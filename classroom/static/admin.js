"use strict";
// Admin app. Student names come from the roster/CSV and are treated as untrusted: every value goes
// into the page through textContent / text nodes (see h()), never innerHTML.

// ------------------------------------------------------------------ helpers
function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, "");
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  kids.flat().forEach(c => { if (c != null && c !== false) e.append(c); });
  return e;
}
// replaceChildren() would print a null argument as the text "null", so drop empties first.
const setKids = (el, ...kids) => el.replaceChildren(...kids.flat().filter(k => k != null && k !== false));
const store = {
  get: k => { try { return sessionStorage.getItem(k) || ""; } catch (e) { return ""; } },
  set: (k, v) => { try { sessionStorage.setItem(k, v); } catch (e) {} },
};
const pad = n => String(n).padStart(2, "0");
const isoDay = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const dstr = ts => isoDay(new Date(ts * 1000));
const tstr = ts => ts == null ? "—" : new Date(ts * 1000).toLocaleTimeString([], {hour: "numeric", minute: "2-digit", second: "2-digit"});
const mmss = sec => { const a = Math.max(0, Math.round(sec)); return `${Math.floor(a / 60)}:${pad(a % 60)}`; };
const hm = sec => sec >= 3600 ? `${Math.floor(sec / 3600)}h ${Math.round((sec % 3600) / 60)}m` : `${Math.round(sec / 60)}m`;
const shortDate = iso => new Date(iso + "T12:00:00").toLocaleDateString([], {month: "short", day: "numeric"});
const longDate = iso => new Date(iso + "T12:00:00").toLocaleDateString([], {weekday: "short", month: "short", day: "numeric", year: "numeric"});
const qs = o => { const p = new URLSearchParams(); for (const [k, v] of Object.entries(o)) if (v !== "" && v != null) p.set(k, v); return p.toString(); };
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : w.endsWith("s") ? "es" : "s"}`;

let showIds = store.get("ids") === "1";
const idText = id => !id ? "—" : showIds ? id : "•".repeat(Math.max(0, id.length - 3)) + id.slice(-3);

// ---------------------------------------------------------------------- api
store.set("pin", "");       // older versions kept the PIN here
class ApiError extends Error {
  constructor(status, data) {
    super(data && typeof data.detail === "string" ? data.detail : `Request failed (${status})`);
    this.status = status; this.data = data;
  }
}
async function rawFetch(path, opts, wait = true) {
  const r = await fetch(path, {...opts, headers: {"Content-Type": "application/json"}});
  if (r.status !== 401) return r;
  const signedIn = signIn();
  if (!wait) return r;
  await signedIn;
  return fetch(path, {...opts, headers: {"Content-Type": "application/json"}});
}
async function api(path, {method = "GET", body} = {}) {
  const r = await rawFetch(path, {method, body: body ? JSON.stringify(body) : undefined});
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new ApiError(r.status, data);
  return data;
}
async function download(path, filename) {
  const r = await rawFetch(path, {});
  if (!r.ok) throw new ApiError(r.status, null);
  const url = URL.createObjectURL(await r.blob());
  const a = h("a", {href: url, download: filename}); document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

// ----------------------------------------------------------------- sign in
// Covers the page until the teacher is signed in. Also used when a session runs out, so the page underneath is kept.
let signingIn = null;
const signIn = () => signingIn || (signingIn = openGate().finally(() => { signingIn = null; }));
function passwordField(label, autocomplete) {
  const input = h("input", {type: "password", autocomplete, required: true, maxlength: 200, "aria-label": label});
  return {input, el: h("label", {class: "field"}, h("span", null, label), input)};
}
function showPasswords(...inputs) {
  return h("label", {class: "showpw"}, h("input", {type: "checkbox", onchange: e => inputs.forEach(i => { i.type = e.target.checked ? "text" : "password"; })}), " Show password");
}
const PASSWORD_HINT = "At least 10 characters, and not just numbers. A few unrelated words work well.";
async function openGate() {
  let a;
  while (!a) {
    try { a = await (await fetch("/api/auth")).json(); }
    catch (e) { await new Promise(done => setTimeout(done, 2000)); }     // the server is restarting
  }
  if (a.signed_in) return;
  const shell = document.querySelector(".shell"), gate = h("div", {class: "gate", role: "dialog", "aria-modal": "true", "aria-labelledby": "gateTitle"});
  const title = t => h("h2", {id: "gateTitle"}, t), problem = h("div", {class: "errbox", role: "alert", hidden: true});
  shell.inert = true; $("status").inert = true;
  document.body.append(gate);
  if (a.setup === "elsewhere") {
    gate.append(h("div", {class: "card gatebox"}, title("Create the admin password"),
      h("div", {class: "help"}, "There is no password yet. For safety, the first one has to be created on the computer that runs the server. Open this page there, at ",
        h("code", null, `http://localhost${location.port ? ":" + location.port : ""}/admin.html`), ", or run ", h("code", null, "tools/set_password.py"), ". Then reload this page.")));
    return new Promise(() => {});
  }
  const pin = a.setup === "pin" ? passwordField("Current admin PIN", "off") : null;
  const pass = passwordField(a.setup ? "New password" : "Password", a.setup ? "new-password" : "current-password");
  const again = a.setup ? passwordField("New password again", "new-password") : null;
  const go = h("button", {class: "btn primary", type: "submit"}, a.setup ? "Create password" : "Sign in");
  await new Promise(done => {
    const form = h("form", {class: "card gatebox", onsubmit: async e => {
      e.preventDefault(); problem.hidden = true;
      const fail = (text, field) => { problem.textContent = text; problem.hidden = false; field.input.focus(); field.input.select(); };
      if (again && again.input.value !== pass.input.value) return fail("The two passwords don't match.", again);
      go.disabled = true;
      try {
        const r = await fetch(a.setup ? "/api/auth/setup" : "/api/auth/login", {method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify({password: pass.input.value, pin: pin ? pin.input.value : undefined})});
        if (r.ok) return done();
        fail(new ApiError(r.status, await r.json().catch(() => null)).message, pin && r.status === 403 ? pin : pass);
      } catch (err) { fail("Can't reach the server. Try again in a moment.", pass); }
      finally { go.disabled = false; }
    }}, title(a.setup ? "Create an admin password" : "Sign in"),
      a.setup ? h("div", {class: "help"}, pin ? "The admin pages now use a password instead of the PIN. Enter your PIN one last time, then choose a password." : "It protects the admin pages, which show student records.") : null,
      h("input", {type: "text", autocomplete: "username", value: "admin", hidden: true, "aria-hidden": "true"}),      // so password managers file it properly
      pin && pin.el, pass.el, a.setup ? h("div", {class: "help"}, PASSWORD_HINT) : null, again && again.el,
      showPasswords(...[pin, pass, again].filter(Boolean).map(f => f.input)), problem, go,
      a.setup ? null : h("div", {class: "help"}, "Forgot it? Run ", h("code", null, "tools/set_password.py"), " on the computer that runs the server."));
    gate.append(form);
    (pin || pass).input.focus();
  });
  gate.remove(); shell.inert = false; $("status").inert = false;
}

let rosterCache = null;
const getRoster = async () => rosterCache || (rosterCache = await api("/api/admin/roster"));
const periodKeys = r => Object.keys(r).sort((a, b) => (isNaN(a) || isNaN(b)) ? a.localeCompare(b) : a - b);
const errText = e => e instanceof ApiError && e.data && e.data.errors ? e.data.errors.join(" ") : e.message;

// -------------------------------------------------------------- UI building
function stat(label) {
  const v = h("div", {class: "v"}, "—"), s = h("div", {class: "s"}), el = h("div", {class: "stat"}, v, h("div", {class: "k"}, label), s);
  return {el, set(value, sub, cls) { v.textContent = value; v.className = "v " + (cls || ""); s.textContent = sub || ""; }};
}
function card(title, ...rest) { return h("div", {class: "card"}, h("header", null, h("div", {class: "label"}, title), ...rest)); }
// A small "i" button that opens a bubble of instructions. text may be a function, read each time the bubble opens.
function info(about, text) {
  const bubble = h("div", {class: "bubble", popover: "auto", role: "note"}), b = h("button", {class: "ibtn", type: "button", "aria-label": `About ${about}`}, "i");
  b.popoverTargetElement = bubble;
  bubble.addEventListener("beforetoggle", e => {
    if (e.newState !== "open") return;
    bubble.textContent = typeof text === "function" ? text() : text;
    const r = b.getBoundingClientRect(), width = Math.min(440, innerWidth - 24), below = r.top < innerHeight / 2;      // opens toward the roomier side
    Object.assign(bubble.style, {width: width + "px", left: Math.max(12, Math.min(r.left - 14, innerWidth - width - 12)) + "px",
      top: below ? r.bottom + 10 + "px" : "auto", bottom: below ? "auto" : innerHeight - r.top + 10 + "px"});
  });
  return [b, bubble];
}
// The bubble stays put while the page moves under it, so close it then.
const closeBubble = e => { const b = document.querySelector(".bubble:popover-open"); if (b && e.target !== b) b.hidePopover(); };
document.addEventListener("scroll", closeBubble, true);
window.addEventListener("resize", closeBubble);
const pageHead = (title, text, ...rest) => h("div", {class: "pagehead"}, h("h2", null, title), info(title, text), ...rest);
const APP_NAME = document.querySelector(".brand b").textContent;      // filled in by the server from branding.py
function badge(text, cls, title) { return h("span", {class: "badge " + (cls || ""), title}, text); }
function empty(text) { return h("div", {class: "empty"}, text); }
function btn(text, onclick, cls) { return h("button", {class: "btn " + (cls || ""), onclick, type: "button"}, text); }
function table(cols, rows, opts = {}) {
  const head = h("tr", null, cols.map(c => {
    const th = h("th", {class: (c.num ? "num " : "") + (c.sort ? "sort" : ""), onclick: c.sort ? () => opts.onSort(c.key) : null},
      c.label + (c.key && opts.sortKey === c.key ? (opts.sortDir > 0 ? " ▲" : " ▼") : ""));
    return th;
  }));
  return h("table", {class: "t"}, h("thead", null, head), h("tbody", null, rows));
}

