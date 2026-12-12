import fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";

const ROOT = "E:\\Vextro";
const BUILD_DIR = path.join(ROOT, ".pptx-work", "vextro-viva");
const OUT_DIR = path.join(ROOT, "deliverables", "sad-design");
const FINAL_PPTX = path.join(OUT_DIR, "VEXTRO_SAD_Viva_Presentation_Abdul_Munim_Ready.pptx");
const RUNTIME_PYTHON = "C:\\Users\\chmun\\.cache\\codex-runtimes\\codex-primary-runtime\\dependencies\\python\\python.exe";
const SKILL_DIR = "C:\\Users\\chmun\\.codex\\plugins\\cache\\openai-primary-runtime\\presentations\\26.1116.12020\\skills\\presentations";
const ARTIFACT_TOOL = "C:\\Users\\chmun\\.cache\\codex-runtimes\\codex-primary-runtime\\dependencies\\node\\node_modules\\@oai\\artifact-tool\\dist\\artifact_tool.mjs";
process.env.RUNTIME_NODE_MODULES = "C:\\Users\\chmun\\.cache\\codex-runtimes\\codex-primary-runtime\\dependencies\\node\\node_modules";

const { Presentation, PresentationFile } = await import(pathToFileURL(ARTIFACT_TOOL).href);

const C = {
  navy: "#173B67",
  navy2: "#0F2743",
  blue: "#2F63B3",
  purple: "#6C45D9",
  green: "#2E8B57",
  orange: "#D97706",
  red: "#C8322B",
  ink: "#172033",
  muted: "#5D6B82",
  line: "#D5DCE8",
  surface: "#F4F7FB",
  lightBlue: "#EAF2F8",
  lightPurple: "#F0EBFF",
  lightGreen: "#EAF6EE",
  lightOrange: "#FFF3E3",
  lightRed: "#FDECEC",
  white: "#FFFFFF",
};

const deck = Presentation.create({ slideSize: { width: 1280, height: 720 } });
const slides = [];

function shape(slide, name, left, top, width, height, fill = C.white, lineFill = C.line, radius = "rounded-lg") {
  return slide.shapes.add({
    geometry: radius ? "roundRect" : "rect",
    name,
    position: { left, top, width, height },
    fill,
    line: { style: "solid", fill: lineFill, width: 1 },
    ...(radius ? { borderRadius: radius } : {}),
  });
}

function textBox(slide, name, value, left, top, width, height, size = 18, color = C.ink, bold = false, align = "left") {
  const s = slide.shapes.add({
    geometry: "textbox",
    name,
    position: { left, top, width, height },
    fill: "none",
    line: { style: "solid", fill: "none", width: 0 },
  });
  s.text = value;
  s.text.style = { fontFamily: "Arial", fontSize: `${size}pt`, color, bold, textAlign: align };
  return s;
}

function addTitle(slide, n, title, subtitle = "") {
  textBox(slide, `eyebrow-${n}`, `VEXTRO  |  DESIGN VIVA  |  ${String(n).padStart(2, "0")}`, 64, 34, 420, 26, 10, C.blue, true);
  textBox(slide, `title-${n}`, title, 64, 65, 1150, 52, 30, C.navy2, true);
  if (subtitle) textBox(slide, `subtitle-${n}`, subtitle, 64, 117, 1140, 34, 14, C.muted, false);
  shape(slide, `rule-${n}`, 64, 151, 1152, 3, C.blue, C.blue, null);
}

function addFooter(slide, n) {
  textBox(slide, `footer-left-${n}`, "Abdul Munim  |  233127", 64, 681, 300, 22, 10, C.muted, false);
  textBox(slide, `footer-right-${n}`, `Mam Maryam Wardah  |  ${n}/12`, 916, 681, 300, 22, 10, C.muted, false, "right");
}

function card(slide, name, x, y, w, h, title, body, accent = C.blue, fill = C.white) {
  const s = shape(slide, `${name}-card`, x, y, w, h, fill, C.line, "rounded-xl");
  shape(slide, `${name}-accent`, x, y, 8, h, accent, accent, "rounded-xl");
  textBox(slide, `${name}-title`, title, x + 24, y + 18, w - 42, 34, 17, C.navy2, true);
  textBox(slide, `${name}-body`, body, x + 24, y + 58, w - 42, h - 74, 12.5, C.muted, false);
  return s;
}

