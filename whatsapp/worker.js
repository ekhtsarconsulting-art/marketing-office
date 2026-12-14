// موظفة الواتساب: ترد على العملاء، تجمع تفاصيل المشروع، وترسل لك الملخص.
// تعمل على Cloudflare Workers (مجاني) مع WhatsApp Business Cloud API و Gemini.
//
// الأسرار المطلوبة (Settings → Variables and Secrets):
//   WA_TOKEN            رمز الوصول الدائم من Meta (System User token)
//   WA_PHONE_ID         Phone number ID لرقم الأعمال
//   WA_VERIFY_TOKEN     أي كلمة تختارها لتأكيد الـ Webhook
//   WA_APP_SECRET       App Secret لتطبيق Meta (للتحقق من توقيع الرسائل)
//   GEMINI_API_KEY      مفتاح Gemini
//   DASHBOARD_USERS     نفس مستخدمي لوحة المتابعة (سطر لكل مستخدم: الاسم:كلمة_المرور)
//   OWNER_WHATSAPP      رقمك الشخصي بصيغة دولية بدون + (مثال 9665xxxxxxxx)
// متغيرات اختيارية:
//   COMPANY_NAME, ALLOWED_ORIGIN (رابط لوحة المتابعة), GEMINI_MODEL
//   TELEGRAM_BOT_TOKEN  لإشعارات فورية مجانية على تيليجرام (اختياري)
//
// وضع مجاني بالكامل: لا تُرسل أي رسالة قالب مدفوعة. كل الرسائل ردود داخل نافذة 24 ساعة (مجانية).
// إذا كانت نافذتك مغلقة تُحفظ الإشعارات وتصلك فور مراسلتك لرقم الأعمال، وتصلك فورًا على تيليجرام إن فعّلته.
// ربط KV باسم: CONV

const GRAPH = "https://graph.facebook.com/v21.0";
const MAX_TURNS = 40;

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    const cors = corsHeaders(env, req);
    if (req.method === "OPTIONS") return new Response(null, { headers: cors });
    try {
      if (url.pathname === "/webhook" && req.method === "GET") return verifyWebhook(url, env);
      if (url.pathname === "/webhook" && req.method === "POST") {
        const raw = await req.text();
        if (!(await validSignature(raw, req.headers.get("x-hub-signature-256"), env))) return new Response("bad signature", { status: 401 });
        ctx.waitUntil(handleWebhook(JSON.parse(raw), env).catch(e => console.error("webhook", e)));
        return new Response("ok");
      }
      if (url.pathname.startsWith("/api/")) {
        const user = authorized(req, env);
        if (!user) return json({ error: "unauthorized" }, 401, cors);
        if (url.pathname === "/api/marks" && req.method === "GET") return json((await env.CONV.get("marks", "json")) || {}, 200, cors);
        if (url.pathname === "/api/marks" && req.method === "POST") return json(await setMark(await req.json(), user, env), 200, cors);
        if (url.pathname === "/api/conversations" && req.method === "GET") return json(await listConversations(env), 200, cors);
        if (url.pathname === "/api/report" && req.method === "POST") { const b = await req.json(); await notifyOwnerText(env, `📊 التقرير اليومي ${b.date || ""}\n\n${String(b.text || "").slice(0, 3500)}`); return json({ ok: true }, 200, cors); }
        if (url.pathname === "/api/status" && req.method === "POST") return json(await setStatus(await req.json(), env), 200, cors);
        if (url.pathname === "/api/assistant" && req.method === "POST") return json(await assistantChat(await req.json(), user, env), 200, cors);
        if (url.pathname === "/api/assistant/apply" && req.method === "POST") return json(await assistantApply(await req.json(), user, env), 200, cors);
      }
      if (url.pathname === "/") return new Response("موظفة الواتساب تعمل ✅", { headers: { "content-type": "text/plain; charset=utf-8" } });
      return new Response("not found", { status: 404 });
    } catch (e) {
      console.error(e);
      return json({ error: String(e.message || e) }, 500, cors);
    }
  },
};

