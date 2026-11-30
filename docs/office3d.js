// المكتب الافتراضي ثلاثي الأبعاد: غرفة، مكاتب، وشخصيات تتحرك وتعمل وتتبادل الملفات.
import * as THREE from "three";
import { OrbitControls } from "./vendor/OrbitControls.js";

const TAU = Math.PI * 2;
const CORRIDOR_X = -4.3;
const lerp = (a, b, t) => a + (b - a) * t;
const damp = (a, b, k, dt) => lerp(a, b, 1 - Math.exp(-k * dt));
const angDamp = (a, b, k, dt) => { let d = ((b - a + Math.PI) % TAU + TAU) % TAU - Math.PI; return a + d * (1 - Math.exp(-k * dt)); };
const rand = (a, b) => a + Math.random() * (b - a);

function mat(color, o = {}) { return new THREE.MeshStandardMaterial({ color, roughness: 0.75, metalness: 0.05, ...o }); }
function box(w, h, d, m) { const x = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); x.castShadow = x.receiveShadow = true; return x; }
function cyl(rt, rb, h, m, seg = 20) { const x = new THREE.Mesh(new THREE.CylinderGeometry(rt, rb, h, seg), m); x.castShadow = x.receiveShadow = true; return x; }
function sph(r, m, ws = 24, hs = 16) { const x = new THREE.Mesh(new THREE.SphereGeometry(r, ws, hs), m); x.castShadow = true; return x; }
function at(o, x, y, z) { o.position.set(x, y, z); return o; }