function chip(slide, name, x, y, w, label, fill = C.lightBlue, color = C.navy) {
  const s = shape(slide, `${name}-chip`, x, y, w, 36, fill, fill, "rounded-full");
  textBox(slide, `${name}-label`, label, x + 8, y + 8, w - 16, 22, 11, color, true, "center");
  return s;
}

function node(slide, name, x, y, w, h, title, body = "", fill = C.lightBlue, border = C.blue) {
  const s = shape(slide, name, x, y, w, h, fill, border, "rounded-xl");
  textBox(slide, `${name}-title`, title, x + 14, y + 12, w - 28, 26, 13, C.navy2, true, "center");
  if (body) textBox(slide, `${name}-body`, body, x + 14, y + 44, w - 28, h - 54, 10.5, C.muted, false, "center");
  return s;
}

function connect(slide, from, to, fromSide = "right", toSide = "left", color = C.muted, kind = "elbow") {
  return slide.shapes.connect(from, to, {
    kind,
    fromSide,
    toSide,
    line: { style: "solid", fill: color, width: 2 },
    tail: { type: "arrow", width: "med", length: "med" },
  });
}

function numberBadge(slide, name, x, y, value, fill = C.blue) {
  const s = slide.shapes.add({
    geometry: "ellipse",
    name,
    position: { left: x, top: y, width: 38, height: 38 },
    fill,
    line: { style: "solid", fill, width: 1 },
  });
  textBox(slide, `${name}-text`, String(value), x, y + 7, 38, 24, 12, C.white, true, "center");
  return s;
}

// Slide 1: cover.
{
  const slide = deck.slides.add(); slides.push(slide);
  slide.background.fill = C.navy2;
  shape(slide, "cover-band", 0, 0, 22, 720, C.purple, C.purple, null);
  textBox(slide, "cover-course", "AIR UNIVERSITY ISLAMABAD  |  CS373L", 78, 54, 600, 30, 13, "#9FC2F2", true);
  textBox(slide, "cover-title", "VEXTRO Software\nDesign Specification", 78, 156, 690, 150, 40, C.white, true);
  textBox(slide, "cover-subtitle", "AI-powered multi-platform e-commerce market intelligence and decision support system", 82, 326, 680, 80, 19, "#D7E3F4", false);
  const panel = shape(slide, "cover-panel", 830, 112, 336, 430, "#173B67", "#385D8B", "rounded-2xl");
  textBox(slide, "cover-panel-tag", "VIVA SNAPSHOT", 864, 150, 260, 24, 11, "#A9C5EA", true);
  textBox(slide, "cover-student", "Abdul Munim", 864, 202, 250, 40, 24, C.white, true);
  textBox(slide, "cover-roll", "Roll No. 233127", 864, 248, 250, 28, 15, "#D7E3F4", false);
  textBox(slide, "cover-group", "Group ID", 864, 310, 90, 22, 11, "#A9C5EA", true);
  shape(slide, "cover-group-line", 864, 338, 250, 2, "#6F8CB0", "#6F8CB0", null);
  textBox(slide, "cover-supervisor-label", "SUPERVISOR", 864, 386, 180, 22, 11, "#A9C5EA", true);
  textBox(slide, "cover-supervisor", "Mam Maryam Wardah", 864, 416, 260, 34, 18, C.white, true);
  chip(slide, "cover-chip-a", 82, 522, 170, "FULL PROJECT SCOPE", "#2B4A70", C.white);
  chip(slide, "cover-chip-b", 264, 522, 170, "ALL REQUIREMENTS", "#2B4A70", C.white);
  chip(slide, "cover-chip-c", 446, 522, 170, "EDITABLE DIAGRAMS", "#2B4A70", C.white);
  textBox(slide, "cover-date", "23 November 2026", 82, 644, 250, 24, 12, "#9FC2F2", false);
}