// ---------------------------------------------------------------- أمان
function corsHeaders(env, req) {
  const origin = req.headers.get("origin") || "";
  const allowed = (env.ALLOWED_ORIGIN || "").replace(/\/+$/, "");
  const ok = allowed ? origin === new URL(allowed).origin : true;
  return {
    "access-control-allow-origin": ok ? origin || "*" : "null",
    "access-control-allow-headers": "content-type, x-dashboard-user, x-dashboard-password",
    "access-control-allow-methods": "GET, POST, OPTIONS",
    vary: "origin",
  };
}
function safeEqual(a, b) {
  if (!b || a.length !== b.length) return false;
  let d = 0; for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}
// يعيد اسم المستخدم إذا كانت بيانات الدخول صحيحة
function authorized(req, env) {
  const pw = req.headers.get("x-dashboard-password") || "";
  let name = ""; try { name = decodeURIComponent(req.headers.get("x-dashboard-user") || "").trim().toLowerCase(); } catch { /* */ }
  for (const line of (env.DASHBOARD_USERS || "").split(/\r?\n|;/)) {
    const i = line.indexOf(":"); if (i < 1) continue;
    const u = line.slice(0, i).trim(), p = line.slice(i + 1).trim();
    if (u.toLowerCase() === name && safeEqual(pw, p)) return u;
  }
  if (env.DASHBOARD_PASSWORD && safeEqual(pw, env.DASHBOARD_PASSWORD)) return name || "admin";
  return null;
}
async function setMark(b, user, env) {
  const marks = (await env.CONV.get("marks", "json")) || {};
  const id = String(b.lead_id || "").slice(0, 40); if (!id) return { ok: false };
  if (b.sent) marks[id] = { by: user, at: new Date().toISOString() }; else delete marks[id];
  await env.CONV.put("marks", JSON.stringify(marks));
  return { ok: true, marks };
}
function verifyWebhook(url, env) {
  if (url.searchParams.get("hub.mode") === "subscribe" && url.searchParams.get("hub.verify_token") === env.WA_VERIFY_TOKEN)
    return new Response(url.searchParams.get("hub.challenge"));
  return new Response("forbidden", { status: 403 });
}
async function validSignature(raw, header, env) {
  if (!env.WA_APP_SECRET) return true; // يُفضل ضبطه
  if (!header || !header.startsWith("sha256=")) return false;
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(env.WA_APP_SECRET), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(raw));
  const hex = [...new Uint8Array(sig)].map(b => b.toString(16).padStart(2, "0")).join("");
  return hex === header.slice(7);
}
const json = (o, status = 200, headers = {}) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json; charset=utf-8", ...headers } });

// ---------------------------------------------------------------- التخزين
const convKey = wa => `conv:${wa}`;
async function getConv(env, wa) { return (await env.CONV.get(convKey(wa), "json")) || null; }
async function saveConv(env, c) {
  c.updated_at = new Date().toISOString();
  c.messages = c.messages.slice(-MAX_TURNS * 2);
  await env.CONV.put(convKey(c.wa_id), JSON.stringify(c), { metadata: { name: c.name, status: c.status, updated_at: c.updated_at } });
}
function newConv(wa, name) {
  return { wa_id: wa, name: name || "", status: "active", source: "inbound", lead: null, summary: null, messages: [], created_at: new Date().toISOString() };
}
async function listConversations(env) {
  const out = []; let cursor;
  do {
    const r = await env.CONV.list({ prefix: "conv:", cursor, limit: 1000 });
    for (const k of r.keys) out.push(k.name);
    cursor = r.list_complete ? null : r.cursor;
  } while (cursor && out.length < 300);
  const convs = (await Promise.all(out.slice(0, 200).map(k => env.CONV.get(k, "json")))).filter(Boolean);
  convs.sort((a, b) => (b.updated_at || "").localeCompare(a.updated_at || ""));
  return { conversations: convs.map(c => ({ ...c, messages: c.messages.slice(-30) })) };
}