function canvasTex(w, h, draw) {
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  draw(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}

// ------------------------------------------------------------ الغرفة
function buildRoom(scene, refs) {
  const carpet = canvasTex(512, 512, (g, w, h) => {
    g.fillStyle = "#24365a"; g.fillRect(0, 0, w, h);
    for (let i = 0; i < 2600; i++) { g.fillStyle = `rgba(255,255,255,${Math.random() * 0.035})`; g.fillRect(Math.random() * w, Math.random() * h, 2, 2); }
    g.strokeStyle = "rgba(255,255,255,0.04)"; g.lineWidth = 2;
    for (let i = 0; i < w; i += 64) { g.beginPath(); g.moveTo(i, 0); g.lineTo(i, h); g.stroke(); g.beginPath(); g.moveTo(0, i); g.lineTo(w, i); g.stroke(); }
  });
  carpet.wrapS = carpet.wrapT = THREE.RepeatWrapping; carpet.repeat.set(5, 3.5);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(20, 14), mat("#ffffff", { map: carpet, roughness: 0.95 }));
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);
  // قاعدة الأرضية
  const base = box(20.4, 0.3, 14.4, mat("#18243b")); at(base, -0.0, -0.151, 0); scene.add(base);

  const wallM = mat("#e8ecf1", { roughness: 0.9 });
  const back = box(20.4, 4.2, 0.2, wallM); at(back, 0, 2.1, -7.1); scene.add(back);
  const left = box(0.2, 4.2, 14.4, wallM); at(left, -10.1, 2.1, 0); scene.add(left);
  const skirtM = mat("#b9c2cf");
  scene.add(at(box(20.4, 0.14, 0.24, skirtM), 0, 0.07, -6.98));
  scene.add(at(box(0.24, 0.14, 14.4, skirtM), -9.98, 0.07, 0));

  // النوافذ
  refs.panes = [];
  const frameM = mat("#ffffff");
  for (const x of [1.2, 4.8, 8.3]) {
    const fr = box(2.6, 2.0, 0.12, frameM); at(fr, x, 2.35, -6.97); scene.add(fr);
    const pane = new THREE.Mesh(new THREE.PlaneGeometry(2.4, 1.8), new THREE.MeshStandardMaterial({ color: "#bfe0ff", emissive: "#9fd0ff", emissiveIntensity: 0.9, roughness: 0.2 }));
    at(pane, x, 2.35, -6.9); scene.add(pane); refs.panes.push(pane);
    scene.add(at(box(0.06, 1.8, 0.05, frameM), x, 2.35, -6.88));
    scene.add(at(box(2.4, 0.06, 0.05, frameM), x, 2.35, -6.88));
    scene.add(at(box(2.8, 0.08, 0.3, frameM), x, 1.32, -6.88)); // عتبة
  }
  // لوحة القسم
  const signT = canvasTex(1024, 200, (g, w, h) => {
    g.fillStyle = "#1d2b44"; g.beginPath(); g.roundRect(0, 0, w, h, 36); g.fill();
    g.fillStyle = "#ffffff"; g.textAlign = "center"; g.textBaseline = "middle"; g.direction = "rtl";
    let fs = 72; const txt = "قسم التطوير · فريق التسويق والبحث";
    do { g.font = `800 ${fs}px Tajawal, sans-serif`; fs -= 2; } while (g.measureText(txt).width > w - 90 && fs > 20);
    g.fillText("قسم التطوير · فريق التسويق والبحث", w / 2, h / 2 + 6);
  });
  const sign = new THREE.Mesh(new THREE.PlaneGeometry(4.2, 0.82), new THREE.MeshStandardMaterial({ map: signT, transparent: true, roughness: 0.5 }));
  at(sign, -2.2, 3.15, -6.98); scene.add(sign);
  // مكيف
  const ac = box(1.7, 0.45, 0.35, mat("#f8fafc")); at(ac, -2.2, 3.85, -6.85); scene.add(ac);
  scene.add(at(box(1.5, 0.04, 0.05, mat("#cbd5e1")), -2.2, 3.66, -6.67));
  // ساعة حائط حقيقية
  const clock = new THREE.Group(); at(clock, -6.6, 3.0, -6.97); scene.add(clock);
  const face = cyl(0.42, 0.42, 0.06, mat("#ffffff"), 40); face.rotation.x = Math.PI / 2; clock.add(face);
  const rim = new THREE.Mesh(new THREE.TorusGeometry(0.42, 0.045, 12, 48), mat("#d0453b")); clock.add(rim);
  for (let i = 0; i < 12; i++) { const t = box(0.03, 0.07, 0.02, mat("#1b2333")); const a = i / 12 * TAU; at(t, Math.sin(a) * 0.34, Math.cos(a) * 0.34, 0.04); t.rotation.z = -a; clock.add(t); }
  const mkHand = (len, w) => { const g = new THREE.Group(); const m = box(w, len, 0.02, mat("#1b2333")); m.position.y = len / 2; g.add(m); g.position.z = 0.06; clock.add(g); return g; };
  refs.hourHand = mkHand(0.2, 0.04); refs.minHand = mkHand(0.3, 0.025);

  // مكتبة كتب على الجدار الأيسر
  const shelf = new THREE.Group(); at(shelf, -9.7, 0, -2.6); shelf.rotation.y = Math.PI / 2; scene.add(shelf);
  const woodM = mat("#f3f4f6");
  shelf.add(at(box(2.4, 2.4, 0.5, mat("#d6dbe2")), 0, 1.2, -0.02));
  const colors = ["#3b6fd8", "#d0453b", "#1f9d6a", "#d48a12", "#7c3aed", "#0f766e", "#334155"];
  for (let r = 0; r < 4; r++) {
    shelf.add(at(box(2.3, 0.05, 0.45, woodM), 0, 0.15 + r * 0.58, 0.04));
    let x = -1.05;
    while (x < 1.0) { const w = rand(0.07, 0.13), h = rand(0.32, 0.46); const b = box(w, h, 0.32, mat(colors[(Math.random() * colors.length) | 0])); at(b, x + w / 2, 0.18 + r * 0.58 + h / 2, 0.06); b.rotation.z = Math.random() < 0.1 ? 0.2 : 0; shelf.add(b); x += w + 0.015; }
  }
  // ركن القهوة
  const coffee = new THREE.Group(); at(coffee, -9.55, 0, 0.9); scene.add(coffee);
  coffee.add(at(box(0.8, 0.95, 1.8, mat("#ffffff")), 0, 0.475, 0));
  coffee.add(at(box(0.84, 0.05, 1.84, mat("#475569")), 0, 0.97, 0));
  coffee.add(at(box(0.4, 0.5, 0.36, mat("#1f2937", { metalness: 0.4, roughness: 0.4 })), -0.05, 1.25, -0.4));
  coffee.add(at(box(0.1, 0.08, 0.1, mat("#d0453b", { emissive: "#d0453b", emissiveIntensity: 0.6 })), 0.16, 1.4, -0.4));
  for (let i = 0; i < 3; i++) coffee.add(at(cyl(0.05, 0.04, 0.1, mat("#ffffff")), 0.1, 1.05, 0.2 + i * 0.16));
  coffee.add(at(cyl(0.18, 0.18, 0.5, mat("#93c5fd", { transparent: true, opacity: 0.7 })), 0, 1.25, 0.65));

  // طاولة اجتماعات
  const meet = new THREE.Group(); at(meet, -6.8, 0, 4.0); scene.add(meet);
  meet.add(at(cyl(1.0, 1.0, 0.07, mat("#f8fafc"), 40), 0, 0.76, 0));
  meet.add(at(cyl(0.08, 0.08, 0.72, mat("#94a3b8")), 0, 0.38, 0));
  meet.add(at(cyl(0.45, 0.45, 0.04, mat("#94a3b8")), 0, 0.02, 0));
  meet.add(at(box(0.5, 0.02, 0.35, mat("#ffffff")), 0.2, 0.8, -0.1));
  for (let i = 0; i < 4; i++) { const a = i / 4 * TAU + Math.PI / 4; const c = makeChair("#64748b"); at(c, Math.sin(a) * 1.45, 0, Math.cos(a) * 1.45); c.rotation.y = a + Math.PI; meet.add(c); }

  // كنبة
  const sofa = new THREE.Group(); at(sofa, -9.1, 0, 5.6); sofa.rotation.y = Math.PI / 2; scene.add(sofa);
  const sofaM = mat("#9aa5b4");
  sofa.add(at(box(2.2, 0.42, 0.9, sofaM), 0, 0.3, 0)); sofa.add(at(box(2.2, 0.6, 0.25, sofaM), 0, 0.7, -0.35));
  sofa.add(at(box(0.25, 0.55, 0.9, sofaM), -1.1, 0.45, 0)); sofa.add(at(box(0.25, 0.55, 0.9, sofaM), 1.1, 0.45, 0));
  sofa.add(at(box(0.5, 0.35, 0.15, mat("#3b6fd8")), -0.5, 0.65, -0.2));

  // نباتات (تتمايل قليلًا)
  refs.plants = [];
  for (const [x, z, s] of [[-9.4, -6.4, 1.3], [9.4, -6.4, 1.2], [-9.4, 6.6, 1.0], [9.3, 6.4, 1.1], [-4.3, -6.6, 0.9]]) {
    const p = new THREE.Group(); at(p, x, 0, z); p.scale.setScalar(s); scene.add(p);
    p.add(at(cyl(0.22, 0.17, 0.4, mat("#e2e8f0")), 0, 0.2, 0));
    const leaves = new THREE.Group(); leaves.position.y = 0.4; p.add(leaves);
    for (let i = 0; i < 7; i++) { const l = sph(0.22, mat(i % 2 ? "#16a34a" : "#15803d"), 10, 8); l.scale.set(1, 1.5, 0.6); const a = i / 7 * TAU; at(l, Math.sin(a) * 0.15, 0.3 + (i % 3) * 0.12, Math.cos(a) * 0.15); l.rotation.set(Math.cos(a) * 0.4, 0, -Math.sin(a) * 0.4); leaves.add(l); }
    refs.plants.push({ g: leaves, ph: Math.random() * TAU });
  }
  // مبرد ماء
  const cooler = new THREE.Group(); at(cooler, 9.3, 0, 4.5); scene.add(cooler);
  cooler.add(at(box(0.5, 1.0, 0.5, mat("#f1f5f9")), 0, 0.5, 0));
  cooler.add(at(cyl(0.2, 0.2, 0.55, mat("#60a5fa", { transparent: true, opacity: 0.6 })), 0, 1.28, 0));
}