// Slide 2: coverage.
{
  const slide = deck.slides.add(); slides.push(slide); slide.background.fill = C.surface;
  addTitle(slide, 2, "One submission, complete design coverage", "The report models the full VEXTRO target system, including implemented and planned modules.");
  const metrics = [
    ["9", "mandatory diagram types", C.blue, C.lightBlue],
    ["3", "important sequence cases", C.purple, C.lightPurple],
    ["2", "swimlane workflows", C.green, C.lightGreen],
    ["100%", "documented FR + NFR traceability", C.orange, C.lightOrange],
  ];
  metrics.forEach((m, i) => {
    const x = 64 + i * 288;
    shape(slide, `metric-${i}`, x, 196, 264, 176, m[3], m[2], "rounded-2xl");
    textBox(slide, `metric-value-${i}`, m[0], x + 22, 226, 220, 70, 38, m[2], true, "center");
    textBox(slide, `metric-label-${i}`, m[1], x + 28, 306, 208, 46, 13, C.ink, true, "center");
  });
  card(slide, "coverage-report", 64, 412, 360, 208, "Report", "A structured SDS with methodology, architecture, design models, database dictionary, interface design, traceability and verification.", C.blue);
  card(slide, "coverage-source", 460, 412, 360, 208, "Editable sources", "Combined and individual diagrams.net files preserve every UML, architecture, DFD, ER and wireframe source for later changes.", C.purple);
  card(slide, "coverage-viva", 856, 412, 360, 208, "Viva deck", "A concise narrative that connects scope, architecture, behavior, data, deployment and validation without hiding known repository issues.", C.green);
  addFooter(slide, 2);
}

// Slide 3: scope.
{
  const slide = deck.slides.add(); slides.push(slide); slide.background.fill = C.white;
  addTitle(slide, 3, "Full project scope by role", "Each role sees a focused workspace, while shared services preserve one canonical market model.");
  card(slide, "scope-consumer", 64, 190, 350, 368, "Consumer intelligence", "Search and filters\nExact-variant comparison\nPrice history and alerts\nForecast and buying guidance\nReview sentiment and trust\nRecommendations and watchlists\nShopping assistant", C.blue, C.lightBlue);
  card(slide, "scope-sme", 465, 190, 350, 368, "SME intelligence", "Business profile and products\nSales import and trends\nCompetitor watchlists\nDemand and reorder guidance\nPricing simulation\nRevenue and margin analysis\nReport export", C.green, C.lightGreen);
  card(slide, "scope-admin", 866, 190, 350, 368, "Administration", "Users and role controls\nCatalog and listings\nPending product matches\nScraper runs and errors\nData-quality monitoring\nModel versions and results\nAudit-ready operations", C.orange, C.lightOrange);
  shape(slide, "scope-shared", 174, 584, 932, 64, C.navy2, C.navy2, "rounded-xl");
  textBox(slide, "scope-shared-text", "Shared foundation: identity + canonical catalog + variant matching + historical evidence + notifications + reports", 196, 600, 888, 42, 13, C.white, true, "center");
  addFooter(slide, 3);
}

// Slide 4: use-case map.
{
  const slide = deck.slides.add(); slides.push(slide); slide.background.fill = C.surface;
  addTitle(slide, 4, "Use cases stay inside one governed boundary", "Human roles trigger business goals; scheduler, marketplaces and providers trigger controlled automation.");
  const boundary = shape(slide, "uc-boundary", 250, 180, 780, 420, C.white, C.navy, "rounded-2xl");
  textBox(slide, "uc-boundary-title", "VEXTRO SYSTEM", 278, 198, 260, 24, 12, C.navy, true);
  const rows = [
    ["Identity", "Register / login", "Profiles and RBAC"],
    ["Consumer", "Search / compare / alerts", "Guidance and trust"],
    ["SME", "Sales / competitors", "Forecasts and pricing"],
    ["Admin", "Catalog / users", "Matches / scraper / models"],
    ["Automation", "Collect / normalize", "AI results / delivery"],
  ];
  rows.forEach((r, i) => {
    const y = 242 + i * 66;
    chip(slide, `uc-r-${i}-a`, 290, y, 136, r[0], i < 2 ? C.lightBlue : i === 2 ? C.lightGreen : i === 3 ? C.lightOrange : C.lightPurple, C.ink);
    chip(slide, `uc-r-${i}-b`, 450, y, 240, r[1], C.surface, C.ink);
    chip(slide, `uc-r-${i}-c`, 716, y, 260, r[2], C.surface, C.ink);
  });
  node(slide, "actor-human", 54, 254, 166, 124, "Human roles", "Visitor | Consumer\nSME | Administrator", C.lightBlue, C.blue);
  node(slide, "actor-scheduler", 54, 430, 166, 104, "Scheduler", "Starts acquisition\nand evaluation", C.lightPurple, C.purple);
  node(slide, "actor-market", 1060, 254, 166, 124, "Marketplaces", "Listings, prices\nand reviews", C.lightRed, C.red);
  node(slide, "actor-provider", 1060, 430, 166, 104, "Providers", "OAuth, SMTP\nand Web Push", C.lightOrange, C.orange);
  shape(slide, "uc-left-line", 220, 318, 30, 2, C.muted, C.muted, null);
  shape(slide, "uc-left-line2", 220, 482, 30, 2, C.muted, C.muted, null);
  shape(slide, "uc-right-line", 1030, 318, 30, 2, C.muted, C.muted, null);
  shape(slide, "uc-right-line2", 1030, 482, 30, 2, C.muted, C.muted, null);
  addFooter(slide, 4);
}