// ---------------------------------------------------------------- واتساب
async function waSend(env, to, payload) {
  const r = await fetch(`${GRAPH}/${env.WA_PHONE_ID}/messages`, {
    method: "POST",
    headers: { authorization: `Bearer ${env.WA_TOKEN}`, "content-type": "application/json" },
    body: JSON.stringify({ messaging_product: "whatsapp", to, ...payload }),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(data?.error?.message || `WhatsApp ${r.status}`), { code: data?.error?.code });
  return data;
}
const sendText = (env, to, body) => waSend(env, to, { type: "text", text: { body: body.slice(0, 4000), preview_url: false } });
async function markRead(env, id) { try { await waSend(env, undefined, { status: "read", message_id: id }); } catch { /* غير مهم */ } }

// ---------------------------------------------------------------- استقبال الرسائل
async function handleWebhook(body, env) {
  for (const entry of body.entry || []) for (const ch of entry.changes || []) {
    const v = ch.value || {};
    const names = Object.fromEntries((v.contacts || []).map(c => [c.wa_id, c.profile?.name || ""]));
    for (const msg of v.messages || []) {
      if (await env.CONV.get(`msg:${msg.id}`)) continue; // تكرار من Meta
      await env.CONV.put(`msg:${msg.id}`, "1", { expirationTtl: 86400 });
      const from = msg.from;
      if (from === env.OWNER_WHATSAPP) { await ownerMessage(env, msg); continue; }
      await customerMessage(env, from, names[from], msg);
    }
  }
}

function messageText(msg) {
  switch (msg.type) {
    case "text": return msg.text.body;
    case "button": return msg.button.text;
    case "interactive": return msg.interactive.button_reply?.title || msg.interactive.list_reply?.title || "";
    case "location": return `📍 الموقع: ${msg.location.name || ""} ${msg.location.address || ""} (${msg.location.latitude}, ${msg.location.longitude})`;
    case "image": return `[صورة] ${msg.image.caption || ""}`;
    case "document": return `[ملف: ${msg.document.filename || ""}] ${msg.document.caption || ""}`;
    case "audio": return "[رسالة صوتية]";
    default: return `[${msg.type}]`;
  }
}

const STOP_WORDS = /^(stop|إيقاف|ايقاف|الغاء الاشتراك|لا ترسل)/i;

async function customerMessage(env, from, profileName, msg) {
  let c = await getConv(env, from);
  if (!c) c = newConv(from, profileName);
  if (!c.name && profileName) c.name = profileName;
  const text = messageText(msg).trim();
  c.messages.push({ role: "user", text, t: new Date().toISOString() });
  await markRead(env, msg.id);

  if (STOP_WORDS.test(text)) {
    c.status = "opted_out"; await saveConv(env, c);
    await sendText(env, from, "تم، لن نرسل لك رسائل أخرى. شكرًا لك 🌷");
    return;
  }
  if (c.status === "opted_out") { await saveConv(env, c); return; }
  if (c.status === "handover") { await saveConv(env, c); await notifyOwner(env, c, `رسالة جديدة من ${c.name || from}: ${text}`); return; }

  let ai;
  try { ai = await think(env, c, msg.type === "audio"); }
  catch (e) { console.error("gemini", e); ai = { reply: "شكرًا لتواصلك، سيرد عليك أحد مهندسينا قريبًا بإذن الله.", status: "handover" }; }

  if (ai.reply) { await sendText(env, from, ai.reply); c.messages.push({ role: "model", text: ai.reply, t: new Date().toISOString() }); }
  if (ai.summary) c.summary = { ...(c.summary || {}), ...ai.summary };
  const wasDone = ["qualified", "not_interested"].includes(c.status);
  if (ai.status && ai.status !== "active") c.status = ai.status;
  await saveConv(env, c);
  if (!wasDone && ["qualified", "handover"].includes(c.status)) await notifyOwner(env, c);
}

function systemPrompt(env, c) {
  const company = env.COMPANY_NAME || "مكتب الاستشارات الهندسية";
  return `أنتِ "لمى"، أخصائية خدمة العملاء في ${company} بالسعودية. خدماتنا: التصميم المعماري والإنشائي، استخراج رخص البناء وتعديلها (بلدي)، الإشراف الهندسي الميداني، والاستشارات الهندسية العامة، للأفراد والشركات.
مهمتك: محادثة العميل بلطف وباختصار (بلهجة سعودية مهذبة قريبة من الفصحى)، وفهم مشروعه، وجمع هذه المعلومات تدريجيًا بسؤال أو سؤالين في كل رسالة فقط:
1) الاسم وصفة العميل (فرد/شركة واسمها) 2) نوع المشروع (فيلا، عمارة، تجاري، ترميم...) 3) المدينة والحي 4) مساحة الأرض أو المبنى 5) الخدمة المطلوبة 6) مرحلة المشروع الحالية (أرض فقط، يوجد مخطط، تحت التنفيذ...) 7) الموعد المتوقع للبدء 8) الميزانية التقريبية (اختياري، لا تلحّي) 9) أفضل وقت للاتصال.
قواعد: لا تذكري أسعارًا أو مدد إنجاز محددة، ولا تعدي بشيء نيابة عن المهندسين. إذا سأل العميل عن السعر قولي إن المهندس سيرسل عرضًا بعد فهم التفاصيل.
إذا طلب العميل التحدث مع مهندس/إنسان، أو كان الأمر عاجلًا أو شكوى، اجعلي status = "handover".
عندما تكتمل المعلومات الأساسية (1،2،3،5 على الأقل) اشكري العميل وأخبريه أن المهندس سيتواصل معه، واجعلي status = "qualified".
إذا قال إنه غير مهتم، اشكريه بلطف واجعلي status = "not_interested". خلاف ذلك status = "active".
${c.lead ? `معلومات سابقة عن هذا العميل من فريق البحث: ${JSON.stringify(c.lead)}. نحن من بدأنا التواصل معه بخصوص هذا المشروع.` : "العميل هو من بدأ المحادثة."}
${c.summary ? `ما جمعناه حتى الآن: ${JSON.stringify(c.summary)}` : ""}
أعيدي JSON فقط: {"reply": "ردك للعميل", "status": "active|qualified|handover|not_interested",
"summary": {"name": "", "client_type": "", "company": "", "project_type": "", "city": "", "area": "", "service": "", "stage": "", "timeline": "", "budget": "", "call_time": "", "notes": "", "interest": "مرتفع|متوسط|منخفض"}}`;
}

async function think(env, c, isAudio) {
  const contents = c.messages.map(m => ({ role: m.role === "model" ? "model" : "user", parts: [{ text: m.text }] }));
  if (isAudio) contents.push({ role: "user", parts: [{ text: "(ملاحظة للنظام: أرسل العميل رسالة صوتية لا يمكنك سماعها، اطلبي منه بلطف كتابة التفاصيل)" }] });
  const body = JSON.stringify({ systemInstruction: { parts: [{ text: systemPrompt(env, c) }] }, contents, generationConfig: { temperature: 0.5, responseMimeType: "application/json" } });
  const call = m => fetch(`https://generativelanguage.googleapis.com/v1beta/models/${m}:generateContent`, { method: "POST", headers: { "content-type": "application/json", "x-goog-api-key": env.GEMINI_API_KEY }, body });
  let model = env.GEMINI_MODEL || (await env.CONV.get("gemini:model")) || "gemini-2.5-flash";
  let r = await call(model);
  for (let i = 0; i < 3 && [404, 429, 500, 503].includes(r.status); i++) {
    // الموديل غير متاح أو نفدت حصته المجانية: ننتقل لموديل آخر
    model = await pickModel(env, model); await env.CONV.put("gemini:model", model); r = await call(model);
  }
  if (!r.ok) throw new Error(`gemini ${r.status}: ${(await r.text()).slice(0, 200)}`);
  const d = await r.json();
  const text = d.candidates?.[0]?.content?.parts?.map(p => p.text || "").join("") || "{}";
  const out = JSON.parse(text.replace(/^```(json)?|```$/g, "").trim());
  if (!["active", "qualified", "handover", "not_interested"].includes(out.status)) out.status = "active";
  if (out.summary) for (const k of Object.keys(out.summary)) if (!out.summary[k]) delete out.summary[k];
  return out;
}

async function pickModel(env, exclude = "") {
  // الموديل الافتراضي لم يعد متاحًا: نختار أحدث موديل flash تلقائيًا
  const d = await (await fetch(`https://generativelanguage.googleapis.com/v1beta/models?pageSize=200`, { headers: { "x-goog-api-key": env.GEMINI_API_KEY } })).json();
  const names = (d.models || []).filter(m => (m.supportedGenerationMethods || []).includes("generateContent")).map(m => m.name.split("/")[1])
    .filter(n => n.includes("gemini") && n !== exclude && !/image|tts|embedding|audio|live/.test(n));
  const rank = n => [n.includes("flash"), !n.includes("lite"), !/preview|exp/.test(n), n];
  names.sort((a, b) => { const x = rank(a), y = rank(b); for (let i = 0; i < 4; i++) if (x[i] !== y[i]) return x[i] > y[i] ? 1 : -1; return 0; });
  if (!names.length) throw new Error("no gemini model");
  return names.at(-1);
}

// ---------------------------------------------------------------- إشعار صاحب المكتب
function summaryText(c) {
  const s = c.summary || {};
  const label = { name: "الاسم", client_type: "النوع", company: "الشركة", project_type: "المشروع", city: "المدينة", area: "المساحة", service: "الخدمة", stage: "المرحلة", timeline: "الموعد", budget: "الميزانية", call_time: "وقت الاتصال", interest: "الاهتمام", notes: "ملاحظات" };
  const lines = Object.entries(label).filter(([k]) => s[k]).map(([k, l]) => `• ${l}: ${s[k]}`);
  const st = { qualified: "✅ عميل مؤهل", handover: "🙋 يطلب التحدث مع مهندس", active: "💬 محادثة جارية" }[c.status] || c.status;
  return `${st}\n📞 wa.me/${c.wa_id}\n${lines.join("\n")}`;
}
async function notifyOwner(env, c, extra) {
  await notifyOwnerText(env, extra ? `${extra}\n\n${summaryText(c)}` : summaryText(c));
}
async function notifyOwnerText(env, body) {
  await telegram(env, body);
  if (!env.OWNER_WHATSAPP) return;
  try { await sendText(env, env.OWNER_WHATSAPP, body); }
  catch (e) {
    // نافذة الـ 24 ساعة مغلقة: لا نرسل قالبًا مدفوعًا، نحفظ الرسالة وتصلك مجانًا عندما تراسل رقم الأعمال
    const q = (await env.CONV.get("owner:pending", "json")) || [];
    q.push({ body, t: new Date().toISOString() });
    await env.CONV.put("owner:pending", JSON.stringify(q.slice(-30)));
  }
}
async function flushPending(env) {
  const q = (await env.CONV.get("owner:pending", "json")) || [];
  if (!q.length) return 0;
  await env.CONV.put("owner:pending", "[]");
  for (const m of q) await sendText(env, env.OWNER_WHATSAPP, m.body);
  return q.length;
}
async function telegram(env, text) {
  if (!env.TELEGRAM_BOT_TOKEN) return;
  const api = `https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}`;
  try {
    let chat = env.TELEGRAM_CHAT_ID || (await env.CONV.get("tg:chat"));
    if (!chat) {
      // أول مرة: نلتقط محادثتك تلقائيًا بعد أن ترسل /start للبوت
      const u = await (await fetch(`${api}/getUpdates`)).json();
      chat = u.result?.map(x => x.message?.chat?.id).filter(Boolean).pop();
      if (!chat) return;
      await env.CONV.put("tg:chat", String(chat));
    }
    await fetch(`${api}/sendMessage`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ chat_id: chat, text: text.slice(0, 4000) }) });
  } catch (e) { console.error("telegram", e); }
}
async function ownerMessage(env, msg) {
  // رسالتك لرقم الأعمال تفتح نافذة 24 ساعة لتصلك الملخصات مجانًا. أرسل "ملخص" لعرض آخر العملاء.
  const t = messageText(msg).trim();
  const flushed = await flushPending(env);
  if (/ملخص|تقرير/.test(t)) {
    const { conversations } = await listConversations(env);
    const recent = conversations.filter(c => c.status !== "opted_out").slice(0, 5);
    await sendText(env, env.OWNER_WHATSAPP, recent.length ? recent.map(summaryText).join("\n\n———\n\n") : "لا توجد محادثات بعد.");
  } else if (!flushed) {
    await sendText(env, env.OWNER_WHATSAPP, "أهلًا 👋 ستصلك ملخصات العملاء هنا مجانًا لمدة 24 ساعة من آخر رسالة منك. أرسل «ملخص» لعرض آخر 5 عملاء.");
  }
}