// Date range + period (+ optional search). f is the filter state object; onChange re-queries.
function rangeOf(f) {
  const t = new Date(), back = n => { const d = new Date(t); d.setDate(d.getDate() - n); return isoDay(d); };
  if (f.preset === "today") return {start: isoDay(t), end: isoDay(t)};
  if (f.preset === "7") return {start: back(6), end: isoDay(t)};
  if (f.preset === "30") return {start: back(29), end: isoDay(t)};
  if (f.preset === "custom") return {start: f.start, end: f.end};
  return {start: "", end: ""};
}
async function filterBar(f, onChange, {search} = {}) {
  const bar = h("div", {class: "filters"});
  const presets = [["today", "Today"], ["7", "7 days"], ["30", "30 days"], ["all", "All time"], ["custom", "Custom"]];
  const seg = h("div", {class: "seg"});
  const custom = h("div", {class: "row"});
  const draw = () => {
    seg.replaceChildren(...presets.map(([k, label]) => h("button", {class: f.preset === k ? "on" : "", type: "button", onclick: () => { f.preset = k; f.page = 0; draw(); onChange(); }}, label)));
    custom.replaceChildren(...(f.preset === "custom" ? [
      h("input", {type: "date", value: f.start, "aria-label": "From", onchange: e => { f.start = e.target.value; f.page = 0; onChange(); }}),
      h("span", {class: "help"}, "to"),
      h("input", {type: "date", value: f.end, "aria-label": "To", onchange: e => { f.end = e.target.value; f.page = 0; onChange(); }})] : []));
  };
  draw();
  const roster = await getRoster();
  const sel = h("select", {"aria-label": "Period", onchange: e => { f.period = e.target.value; f.page = 0; onChange(); }},
    h("option", {value: ""}, "All periods"),
    periodKeys(roster.roster).map(p => h("option", {value: p, selected: f.period === p}, "Period " + p)));
  bar.append(seg, custom, sel);
  if (search) {
    let t = null;
    bar.append(h("input", {type: "search", placeholder: "Search name or ID", value: f.q || "", "aria-label": "Search",
      oninput: e => { f.q = e.target.value; f.page = 0; clearTimeout(t); t = setTimeout(onChange, 250); }}));
  }
  return bar;
}

// ------------------------------------------------------------------- router
let current = {}, token = 0, latest = null;
const views = {};
async function route() {
  const name = (location.hash || "#live").slice(1);
  const view = views[name] ? name : "live";
  document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("on", a.getAttribute("href") === "#" + view));
  const my = ++token;
  if (current.timer) clearInterval(current.timer);
  current = {name: view, redraws: []};
  $("view").replaceChildren();
  try { await views[view](() => my === token); }
  catch (e) { if (my === token) $("view").replaceChildren(h("div", {class: "errbox"}, "Couldn't load this page: " + errText(e))); }
}
window.addEventListener("hashchange", route);
let resizeT = null;
window.addEventListener("resize", () => { clearTimeout(resizeT); resizeT = setTimeout(() => (current.redraws || []).forEach(f => f()), 150); });

// ------------------------------------------------------------------- Roster
views.roster = async alive => {
  const view = $("view");
  rosterCache = null;
  let data = await getRoster();
  if (!alive()) return;
  const f = {q: "", period: ""};

  // --- import
  const imp = {text: "", mode: "replace"};
  const fileIn = h("input", {type: "file", accept: ".csv,.tsv,.txt,text/csv", "aria-label": "CSV file"});
  const defIn = h("input", {placeholder: "e.g. 3", size: 6, "aria-label": "Period for the whole file", oninput: () => preview()});
  const modeSeg = h("div", {class: "seg"});
  const drawMode = () => modeSeg.replaceChildren(...[["replace", "Replace roster"], ["merge", "Add & update"]].map(([k, l]) =>
    h("button", {type: "button", class: imp.mode === k ? "on" : "", onclick: () => { imp.mode = k; drawMode(); preview(); }}, l)));
  drawMode();
  const out = h("div");
  fileIn.addEventListener("change", async () => {
    const file = fileIn.files[0];
    if (!file) return;
    imp.text = await file.text();
    preview();
  });
  async function preview() {
    if (!imp.text) return;
    out.replaceChildren(h("div", {class: "help"}, "Checking file…"));
    try {
      const r = await api("/api/admin/roster/import", {method: "POST", body: {csv: imp.text, mode: imp.mode, default_period: defIn.value, preview: true}});
      if (alive()) renderPreview(r);
    } catch (e) {
      const warn = e.data && e.data.warnings && e.data.warnings.length ? warnList(e.data.warnings) : null;
      setKids(out, h("div", {class: "errbox"}, errText(e)), warn);
    }
  }
  function warnList(w) {
    return h("div", {class: "warnbox"}, `${plural(w.length, "note")} about this file:`,
      h("ul", null, w.slice(0, 8).map(x => h("li", null, x)), w.length > 8 ? h("li", null, `…and ${w.length - 8} more`) : null));
  }
  function renderPreview(r) {
    const apply = btn(imp.mode === "replace" ? "Replace roster" : "Add & update", async () => {
      if (imp.mode === "replace" && r.removed && !confirm(`This removes ${plural(r.removed, "student")} who are not in the file, and any of them waiting in the queue. Continue?`)) return;
      apply.disabled = true;
      try {
        const done = await api("/api/admin/roster/import", {method: "POST", body: {csv: imp.text, mode: imp.mode, default_period: defIn.value, preview: false}});
        imp.text = ""; fileIn.value = ""; rosterCache = null; data = await getRoster();
        out.replaceChildren(h("div", {class: "okbox"}, `Roster updated: ${plural(done.total, "student")} in ${plural(done.periods.length, "period")}.`));
        drawTable();
      } catch (e) { out.replaceChildren(h("div", {class: "errbox"}, errText(e))); }
    }, "primary");
    setKids(out,
      h("div", {class: "row", style: "margin-top:14px"},
        h("div", null, h("b", null, plural(r.total, "student")), ` in ${plural(r.periods.length, "period")}`, " · ",
          h("span", {class: "green"}, `${r.added} new`), " · ", h("span", {class: r.removed ? "red" : ""}, `${r.removed} removed`)),
        h("div", {class: "grow"}), apply),
      r.warnings.length ? warnList(r.warnings) : null,
      h("div", {class: "scroll", style: "max-height:240px;margin-top:12px"}, table([{label: "Period"}, {label: "Students", num: true}, {label: "First few"}],
        r.periods.map(p => h("tr", null, h("td", null, "Period " + p.period), h("td", {class: "num"}, p.count),
          h("td", {class: "mono"}, p.sample.map(s => s.name).join(", ") + (p.count > p.sample.length ? ", …" : "")))))));
  }
  const importCard = card("Import from CSV");
  importCard.append(h("div", {class: "body"},
    h("div", {class: "help"}, "A header row plus one student per row. Columns (any order): ", h("code", null, "Name"), " (or ", h("code", null, "First"), " and ", h("code", null, "Last"), "), ",
      h("code", null, "ID"), ", ", h("code", null, "Period"), ". \"Last, First\" names are flipped to \"First Last\". Nothing changes until you press the green button."),
    h("div", {class: "row", style: "margin-top:14px"}, h("label", {class: "field"}, h("span", null, "CSV file"), fileIn),
      h("label", {class: "field"}, h("span", null, "Period, if the file has no Period column"), defIn),
      h("div", {class: "field"}, h("span", null, "When importing"), modeSeg)),
    out));

  // --- add one
  const aP = h("input", {placeholder: "Period", size: 6, "aria-label": "Period"}), aN = h("input", {placeholder: "Name", "aria-label": "Name"}), aI = h("input", {placeholder: "ID", size: 10, "aria-label": "ID"});
  const aMsg = h("span", {class: "help"});
  const addCard = card("Add a student", aMsg);
  addCard.append(h("div", {class: "body row"}, aP, aN, aI, btn("Add", async () => {
    try {
      await api("/api/admin/roster/student", {method: "POST", body: {period: aP.value, name: aN.value, id: aI.value}});
      aMsg.textContent = `Added ${aN.value.trim()}.`; aN.value = aI.value = "";
      rosterCache = null; data = await getRoster(); drawTable();
    } catch (e) { aMsg.textContent = errText(e); }
  }, "primary")));

  // --- list
  const body = h("div", {class: "scroll", style: "max-height:520px"}), count = h("span", {class: "help"});
  const listCard = card("Students", count);
  const search = h("input", {type: "search", placeholder: "Search name or ID", "aria-label": "Search", oninput: e => { f.q = e.target.value.toLowerCase(); drawTable(); }});
  const psel = h("select", {"aria-label": "Period", onchange: e => { f.period = e.target.value; drawTable(); }});
  listCard.querySelector("header").append(search, psel);
  listCard.append(body);
  function drawTable() {
    psel.replaceChildren(h("option", {value: ""}, "All periods"), periodKeys(data.roster).map(p => h("option", {value: p, selected: f.period === p}, "Period " + p)));
    const rows = [];
    for (const p of periodKeys(data.roster)) {
      if (f.period && p !== f.period) continue;
      for (const s of data.roster[p]) {
        if (f.q && !(s.name.toLowerCase().includes(f.q) || s.id.includes(f.q))) continue;
        rows.push(h("tr", null, h("td", {class: "name"}, s.name), h("td", null, "Period " + p), h("td", {class: "mono"}, idText(s.id)),
          h("td", {class: "num"}, btn("Remove", async () => {
            if (!confirm(`Remove ${s.name} from period ${p}?`)) return;
            try { await api(`/api/admin/roster/student?${qs({period: p, name: s.name})}`, {method: "DELETE"}); rosterCache = null; data = await getRoster(); drawTable(); }
            catch (e) { alert(errText(e)); }
          }, "sm danger"))));
      }
    }
    count.textContent = `${rows.length} shown · ${data.count} total`;
    body.replaceChildren(rows.length ? table([{label: "Name"}, {label: "Period"}, {label: "ID"}, {label: ""}], rows) : empty("No students match."));
  }
  current.onIds = drawTable;
  drawTable();
  view.append(pageHead("Roster", "Roster setup is completed in this view. Students can be added manually or imported as a replacement or update."), importCard, addCard, listCard);
};