// Slide 5: layered architecture.
{
  const slide = deck.slides.add(); slides.push(slide); slide.background.fill = C.white;
  addTitle(slide, 5, "Architecture separates requests from background work", "Interactive requests stay fast and governed; collection, inference, alerts and reports scale independently.");
  const layers = [
    ["UI layer", "Public web  |  Consumer  |  SME  |  Administrator", C.lightBlue, C.blue],
    ["API layer", "Auth  |  Catalog  |  Price  |  Trust  |  SME  |  Admin", C.lightPurple, C.purple],
    ["Domain services", "Identity  |  Matching  |  Comparison  |  Forecast  |  Notification", C.lightGreen, C.green],
    ["Background processing", "Scrapy  |  Normalization  |  ML inference  |  Alerts  |  Reports", C.lightOrange, C.orange],
    ["Data + external", "PostgreSQL  |  artifacts  |  reports  |  marketplaces  |  providers", C.lightRed, C.red],
  ];
  const boxes = [];
  layers.forEach((l, i) => {
    const y = 184 + i * 88;
    shape(slide, `layer-${i}`, 130, y, 1020, 66, l[2], l[3], "rounded-xl");
    shape(slide, `layer-label-bg-${i}`, 130, y, 210, 66, l[3], l[3], "rounded-xl");
    textBox(slide, `layer-label-${i}`, l[0], 148, y + 19, 174, 28, 14, C.white, true, "center");
    textBox(slide, `layer-body-${i}`, l[1], 372, y + 19, 744, 28, 14, C.ink, true, "center");
    boxes.push(slide.shapes.items[slide.shapes.items.length - 4]);
  });
  for (let i = 0; i < 4; i++) shape(slide, `layer-arrow-${i}`, 638, 250 + i * 88, 4, 22, C.muted, C.muted, null);
  textBox(slide, "architecture-principle", "Design principle", 64, 632, 130, 22, 11, C.blue, true);
  textBox(slide, "architecture-principle-body", "No browser-to-database path. Every mutation crosses authentication, validation, domain rules and a repository boundary.", 204, 629, 994, 28, 13, C.ink, true);
  addFooter(slide, 5);
}

// Slide 6: domain model.
{
  const slide = deck.slides.add(); slides.push(slide); slide.background.fill = C.surface;
  addTitle(slide, 6, "Canonical identity is the core design decision", "ProductVariant prevents misleading comparisons; every marketplace offer and price observation keeps a traceable source.");
  const user = node(slide, "dm-user", 64, 196, 178, 86, "User", "roles + preferences", C.lightBlue, C.blue);
  const alert = node(slide, "dm-alert", 64, 362, 178, 86, "PriceAlert", "target + active state", C.lightOrange, C.orange);
  const canonical = node(slide, "dm-canonical", 340, 196, 210, 86, "CanonicalProduct", "brand + model + category", C.lightPurple, C.purple);
  const variant = node(slide, "dm-variant", 634, 196, 210, 86, "ProductVariant", "SKU + exact attributes", C.lightGreen, C.green);
  const listing = node(slide, "dm-listing", 634, 362, 210, 86, "ProductListing", "platform + seller + price", C.lightBlue, C.blue);
  const history = node(slide, "dm-history", 938, 362, 210, 86, "PriceHistory", "value + observed_at", C.lightOrange, C.orange);
  const org = node(slide, "dm-org", 340, 526, 210, 86, "Organization", "members + ownership", C.lightGreen, C.green);
  const business = node(slide, "dm-business", 634, 526, 210, 86, "BusinessProduct", "SKU + stock + selling price", C.lightPurple, C.purple);
  const pending = node(slide, "dm-pending", 938, 196, 210, 86, "Pending match", "payload + confidence + state", C.lightRed, C.red);
  connect(slide, user, alert, "bottom", "top", C.blue, "straight");
  connect(slide, canonical, variant, "right", "left", C.purple, "straight");
  connect(slide, variant, listing, "bottom", "top", C.green, "straight");
  connect(slide, listing, history, "right", "left", C.blue, "straight");
  connect(slide, org, business, "right", "left", C.green, "straight");
  connect(slide, pending, variant, "left", "right", C.red, "straight");
  chip(slide, "dm-rel1", 540, 217, 104, "contains", C.white, C.muted);
  chip(slide, "dm-rel2", 691, 298, 98, "listed as", C.white, C.muted);
  chip(slide, "dm-rel3", 842, 383, 100, "records", C.white, C.muted);
  chip(slide, "dm-rel4", 551, 547, 82, "owns", C.white, C.muted);
  addFooter(slide, 6);
}