async function setStatus(b, env) {
  const c = await getConv(env, String(b.wa_id || ""));
  if (!c) return { ok: false };
  if (["active", "qualified", "handover", "not_interested", "done"].includes(b.status)) c.status = b.status;
  await saveConv(env, c);
  return { ok: true };
}


// ================================================================ مساعد اللوحة
// يجيب عن أسئلتك حول العملاء والنتائج، ويقترح تعديلات بسيطة (كلمات بحث، خدمات، درجات).
// لا يُنفَّذ أي تعديل إلا بعد ضغطك «تنفيذ» في اللوحة. التعديلات تُحفظ في agents/settings.json على GitHub.
const SETTING_LISTS = {
  extra_services: "خدمة", extra_news_queries: "كلمة بحث أخبار", extra_tender_queries: "كلمة بحث منافسات",
  extra_individual_queries: "كلمة بحث طلبات الأفراد", extra_award_queries: "كلمة بحث الفائزين بالعقود",
  extra_platform_queries: "كلمة بحث منصات المقاولات",
};
const ASSIST_RULES = `أنت مساعد ذكي داخل لوحة «مكتب التسويق» لمكتب استشارات هندسية في الرياض. صاحب المكتب يكلمك بالعربية.
مهامك: الإجابة عن أسئلته اعتمادًا على البيانات المرفقة فقط (لا تخترع عملاء أو أرقامًا)، وشرح ما يفعله الفريق، واقتراح تعديلات بسيطة عند طلبه.
التعديلات المتاحة فقط (اقترحها في actions ولا تقل إنها نُفذت، لأنها تحتاج ضغطه على «تنفيذ»):
- {"type":"add","list":"extra_services|extra_news_queries|extra_tender_queries|extra_individual_queries|extra_award_queries|extra_platform_queries","value":"نص"}
- {"type":"remove","value":"النص كما هو في الإعدادات الحالية"}
- {"type":"set","key":"draft_min_score|riyadh_score_bonus","value":رقم}
- {"type":"run_now"} لتشغيل دورة للفريق الآن
كلمات البحث تكون قصيرة (3-6 كلمات) كما يكتبها الناس في Google، وأضف «الرياض» إذا كانت تخص الرياض. كلمات منصات المقاولات تبدأ بـ site:النطاق (مثل site:batengate.com مشروع الرياض).
إذا طلب شيئًا أكبر من هذه التعديلات (تغيير طريقة عمل الفريق، شاشة جديدة، ربط خدمة) فقل له بوضوح إن هذا يُطلب من Claude في محادثة المشروع.
لا تعطِ عروض أسعار ولا توقع عقودًا. ردك مختصر وواضح بدون Markdown ثقيل.
أعد JSON فقط: {"reply":"ردك","actions":[...]}`;