// ------------------------------------------------------------- Activity log
const fAct = {preset: "7", start: "", end: "", period: "", q: "", page: 0};
views.activity = async alive => {
  const view = $("view"), PAGE = 50;
  const body = h("div"), pager = h("div", {class: "pager"}), listCard = card("Passes");
  let rows = [], total = 0;
  async function load() {
    listCard.classList.add("loading");
    try {
      const r = await api("/api/admin/log?" + qs({...rangeOf(fAct), period: fAct.period, q: fAct.q, limit: PAGE, offset: fAct.page * PAGE}));
      if (!alive()) return;
      rows = r.rows; total = r.total; draw();
    } catch (e) { body.replaceChildren(h("div", {class: "errbox", style: "margin:16px"}, errText(e))); }
    listCard.classList.remove("loading");
  }
  function draw() {
    body.replaceChildren(rows.length ? h("div", {class: "scroll"}, table(
      [{label: "Date"}, {label: "Student"}, {label: "Period"}, {label: "ID"}, {label: "Out"}, {label: "In"}, {label: "Time", num: true}, {label: "How"}, {label: "Result"}],
      rows.map(r => {
        let result;
        if (r.status === "out") result = badge("Out now", "out");
        else if (r.status === "incomplete") result = badge("No return logged", "warn", "No return was recorded: the server restarted, or the student never scanned back");
        else result = r.over ? badge("Over +" + mmss(r.seconds - r.allowed), "over") : badge("On time", "ok");
        return h("tr", null, h("td", {class: "mono"}, dstr(r.out_at)),
          h("td", {class: "name"}, r.unqueued ? h("span", {style: "color:var(--muted)"}, "Not queued") : r.name),
          h("td", null, r.period ? "Period " + r.period : "—"), h("td", {class: "mono"}, idText(r.student_id)),
          h("td", {class: "mono"}, tstr(r.out_at)), h("td", {class: "mono"}, tstr(r.in_at)),
          h("td", {class: "num"}, r.seconds == null ? "—" : mmss(r.seconds)),
          h("td", null, r.unqueued ? "—" : r.method === "scan" ? badge("Scan", "ok", "Student scanned their ID card") : r.method === "teacher" ? badge("Teacher", "warn", "Added by a teacher") : badge("Tap", "", "Student tapped their name")),
          h("td", null, result, r.source === "manual" ? [" ", badge("Manual", "warn", "Marked returned by an admin")] : null));
      }))) : empty("No passes in this range."));
    const pages = Math.max(1, Math.ceil(total / PAGE));
    pager.replaceChildren(btn("← Prev", () => { fAct.page--; load(); }, "sm"), h("span", null, `Page ${fAct.page + 1} of ${pages} · ${plural(total, "pass")}`),
      btn("Next →", () => { fAct.page++; load(); }, "sm"));
    pager.children[0].disabled = fAct.page === 0; pager.children[2].disabled = fAct.page + 1 >= pages;
  }
  const exportBtn = btn("Export CSV", async () => {
    try { await download("/api/admin/log.csv?" + qs({...rangeOf(fAct), period: fAct.period, q: fAct.q}), "pass-activity.csv"); } catch (e) { alert(errText(e)); }
  });
  listCard.querySelector("header").append(exportBtn);
  listCard.append(body, pager);
  view.append(pageHead("Pass Log", "To see specific by-period trends or aggregate data see PASS DATA under ANALYTICS."),
    await filterBar(fAct, load, {search: true}), listCard);
  current.onIds = draw;
  await load();
};