function makeChair(color) {
  const c = new THREE.Group();
  const m = mat(color, { roughness: 0.6 });
  c.add(at(box(0.55, 0.09, 0.55, m), 0, 0.46, 0));
  c.add(at(box(0.55, 0.65, 0.09, m), 0, 0.82, -0.26));
  c.add(at(cyl(0.035, 0.035, 0.4, mat("#475569")), 0, 0.23, 0));
  for (let i = 0; i < 5; i++) { const leg = box(0.05, 0.04, 0.32, mat("#334155")); const a = i / 5 * TAU; at(leg, Math.sin(a) * 0.15, 0.04, Math.cos(a) * 0.15); leg.rotation.y = a; c.add(leg); }
  return c;
}

// ------------------------------------------------------------ المكاتب
const LAYOUT = {
  bdm: { x: -6.6, z: -4.4, big: true, aisle: -6.15 },
  research: { x: -2.4, z: -3.2, aisle: -4.85 },
  tender: { x: 1.1, z: -3.2, aisle: -4.85 },
  leadgen: { x: 4.6, z: -3.2, aisle: -4.85 },
  intel: { x: 8.0, z: -3.2, aisle: -4.85 },
  whatsapp: { x: -2.4, z: 1.9, aisle: 0.2 },
  qualify: { x: 1.1, z: 1.9, aisle: 0.2 },
  outreach: { x: 4.6, z: 1.9, aisle: 0.2 },
  crm: { x: 8.0, z: 1.9, aisle: 0.2 },
};

function buildDesk(scene, m, L) {
  const g = new THREE.Group(); at(g, L.x, 0, L.z); scene.add(g);
  const w = L.big ? 2.5 : 2.0, d = L.big ? 1.15 : 1.0;
  const top = box(w, 0.07, d, mat(L.big ? "#e5e7eb" : "#f8fafc", { roughness: 0.4 })); at(top, 0, 0.78, 0); g.add(top);
  const legM = mat("#c4ccd7");
  for (const sx of [-1, 1]) g.add(at(box(0.07, 0.75, d - 0.1, legM), sx * (w / 2 - 0.08), 0.375, 0));
  g.add(at(box(w - 0.2, 0.4, 0.04, legM), 0, 0.55, d / 2 - 0.08)); // لوح أمامي
  if (L.big) g.add(at(box(0.5, 0.6, d - 0.15, mat("#d1d5db")), w / 2 - 0.35, 0.42, 0));
  // الشاشة (بجانب الموظف) + لمعان عند العمل
  const mon = new THREE.Group(); at(mon, -0.55, 0.82, 0.12); mon.rotation.y = Math.PI + 0.5; g.add(mon);
  mon.add(at(box(0.08, 0.28, 0.08, mat("#475569")), 0, 0.14, 0));
  mon.add(at(box(0.28, 0.03, 0.2, mat("#475569")), 0, 0.015, 0));
  mon.add(at(box(0.78, 0.48, 0.05, mat("#1f2937")), 0, 0.5, 0));
  const screen = new THREE.Mesh(new THREE.PlaneGeometry(0.72, 0.42), new THREE.MeshStandardMaterial({ color: "#0b1220", emissive: "#2d6cdf", emissiveIntensity: 0.25 }));
  at(screen, 0, 0.5, 0.027); mon.add(screen);
  const logo = sph(0.03, mat("#94a3b8", { emissive: "#60a5fa", emissiveIntensity: 0.2 }), 10, 8); at(logo, 0, 0.55, -0.03); mon.add(logo);
  // لوحة مفاتيح وماوس وكوب وأوراق
  g.add(at(box(0.6, 0.025, 0.2, mat("#cbd5e1")), 0, 0.825, -0.22));
  g.add(at(box(0.08, 0.025, 0.12, mat("#94a3b8")), 0.45, 0.825, -0.22));
  const mug = cyl(0.05, 0.045, 0.11, mat(m.chair)); at(mug, 0.75, 0.87, 0.15); g.add(mug);
  g.add(at(box(0.3, 0.02, 0.4, mat("#ffffff")), 0.55, 0.825, 0.2));
  if (L.big) { const lamp = new THREE.Group(); at(lamp, 0.95, 0.8, 0.3); g.add(lamp); lamp.add(at(cyl(0.12, 0.12, 0.03, mat("#1f2937")), 0, 0.02, 0)); lamp.add(at(cyl(0.02, 0.02, 0.5, mat("#1f2937")), 0, 0.27, 0)); lamp.add(at(cyl(0.06, 0.16, 0.14, mat("#fbbf24", { emissive: "#fbbf24", emissiveIntensity: 0.4 })), 0, 0.53, 0)); }
  // الكرسي
  const chair = makeChair(m.chair); at(chair, L.x, 0, L.z - 0.85); scene.add(chair);
  // حلقة الحالة على الأرض
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.62, 0.72, 48), new THREE.MeshBasicMaterial({ color: "#64748b", transparent: true, opacity: 0.5 }));
  ring.rotation.x = -Math.PI / 2; at(ring, L.x, 0.01, L.z - 0.85); scene.add(ring);
  return { screen, logo, ring, chair };
}