// Slide 7: sequences.
{
  const slide = deck.slides.add(); slides.push(slide); slide.background.fill = C.white;
  addTitle(slide, 7, "Three sequence cases exercise the key boundaries", "Each case crosses UI or automation, application API, domain service and persistent evidence.");
  const cases = [
    ["1", "Search + compare", ["React sends filters", "Catalog loads canonical variants", "Comparison ranks exact listings", "UI shows price and source"], C.blue, C.lightBlue],
    ["2", "Price alert", ["Consumer stores target", "New observation is committed", "Worker evaluates active alerts", "Durable event drives delivery"], C.orange, C.lightOrange],
    ["3", "Ingestion + matching", ["Scheduler starts spider", "API validates service key", "Matcher resolves exact variant", "Uncertain item waits for admin"], C.purple, C.lightPurple],
  ];
  cases.forEach((c, i) => {
    const x = 64 + i * 396;
    shape(slide, `seq-card-${i}`, x, 190, 360, 416, c[4], c[3], "rounded-2xl");
    numberBadge(slide, `seq-num-${i}`, x + 24, 214, c[0], c[3]);
    textBox(slide, `seq-title-${i}`, c[1], x + 78, 217, 250, 32, 18, C.navy2, true);
    c[2].forEach((step, j) => {
      const y = 292 + j * 70;
      numberBadge(slide, `seq-step-num-${i}-${j}`, x + 30, y, j + 1, C.navy2);
      textBox(slide, `seq-step-${i}-${j}`, step, x + 84, y + 4, 240, 34, 12.5, C.ink, true);
      if (j < 3) shape(slide, `seq-step-line-${i}-${j}`, x + 48, y + 38, 3, 32, C.line, C.line, null);
    });
  });
  addFooter(slide, 7);
}

