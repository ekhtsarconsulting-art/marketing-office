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
  for (const line of (env.DASHBOARD_USERS || "").split(/\r?\n/)) {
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