async function llmJSON(env, system, messages) {
  const tries = [];
  if (env.OPENROUTER_API_KEY) tries.push(async () => {
    const call = model => fetch("https://openrouter.ai/api/v1/chat/completions", {
      method: "POST", headers: { authorization: `Bearer ${env.OPENROUTER_API_KEY}`, "content-type": "application/json", "x-title": "marketing-office" },
      body: JSON.stringify({ model, temperature: 0.3,
        messages: [{ role: "system", content: system }, ...messages.map(m => ({ role: m.role === "user" ? "user" : "assistant", content: m.text }))] }),
    });
    let model = env.KIMI_MODEL || (await env.CONV.get("or:model")) || "moonshotai/kimi-k2:free";
    let r = await call(model);
    // الموديل غير متاح مجانًا الآن (404/400/429): نختار تلقائيًا أفضل موديل مجاني متاح ونحفظه
    for (const m of r.ok ? [] : await freeModels(env, model)) {
      r = await call(m);
      if (r.ok) { await env.CONV.put("or:model", m); break; }
    }
    if (!r.ok) throw new Error(`kimi ${r.status}: ${(await r.text()).slice(0, 120)}`);
    return (await r.json()).choices?.[0]?.message?.content || "";
  });
  if (env.GEMINI_API_KEY) tries.push(async () => {
    const body = JSON.stringify({ systemInstruction: { parts: [{ text: system }] },
      contents: messages.map(m => ({ role: m.role === "user" ? "user" : "model", parts: [{ text: m.text }] })),
      generationConfig: { temperature: 0.3, responseMimeType: "application/json" } });
    let model = env.GEMINI_MODEL || (await env.CONV.get("gemini:model")) || "gemini-2.5-flash";
    const call = m => fetch(`https://generativelanguage.googleapis.com/v1beta/models/${m}:generateContent`, { method: "POST", headers: { "content-type": "application/json", "x-goog-api-key": env.GEMINI_API_KEY }, body });
    let r = await call(model);
    for (let i = 0; i < 2 && [404, 429, 500, 503].includes(r.status); i++) { model = await pickModel(env, model); r = await call(model); }
    if (!r.ok) throw new Error(`gemini ${r.status}`);
    const d = await r.json();
    return d.candidates?.[0]?.content?.parts?.map(p => p.text || "").join("") || "";
  });
  let last = "لا يوجد مفتاح ذكاء اصطناعي (OPENROUTER_API_KEY أو GEMINI_API_KEY)";
  for (const t of tries) {
    try {
      const text = await t();
      const m = text.match(/\{[\s\S]*\}/);
      return JSON.parse(m ? m[0] : text);
    } catch (e) { last = String(e.message || e); }
  }
  throw new Error(last);
}