// ------------------------------------------------------------ الشخصيات
const POSES = {
  sit: { hipsY: 0.5, hip: -1.52, knee: 1.5, sh: -0.85, el: -0.75, shZ: 0.05, torso: 0.06 },
  stand: { hipsY: 0.94, hip: 0, knee: 0, sh: 0.02, el: -0.12, shZ: 0.06, torso: 0 },
};

function shemaghTex(red) {
  return canvasTex(256, 256, (g, w, h) => {
    g.fillStyle = "#ffffff"; g.fillRect(0, 0, w, h);
    if (!red) { g.fillStyle = "rgba(0,0,0,0.04)"; for (let i = 0; i < w; i += 16) g.fillRect(i, 0, 2, h); return; }
    g.fillStyle = "#c8102e";
    for (let y = 0; y < h; y += 32) for (let x = 0; x < w; x += 32) { g.fillRect(x, y, 14, 14); g.fillRect(x + 16, y + 16, 14, 14); }
  });
}

class Person {
  constructor(m, L, scene) {
    this.m = m; this.L = L; this.id = m.id;
    this.seat = new THREE.Vector3(L.x, 0, L.z - 0.85);
    this.root = new THREE.Group(); this.root.position.copy(this.seat); this.root.userData.id = m.id; scene.add(this.root);
    this.heading = 0; this.targetHeading = 0;
    this.pose = { ...POSES.sit }; this.poseName = "sit";
    this.queue = []; this.task = null; this.walkPh = 0; this.t = Math.random() * 10;
    this.status = "idle"; this.gesture = 0; this.speed = 1.55;
    this.build();
  }
  build() {
    const m = this.m, skin = mat(m.f ? "#f1c7a5" : "#d9a37f", { roughness: 0.6 });
    const top = mat(m.top), pants = mat(m.pants), shoe = mat("#1f2937");
    const J = this.j = {};
    J.hips = new THREE.Group(); this.root.add(J.hips);
    J.hips.add(at(box(0.36, 0.17, 0.23, pants), 0, 0, 0));
    J.torso = new THREE.Group(); J.hips.add(J.torso);
    const chest = new THREE.Mesh(new THREE.CapsuleGeometry(0.2, 0.3, 6, 16), top); chest.scale.set(1.1, 1, 0.66); chest.castShadow = true; at(chest, 0, 0.3, 0); J.torso.add(chest);
    if (m.tie) { J.torso.add(at(box(0.07, 0.3, 0.02, mat(m.tie)), 0, 0.33, 0.135)); J.torso.add(at(box(0.16, 0.06, 0.03, mat("#ffffff")), 0, 0.5, 0.12)); }
    if (m.bisht) { const b = new THREE.Mesh(new THREE.CapsuleGeometry(0.215, 0.3, 6, 16, 1), mat(m.bisht)); b.scale.set(1.12, 1.02, 0.7); at(b, 0, 0.3, -0.012); b.castShadow = true; J.torso.add(b);
      J.torso.add(at(box(0.18, 0.5, 0.02, mat(m.top)), 0, 0.3, 0.14)); J.torso.add(at(box(0.03, 0.5, 0.02, mat("#d4a017")), -0.1, 0.3, 0.145)); J.torso.add(at(box(0.03, 0.5, 0.02, mat("#d4a017")), 0.1, 0.3, 0.145)); }
    if (m.badge) J.torso.add(at(box(0.06, 0.08, 0.02, mat("#ffffff")), 0.12, 0.42, 0.13));
    // الرأس
    J.head = new THREE.Group(); at(J.head, 0, 0.6, 0); J.head.scale.setScalar(1.18); J.torso.add(J.head);
    J.head.add(at(cyl(0.06, 0.07, 0.1, skin), 0, 0.02, 0));
    const head = sph(0.15, skin); at(head, 0, 0.17, 0); head.scale.set(1, 1.08, 1); J.head.add(head);
    const eyeM = mat("#111827");
    for (const s of [-1, 1]) { J.head.add(at(sph(0.018, eyeM, 8, 6), s * 0.05, 0.19, 0.135)); J.head.add(at(box(0.05, 0.012, 0.01, mat("#3b2a1a")), s * 0.05, 0.235, 0.14)); }
    J.head.add(at(box(0.05, 0.012, 0.01, mat("#9a3412")), 0, 0.11, 0.145)); // فم
    if (m.glasses) { const gm = mat("#111827"); for (const s of [-1, 1]) { const r = new THREE.Mesh(new THREE.TorusGeometry(0.035, 0.006, 6, 16), gm); at(r, s * 0.05, 0.19, 0.15); J.head.add(r); } J.head.add(at(box(0.03, 0.006, 0.006, gm), 0, 0.19, 0.152)); }
    if (m.headwear === "hijab") {
      const hm = mat(m.hijab, { roughness: 0.85 });
      const hood = new THREE.Mesh(new THREE.SphereGeometry(0.175, 28, 18, 0, TAU, 0, Math.PI * 0.3), hm); hood.castShadow = true; at(hood, 0, 0.18, -0.012); hood.scale.set(1, 1.1, 1.02); J.head.add(hood);
      const shell = new THREE.Mesh(new THREE.SphereGeometry(0.175, 28, 18, Math.PI / 2 + 0.85, TAU - 1.7, 0, Math.PI * 0.66), hm); shell.material.side = THREE.DoubleSide; shell.castShadow = true; at(shell, 0, 0.18, -0.012); shell.scale.set(1, 1.1, 1.02); J.head.add(shell);
      // إطار الوجه
      const frame = new THREE.Mesh(new THREE.TorusGeometry(0.135, 0.03, 10, 30), hm); at(frame, 0, 0.17, 0.085); frame.scale.set(0.95, 1.15, 1); J.head.add(frame);
      const back = sph(0.17, hm); back.scale.set(1, 1.1, 0.9); at(back, 0, 0.14, -0.04); J.head.add(back);
      const drape = cyl(0.14, 0.27, 0.3, hm, 28); at(drape, 0, -0.05, -0.01); J.head.add(drape);
    } else if (m.headwear === "shemagh") {
      const sm = mat("#ffffff", { map: shemaghTex(m.red), roughness: 0.9 });
      const cap = new THREE.Mesh(new THREE.SphereGeometry(0.172, 28, 18, 0, TAU, 0, Math.PI * 0.3), sm); cap.castShadow = true; at(cap, 0, 0.18, -0.01); cap.scale.set(1.02, 1.12, 1.04); J.head.add(cap);
      const capS = new THREE.Mesh(new THREE.SphereGeometry(0.172, 28, 18, Math.PI / 2 + 0.8, TAU - 1.6, 0, Math.PI * 0.6), sm); capS.material = sm.clone(); capS.material.side = THREE.DoubleSide; capS.castShadow = true; at(capS, 0, 0.18, -0.01); capS.scale.set(1.02, 1.12, 1.04); J.head.add(capS);
      const back = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.27, 0.42, 28, 1, true, Math.PI * 0.55, Math.PI * 0.9), sm); back.material.side = THREE.DoubleSide; back.castShadow = true; at(back, 0, 0.03, 0); back.rotation.y = 0; J.head.add(back);
      for (const s of [-1, 1]) { const side = box(0.04, 0.38, 0.12, sm); at(side, s * 0.18, 0.06, 0.03); side.rotation.z = s * 0.15; J.head.add(side); }
      const agalM = mat("#111111", { roughness: 0.5 });
      for (const dy of [0, 0.035]) { const a = new THREE.Mesh(new THREE.TorusGeometry(0.15, 0.016, 8, 32), agalM); a.rotation.x = Math.PI / 2 - 0.12; at(a, 0, 0.29 + dy, -0.015); J.head.add(a); }
    } else {
      const hair = new THREE.Mesh(new THREE.SphereGeometry(0.158, 24, 14, 0, TAU, 0, Math.PI * 0.5), mat(m.hair || "#2b1d14", { roughness: 0.9 })); hair.castShadow = true; at(hair, 0, 0.19, -0.012); J.head.add(hair);
      J.head.add(at(box(0.3, 0.12, 0.08, mat(m.hair || "#2b1d14")), 0, 0.21, -0.11));
      if (m.beard) { const b = sph(0.12, mat(m.hair || "#2b1d14")); b.scale.set(1, 0.6, 0.6); at(b, 0, 0.08, 0.07); J.head.add(b); J.head.add(at(box(0.05, 0.012, 0.01, mat("#9a3412")), 0, 0.11, 0.15)); }
      for (const s of [-1, 1]) J.head.add(at(sph(0.03, skin, 8, 6), s * 0.15, 0.17, 0));
    }
    // الأذرع
    const sleeve = m.bisht ? mat(m.bisht) : top;
    const arm = s => {
      const sh = new THREE.Group(); at(sh, s * 0.25, 0.5, 0); J.torso.add(sh);
      const ua = new THREE.Mesh(new THREE.CapsuleGeometry(0.055, 0.22, 4, 10), sleeve); ua.castShadow = true; at(ua, 0, -0.15, 0); sh.add(ua);
      const el = new THREE.Group(); at(el, 0, -0.3, 0); sh.add(el);
      const fa = new THREE.Mesh(new THREE.CapsuleGeometry(0.048, 0.2, 4, 10), sleeve); fa.castShadow = true; at(fa, 0, -0.13, 0); el.add(fa);
      const hand = sph(0.048, skin, 10, 8); at(hand, 0, -0.29, 0); el.add(hand);
      return { sh, el };
    };
    const la = arm(-1), ra = arm(1); J.lSh = la.sh; J.lEl = la.el; J.rSh = ra.sh; J.rEl = ra.el;
    // ملف يُحمل عند التسليم
    this.folder = box(0.26, 0.34, 0.03, mat("#3b6fd8", { emissive: "#1e3a8a", emissiveIntensity: 0.2 })); at(this.folder, 0, -0.33, 0.06); this.folder.visible = false; J.rEl.add(this.folder);
    // الأرجل
    const leg = s => {
      const hp = new THREE.Group(); at(hp, s * 0.1, -0.04, 0); J.hips.add(hp);
      const th = new THREE.Mesh(new THREE.CapsuleGeometry(0.075, 0.28, 4, 10), m.thobe ? top : pants); th.castShadow = true; at(th, 0, -0.2, 0); hp.add(th);
      const kn = new THREE.Group(); at(kn, 0, -0.42, 0); hp.add(kn);
      const sh = new THREE.Mesh(new THREE.CapsuleGeometry(0.065, 0.3, 4, 10), m.thobe ? top : pants); sh.castShadow = true; at(sh, 0, -0.2, 0); kn.add(sh);
      const ft = box(0.11, 0.07, 0.24, shoe); at(ft, 0, -0.42, 0.05); kn.add(ft);
      return { hp, kn };
    };
    const ll = leg(-1), rl = leg(1); J.lHip = ll.hp; J.lKnee = ll.kn; J.rHip = rl.hp; J.rKnee = rl.kn;
    this.root.traverse(o => { if (o.isMesh) o.userData.personId = this.id; });
  }

  // --- مهام الحركة ---
  go(path, then = []) { for (const p of path) this.queue.push({ type: "walk", to: p }); this.queue.push(...then); }
  busy() { return this.task || this.queue.length; }

  update(dt) {
    this.t += dt;
    if (!this.task && this.queue.length) { this.task = this.queue.shift(); this.task.t = 0; if (this.task.onStart) this.task.onStart(this); }
    let moving = false, target = this.poseName === "sit" ? POSES.sit : POSES.stand;
    const T = this.task;
    if (T) {
      T.t += dt;
      if (T.type === "stand") { this.poseName = "stand"; target = POSES.stand; if (T.t > 0.55) this.done(); }
      else if (T.type === "walk") {
        this.poseName = "stand"; target = POSES.stand;
        const p = this.root.position, dx = T.to.x - p.x, dz = T.to.z - p.z, dist = Math.hypot(dx, dz);
        if (this.pose.hipsY < 0.85) { /* ينتظر حتى يقف */ }
        else if (dist < 0.05) { p.x = T.to.x; p.z = T.to.z; this.done(); }
        else { const step = Math.min(dist, this.speed * dt); p.x += dx / dist * step; p.z += dz / dist * step; this.targetHeading = Math.atan2(dx, dz); moving = true; }
      } else if (T.type === "wait") {
        target = this.poseName === "sit" ? POSES.sit : POSES.stand;
        if (T.face !== undefined) this.targetHeading = T.face;
        this.gesture = T.gesture ? 1 : 0;
        if (T.t > T.dur) { this.gesture = 0; this.done(); }
      } else if (T.type === "sit") {
        this.targetHeading = 0; this.poseName = "sit"; target = POSES.sit;
        if (T.t > 0.7) this.done();
      } else if (T.type === "call") { T.fn(this); this.done(); }
    }
    // دمج الوضعيات
    for (const k in target) this.pose[k] = damp(this.pose[k], target[k], 7, dt);
    this.heading = angDamp(this.heading, this.targetHeading, 9, dt);
    this.root.rotation.y = this.heading;
    const J = this.j, P = this.pose;
    let lHip = P.hip, rHip = P.hip, lKn = P.knee, rKn = P.knee, lSh = P.sh, rSh = P.sh, lEl = P.el, rEl = P.el, bob = 0, headY = 0, headX = 0, torsoY = 0;
    if (moving) {
      this.walkPh += dt * 8.5;
      const s = Math.sin(this.walkPh);
      lHip += s * 0.55; rHip -= s * 0.55;
      lKn += Math.max(0, -Math.sin(this.walkPh - 0.6)) * 0.9; rKn += Math.max(0, Math.sin(this.walkPh - 0.6)) * 0.9;
      lSh -= s * 0.45; rSh += s * 0.45; lEl -= 0.25; rEl -= 0.25;
      bob = Math.abs(Math.cos(this.walkPh)) * 0.045; torsoY = s * 0.06;
    } else if (this.poseName === "sit" && this.status === "working") {
      const k = this.t * 16;
      lEl += Math.sin(k) * 0.07; rEl += Math.sin(k + 1.7) * 0.07; lSh += Math.sin(k * 0.5) * 0.03;
      headX = 0.12 + Math.sin(this.t * 0.7) * 0.04; headY = -0.35 + Math.sin(this.t * 0.5) * 0.1;
    } else if (this.poseName === "sit") {
      // خمول: تنفس ونظر حوله
      bob = Math.sin(this.t * 1.6) * 0.006; headY = Math.sin(this.t * 0.37) * 0.45; headX = Math.sin(this.t * 0.23) * 0.06;
      lSh = -0.55; rSh = -0.55; lEl = -0.9; rEl = -0.9;
    } else {
      bob = Math.sin(this.t * 1.8) * 0.006; headY = Math.sin(this.t * 0.5) * 0.15;
    }
    if (this.gesture) { rSh = -1.35 + Math.sin(this.t * 3) * 0.08; rEl = -0.35; headX = -0.05; }
    if (this.receive > 0) { this.receive -= dt; lSh = -1.2; lEl = -0.4; }
    J.hips.position.y = P.hipsY + bob;
    J.torso.rotation.x = P.torso; J.torso.rotation.y = torsoY;
    J.head.rotation.y = damp(J.head.rotation.y, headY, 4, dt); J.head.rotation.x = damp(J.head.rotation.x, headX, 4, dt);
    J.lHip.rotation.x = lHip; J.rHip.rotation.x = rHip; J.lKnee.rotation.x = lKn; J.rKnee.rotation.x = rKn;
    J.lSh.rotation.x = lSh; J.rSh.rotation.x = rSh; J.lEl.rotation.x = lEl; J.rEl.rotation.x = rEl;
    J.lSh.rotation.z = -P.shZ; J.rSh.rotation.z = P.shZ;
  }
  done() { this.task = null; }
}