// ---------------------------------------------------------------- Pass Bank
const fBank = {q: "", period: "", show: ""};
views.bank = async alive => {
  const view = $("view");
  let d = await api("/api/admin/bank"); if (!alive()) return;
  const msg = h("div", {class: "help", style: "min-height:1.4em;margin-bottom:12px"});
  const flash = (t, bad) => { msg.textContent = t; msg.style.color = bad ? "var(--over)" : "var(--green)"; setTimeout(() => { msg.textContent = ""; }, 4000); };
  const reload = async () => { d = await api("/api/admin/bank"); if (alive()) { drawSettings(); drawPeriods(); drawStudents(); } };
  const act = async (fn, ok) => { try { await fn(); if (ok) flash(ok); await reload(); } catch (e) { flash(errText(e), true); } };
  const save = (field, value) => act(() => api("/api/admin/settings", {method: "PUT", body: {[field]: String(value)}}), "Saved");

  // ---- settings
  const settingsBody = h("div", {class: "body"});
  function drawSettings() {
    const st = d.settings, on = st.bank_enabled === "on";
    const num = (label, field, min, max, hint) => h("label", {class: "field"}, h("span", null, label),
      h("input", {type: "number", min, max, value: st[field], style: "width:110px", onchange: e => save(field, e.target.value)}),
      hint ? h("div", {class: "help", style: "max-width:220px"}, hint) : null);
    settingsBody.replaceChildren(
      h("div", {class: "row", style: "margin-bottom:16px"},
        h("div", {class: "seg"}, [["off", "Off"], ["on", "On"]].map(([v, t]) => h("button", {type: "button", class: (on ? "on" : "off") === v ? "on" : "", onclick: () => save("bank_enabled", v)}, t))),
        h("div", {class: "help grow"}, on ? "Pass limits are being enforced for tap and scan." : "Pass limits are not being enforced for tap or scan.")),
      h("div", {class: "row", style: "align-items:flex-start"},
        num("Passes per student", "bank_size", 1, 99, "What every student gets when banks refill."),
        num("Grace (seconds)", "late_grace", 0, 600, "Seconds past the pass length that still count as on time."),
        num("Free late warnings", "late_warnings", 0, 10, "Late returns per refill period that only get a warning."),
        num("Passes taken per late return", "late_debit", 0, 10, "Taken for each late return after the warnings.")));
  }

  // The number of warnings is a setting, so the sentence follows it.
  const rulesText = () => {
    const n = +d.settings.late_warnings;
    const late = n === 0 ? "Late returns may have a penalty."
      : `The first ${n === 1 ? "late return" : `${n} late returns`} in a refill period will only show a warning on the kiosk. Subsequent late returns may have a penalty.`;
    return `Every trip costs 1 pass. ${late} Pass counts will never go below zero. A student who scans the kiosk with no passes or is currently marked "On hold" is told to see you. A teacher's "Mark returned" is never counted as late.`;
  };

  // ---- grading periods
  const periodsBody = h("div");
  const nameIn = h("input", {placeholder: "Name, e.g. Quarter 2", "aria-label": "Name"}), startIn = h("input", {type: "date", "aria-label": "Start"}), endIn = h("input", {type: "date", "aria-label": "End"});
  function drawPeriods() {
    periodsBody.replaceChildren(
      d.periods.length ? table([{label: "Name"}, {label: "Starts"}, {label: "Ends"}, {label: ""}, {label: ""}], d.periods.map(p => h("tr", null,
        h("td", {class: "name"}, p.name), h("td", {class: "mono"}, p.start), h("td", {class: "mono"}, p.end),
        h("td", null, p.status === "current" ? badge("Current", "ok") : p.status === "past" ? badge("Past", "") : badge("Upcoming", "warn")),
        h("td", {class: "num"}, btn("Remove", () => { if (confirm(`Remove ${p.name}?`)) act(() => api(`/api/admin/bank/periods/${p.id}`, {method: "DELETE"})); }, "sm danger")))))
        : h("div", {class: "empty"}, "No grading periods yet."),
      h("div", {class: "body"}, h("div", {class: "row"}, nameIn, startIn, h("span", {class: "help"}, "to"), endIn,
        btn("Add period", () => act(async () => { await api("/api/admin/bank/periods", {method: "POST", body: {name: nameIn.value, start: startIn.value, end: endIn.value}}); nameIn.value = startIn.value = endIn.value = ""; }, "Grading period added"), "primary"),
        h("div", {class: "grow"}),
        btn("Refill all banks now", () => { if (confirm(`Give every student ${d.settings.bank_size} passes and clear their late counts? Holds stay.`)) act(async () => { const r = await api("/api/admin/bank/refill", {method: "POST"}); flash(`Refilled ${r.students} students`); }); }, "danger"))));
  }

  // ---- students
  const listBody = h("div", {class: "scroll", style: "max-height:560px"}), histBox = h("div");
  const who = s => ({period: s.period, name: s.name});
  async function showHistory(s) {
    try {
      const r = await api("/api/admin/bank/ledger?" + qs(who(s)));
      const c = card(`History: ${s.name}`, btn("Close", () => histBox.replaceChildren(), "sm"));
      c.append(r.rows.length ? h("div", {class: "scroll", style: "max-height:300px"}, table([{label: "When"}, {label: "Change", num: true}, {label: "Left", num: true}, {label: "Why"}, {label: "Note"}],
        r.rows.map(e => h("tr", null, h("td", {class: "mono"}, dstr(e.at) + " " + tstr(e.at)), h("td", {class: "num", style: e.delta < 0 ? "color:var(--over)" : e.delta > 0 ? "color:var(--green)" : ""}, e.delta > 0 ? "+" + e.delta : e.delta),
          h("td", {class: "num"}, e.balance), h("td", null, e.reason), h("td", {class: "help"}, e.note))))) : empty("No history yet."));
      histBox.replaceChildren(c);
    } catch (e) { flash(errText(e), true); }
  }
  function drawStudents() {
    const q = fBank.q.toLowerCase();
    const rows = d.students.filter(s => (!fBank.period || s.period === fBank.period) && (!q || s.name.toLowerCase().includes(q) || s.id.includes(q))
      && (fBank.show === "" || (fBank.show === "low" && s.remaining <= 2 && s.remaining > 0) || (fBank.show === "none" && s.remaining === 0) || (fBank.show === "hold" && s.hold)));
    listBody.replaceChildren(rows.length ? table([{label: "Student"}, {label: "Period"}, showIds ? {label: "ID"} : null, {label: "Passes left", num: true}, {label: "Late returns", num: true}, {label: "Status"}, {label: ""}].filter(Boolean),
      rows.map(s => h("tr", null, h("td", {class: "name"}, s.name), h("td", null, "Period " + s.period), showIds ? h("td", {class: "mono"}, idText(s.id)) : null,
        h("td", {class: "num"}, badge(String(s.remaining), s.remaining === 0 ? "over" : s.remaining <= 2 ? "warn" : "ok")),
        h("td", {class: "num"}, s.lates || "0"),
        h("td", null, s.hold ? badge("On hold", "over", s.note || "") : badge("Active", ""), s.hold && s.note ? h("span", {class: "help", style: "margin-left:8px"}, s.note) : null),
        h("td", {class: "num", style: "white-space:nowrap"},
          btn("−1", () => act(() => api("/api/admin/bank/adjust", {method: "POST", body: {...who(s), delta: -1}})), "sm"), " ",
          btn("+1", () => act(() => api("/api/admin/bank/adjust", {method: "POST", body: {...who(s), delta: 1}})), "sm"), " ",
          btn("Set…", () => { const v = prompt(`Passes for ${s.name}`, String(s.remaining)); if (v === null) return; const n = parseInt(v, 10);
            if (isNaN(n) || n < 0 || n > 99) return flash("Enter a number from 0 to 99", true);
            act(() => api("/api/admin/bank/adjust", {method: "POST", body: {...who(s), delta: n - s.remaining, note: "Set by teacher"}})); }, "sm"), " ",
          s.hold ? btn("Resume", () => act(() => api("/api/admin/bank/hold", {method: "POST", body: {...who(s), hold: false}}), `${s.name} can take passes again`), "sm primary")
                 : btn("Hold", () => { const n = prompt(`Put ${s.name}'s pass privilege on hold? Optional note (only you see it):`, ""); if (n === null) return;
                     act(() => api("/api/admin/bank/hold", {method: "POST", body: {...who(s), hold: true, note: n}}), `${s.name} is on hold`); }, "sm danger"), " ",
          btn("History", () => showHistory(s), "sm"))))) : empty("No students match."));
  }
  const search = h("input", {type: "search", placeholder: "Search name or ID", "aria-label": "Search", oninput: e => { fBank.q = e.target.value; drawStudents(); }});
  const psel = h("select", {"aria-label": "Period", onchange: e => { fBank.period = e.target.value; drawStudents(); }}, h("option", {value: ""}, "All periods"),
    Object.keys(d.students.reduce((o, s) => (o[s.period] = 1, o), {})).sort((a, b) => a - b).map(p => h("option", {value: p, selected: fBank.period === p}, "Period " + p)));
  const ssel = h("select", {"aria-label": "Show", onchange: e => { fBank.show = e.target.value; drawStudents(); }},
    [["", "Everyone"], ["low", "Low (1 or 2 left)"], ["none", "None left"], ["hold", "On hold"]].map(([v, t]) => h("option", {value: v, selected: fBank.show === v}, t)));
  const exp = btn("Export CSV", async () => { try { await download("/api/admin/bank.csv", "pass-bank.csv"); } catch (e) { flash(errText(e), true); } });
  const studentsCard = card("Students", search, psel, ssel, exp);
  studentsCard.append(listBody);
  const settingsCard = card(["Rules", ...info("Rules", rulesText)]); settingsCard.append(settingsBody);
  const periodsCard = card(["Grading periods", ...info("Grading periods", "Grading Periods are synonymous with pass refill periods. Following the grading period structure is a solid procedural choice. With no grading periods, pass refills will need to be completed manually. If you decide to have a set number of passes per year, define that number under RULES in PASS BANK.")]); periodsCard.append(periodsBody);
  view.append(pageHead("Pass Bank", "How many passes each student has, who has a restroom hold, and the penalty for late returns."), msg, settingsCard, periodsCard, histBox, studentsCard);
  current.onIds = drawStudents;
  drawSettings(); drawPeriods(); drawStudents();
};