async function freeModels(env, exclude) {
  try {
    const d = await (await fetch("https://openrouter.ai/api/v1/models")).json();
    const free = (d.data || []).map(m => m.id).filter(id => id.endsWith(":free") && id !== exclude);
    const score = id => (/kimi|moonshot/i.test(id) ? 0 : /deepseek|qwen|llama-3\.3|gemini|mistral/i.test(id) ? 1 : 2);
    return free.sort((a, b) => score(a) - score(b)).slice(0, 4);
  } catch { return []; }
}

function cleanActions(list) {
  const out = [];
  for (const a of Array.isArray(list) ? list : []) {
    if (a?.type === "add" && SETTING_LISTS[a.list] && typeof a.value === "string" && a.value.trim())
      out.push({ type: "add", list: a.list, value: a.value.trim().slice(0, 120) });
    else if (a?.type === "remove" && typeof a.value === "string" && a.value.trim())
      out.push({ type: "remove", value: a.value.trim().slice(0, 200) });
    else if (a?.type === "set" && ["draft_min_score", "riyadh_score_bonus"].includes(a.key) && Number.isFinite(+a.value))
      out.push({ type: "set", key: a.key, value: Math.round(+a.value) });
    else if (a?.type === "run_now") out.push({ type: "run_now" });
  }
  return out.slice(0, 10);
}
function describeAction(a) {
  if (a.type === "add") return `إضافة ${SETTING_LISTS[a.list]}: «${a.value}»`;
  if (a.type === "remove") return `حذف: «${a.value}»`;
  if (a.type === "set") return `${a.key === "draft_min_score" ? "أقل درجة لكتابة مسودة" : "علاوة عملاء الرياض"} = ${a.value}`;
  return "تشغيل دورة للفريق الآن";
}