// ------------------------------------------------------------ المسارات
function chainDesk(L) { return [new THREE.Vector3(CORRIDOR_X, 0, L.aisle), new THREE.Vector3(L.x, 0, L.aisle), new THREE.Vector3(L.x, 0, L.z - 0.85)]; }
function chainBeside(L) { const x = L.x + (L.big ? 1.55 : 1.25); return [new THREE.Vector3(CORRIDOR_X, 0, L.aisle), new THREE.Vector3(x, 0, L.aisle), new THREE.Vector3(x, 0, L.z - 0.85)]; }
const SPOTS = {
  coffee: [new THREE.Vector3(CORRIDOR_X, 0, 0.9), new THREE.Vector3(-8.75, 0, 0.9)],
  meeting: i => { const a = i / 8 * TAU; const p = new THREE.Vector3(-6.8 + Math.sin(a) * 1.25, 0, 4.0 + Math.cos(a) * 1.25); return [new THREE.Vector3(CORRIDOR_X, 0, p.z), p]; },
  floor: [new THREE.Vector3(CORRIDOR_X, 0, -1.8)],
  cooler: [new THREE.Vector3(CORRIDOR_X, 0, 4.0), new THREE.Vector3(8.6, 0, 4.0)],
};
function pathBetween(a, b) {
  // a و b سلسلتان تبدآن من الممر الرئيسي
  let out;
  if (a.length > 1 && b.length > 1 && Math.abs(a[0].z - b[0].z) < 0.01) out = [...a.slice(1).reverse(), ...b.slice(1)];
  else out = [...a.slice().reverse(), ...b];
  return out.filter((p, i) => i === 0 || p.distanceTo(out[i - 1]) > 0.01);
}