// --------------------------------------------------------------------- Data
const fData = {preset: "30", start: "", end: "", period: ""};
views.data = async alive => {
  const view = $("view");
  const tiles = h("div", {class: "tiles"}), note = h("div"), charts = h("div", {class: "charts"}), studentsCard = card("Per student");
  const studentsBody = h("div");
  let d = null, sort = {key: "trips", dir: -1}, sq = "";
  const limit = () => ((latest && latest.duration) || 420);

  function chartCard(title, legend, makeChart, makeTable) {
    const body = h("div", {class: "body"}), c = h("div", {class: "card"});
    let asTable = false;
    const toggle = btn("Table", () => { asTable = !asTable; toggle.textContent = asTable ? "Chart" : "Table"; draw(); }, "sm");
    c.append(h("header", null, h("div", {class: "label"}, title), toggle), body);
    function draw() {
      if (asTable) { body.replaceChildren(h("div", {class: "scroll", style: "max-height:300px"}, makeTable())); return; }
      const wrap = h("div", {class: "chart"});
      setKids(body, legend ? legendEl(legend) : null, wrap);
      wrap.append(makeChart(Math.max(320, wrap.clientWidth || body.clientWidth || 560)));
    }
    current.redraws.push(() => { if (!asTable && c.isConnected) draw(); });
    c._draw = draw;
    return c;
  }
  const legendEl = items => h("div", {class: "legend"}, items.map(i => h("span", null, h("i", {style: `background:${i.color}`}), i.name)));
  const STACK = [{name: "Trips", color: CH.blue}, {name: "Over time", color: CH.over}];
  const stackLegend = [{name: "Within limit", color: CH.blue}, {name: "Over time", color: CH.over}];

  function render() {
    const o = d.overall;
    const mk = (label, v, s, cls) => { const t = stat(label); t.set(v, s, cls); return t.el; };
    tiles.replaceChildren(
      mk("Trips", String(o.trips), `${plural(o.unique_students, "student")} went`),
      mk("Average trip", mmss(o.avg_seconds), `median ${mmss(o.median_seconds)}`),
      mk("Longest trip", mmss(o.longest_seconds)),
      mk("Over time", String(o.over), o.trips ? `${o.over_pct}% of trips` : "", o.over ? "red" : ""),
      mk("Total time out", hm(o.total_seconds)),
      mk("Not queued", String(o.unqueued), "pass taken without queuing"));
    const notes = [];
    if (o.incomplete) notes.push(`${plural(o.incomplete, "trip")} with no return logged ${o.incomplete === 1 ? "is" : "are"} left out of these numbers.`);
    if (o.manual_returns) notes.push(`${plural(o.manual_returns, "trip")} ${o.manual_returns === 1 ? "was" : "were"} marked returned by an admin, so the time may be off.`);
    note.replaceChildren(...notes.map(n => h("div", {class: "warnbox", style: "margin:0 0 16px"}, n)));

    charts.replaceChildren();
    if (!o.trips && !d.students.length) { charts.append(empty("No data in this range yet.")); studentsCard.hidden = true; return; }
    studentsCard.hidden = false;
    const daily = d.daily;
    charts.append(
      chartCard("Trips per day", stackLegend,
        w => columnChart({width: w, series: STACK.map((s, i) => ({...s, name: stackLegend[i].name})), aria: "Trips per day",
          data: daily.map(x => ({label: shortDate(x.date), title: longDate(x.date), values: [x.trips - x.over, x.over]}))}),
        () => table([{label: "Date"}, {label: "Trips", num: true}, {label: "Over time", num: true}], daily.map(x => h("tr", null, h("td", null, longDate(x.date)), h("td", {class: "num"}, x.trips), h("td", {class: "num"}, x.over))))),
      chartCard("Average trip length", null,
        w => lineChart({width: w, name: "Average", aria: "Average trip length per day", yFmt: v => (Math.round(v * 10) / 10) + "m",
          ref: {value: limit() / 60, label: `${limit() / 60} min limit`},
          data: daily.map(x => ({label: shortDate(x.date), title: longDate(x.date), y: x.avg_seconds / 60}))}),
        () => table([{label: "Date"}, {label: "Average", num: true}], daily.map(x => h("tr", null, h("td", null, longDate(x.date)), h("td", {class: "num"}, mmss(x.avg_seconds)))))),
      (() => {
        const act = d.hourly.filter(x => x.trips), lo = Math.min(7, ...act.map(x => x.hour)), hi = Math.max(15, ...act.map(x => x.hour));
        const hrs = d.hourly.filter(x => x.hour >= lo && x.hour <= hi), lab = x => ((x.hour + 11) % 12 + 1) + (x.hour < 12 ? "a" : "p");
        return chartCard("Trips by time of day", stackLegend,
          w => columnChart({width: w, series: STACK.map((s, i) => ({...s, name: stackLegend[i].name})), aria: "Trips by hour",
            data: hrs.map(x => ({label: lab(x), title: `${lab(x)} hour`, values: [x.trips - x.over, x.over]}))}),
          () => table([{label: "Hour"}, {label: "Trips", num: true}, {label: "Over time", num: true}], hrs.map(x => h("tr", null, h("td", null, lab(x)), h("td", {class: "num"}, x.trips), h("td", {class: "num"}, x.over)))));
      })(),
      chartCard("Trips by period", null,
        w => hbarChart({width: w, aria: "Trips by period", data: d.by_period.map(p => ({label: "Period " + p.period, value: p.trips,
          tip: [{label: "Trips", value: String(p.trips)}, {label: "Students", value: String(p.students)}, {label: "Average", value: mmss(p.avg_seconds)}, {label: "Over time", value: String(p.over)}]}))}),
        () => table([{label: "Period"}, {label: "Trips", num: true}, {label: "Students", num: true}, {label: "Average", num: true}, {label: "Over time", num: true}],
          d.by_period.map(p => h("tr", null, h("td", null, "Period " + p.period), h("td", {class: "num"}, p.trips), h("td", {class: "num"}, p.students), h("td", {class: "num"}, mmss(p.avg_seconds)), h("td", {class: "num"}, p.over))))));
    charts.querySelectorAll(".card").forEach(c => c._draw());
    drawStudents();
  }

  function drawStudents() {
    const max = Math.max(1, ...d.students.map(s => s.trips));
    const val = {name: s => s.name.toLowerCase(), period: s => (isNaN(s.period) ? 1e6 : +s.period), trips: s => s.trips, total_seconds: s => s.total_seconds,
      avg_seconds: s => s.avg_seconds, longest_seconds: s => s.longest_seconds, over: s => s.over, over_seconds: s => s.over_seconds, last_out: s => s.last_out || 0}[sort.key];
    const list = d.students.filter(s => !sq || s.name.toLowerCase().includes(sq) || (s.id || "").includes(sq))
      .sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : a.name.localeCompare(b.name)) * sort.dir);
    const cols = [{label: "Student", key: "name", sort: true}, {label: "Period", key: "period", sort: true}, showIds ? {label: "ID"} : null,
      {label: "Trips", key: "trips", sort: true, num: true}, {label: "Total", key: "total_seconds", sort: true, num: true}, {label: "Average", key: "avg_seconds", sort: true, num: true},
      {label: "Longest", key: "longest_seconds", sort: true, num: true}, {label: "Over time", key: "over", sort: true, num: true}, {label: "Time over", key: "over_seconds", sort: true, num: true},
      {label: "Last trip", key: "last_out", sort: true}, {label: "12-week trend"}].filter(Boolean);
    const tr = s => h("tr", null, h("td", {class: "name"}, s.name), h("td", null, "Period " + s.period), showIds ? h("td", {class: "mono"}, idText(s.id)) : null,
      h("td", {class: "num"}, s.trips, h("span", {class: "bar-in", style: `width:${Math.round(48 * s.trips / max)}px`})),
      h("td", {class: "num"}, s.trips ? hm(s.total_seconds) : "—"), h("td", {class: "num"}, s.trips ? mmss(s.avg_seconds) : "—"), h("td", {class: "num"}, s.trips ? mmss(s.longest_seconds) : "—"),
      h("td", {class: "num", style: s.over ? "color:var(--over)" : ""}, s.over ? "▲ " + s.over : "0"), h("td", {class: "num"}, s.over_seconds ? mmss(s.over_seconds) : "—"),
      h("td", {class: "mono"}, s.last_out ? dstr(s.last_out) : "—"),
      h("td", null, sparkline(s.weekly, `Trips per week, last 12 weeks (week of ${shortDate(d.week_starts[0])} to ${shortDate(d.week_starts[11])}): ${s.weekly.join(", ")}`)));
    studentsBody.replaceChildren(list.length ? h("div", {class: "scroll", style: "max-height:640px"}, table(cols, list.map(tr), {sortKey: sort.key, sortDir: sort.dir,
      onSort: k => { sort = {key: k, dir: sort.key === k ? -sort.dir : (k === "name" || k === "period" ? 1 : -1)}; drawStudents(); }})) : empty("No students match."));
  }

  let busy = 0;
  async function load() {
    const my = ++busy;
    [tiles, charts, studentsCard].forEach(x => x.classList.add("loading"));
    try {
      const r = await api("/api/admin/stats?" + qs({...rangeOf(fData), period: fData.period}));
      if (!alive() || my !== busy) return;
      d = r; render();
    } catch (e) { tiles.replaceChildren(h("div", {class: "errbox"}, errText(e))); }
    [tiles, charts, studentsCard].forEach(x => x.classList.remove("loading"));
  }
  const exp = btn("Export CSV", async () => { try { await download("/api/admin/stats.csv?" + qs({...rangeOf(fData), period: fData.period}), "pass-student-data.csv"); } catch (e) { alert(errText(e)); } });
  const sIn = h("input", {type: "search", placeholder: "Search student", "aria-label": "Search student", oninput: e => { sq = e.target.value.toLowerCase(); if (d) drawStudents(); }});
  studentsCard.querySelector("header").append(sIn, exp);
  studentsCard.append(studentsBody);
  view.append(pageHead("Pass Data", "This view shows counts, duration, and trends for the selected dates and class periods."),
    await filterBar(fData, load), tiles, note, charts, h("div", {style: "height:22px"}), studentsCard);
  current.onIds = () => { if (d) drawStudents(); };
  await load();
};

// ----------------------------------------------------------------- Settings
// A titled block inside an open section.
const subBlock = (title, ...right) => h("div", {class: "sub"}, h("div", {class: "row subhead"}, h("div", {class: "label grow"}, title), ...right));

