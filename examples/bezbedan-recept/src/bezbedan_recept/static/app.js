// Bezbedan recept – ekran za lekara. Bez build koraka i bez spoljnih biblioteka.
// Ekran samo prikazuje ono što API vrati: tonovi i tekstovi statusa dolaze iz presentation.py (REQ-09).
"use strict";

const USER_HEADER = "X-Demo-User";
const STORAGE_KEY = "bezbedan-recept.user";

const state = {
  users: [],
  user: null,          // {user_id, display_name, role, role_label, can_issue}
  items: [],           // {query, match, chosenId}
  report: null,        // poslednji rezultat provere za trenutni spisak lekova
};

const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c !== null && c !== undefined) node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

class ApiError extends Error {
  constructor(status, body) {
    super((body && body.detail && typeof body.detail === "string") ? body.detail : `Greška ${status}`);
    this.status = status;
    this.body = body;
  }
}

// REQ-10: svaki zahtev nosi identitet izabranog korisnika
async function api(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  if (state.user) headers[USER_HEADER] = state.user.user_id;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  const resp = await fetch(path, {
    method: options.method || "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });
  let body = null;
  try { body = await resp.json(); } catch (_) { body = null; }
  if (!resp.ok) throw new ApiError(resp.status, body);
  return { body, resp };
}

function showGlobalError(err) {
  const box = $("global-error");
  if (!err) { box.hidden = true; box.textContent = ""; return; }
  box.hidden = false;
  box.textContent = "";
  // REQ-05: greška baze se prikazuje kao greška – nikad kao prazan rezultat
  const title = err.status === 503 ? "Provera NIJE izvršena. " : "";
  box.append(el("strong", {}, title), err.message);
  if (err.body && err.body.cause) box.append(el("div", { class: "hint" }, "Uzrok: " + err.body.cause));
}

// ---- korisnik (REQ-10) ----------------------------------------------------------------

async function loadUsers() {
  const { body } = await api("/api/demo-users");
  state.users = body.users;
  const select = $("user-select");
  for (const u of state.users) {
    select.append(el("option", { value: u.user_id }, `${u.display_name} – ${u.role_label}`));
  }
  let saved = null;
  try { saved = sessionStorage.getItem(STORAGE_KEY); } catch (_) { saved = null; }
  if (saved && state.users.some((u) => u.user_id === saved)) {
    select.value = saved;
    await selectUser(saved);
  }
}

async function selectUser(userId) {
  showGlobalError(null);
  try { sessionStorage.setItem(STORAGE_KEY, userId || ""); } catch (_) { /* nije bitno */ }
  const badge = $("user-role");
  if (!userId) {
    state.user = null;
    badge.hidden = true;
    $("workspace").hidden = true;
    $("login-hint").hidden = false;
    return;
  }
  state.user = state.users.find((u) => u.user_id === userId) || null;
  try {
    const { body } = await api("/api/me");
    state.user = body;
  } catch (err) {
    state.user = null;
    showGlobalError(err);
    return;
  }
  badge.hidden = false;
  badge.textContent = state.user.role_label;
  $("workspace").hidden = false;
  $("login-hint").hidden = true;
  renderIssue();
  loadInfo();
  if (!$("tab-audit").hidden) loadAudit();
}

// REQ-09: verzija podataka je uvek vidljiva
async function loadInfo() {
  const box = $("data-version");
  try {
    const { body } = await api("/api/info");
    box.textContent = "";
    box.append("Verzija podataka: ", el("strong", {}, body.data_version),
      ` · ${body.source} · ${body.drugs} lekova, ${body.pairs} parova`);
  } catch (err) {
    box.textContent = "Verzija podataka: nedostupna (baza nije učitana)";
    showGlobalError(err);
  }
}

// ---- lekovi (REQ-06) ------------------------------------------------------------------

function invalidateReport() {
  state.report = null;
  $("result").hidden = true;
  $("issue-result").hidden = true;
  renderIssue();
}

async function addDrug(query) {
  query = query.trim();
  if (!query) return;
  showGlobalError(null);
  try {
    const { body } = await api("/api/drugs/match?q=" + encodeURIComponent(query));
    state.items.push({ query, match: body, chosenId: null });
    $("drug-input").value = "";
    invalidateReport();
    renderItems();
  } catch (err) {
    showGlobalError(err);
  }
}

function itemView(item, index) {
  const m = item.match;
  const chosen = item.chosenId ? m.candidates.find((c) => c.id === item.chosenId) : null;
  let tone = m.display.tone;
  let label = m.display.label;
  if (chosen) {
    tone = "identified";
    label = `Potvrdio lekar: ${chosen.name} (${chosen.id})`;
  }
  const li = el("li", { class: `item tone-${tone}` },
    el("div", { class: "item-head" },
      el("span", {},
        el("span", { class: "item-query" }, item.query), " ",
        el("span", { class: "item-status" }, "— " + label),
        m.drug ? el("span", { class: "drug-sub" }, `${m.drug.id}${m.drug.atc ? " · ATC " + m.drug.atc : ""}`) : null),
      el("button", { class: "btn small", type: "button", "aria-label": "Ukloni " + item.query,
        onclick: () => { state.items.splice(index, 1); invalidateReport(); renderItems(); } }, "Ukloni")));

  // REQ-06: približan poklop – lekar bira kandidata; do tada se lek ne proverava
  if (m.status === "NEEDS_CONFIRMATION" && !chosen) {
    const box = el("div", { class: "candidates" }, el("span", {}, "Da li ste mislili:"));
    for (const c of m.candidates) {
      box.append(el("button", { class: "btn small", type: "button",
        onclick: () => { item.chosenId = c.id; invalidateReport(); renderItems(); } },
        `${c.name} (${c.id})`));
    }
    li.append(box);
  } else if (chosen) {
    li.append(el("div", { class: "candidates" },
      el("button", { class: "btn small", type: "button",
        onclick: () => { item.chosenId = null; invalidateReport(); renderItems(); } }, "Poništi izbor")));
  }
  return li;
}

function renderItems() {
  const list = $("items");
  list.textContent = "";
  state.items.forEach((item, i) => list.append(itemView(item, i)));
  $("items-empty").hidden = state.items.length > 0;
  $("check-btn").disabled = state.items.length === 0;
}

function payloadItems() {
  return state.items.map((i) => (i.chosenId ? { query: i.query, drug_id: i.chosenId } : { query: i.query }));
}

// ---- provera (REQ-01 … REQ-09) -------------------------------------------------------

async function checkPrescription() {
  showGlobalError(null);
  invalidateReport();
  try {
    const { body } = await api("/api/prescriptions/check", { method: "POST", body: { items: payloadItems() } });
    state.report = body;
    renderReport(body);
  } catch (err) {
    showGlobalError(err);
  }
}

const ICONS = { danger: "⛔", warning: "⚠", caution: "⚠", "unknown-level": "❓", unverified: "❓", "no-record": "ℹ", neutral: "ℹ" };

function drugCell(query, drug) {
  return el("td", {}, query, drug ? el("span", { class: "drug-sub" }, `${drug.name} · ${drug.id}`) : null);
}

function renderReport(report) {
  $("result").hidden = false;
  const overall = $("overall");
  overall.className = `overall tone-${report.display.tone}`;
  overall.textContent = "";
  overall.append(el("span", { class: "icon", "aria-hidden": "true" }, ICONS[report.display.tone] || "ℹ"),
    report.display.label);
  $("result-version").textContent = report.data_version;

  const body = $("pairs-body");
  body.textContent = "";
  for (const p of report.pairs) {
    const tone = p.display.tone;
    const levelCell = p.level
      ? el("span", { class: `pill tone-${tone}` }, p.level)
      : el("span", { class: `pill tone-${tone}` }, p.status === "NOT_VERIFIED" ? "NIJE PROVERENO" : (p.status === "DUPLICATE" ? "duplikat" : "nema zapisa"));
    body.append(el("tr", { class: `row-${tone}` },
      drugCell(p.query_a, p.drug_a), drugCell(p.query_b, p.drug_b),
      el("td", {}, levelCell), el("td", {}, p.display.label),
      el("td", {}, p.management || p.mechanism || "—")));
  }
  $("pairs-empty").hidden = report.pairs.length > 0;

  // REQ-07: lek-hrana za svaki potvrđen lek; lek bez zapisa piše „nema zapisa“, ne „bezbedno“
  const food = $("food");
  food.textContent = "";
  const names = {};
  for (const m of report.matches) if (m.drug) names[m.drug.id] = m.drug.name;
  for (const p of report.pairs) {
    if (p.drug_a) names[p.drug_a.id] = p.drug_a.name;
    if (p.drug_b) names[p.drug_b.id] = p.drug_b.name;
  }
  const ids = Object.keys(report.food);
  for (const id of ids) {
    const warnings = report.food[id];
    const block = el("div", { class: "food-drug" }, el("h4", {}, names[id] || id));
    if (warnings.length === 0) {
      block.append(el("span", { class: "pill tone-no-record" },
        `Nema zabeleženih upozorenja lek-hrana u verziji ${report.data_version}`));
    } else {
      const ul = el("ul", { class: "food-list" });
      for (const w of warnings) {
        ul.append(el("li", {},
          el("span", { class: "pill tone-warning" }, w.level || "nivo nepoznat"), " ",
          el("strong", {}, w.food), w.description ? " – " + w.description : "",
          w.management ? el("div", { class: "hint" }, "Preporuka: " + w.management) : null));
      }
      block.append(ul);
    }
    food.append(block);
  }
  if (report.unverified_drugs.length) {
    food.append(el("div", { class: "alert tone-unverified" },
      "NIJE PROVERENO za: " + report.unverified_drugs.join(", ") + " – upozorenja lek-hrana za ove lekove nisu prikazana jer lek nije potvrđen."));
  }
  renderIssue();
}

// ---- izdavanje (REQ-03, REQ-10) ------------------------------------------------------

function justificationRequired() {
  const r = state.report;
  return !!r && (r.requires_justification || r.unverified_drugs.length > 0);
}

function renderIssue() {
  const card = $("issue-card");
  card.hidden = !state.report || !state.user || state.report.status === "EMPTY";
  if (card.hidden) return;
  const doctor = state.user.can_issue;
  $("issue-nurse").hidden = doctor;
  $("issue-form").hidden = !doctor;
  const required = justificationRequired();
  const label = $("justification-label");
  label.textContent = required ? "Obrazloženje lekara (obavezno)" : "Obrazloženje lekara (opciono)";
  label.classList.toggle("required", required);
  $("justification-hint").textContent = state.report.requires_justification
    ? "Recept sadrži interakciju nivoa Major. Ne može se izdati bez obrazloženja."
    : (state.report.unverified_drugs.length
      ? "Neki lekovi nisu provereni u bazi. Potvrdite ih ili upišite obrazloženje."
      : "");
}

async function issuePrescription(event) {
  event.preventDefault();
  const justification = $("justification").value.trim();
  const out = $("issue-result");
  out.hidden = true;
  if (justificationRequired() && !justification) {
    out.hidden = false;
    out.className = "alert tone-danger";
    out.textContent = "Upišite obrazloženje pre izdavanja.";
    $("justification").focus();
    return;
  }
  try {
    const { body } = await api("/api/prescriptions/issue", {
      method: "POST", body: { items: payloadItems(), justification: justification || null } });
    out.hidden = false;
    out.className = "alert tone-neutral";
    out.textContent = `Recept je izdat (korisnik ${body.issued_by}) i zabeležen u audit logu.`;
    $("justification").value = "";
  } catch (err) {
    out.hidden = false;
    out.className = "alert tone-danger";
    out.textContent = err.message;
  }
}

// ---- audit log (REQ-11) --------------------------------------------------------------

async function loadAudit() {
  if (!state.user) return;
  const body = $("audit-body");
  try {
    const { body: data } = await api("/api/audit?limit=200");
    body.textContent = "";
    for (const e of data.entries) {
      body.append(el("tr", {},
        el("td", {}, e.id), el("td", {}, e.ts.replace("T", " ").slice(0, 19)), el("td", {}, e.user),
        el("td", {}, e.action), el("td", {}, (e.drugs || []).join(", ")), el("td", {}, e.status),
        el("td", {}, e.justification || "—"), el("td", {}, e.data_version)));
    }
    if (!data.entries.length) body.append(el("tr", {}, el("td", { colspan: "8", class: "muted" }, "Još nema zapisa.")));
  } catch (err) {
    showGlobalError(err);
  }
}

async function exportAudit() {
  try {
    const { body, resp } = await api("/api/audit/export");
    const disposition = resp.headers.get("Content-Disposition") || "";
    const match = /filename="([^"]+)"/.exec(disposition);
    const blob = new Blob([JSON.stringify(body, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = el("a", { href: url, download: match ? match[1] : "audit-log.json" });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    loadAudit();
  } catch (err) {
    showGlobalError(err);
  }
}

// ---- tabovi i događaji ---------------------------------------------------------------

function switchTab(name) {
  for (const t of document.querySelectorAll(".tab")) {
    const active = t.dataset.tab === name;
    t.classList.toggle("active", active);
    t.setAttribute("aria-selected", String(active));
  }
  $("tab-recept").hidden = name !== "recept";
  $("tab-audit").hidden = name !== "audit";
  if (name === "audit") loadAudit();
}

document.addEventListener("DOMContentLoaded", () => {
  $("user-select").addEventListener("change", (e) => selectUser(e.target.value));
  $("add-form").addEventListener("submit", (e) => { e.preventDefault(); addDrug($("drug-input").value); });
  $("check-btn").addEventListener("click", checkPrescription);
  $("clear-btn").addEventListener("click", () => { state.items = []; invalidateReport(); renderItems(); });
  $("issue-form").addEventListener("submit", issuePrescription);
  $("audit-refresh").addEventListener("click", loadAudit);
  $("audit-export").addEventListener("click", exportAudit);
  for (const t of document.querySelectorAll(".tab")) t.addEventListener("click", () => switchTab(t.dataset.tab));
  renderItems();
  loadUsers().catch(showGlobalError);
});