// ------------------------------------------------------------ المشهد
export async function createOffice3D(container, team, hooks = {}) {
  const probe = document.createElement("canvas");
  if (!(probe.getContext("webgl2") || probe.getContext("webgl"))) throw new Error("no-webgl");
  try { await Promise.race([document.fonts.load("800 72px Tajawal"), new Promise(r => setTimeout(r, 2500))]); } catch { /* خط احتياطي */ }

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  container.appendChild(renderer.domElement);
  const labels = document.createElement("div"); labels.className = "o3-labels"; container.appendChild(labels);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#121c2f");
  scene.fog = new THREE.Fog("#121c2f", 34, 60);
  const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 200);
  const HOME = { pos: new THREE.Vector3(10.5, 10.5, 13.5), target: new THREE.Vector3(0.3, 0.4, -0.3) };
  camera.position.copy(HOME.pos);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(HOME.target); controls.enableDamping = true; controls.dampingFactor = 0.07;
  controls.minDistance = 4; controls.maxDistance = 38; controls.maxPolarAngle = 1.32; controls.minPolarAngle = 0.25;
  controls.minAzimuthAngle = -0.35; controls.maxAzimuthAngle = 1.75;
  controls.autoRotateSpeed = 0.6;

  const hemi = new THREE.HemisphereLight("#dbeafe", "#1e293b", 1.0); scene.add(hemi);
  const sun = new THREE.DirectionalLight("#fff4e0", 2.2); sun.position.set(6, 14, 4); sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048); Object.assign(sun.shadow.camera, { left: -14, right: 14, top: 12, bottom: -12, near: 1, far: 40 }); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.02;
  scene.add(sun);
  const windowLight = new THREE.DirectionalLight("#bfdbfe", 0.7); windowLight.position.set(3, 4, -10); scene.add(windowLight);
  const warm = new THREE.PointLight("#ffd9a0", 0, 30, 1.5); warm.position.set(0, 5, 0); scene.add(warm);

  const refs = {}; buildRoom(scene, refs);
  const people = {}, desks = {};
  for (const m of team) {
    const L = LAYOUT[m.id]; if (!L) continue;
    desks[m.id] = buildDesk(scene, m, L);
    people[m.id] = new Person(m, L, scene);
    const el = document.createElement("div"); el.className = "o3-lbl";
    el.innerHTML = `<div class="o3-bub"></div><div class="o3-name"><b>${m.name}</b><span>${m.title}</span></div>`;
    el.onclick = () => focus(m.id);
    labels.appendChild(el); people[m.id].label = el; people[m.id].bubble = el.querySelector(".o3-bub");
  }

  // الوقت ونهار/ليل بتوقيت الرياض
  function riyadhNow() { return new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Riyadh" })); }
  function applyDaylight() {
    const d = riyadhNow(), h = d.getHours() + d.getMinutes() / 60;
    const day = h >= 6 && h < 18;
    for (const p of refs.panes) { p.material.emissive.set(day ? "#9fd0ff" : "#1e3a8a"); p.material.color.set(day ? "#bfe0ff" : "#0f172a"); p.material.emissiveIntensity = day ? 0.9 : 0.5; }
    sun.intensity = day ? 2.2 : 0.5; hemi.intensity = day ? 1.0 : 0.55; warm.intensity = day ? 0 : 55;
    scene.background.set(day ? "#16223a" : "#0b1120");
    refs.hourHand.rotation.z = -((h % 12) / 12) * TAU; refs.minHand.rotation.z = -(d.getMinutes() / 60) * TAU;
  }
  applyDaylight(); const dayTimer = setInterval(applyDaylight, 30000);

  // الحجم
  function resize() { const w = container.clientWidth, h = container.clientHeight; renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix(); }
  const ro = new ResizeObserver(resize); ro.observe(container); resize();

  // التحديد بالنقر
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(); let downAt = null;
  renderer.domElement.addEventListener("pointerdown", e => { downAt = [e.clientX, e.clientY]; controls.autoRotate = false; });
  renderer.domElement.addEventListener("pointerup", e => {
    if (!downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 5) return;
    const r = renderer.domElement.getBoundingClientRect();
    ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObjects(Object.values(people).map(p => p.root), true)[0];
    if (hit) focus(hit.object.userData.personId);
  });
  let camTween = null, selected = null;
  function focus(id) {
    const p = people[id]; if (!p) return;
    selected = id; hooks.onSelect?.(id);
    const tgt = p.root.position.clone().setY(1.0);
    const dir = camera.position.clone().sub(controls.target).normalize();
    camTween = { t: 0, fromP: camera.position.clone(), fromT: controls.target.clone(), toT: tgt, toP: tgt.clone().add(dir.multiplyScalar(6.5)), follow: id };
    for (const q of Object.values(people)) q.label.classList.toggle("sel", q.id === id);
  }
  function home() { selected = null; camTween = { t: 0, fromP: camera.position.clone(), fromT: controls.target.clone(), toT: HOME.target.clone(), toP: HOME.pos.clone() }; for (const q of Object.values(people)) q.label.classList.remove("sel"); }

  // --- سلوكيات ---
  function walkTo(p, chain, then) { p.queue.push({ type: "stand" }); p.go(pathBetween(chainDesk(p.L), chain), then); }
  function backToSeat(p, fromChain) { p.go(pathBetween(fromChain, chainDesk(p.L)), [{ type: "sit" }]); }
  function handoff(fromId, toId) {
    const a = people[fromId], b = people[toId]; if (!a || !b || fromId === toId || a.busy()) return false;
    const dest = chainBeside(b.L);
    a.queue.push({ type: "call", fn: () => { a.folder.visible = true; } });
    walkTo(a, dest, [
      { type: "wait", dur: 2.4, face: -Math.PI / 2, gesture: true, onStart: () => { b.receive = 2.2; } },
      { type: "call", fn: () => { a.folder.visible = false; } },
    ]);
    backToSeat(a, dest);
    return true;
  }
  function announce(id) {
    const p = people[id]; if (!p || p.busy()) return;
    walkTo(p, SPOTS.floor, [{ type: "wait", dur: 3, face: Math.PI / 2, gesture: true }]);
    backToSeat(p, SPOTS.floor);
  }
  function idleTrip() {
    const free = Object.values(people).filter(p => !p.busy() && p.status !== "working");
    if (!free.length) return;
    const p = free[(Math.random() * free.length) | 0];
    const r = Math.random();
    let chain, face;
    if (r < 0.45) { chain = SPOTS.coffee; face = -Math.PI / 2; }
    else if (r < 0.75) { chain = SPOTS.meeting((Math.random() * 8) | 0); const s = chain[1]; face = Math.atan2(-6.8 - s.x, 4.0 - s.z); }
    else { chain = SPOTS.cooler; face = Math.PI / 2; }
    walkTo(p, chain, [{ type: "wait", dur: rand(3, 6), face }]);
    backToSeat(p, chain);
  }
  let idleTimer = setInterval(idleTrip, 9000);

  function setAgent(id, { status, text, done } = {}) {
    const p = people[id]; if (!p) return;
    if (status) p.status = status;
    const d = desks[id];
    const col = p.status === "working" ? "#22c55e" : p.status === "error" ? "#ef4444" : "#64748b";
    d.ring.material.color.set(col); d.ring.material.opacity = p.status === "idle" ? 0.35 : 0.85;
    d.screen.material.emissiveIntensity = p.status === "working" ? 1.1 : 0.25;
    if (text !== undefined) { p.bubble.textContent = text; p.label.dataset.state = p.status; p.bubbleUntil = performance.now() + (p.status === "working" ? 9000 : 0); }
    if (done !== undefined) p.label.title = done ? `أنجز ${done} مهمة` : "";
  }

  // --- الحلقة ---
  const clock = new THREE.Clock(); let raf, v = new THREE.Vector3();
  function frame() {
    raf = requestAnimationFrame(frame);
    const dt = Math.min(clock.getDelta(), 0.05), now = performance.now();
    for (const p of Object.values(people)) p.update(dt);
    for (const id in desks) { const d = desks[id], p = people[id]; if (p.status === "working") d.screen.material.emissiveIntensity = 0.9 + Math.sin(now / 300 + id.length) * 0.25; d.ring.rotation.z += dt * (p.status === "working" ? 1.2 : 0.2); }
    for (const pl of refs.plants) pl.g.rotation.z = Math.sin(now / 1400 + pl.ph) * 0.03;
    if (camTween) {
      camTween.t = Math.min(1, camTween.t + dt / 1.1); const e = 1 - Math.pow(1 - camTween.t, 3);
      if (camTween.follow) camTween.toT.copy(people[camTween.follow].root.position).setY(1.0);
      controls.target.lerpVectors(camTween.fromT, camTween.toT, e); camera.position.lerpVectors(camTween.fromP, camTween.toP, e);
      if (camTween.t >= 1) camTween = null;
    } else if (selected) {
      const p = people[selected].root.position; const tgt = v.set(p.x, 1.0, p.z); const delta = tgt.clone().sub(controls.target).multiplyScalar(1 - Math.exp(-4 * dt));
      controls.target.add(delta); camera.position.add(delta);
    }
    controls.update();
    renderer.render(scene, camera);
    // الملصقات
    const w = container.clientWidth, h = container.clientHeight;
    for (const p of Object.values(people)) {
      v.copy(p.root.position); v.y += p.pose.hipsY + 1.15; v.project(camera);
      const vis = v.z < 1 && Math.abs(v.x) < 1.1 && Math.abs(v.y) < 1.1;
      p.label.style.display = vis ? "" : "none"; if (!vis) continue;
      const showBub = p.status === "working" || p.status === "error" || now < (p.bubbleUntil || 0) || selected === p.id || p.label.matches(":hover");
      p.label.classList.toggle("bub-on", showBub);
      const depth = Math.max(0.6, Math.min(1.1, 1.25 - v.z * 0.5));
      p.label.style.transform = `translate(${(v.x * 0.5 + 0.5) * w}px, ${(-v.y * 0.5 + 0.5) * h}px) translate(-50%,-100%) scale(${depth})`;
      p.label.style.zIndex = String(1000 - Math.round(v.z * 1000));
    }
  }
  frame();

  return {
    setAgent, handoff, announce, focus, home,
    autoTour(on) { controls.autoRotate = on; if (on) home(); },
    dispose() { cancelAnimationFrame(raf); clearInterval(idleTimer); clearInterval(dayTimer); ro.disconnect(); renderer.dispose(); container.innerHTML = ""; },
  };
}