// Shut down or restart the computer this server runs on. Needs the one-time sudo rule.
function computerCard(alive) {
  const c = h("div"), msg = h("div", {class: "help", style: "margin-top:12px"});
  const down = btn("Shut down", () => go("shutdown"), "danger"), again = btn("Restart", () => go("restart"));
  down.disabled = again.disabled = true;
  async function go(action) {
    const out = latest && latest.out;
    const q = (action === "shutdown" ? "Shut down this computer? The kiosk and hallway display will go blank." : "Restart this computer? The kiosk and display will be back in about a minute.")
      + (out ? `\n\n${out.student} is out right now. That trip will be logged as "No return logged".` : "");
    if (!confirm(q)) return;
    try {
      await api(`/api/admin/system/${action}`, {method: "POST", body: {confirm: true}});
      msg.textContent = action === "shutdown" ? "Shutting down. Wait until the green light on the Pi stops flashing, then unplug it." : "Restarting. This page reconnects in about a minute.";
      down.disabled = again.disabled = true;
    } catch (e) { msg.textContent = errText(e); }
  }
  c.append(h("div", {class: "row"}, down, again),
    h("div", {class: "help", style: "margin-top:12px"}, "Use Shut down before unplugging the Pi, so the roster and trip log are saved safely."), msg);
  api("/api/admin/system").then(r => {
    if (!alive()) return;
    down.disabled = again.disabled = !r.can_power;
    if (!r.can_power) msg.textContent = r.why;
  }).catch(() => { msg.textContent = "Could not check this computer."; });
  return c;
}

function passwordCard() {
  const current = passwordField("Current password", "current-password"), next = passwordField("New password", "new-password"), again = passwordField("New password again", "new-password");
  const all = [current.input, next.input, again.input], msg = h("div", {role: "status", hidden: true}), save = h("button", {class: "btn", type: "submit"}, "Change password");
  const say = (text, cls) => { msg.textContent = text; msg.className = cls; msg.hidden = false; };
  return h("form", {class: "pwform", onsubmit: async e => {
    e.preventDefault();
    if (next.input.value !== again.input.value) return say("The two new passwords don't match.", "errbox");
    save.disabled = true;
    try {
      await api("/api/admin/password", {method: "POST", body: {current: current.input.value, password: next.input.value}});
      all.forEach(i => { i.value = ""; });
      say("Password changed. Every other device has been signed out.", "okbox");
    } catch (err) { say(errText(err), "errbox"); }
    save.disabled = false;
  }}, h("input", {type: "text", autocomplete: "username", value: "admin", hidden: true, "aria-hidden": "true"}),
    current.el, next.el, h("div", {class: "help"}, PASSWORD_HINT), again.el, showPasswords(...all), h("div", null, save), msg);
}

// The kiosks allowed to show names. sync() runs with every state update; the list is only fetched while it is on show.
function kiosksCard(alive) {
  const codeBox = h("div"), list = h("div"), problem = h("div", {class: "errbox", hidden: true, role: "alert"});
  let data = null, fetched = 0, offset = 0;
  const pairBtn = btn("Pair a kiosk", () => newCode(), "sm primary");
  const c = subBlock(["Paired kiosks", ...info("paired kiosks", "Student names are sent only to paired kiosks. Select PAIR A KIOSK, then enter the code on the kiosk. Each code pairs one kiosk and expires after five minutes. "
    + "A kiosk remains paired until it is unpaired here or its browser data is cleared. A kiosk opened as localhost on the computer that runs the server does not require pairing.")], pairBtn);
  c.append(problem, codeBox, list);
  const attempt = async fn => { try { await fn(); problem.hidden = true; } catch (e) { problem.textContent = errText(e); problem.hidden = false; } };
  const newCode = () => attempt(async () => { await api("/api/admin/kiosks/code", {method: "POST"}); await load(); });
  async function load() {
    fetched = Date.now();
    const had = data && data.code, before = data ? data.kiosks.length : 0;
    const d = await api("/api/admin/kiosks");
    if (!alive()) return;
    data = d; offset = d.now - Date.now() / 1000;
    if (had && !d.code && d.kiosks.length > before) codeBox.replaceChildren(h("div", {class: "okbox", style: "margin-bottom:14px"}, "Kiosk paired."));
    else drawCode();
    list.replaceChildren(d.kiosks.length ? h("div", {class: "scroll"}, table([{label: "Kiosk"}, {label: "Paired"}, {label: "Address"}, {label: ""}, {label: ""}],
      d.kiosks.map(k => h("tr", null, h("td", {class: "name"}, `Kiosk ${k.id}`), h("td", {class: "mono"}, dstr(k.paired_at)), h("td", {class: "mono"}, k.address),
        h("td", null, k.connected ? badge("Connected", "ok") : badge("Not connected", "")),
        h("td", {class: "num"}, btn("Unpair", () => {
          if (confirm(`Unpair Kiosk ${k.id}? It will stop showing student names.`)) attempt(async () => { await api(`/api/admin/kiosks/${k.id}`, {method: "DELETE"}); await load(); });
        }, "sm danger")))))) : empty("No kiosks are paired."));
  }
  function drawCode() {
    const left = data && data.code ? data.code.expires_at - (Date.now() / 1000 + offset) : 0;
    if (left > 0) codeBox.replaceChildren(h("div", {class: "paircode"}, h("b", null, data.code.code.slice(0, 3) + " " + data.code.code.slice(3)),
      h("div", {class: "help"}, `Enter this code on the kiosk. It expires in ${mmss(left)}.`)));
    else if (codeBox.querySelector(".paircode")) codeBox.replaceChildren(h("div", {class: "help"}, "The code is no longer valid. Select PAIR A KIOSK for a new one."));
  }
  return {el: c, newCode, sync() {
    if (c.hidden || !(c.closest("details") || {}).open) return;
    if (data && data.code) drawCode();
    if (Date.now() - fetched > 2000) attempt(load);
  }};
}

// Live readings from the real sensor, for tuning the pass and holder. Polls while the page is open.
function sensorCard(alive) {
  const status = h("div", {class: "sensor-status none"}, "Waiting…"), note = h("div", {class: "help", style: "margin:-6px 0 14px"});
  const tChanges = stat("Changes"), tGap = stat("Shortest gap"), tLast = stat("Last change");
  const tiles = h("div", {class: "tiles", style: "margin-bottom:16px"}, tChanges.el, tGap.el, tLast.el), list = h("div");
  const c = subBlock("Sensor test", btn("Reset", async () => { try { await api("/api/admin/sensor/reset", {method: "POST"}); poll(); } catch (e) { /* next poll shows it */ } }, "sm"));
  c.append(
    h("div", {class: "help", style: "margin-bottom:14px"}, "Lift the pass out of the holder and put it back a few times. Each lift and each return should add exactly one row below. Extra rows, or gaps well under a second, mean the sensor is flickering: change the magnet gap or how firmly the pass seats."),
    status, note, tiles, list);
  const gapText = g => g == null ? "—" : g < 10 ? `${Math.round(g * 1000)} ms` : `${g.toFixed(1)} s`;
  async function poll() {
    if (!(c.closest("details") || {}).open) return;      // only while its section is open
    let d;
    try { d = await api("/api/admin/sensor"); } catch (e) { return; }
    if (!alive()) return;
    tiles.hidden = list.hidden = !d.configured; note.hidden = !d.configured;
    if (!d.configured) {
      status.className = "sensor-status none";
      status.textContent = "No sensor is set up on this computer. Open this page on the Pi that has the sensor (it runs with CLASSROOM_GPIO_PIN set).";
      status.style.fontSize = "1rem"; status.style.letterSpacing = "0"; return;
    }
    status.style.fontSize = status.style.letterSpacing = "";
    status.className = "sensor-status " + (d.docked === null ? "none" : d.docked ? "docked" : "undocked");
    status.textContent = d.docked === null ? "Waiting for a reading…" : d.docked ? "Docked: pass is in the holder" : "Out: pass is lifted";
    note.textContent = d.simulator ? "The simulator is on, so the kiosk ignores the sensor. These readings are still live." : "";
    tChanges.set(String(d.changes));
    tGap.set(gapText(d.min_gap), d.min_gap != null && d.min_gap < 0.5 ? "very quick: likely flicker" : "", d.min_gap != null && d.min_gap < 0.5 ? "amber" : "");
    tLast.set(d.events.length ? tstr(d.events[0].at) : "—");
    list.replaceChildren(d.events.length ? h("div", {class: "scroll", style: "max-height:320px"}, table([{label: "Time"}, {label: "Reading"}, {label: "Since previous", num: true}, {label: ""}],
      d.events.map((e, i) => h("tr", null, h("td", {class: "mono"}, tstr(e.at)),
        h("td", {class: "name"}, e.docked ? "Docked" : "Out of holder"), h("td", {class: "num"}, e.gap == null ? "—" : gapText(e.gap)),
        h("td", null, e.gap == null ? badge("Start", "") : e.gap < 0.5 ? badge("Quick", "warn", "Under half a second since the last change") : null))))) : empty("No readings yet."));
  }
  current.timer = setInterval(poll, 500);
  poll();
  return c;
}