// Slide 8: activity + state.
{
  const slide = deck.slides.add(); slides.push(slide); slide.background.fill = C.surface;
  addTitle(slide, 8, "Uncertain data is isolated, reviewed and replayable", "The acquisition activity and PendingProductMatch state machine prevent low-confidence records from contaminating the catalog.");
  textBox(slide, "wf-left-title", "Marketplace ingestion activity", 64, 184, 520, 28, 17, C.navy2, true);
  const wf = [
    node(slide, "wf-schedule", 76, 236, 180, 76, "Schedule crawl", "Scheduler lane", C.lightBlue, C.blue),
    node(slide, "wf-validate", 318, 236, 180, 76, "Validate", "payload | API lane", C.lightPurple, C.purple),
    node(slide, "wf-match", 76, 372, 180, 76, "Resolve variant", "matching lane", C.lightGreen, C.green),
    node(slide, "wf-review", 318, 372, 180, 76, "Admin review", "uncertain match", C.lightOrange, C.orange),
    node(slide, "wf-upsert", 197, 508, 180, 76, "Upsert + record", "listing + history", C.lightBlue, C.blue),
  ];
  connect(slide, wf[0], wf[1], "right", "left", C.muted, "straight");
  connect(slide, wf[1], wf[2], "bottom", "top", C.muted, "elbow");
  connect(slide, wf[2], wf[3], "right", "left", C.orange, "straight");
  connect(slide, wf[2], wf[4], "bottom", "top", C.green, "straight");
  connect(slide, wf[3], wf[4], "bottom", "right", C.orange, "elbow");
  shape(slide, "wf-divider", 620, 184, 2, 430, C.line, C.line, null);
  textBox(slide, "state-title", "PendingProductMatch lifecycle", 680, 184, 500, 28, 17, C.navy2, true);
  const stPending = node(slide, "st-pending", 714, 250, 184, 82, "PENDING", "payload retained", C.lightOrange, C.orange);
  const stResolved = node(slide, "st-resolved", 970, 250, 184, 82, "RESOLVED", "variant assigned", C.lightPurple, C.purple);
  const stReplay = node(slide, "st-replayed", 970, 430, 184, 82, "REPLAYED", "listing accepted", C.lightGreen, C.green);
  const stDismiss = node(slide, "st-dismissed", 714, 430, 184, 82, "DISMISSED", "no catalog mutation", C.lightRed, C.red);
  connect(slide, stPending, stResolved, "right", "left", C.purple, "straight");
  connect(slide, stResolved, stReplay, "bottom", "top", C.green, "straight");
  connect(slide, stPending, stDismiss, "bottom", "top", C.red, "straight");
  chip(slide, "state-approve", 884, 272, 100, "assign", C.white, C.muted);
  chip(slide, "state-replay", 1010, 358, 104, "replay", C.white, C.muted);
  chip(slide, "state-dismiss", 753, 358, 104, "dismiss", C.white, C.muted);
  textBox(slide, "state-note", "Replay failure keeps RESOLVED so approved work is never lost.", 714, 552, 440, 44, 12.5, C.ink, true, "center");
  addFooter(slide, 8);
}

// Slide 9: components and deployment.
{
  const slide = deck.slides.add(); slides.push(slide); slide.background.fill = C.white;
  addTitle(slide, 9, "Components map cleanly to deployment nodes", "Interfaces remain explicit: HTTPS/REST at the edge, repositories around PostgreSQL, and providers behind adapters.");
  const browser = node(slide, "dep-browser", 64, 245, 160, 110, "Browser", "React + API client", C.lightBlue, C.blue);
  const edge = node(slide, "dep-edge", 278, 245, 160, 110, "Frontend", "Nginx + Vite bundle", C.lightGreen, C.green);
  const api = node(slide, "dep-api", 492, 205, 210, 150, "Application node", "FastAPI routers\nAuth + services\nRepositories", C.lightPurple, C.purple);
  const db = node(slide, "dep-db", 766, 205, 190, 150, "Database node", "PostgreSQL\nPersistent volume\npg_dump", C.lightOrange, C.orange);
  const worker = node(slide, "dep-worker", 492, 448, 210, 150, "Worker node", "Scrapy\nNormalization\nML + outbox jobs", C.lightRed, C.red);
  const providers = node(slide, "dep-providers", 1018, 328, 198, 150, "External services", "Marketplaces\nOAuth\nSMTP + Web Push", C.lightBlue, C.blue);
  connect(slide, browser, edge, "right", "left", C.blue, "straight");
  connect(slide, edge, api, "right", "left", C.green, "straight");
  connect(slide, api, db, "right", "left", C.purple, "straight");
  connect(slide, worker, api, "top", "bottom", C.red, "straight");
  connect(slide, worker, providers, "right", "left", C.red, "elbow");
  connect(slide, api, providers, "right", "left", C.blue, "elbow");
  chip(slide, "dep-https", 214, 277, 72, "443", C.white, C.muted);
  chip(slide, "dep-rest", 420, 277, 88, "REST", C.white, C.muted);
  chip(slide, "dep-sql", 690, 277, 90, "5432", C.white, C.muted);
  card(slide, "dep-demo", 64, 482, 340, 116, "Demo vs production", "Docker Compose may co-locate nodes for demonstration; the contracts still support independent production scaling.", C.navy);
  addFooter(slide, 9);
}