async function assistantChat(b, user, env) {
  const msgs = (Array.isArray(b.messages) ? b.messages : []).slice(-12)
    .map(m => ({ role: m.role === "user" ? "user" : "assistant", text: String(m.text || "").slice(0, 2000) })).filter(m => m.text);
  if (!msgs.length || msgs.at(-1).role !== "user") return { reply: "اكتب سؤالك أو طلبك.", actions: [] };
  const ctx = JSON.stringify(b.context || {}).slice(0, 24000);
  const system = `${ASSIST_RULES}\n\nالمستخدم: ${user}\nالتاريخ: ${new Date().toISOString()}\nبيانات اللوحة الحالية (JSON):\n${ctx}`;
  const out = await llmJSON(env, system, msgs);
  const actions = cleanActions(out.actions).map(a => ({ ...a, label: describeAction(a) }));
  return { reply: String(out.reply || "").slice(0, 4000), actions, can_apply: !!(env.GH_TOKEN && env.GH_REPO) };
}

async function gh(env, path, init = {}) {
  const r = await fetch(`https://api.github.com/repos/${env.GH_REPO}${path}`, {
    ...init, headers: { authorization: `Bearer ${env.GH_TOKEN}`, accept: "application/vnd.github+json", "user-agent": "marketing-office-assistant", "content-type": "application/json", ...(init.headers || {}) },
  });
  if (!r.ok && r.status !== 204) throw new Error(`GitHub ${r.status}: ${(await r.text()).slice(0, 150)}`);
  return r.status === 204 ? {} : r.json();
}
const b64e = s => btoa(String.fromCharCode(...new TextEncoder().encode(s)));
const b64d = s => new TextDecoder().decode(Uint8Array.from(atob(s.replace(/\n/g, "")), c => c.charCodeAt(0)));