views.settings = async alive => {
  const view = $("view"), msg = h("div", {hidden: true, role: "status"});
  let msgTimer = null;
  const note = (text, cls) => {        // floats over the page, so it shows wherever the open section is
    msg.hidden = false; msg.className = "toast " + cls; msg.textContent = text;
    clearTimeout(msgTimer); msgTimer = setTimeout(() => { msg.hidden = true; }, cls === "okbox" ? 2500 : 7000);
  };
  const groups = [], sections = [];
  // One line that expands. Closed, it shows the current choice (summary); opening one closes the others.
  function section(title, summary, ...body) {
    const now = h("span", {class: "now"});
    const el = h("details", {class: "card section", open: store.get("settings-open") === title}, h("summary", null, h("span", {class: "label"}, title), now), h("div", {class: "body"}, ...body));
    el.addEventListener("toggle", () => {
      if (el.open) { sections.forEach(x => { if (x !== el) x.open = false; }); store.set("settings-open", title); }
      else if (store.get("settings-open") === title) store.set("settings-open", "");
    });
    sections.push(el);
    groups.push(s => { now.textContent = summary(s.settings, s); });
    return el;
  }
  // A choice between options. options: [key, title, subtitle, preview?]
  function group(title, field, options, extra, saved) {
    const opts = h("div", {class: "opts", role: "radiogroup", "aria-label": title}), c = title ? subBlock(title) : h("div");
    options.forEach(([v, t, sub, prev]) => {
      const choose = async () => {
        if (el.classList.contains("disabled")) return;
        try { await api("/api/admin/settings", {method: "PUT", body: {[field]: v}}); note("Saved", "okbox"); if (saved) saved(v); }
        catch (e) { note(errText(e), "errbox"); }
      };
      // A div (not a button): buttons don't lay out their contents reliably in every browser.
      const el = h("div", {class: "opt", role: "radio", tabindex: "0", "data-v": v, onclick: choose,
        onkeydown: e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(); } }},
        prev, h("div", null, h("b", null, t), h("small", null, sub)));
      opts.append(el);
    });
    c.append(opts); if (extra) c.append(extra);
    groups.push(s => opts.querySelectorAll(".opt").forEach(o => {
      const on = o.dataset.v === s.settings[field];
      o.classList.toggle("on", on); o.setAttribute("aria-checked", on);
      if (field === "simulator" && o.dataset.v === "off") { o.classList.toggle("disabled", !s.sensor); o.setAttribute("aria-disabled", !s.sensor); }
    }));
    return c;
  }
  const simNote = h("div", {class: "help", style: "margin-top:10px"});
  // A labelled drop-down that saves on change.
  function selectRow(label, field, options, hint) {
    const sel = h("select", {"aria-label": label, onchange: async e => {
      try { await api("/api/admin/settings", {method: "PUT", body: {[field]: e.target.value}}); note("Saved", "okbox"); }
      catch (err) { note(errText(err), "errbox"); }
    }}, options.map(([v, t]) => h("option", {value: v}, t)));
    groups.push(st => { sel.value = st.settings[field]; });
    return h("div", {class: "field", style: "margin-bottom:16px"}, h("span", null, label), sel, hint ? h("div", {class: "help"}, hint) : null);
  }
  // Pass length: applies from the next trip, so a student who is already out keeps the length they started with.
  const lenSteps = [60, 120, 180, 240, 300, 360, 420, 480, 540, 600, 720, 900, 1200, 1800, 2700, 3600];
  const lenText = sec => sec % 60 === 0 ? `${sec / 60} minute${sec === 60 ? "" : "s"}` : `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")} minutes`;
  const lenSel = h("select", {"aria-label": "Pass length", onchange: async e => {
    try { await api("/api/admin/settings", {method: "PUT", body: {pass_seconds: e.target.value}}); note("Saved. It applies from the next trip.", "okbox"); }
    catch (err) { note(errText(err), "errbox"); }
  }});
  function syncLength(st) {
    const cur = Number(st.settings.pass_seconds), steps = lenSteps.includes(cur) ? lenSteps : [...lenSteps, cur].sort((a, b) => a - b);
    if (lenSel.dataset.have !== steps.join()) { lenSel.dataset.have = steps.join(); lenSel.replaceChildren(...steps.map(v => h("option", {value: String(v)}, lenText(v)))); }
    if (document.activeElement !== lenSel) lenSel.value = String(cur);
  }
  // A labelled whole number that saves on change.
  function numberRow(label, field, min, max, hint) {
    const box = h("input", {type: "number", min, max, style: "width:110px", "aria-label": label, onchange: async e => {
      try { await api("/api/admin/settings", {method: "PUT", body: {[field]: e.target.value}}); note("Saved", "okbox"); }
      catch (err) { note(`${label}: enter a whole number from ${min} to ${max}`, "errbox"); box.value = latest.settings[field]; }
    }});
    groups.push(st => { if (document.activeElement !== box) box.value = st.settings[field]; });
    return h("div", {class: "field", style: "margin-bottom:16px"}, h("span", null, label), box, hint ? h("div", {class: "help"}, hint) : null);
  }
  const onOff = v => v === "on" ? "on" : "off";
  const swatch = (...colors) => h("div", {class: "prev"}, colors.map(c => h("i", {class: "sw", style: `background:${c}`})));

  const procedures = section("Procedures", c => `Attendance ${onOff(c.attendance)} · Hall pass ${onOff(c.hall_pass)} · Resource checkout ${onOff(c.checkout)}`,
    selectRow("Attendance", "attendance", [["on", "On"], ["off", "Off"]], "Students scan their ID at the door. The first scan in a class checks them in."),
    selectRow("Hall pass", "hall_pass", [["on", "On"], ["off", "Off"]], "The pass, its line, the pass bank and the pass log. Turning a procedure off hides it but keeps its records."),
    selectRow("Resource checkout", "checkout", [["on", "On"], ["off", "Off"]], "Students borrow and return classroom resources at the kiosk. Add the resources on the Resources page."));
  const rules = section("Attendance Rules", c => `On time within ${c.on_time_minutes} min · Tardy-absent after ${c.tardy_absent_percent}% · Detention ${onOff(c.detention)}`,
    numberRow("Minutes after the bell that count as on time", "on_time_minutes", 0, 30),
    numberRow("Tardy becomes tardy-absent after this % of class", "tardy_absent_percent", 1, 100, "50 means halfway through the class."),
    selectRow("Detention list", "detention", [["off", "Off"], ["on", "On"]], "Adds a page where you keep track of detentions owed and served."),
    h("div", {class: "help"}, "New rules apply to scans from now on. Check-ins already recorded keep their status."));
  const scanRows = subBlock("When students scan");
  scanRows.append(
    selectRow("Time to scan when called", "call_timeout", [["30", "30 seconds"], ["60", "1 minute"], ["120", "2 minutes"], ["300", "5 minutes"], ["0", "Never skip"]],
      "When the pass is free, the next student has this long to scan their ID. After that they are skipped and can scan again to rejoin at the back."),
    selectRow("Close a trip with no return scan after", "max_trip_minutes", [["10", "10 minutes"], ["15", "15 minutes"], ["30", "30 minutes"], ["60", "1 hour"]],
      "Keeps the pass from being stuck out if a student forgets to scan back. The trip is kept in the log as \"No return logged\"."));
  const askFor = group("How students ask for the pass", "identify", [
    ["scan", "Scan ID card (recommended)", "Scan to join the line, start the trip and end it. No sensor or physical pass is needed"],
    ["tap", "Tap names", "Tap a class period, then a name. The physical pass (or simulator) starts the timer. Anyone at the kiosk can see the names of classmates and select a name that is not their own"]],
    null, async v => { if (v === "tap" && !(await api("/api/admin/kiosks")).kiosks.length) kiosks.newCode(); });
  const kiosks = kiosksCard(alive);
  const interaction = section("Student Interaction", (c, s) => (passOn(s) ? (c.identify === "scan" ? "Scan ID card for the pass" : "Tap names for the pass") + " · " : "") + `Typed IDs ${c.scan_strict === "on" ? "ignored" : "accepted"}`,
    askFor, kiosks.el, scanRows,
    selectRow("Typed IDs", "scan_strict", [["on", "Ignore IDs typed by hand (recommended)"], ["off", "Accept typed IDs"]],
      "A scanner types a whole ID in a fraction of a second. With this on, the kiosk refuses anything typed at human speed."));
  const touchNote = h("div", {class: "warnbox", hidden: true, style: "margin:0 0 16px"});
  const checkouts = section("Resource Checkout", c => `${c.checkout_tap === "on" ? "Scan or tap" : "Scan the item"} · Up to ${plural(+c.checkout_limit, "item")} per student`,
    group("How students check out", "checkout_tap", [
      ["off", "Scan the item (recommended)", "Students scan the item, then their ID. An item with its own number is returned by scanning it again. Works on every kiosk"],
      ["on", "Scan or tap", "Adds a choice on the screen after an ID scan: hall pass or borrow something. The kiosk needs a touch screen. Scanning the item still works"]], touchNote),
    numberRow("Items one student may have out", "checkout_limit", 1, 20),
    numberRow("Seconds to scan an ID after the item", "checkout_seconds", 5, 60, "After this the kiosk forgets the item, and nothing is checked out."),
    h("div", {class: "help"}, "Resources can be borrowed while passes are closed or suspended. Add resources and print their labels on the ", h("a", {href: "#resources", style: "color:var(--blue)"}, "Resources page"), "."));
  let kioskScreens = null, askedKiosks = 0;
  async function syncTouch(s) {       // is there a touch screen to tap on?
    const tapping = s.settings.checkout === "on" && s.settings.checkout_tap === "on";
    touchNote.hidden = !tapping || !kioskScreens || (kioskScreens.open > 0 && kioskScreens.touch === kioskScreens.open);
    if (kioskScreens) touchNote.textContent = !kioskScreens.open ? "No kiosk is open right now, so it is not known whether it has a touch screen."
      : kioskScreens.touch ? "One of the open kiosks did not report a touch screen. Students there can scan items but cannot tap." : "The open kiosk did not report a touch screen. Students cannot use the choices without one.";
    if (!tapping || Date.now() - askedKiosks < 5000) return;
    askedKiosks = Date.now();
    try { kioskScreens = await api("/api/admin/checkout/kiosks"); } catch (e) { kioskScreens = null; }
  }
  const praise = section("Streaks and Badges", c => c.acknowledge === "on" ? "On" + (+c.class_goal && c.attendance === "on" ? ` · Class goal ${c.class_goal}% on time` : "") : "Off",
    selectRow("Streaks and badges", "acknowledge", [["on", "On"], ["off", "Off"]], "Students who are on time, or bring the pass back on time, see their streak and any new badge at the kiosk. Turning this off hides them and keeps the records they are worked out from."),
    numberRow("Class goal: % on time this week", "class_goal", 0, 100, "Shown on the hallway display with how the class is doing. No names, and absences are not counted. 0 hides it."));
  const buffer = section("Pass Buffer", c => +c.pass_block_first || +c.pass_block_last ? `Closed first ${c.pass_block_first} and last ${c.pass_block_last} min of class` : "No buffer",
    numberRow("Closed for the first minutes of class", "pass_block_first", 0, 60, "Keeps students in the room while class gets started. 0 turns this off."),
    numberRow("Closed for the last minutes of class", "pass_block_last", 0, 60, "The line is cleared when passes close. 0 turns this off."),
    h("div", {class: "help"}, "Uses your ", h("a", {href: "#schedules", style: "color:var(--blue)"}, "bell schedules"), ". You can always start a trip yourself from the Live page."));
  const passLength = section("Pass Length", c => lenText(+c.pass_seconds),
    h("div", {class: "field"}, h("span", null, "How long a student may be out"), lenSel,
      h("div", {class: "help"}, "Applies from the next trip. A student who is already out keeps the length they started with. This overrides CLASSROOM_SECONDS.")));
  const theme = section("Theme", c => c.theme === "memphis" ? "Memphis" : "Standard",
    group("", "theme", [
      ["standard", "Standard", "Calm, dark and high contrast", swatch("#1a1a1a", "#22b05a", "#d4860f", "#c0392b")],
      ["memphis", "Memphis", "Cream, black and bold primaries, from the CATSv3 dashboard", swatch("#f5f0e8", "#e8372a", "#ffd23f", "#2b4eff")]]));
  // Tick boxes for the views of the bar along the bottom of these pages (see BAR_VIEWS in live.js).
  const barBoxes = h("div", {class: "checks", role: "group", "aria-label": "What the bar shows"}, Object.entries(BAR_VIEWS).map(([k, v]) => {
    const box = h("input", {type: "checkbox", onchange: async () => {
      try { await api("/api/admin/settings", {method: "PUT", body: {["footer_" + k]: box.checked ? "on" : "off"}}); note("Saved", "okbox"); }
      catch (e) { note(errText(e), "errbox"); box.checked = latest.settings["footer_" + k] === "on"; }
    }});
    groups.push(st => { box.checked = st.settings["footer_" + k] === "on"; });
    return h("label", null, box, h("span", null, v.label, h("small", null, v.hint)));
  }));
  const bottomBar = section("Bottom Bar", c => {
    const on = Object.keys(BAR_VIEWS).filter(k => c["footer_" + k] === "on").map(k => BAR_VIEWS[k].label);
    return on.length ? on.join(", ") + (on.length > 1 && +c.footer_seconds ? ` · every ${c.footer_seconds} seconds` : "") : "Nothing chosen";
  }, barBoxes,
    selectRow("Change view", "footer_seconds", [["5", "Every 5 seconds"], ["10", "Every 10 seconds"], ["20", "Every 20 seconds"], ["60", "Every minute"], ["0", "Only when I click"]],
      "The bar along the bottom of these pages. It waits while the mouse is over it, and has its own Pause button."));
  const countdown = section("Countdown Style", c => c.bar_style === "pill" ? "Pill" : "Thick bar",
    group("", "bar_style", [
      ["thick", "Thick bar", "Large digits with a thick progress bar beneath", h("div", {class: "prev col"}, h("div", {class: "d"}, "4:32"), h("div", {class: "b"}, h("i")))],
      ["pill", "Pill", "One large pill with the time inside the bar", h("div", {class: "prev"}, h("div", {class: "p"}, h("i"), h("span", null, "4:32")))]]));
  const passInput = group("Pass input", "simulator", [
    ["off", "Sensor", "The physical pass and hall sensor control the pass"],
    ["on", "Simulator", "For testing: the sensor is ignored and test buttons on the kiosk take and return the pass"]], simNote);
  const sensor = sensorCard(alive);
  const testing = section("Sensor and Testing", (c, s) => (passOn(s) && c.identify === "tap" ? (c.simulator === "on" ? "Simulator" : "Sensor") + " · " : "") + `Test controls ${c.test_controls === "show" ? "shown" : "hidden"}`,
    passInput,
    group("Test controls on the kiosk", "test_controls", [
      ["hide", "Hide", "For the real classroom. The server also refuses simulator requests"],
      ["show", "Show", "For testing. Adds Take pass and Return pass buttons, and a box to type an ID"]]),
    sensor);
  view.append(pageHead("Settings", "Click a section to open it. Changes save immediately and propagate to the kiosk and hallway display."),
    procedures, rules, praise, checkouts, interaction, buffer, passLength, bottomBar, theme, countdown, testing,
    section("Admin Password", () => "Change the password", passwordCard()),
    section("This Computer", () => "Shut down or restart", computerCard(alive)), msg);
  current.onState = s => {
    syncLength(s);
    groups.forEach(g => g(s));
    const scanning = s.settings.identify === "scan";
    rules.hidden = !attendanceOn(s); checkouts.hidden = s.settings.checkout !== "on"; syncTouch(s);
    [buffer, passLength, countdown, askFor, passInput, sensor].forEach(c => { c.hidden = !passOn(s); });
    scanRows.hidden = !scanning || !passOn(s); kiosks.el.hidden = scanning || !passOn(s); kiosks.sync(); passInput.classList.toggle("dim", scanning);
    simNote.textContent = scanning ? "Not used while students scan ID cards: the scans replace the pass." : s.settings.simulator === "on" && s.settings.test_controls === "hide" ? "The simulator is on, but its buttons are hidden, so nothing can take the pass until you show the test controls." : s.sensor ? "While the simulator is on, the real sensor is ignored. Switching back to Sensor takes over from wherever the pass is."
      : "No sensor is set up on this computer (start with CLASSROOM_GPIO_PIN), so the simulator is the only way to control the pass.";
  };
  if (latest) current.onState(latest);
};

// --------------------------------------------------------------------- boot
startClock($("clock"));
$("showIds").checked = showIds;
$("showIds").addEventListener("change", e => { showIds = e.target.checked; store.set("ids", showIds ? "1" : ""); if (current.onIds) current.onIds(); });
$("signOut").addEventListener("click", async () => {
  try { await fetch("/api/auth/logout", {method: "POST"}); } catch (e) { return alert("Can't reach the server, so you are still signed in."); }
  location.reload();
});
function showModules(s) {     // pages of a procedure that is off are hidden
  document.querySelectorAll("#nav [data-mod]").forEach(a => {
    a.hidden = s.settings[a.dataset.mod] !== "on" || (a.dataset.mod === "detention" && !attendanceOn(s));
  });
}
async function boot() {     // called once every page script has loaded
  let signedIn = false;
  connect((s, left) => { latest = s; window.leftNow = left; setPill(s); showModules(s); if (signedIn) refreshToday(s); drawBar(s, left); if (current.onState) current.onState(s, left); });
  await signIn();
  signedIn = true;
  route();
}