// Slide 10: data design.
{
  const slide = deck.slides.add(); slides.push(slide); slide.background.fill = C.surface;
  addTitle(slide, 10, "One normalized database, three readable ER views", "Stable identifiers connect identity and catalog, market intelligence, and SME operations without duplicating ownership.");
  card(slide, "data-core", 64, 190, 350, 306, "Identity + catalog", "Users and roles\nCategories and brands\nCanonical products\nExact product variants\nPlatforms and sellers\nListings and images", C.blue, C.lightBlue);
  card(slide, "data-intel", 465, 190, 350, 306, "Price + review + AI", "Historical prices\nPrice alerts and forecasts\nRaw reviews and analyses\nSeller trust\nAssistant history\nNotification events and delivery", C.purple, C.lightPurple);
  card(slide, "data-sme", 866, 190, 350, 306, "SME + operations", "Organizations and members\nBusiness products\nSales imports and records\nDemand and pricing scenarios\nScrape runs and errors\nPending matches and reports", C.green, C.lightGreen);
  textBox(slide, "data-shared-label", "SHARED IDENTIFIERS", 64, 542, 170, 24, 11, C.blue, true);
  chip(slide, "data-id1", 242, 532, 150, "user_id", C.white, C.ink);
  chip(slide, "data-id2", 406, 532, 196, "product_variant_id", C.white, C.ink);
  chip(slide, "data-id3", 616, 532, 150, "listing_id", C.white, C.ink);
  chip(slide, "data-id4", 780, 532, 180, "organization_id", C.white, C.ink);
  chip(slide, "data-id5", 974, 532, 190, "model_version_id", C.white, C.ink);
  textBox(slide, "data-rule", "Retention rule: observations and analyses are appended or versioned; they are not silently overwritten.", 64, 604, 1152, 30, 14, C.ink, true, "center");
  addFooter(slide, 10);
}

// Slide 11: UI and traceability.
{
  const slide = deck.slides.add(); slides.push(slide); slide.background.fill = C.white;
  addTitle(slide, 11, "Role-specific UI, one traceable design language", "The screen hierarchy mirrors use cases and APIs; every requirement maps to design elements and verification evidence.");
  const roles = [
    ["CONSUMER", "Search / compare / alerts", C.blue, C.lightBlue],
    ["SME", "Sales / competitors / pricing", C.green, C.lightGreen],
    ["ADMIN", "Users / catalog / health", C.orange, C.lightOrange],
  ];
  roles.forEach((r, i) => {
    const x = 64 + i * 396;
    shape(slide, `ui-frame-${i}`, x, 188, 360, 344, C.white, r[2], "rounded-xl");
    shape(slide, `ui-head-${i}`, x, 188, 360, 54, r[2], r[2], "rounded-xl");
    textBox(slide, `ui-role-${i}`, r[0], x + 18, 204, 126, 24, 12, C.white, true);
    textBox(slide, `ui-task-${i}`, r[1], x + 146, 204, 194, 24, 10, C.white, true, "right");
    shape(slide, `ui-nav-${i}`, x + 16, 258, 82, 248, C.surface, C.line, "rounded-lg");
    shape(slide, `ui-kpi-a-${i}`, x + 116, 258, 100, 70, r[3], r[2], "rounded-lg");
    shape(slide, `ui-kpi-b-${i}`, x + 232, 258, 100, 70, r[3], r[2], "rounded-lg");
    shape(slide, `ui-chart-${i}`, x + 116, 346, 216, 102, C.surface, C.line, "rounded-lg");
    shape(slide, `ui-action-${i}`, x + 116, 464, 216, 42, r[3], r[2], "rounded-lg");
  });
  shape(slide, "rtm-strip", 64, 566, 1152, 76, C.navy2, C.navy2, "rounded-xl");
  textBox(slide, "rtm-title", "TRACEABILITY", 90, 587, 140, 24, 11, "#9FC2F2", true);
  textBox(slide, "rtm-flow", "Requirement ID   >   design element   >   database / interface   >   repository evidence", 252, 582, 900, 34, 16, C.white, true, "center");
  addFooter(slide, 11);
}