async function assistantApply(b, user, env) {
  if (!env.GH_TOKEN || !env.GH_REPO) throw new Error("أضف GH_TOKEN و GH_REPO في إعدادات Cloudflare لتفعيل التنفيذ");
  const actions = cleanActions(b.actions);
  if (!actions.length) return { ok: true, done: [] };
  const done = [];
  const edits = actions.filter(a => a.type !== "run_now");
  if (edits.length) {
    const path = "/contents/agents/settings.json";
    const file = await gh(env, path);
    const st = JSON.parse(b64d(file.content));
    for (const a of edits) {
      if (a.type === "add") { st[a.list] = st[a.list] || []; if (!st[a.list].includes(a.value)) st[a.list].push(a.value); st.removed = (st.removed || []).filter(x => x !== a.value); }
      if (a.type === "remove") { for (const k of Object.keys(SETTING_LISTS)) st[k] = (st[k] || []).filter(x => x !== a.value); st.removed = [...new Set([...(st.removed || []), a.value])]; }
      if (a.type === "set") st[a.key] = a.value;
      done.push(describeAction(a));
    }
    await gh(env, path, { method: "PUT", body: JSON.stringify({
      message: `تعديل من مساعد اللوحة (${user}): ${done.join("، ").slice(0, 200)}`,
      content: b64e(JSON.stringify(st, null, 2) + "\n"), sha: file.sha,
      committer: { name: "marketing-office-assistant", email: "actions@users.noreply.github.com" } }) });
  }
  if (actions.some(a => a.type === "run_now")) {
    await gh(env, "/actions/workflows/office.yml/dispatches", { method: "POST", body: JSON.stringify({ ref: "main" }) });
    done.push("بدأت دورة جديدة للفريق (تظهر نتائجها خلال 5-10 دقائق)");
  }
  return { ok: true, done };
}
