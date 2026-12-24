"use strict";
// The Streaks & Badges page of the admin app.
// Same rule as admin.js: every value goes into the page as text, never as HTML.

const GRID_WEEKS = 18;
const fAck = {period: null, q: ""};
views.streaks = async alive => {
  const view = $("view"), mentionBody = h("div"), body = h("div"), one = h("div"), msg = h("span", {class: "help"});
  let d = null, sort = {key: "attendance", dir: -1}, key = null;
  const roster = (await getRoster()).roster;
  if (!alive()) return;
  // Until you choose, it opens on the class that is meeting now.
  const period = () => fAck.period !== null ? fAck.period : latest && latest.class && roster[latest.class.period] ? latest.class.period : "";
  const pSel = h("select", {"aria-label": "Period", onchange: e => { fAck.period = e.target.value; one.replaceChildren(); load(); }}, h("option", {value: ""}, "All periods"),
    periodKeys(roster).map(p => h("option", {value: p}, "Period " + p)));
  const qIn = h("input", {type: "search", placeholder: "Search name", "aria-label": "Search", value: fAck.q, oninput: e => { fAck.q = e.target.value; drawStudents(); }});
  const fail = e => { msg.textContent = errText(e); };
  async function load() {
    pSel.value = period();
    try { d = await api("/api/admin/acknowledgments?" + qs({period: period()})); if (alive()) { drawMention(); drawStudents(); } }
    catch (e) { if (alive()) body.replaceChildren(h("div", {class: "errbox", style: "margin:16px"}, errText(e))); }
  }
  async function told(m) {
    try { await api("/api/admin/acknowledgments/mention", {method: "POST", body: {period: m.period, name: m.name, badge: m.badge.key}}); msg.textContent = ""; }
    catch (e) { fail(e); }
    today.key = null;            // the bottom bar shows this list too
    await load();
  }
  function drawMention() {
    mentionBody.replaceChildren(d.mention.length ? h("ul", {class: "mention scroll", style: "max-height:330px"}, d.mention.map(m => h("li", null, badgeArt(m.badge, true),
      h("div", {class: "grow"}, h("b", null, m.name), h("small", null, `${m.badge.name}: ${m.badge.text.toLowerCase()}. Earned ${shortDate(m.badge.on)}${period() ? "" : `, period ${m.period}`}`)),
      btn("Mentioned it", () => told(m), "sm")))) : empty("No new badges to mention."));
  }
  const streak = (s, p) => s[p] ? s[p].streak : 0;
  function drawStudents() {
    const has = p => d.procedures.includes(p), q = fAck.q.toLowerCase();
    if (sort.key !== "name" && sort.key !== "badges" && !has(sort.key)) sort = {key: d.procedures[0], dir: -1};
    const val = {name: s => s.name.toLowerCase(), badges: s => s.badges.length}[sort.key] || (s => streak(s, sort.key));
    const list = d.students.filter(s => !q || s.name.toLowerCase().includes(q)).sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : 0) * sort.dir || a.name.localeCompare(b.name));
    const cols = [{key: "name", label: "Student", sort: true}, period() ? null : {label: "Period"},
      has("attendance") ? {key: "attendance", label: "On-time streak", num: true, sort: true} : null, has("attendance") ? {label: "Best", num: true} : null,
      has("hall_pass") ? {key: "hall_pass", label: "Pass streak", num: true, sort: true} : null, has("hall_pass") ? {label: "Best", num: true} : null,
      {key: "badges", label: "Badges", sort: true}, {label: ""}].filter(Boolean);
    body.replaceChildren(list.length ? h("div", {class: "scroll", style: "max-height:640px"}, table(cols, list.map(s => h("tr", null, h("td", {class: "name"}, s.name),
      period() ? null : h("td", null, "Period " + s.period),
      ["attendance", "hall_pass"].filter(has).flatMap(p => [h("td", {class: "num"}, s[p].streak), h("td", {class: "num", style: "color:var(--muted)"}, s[p].best)]),
      h("td", null, h("div", {class: "badgerow"}, s.badges.map(b => { const a = h("span", {title: `${b.name}: ${b.text}`, role: "img", "aria-label": b.name}, badgeArt(b, true)); return a; }))),
      h("td", {class: "num"}, btn("Details", () => show(s), "sm")))),
      {sortKey: sort.key, sortDir: sort.dir, onSort: k => { sort = {key: k, dir: sort.key === k ? -sort.dir : k === "name" ? 1 : -1}; drawStudents(); }})) : empty("No students match."));
  }
  async function show(s) {
    try {
      const r = await api("/api/admin/acknowledgments/student?" + qs({period: s.period, name: s.name}));
      if (!alive()) return;
      const c = card(`${r.student}, period ${r.period}`, btn("Close", () => one.replaceChildren(), "sm"));
      c.append(h("div", {class: "body"}, h("div", {class: "help", style: "margin-bottom:8px"}, `${gridLabel(r)}, last ${GRID_WEEKS} weeks`), dayGrid(r.days, r.today, GRID_WEEKS),
        h("div", {class: "badgelist"}, r.badges.map(b => h("div", null, badgeArt(b, !!b.on), h("div", null, h("b", null, b.name), h("small", null, b.on ? `Earned ${shortDate(b.on)}. ${b.text}` : `${b.have} of ${b.need}. ${b.text}`)))))));
      one.replaceChildren(c); c.scrollIntoView({block: "nearest"});
    } catch (e) { fail(e); }
  }
  const mention = card("Worth a mention", msg), list = card("Students");
  mention.append(mentionBody); list.append(body);
  view.append(pageHead("Streaks & Badges", `Students can only see their own badges and streaks at the kiosk. An absence doesn't end a streak, but arriving tardy or returning late from a pass does. If ${APP_NAME} is synced with a SIS, this can be changed.`),
    h("div", {class: "filters"}, pSel, qIn), mention, one, list);
  current.onState = s => { const k = JSON.stringify([s.attendance_version, s.class, s.roster_version, s.out && s.out.started_at, s.settings.attendance, s.settings.hall_pass]); if (key !== null && k !== key) load(); key = k; };
  await load();
};