// Slide 12: verification and close.
{
  const slide = deck.slides.add(); slides.push(slide); slide.background.fill = C.navy2;
  textBox(slide, "close-tag", "VEXTRO  |  VERIFICATION AND CLOSE", 64, 40, 520, 24, 11, "#9FC2F2", true);
  textBox(slide, "close-title", "Design complete.\nEvidence transparent.", 64, 92, 600, 110, 36, C.white, true);
  textBox(slide, "close-subtitle", "The final design covers the full target project while clearly separating validated repository evidence from future implementation work.", 66, 218, 570, 72, 17, "#D7E3F4", false);
  const checks = [
    ["478", "scraper tests passed", C.green],
    ["722", "frontend modules built", C.blue],
    ["1", "existing frontend lint issue", C.orange],
    ["1", "existing backend filter-test failure", C.red],
  ];
  checks.forEach((c, i) => {
    const x = 64 + (i % 2) * 286;
    const y = 346 + Math.floor(i / 2) * 126;
    shape(slide, `close-check-${i}`, x, y, 260, 98, "#173B67", "#385D8B", "rounded-xl");
    textBox(slide, `close-check-v-${i}`, c[0], x + 18, y + 18, 82, 48, 27, c[2], true, "center");
    textBox(slide, `close-check-l-${i}`, c[1], x + 104, y + 24, 138, 46, 12, C.white, true);
  });
  shape(slide, "close-panel", 724, 86, 492, 512, "#173B67", "#385D8B", "rounded-2xl");
  textBox(slide, "close-panel-title", "Viva summary", 760, 122, 400, 34, 22, C.white, true);
  const points = [
    "Exact variants keep comparison trustworthy.",
    "Background work never blocks normal API requests.",
    "Low-confidence data waits for administrator review.",
    "Versioned evidence keeps AI and market results explainable.",
    "Every requirement is traceable across design and verification.",
  ];
  points.forEach((p, i) => {
    numberBadge(slide, `close-point-n-${i}`, 760, 188 + i * 66, i + 1, i === 4 ? C.green : C.blue);
    textBox(slide, `close-point-${i}`, p, 816, 190 + i * 66, 354, 40, 13, C.white, true);
  });
  textBox(slide, "close-student", "Abdul Munim  |  233127", 760, 538, 220, 24, 12, "#9FC2F2", true);
  textBox(slide, "close-supervisor", "Mam Maryam Wardah", 974, 538, 196, 24, 12, "#9FC2F2", true, "right");
  textBox(slide, "close-final", "Thank you", 64, 638, 300, 40, 24, C.white, true);
}

await fs.mkdir(BUILD_DIR, { recursive: true });
await fs.mkdir(OUT_DIR, { recursive: true });

async function writeBlob(filePath, blob) {
  await fs.writeFile(filePath, new Uint8Array(await blob.arrayBuffer()));
}

for (const [index, slide] of deck.slides.items.entries()) {
  const png = await deck.export({ slide, format: "png", scale: 1 });
  await writeBlob(path.join(BUILD_DIR, `slide-${String(index + 1).padStart(2, "0")}.png`), png);
}
await writeBlob(path.join(BUILD_DIR, "montage.webp"), await deck.export({ format: "webp", montage: true }));

const { finalizePresentation } = await import(pathToFileURL(path.join(SKILL_DIR, "container_tools", "artifact_tool_utils.mjs")).href);
const requirements = {
  explicitTotalSlideCount: 12,
  requiredNativeTableOwnerSlides: [],
  requiredNativeChartOwnerSlides: [],
};
const fontPolicy = { basis: "design", families: ["Arial"] };
const stagingDir = path.join(BUILD_DIR, ".codex-finalizer");
await fs.mkdir(stagingDir, { recursive: true });
const candidatePath = path.join(stagingDir, "candidate.pptx");
await (await PresentationFile.exportPptx(deck)).save(candidatePath);
const result = await finalizePresentation({
  ...requirements,
  workspaceDir: ROOT,
  candidatePath,
  finalPath: FINAL_PPTX,
  pythonExecutable: RUNTIME_PYTHON,
  integrityValidatorPath: path.join(SKILL_DIR, "container_tools", "inspect_presentation_package_integrity.py"),
  layoutValidatorPath: path.join(SKILL_DIR, "container_tools", "inspect_presentation_layout_geometry.py"),
  layoutArgs: ["--expected-slide-size-emu", "12192000,6858000", "--validate-bullet-geometry", "--validate-heading-fit"],
  requiredNativeTableOwnerSlides: [],
  fontPolicy,
  verifyArtifactToolImport: true,
  receiptPath: path.join(stagingDir, "VEXTRO_SAD_Viva_Presentation_Abdul_Munim_Ready.pptx.validation.json"),
});

console.log(FINAL_PPTX);
console.log(JSON.stringify(result, null, 2));
