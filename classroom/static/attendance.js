"use strict";
// Attendance pages of the admin app: Attendance, Attendance Data, Detention and Bell Schedules.
// Same rule as admin.js: every value goes into the page as text, never as HTML.

const STATUS = {"on-time": ["On time", "ok"], "tardy": ["Tardy", "tardy"], "tardy-absent": ["Tardy-absent", "tardy"],
  "absent": ["Absent", "over"], "expected": ["Not yet", ""]};
const statusBadge = s => badge(...STATUS[s]);

// --------------------------------------------------------------- Attendance
const fAtt = {date: "", period: null, status: "", q: ""};
views.attendance = async alive => {
  const view = $("view"), counts = h("div", {class: "counts"}), body = h("div"), sub = h("span", {class: "help"}), msg = h("span", {class: "help"});
  let d = null, days = [], key = null;
  const dateIn = h("input", {type: "date", "aria-label": "Date", onchange: e => { if (e.target.value) go(e.target.value); }});
  const older = btn("← Older", () => go(days.find(x => x < d.date)), "sm"), newer = btn("Newer →", () => go(days.filter(x => x > d.date).pop()), "sm");
  const pSel = h("select", {"aria-label": "Period", onchange: e => { fAtt.period = e.target.value; draw(); }});
  const sSel = h("select", {"aria-label": "Status", onchange: e => { fAtt.status = e.target.value; draw(); }},
    h("option", {value: ""}, "Any status"), Object.entries(STATUS).map(([k, [t]]) => h("option", {value: k, selected: fAtt.status === k}, t)));
  const qIn = h("input", {type: "search", placeholder: "Search name or ID", "aria-label": "Search", value: fAtt.q, oninput: e => { fAtt.q = e.target.value; draw(); }});
  const go = day => { fAtt.date = day === d.today ? "" : day; load(); };
  async function load() {
    try {
      const [a, b] = await Promise.all([api("/api/admin/attendance/day?" + qs({date: fAtt.date})), api("/api/admin/attendance/days")]);
      if (!alive()) return;
      d = a; days = b.days.includes(b.today) ? b.days : [b.today, ...b.days].sort().reverse();
      draw();
    } catch (e) { if (alive()) body.replaceChildren(h("div", {class: "errbox", style: "margin:16px"}, errText(e))); }
  }
  async function mark(s, status) {
    try { await api("/api/admin/attendance/mark", {method: "POST", body: {date: d.date, period: s.period, name: s.name, status}}); msg.textContent = `${s.name}: ${STATUS[status][0].toLowerCase()}`; }
    catch (e) { msg.textContent = errText(e); }
    setTimeout(() => { msg.textContent = ""; }, 4000);
    await load();
  }
  function draw() {
    if (body.contains(document.activeElement) && document.activeElement.tagName === "SELECT") {     // don't pull an open menu away
      document.activeElement.addEventListener("blur", () => alive() && draw(), {once: true}); return;
    }
    dateIn.value = d.date; dateIn.max = d.today;
    older.disabled = !days.some(x => x < d.date); newer.disabled = !days.some(x => x > d.date);
    const periods = [...new Set(d.students.map(s => s.period))];
    // Until you choose, today opens on the class that is meeting now.
    const period = fAtt.period !== null ? fAtt.period : d.current && periods.includes(d.current) ? d.current : "";
    pSel.replaceChildren(h("option", {value: ""}, "All periods"), ...periods.map(p => h("option", {value: p, selected: p === period}, "Period " + p)));
    const inPeriod = d.students.filter(s => !period || s.period === period), n = k => inPeriod.filter(s => s.status === k).length;
    const pct = k => inPeriod.length ? `${Math.round(100 * n(k) / inPeriod.length)}%` : "";
    // One line of counts; the large boxes are on Attendance Data.
    counts.replaceChildren(...[["on-time", "green"], ["tardy", "amber"], ["tardy-absent", "amber"], ["absent", "red"], ["expected", ""]].filter(([k]) => k !== "expected" || n(k)).map(([k, c]) =>
      h("div", null, h("b", {class: n(k) ? c : ""}, String(n(k))), ` ${STATUS[k][0]}`, n(k) && k !== "expected" ? h("small", null, ` ${pct(k)}`) : null)));
    sub.textContent = `${longDate(d.date)}${d.date === d.today && d.schedule ? ` · ${d.schedule} schedule` : ""}`;
    const q = fAtt.q.toLowerCase();
    const rows = inPeriod.filter(s => (!fAtt.status || s.status === fAtt.status) && (!q || s.name.toLowerCase().includes(q) || s.id.includes(q)));
    body.replaceChildren(rows.length ? h("div", {class: "scroll", style: "max-height:640px"}, table(
      [{label: "Student"}, {label: "Period"}, {label: "ID"}, {label: "Checked in"}, {label: "Status"}, {label: "Change"}],
      rows.map(s => h("tr", null, h("td", {class: "name"}, s.name), h("td", null, "Period " + s.period), h("td", {class: "mono"}, idText(s.id)),
        h("td", {class: "mono"}, s.at ? clockText(s.at) : "—"),
        h("td", null, statusBadge(s.status), s.method === "teacher" ? [" ", badge("By teacher", "")] : null),
        h("td", null, h("select", {"aria-label": `Change ${s.name}`, onchange: e => { const v = e.target.value; e.target.blur(); mark(s, v); }},
          h("option", {value: ""}, "Mark…"), ["on-time", "tardy", "tardy-absent", "absent"].filter(k => k !== s.status).map(k => h("option", {value: k}, STATUS[k][0]))))))))
      : empty(d.students.length ? "No students match." : d.date === d.today ? (d.schedule ? "None of today's classes has students on the roster." : "No bell schedule covers today.") : "Nobody checked in on this day."));
  }
  const exp = btn("Export CSV", async () => {
    try { await download("/api/admin/attendance.csv?" + qs({start: d.date, end: d.date, period: pSel.value}), `attendance-${d.date}.csv`); } catch (e) { alert(errText(e)); }
  });
  const list = card("Students", msg, exp); list.append(body);
  view.append(pageHead("Attendance", `The ATTENDANCE record is intended as a memory aid and is not a replacement for the official classroom roll. If your school supports attendance sync with ${APP_NAME}, that will be set up at deployment.`, sub),
    h("div", {class: "filters"}, older, dateIn, newer, pSel, sSel, qIn), counts, list);
  current.onIds = () => { if (d) draw(); };
  current.onState = s => { const k = JSON.stringify([s.attendance_version, s.class, s.roster_version]); if (key !== null && k !== key && !fAtt.date) load(); key = k; };
  current.timer = setInterval(() => { if (!fAtt.date) load(); }, 30000);
  await load();
};

// --------------------------------------------------------- Attendance Data
const fTr = {preset: "30", start: "", end: "", period: ""};
views.trends = async alive => {
  const view = $("view"), tiles = h("div", {class: "tiles"}), chart = h("div", {class: "body"}), body = h("div");
  let d = null, sort = {key: "late", dir: -1};
  const ORDER = ["on-time", "tardy", "tardy-absent", "absent"];
  const late = s => s.tardy + s["tardy-absent"];
  function drawChart() {
    if (!d || !chart.isConnected) return;
    if (!d.daily.length) { chart.replaceChildren(empty("No check-ins in this range yet.")); return; }
    const wrap = h("div", {class: "chart"});
    chart.replaceChildren(wrap);
    // The share on time per day: classes differ in size, so a percentage compares fairly.
    wrap.append(lineChart({width: Math.max(320, wrap.clientWidth || 560), name: "On time", aria: "Percent on time per day", yFmt: v => `${Math.round(v)}%`, color: CH.good,
      data: d.daily.map(x => ({label: shortDate(x.date), title: longDate(x.date), y: 100 * x["on-time"] / ORDER.reduce((n, k) => n + x[k], 0)}))}));
  }
  function drawStudents() {
    const val = {name: s => s.name.toLowerCase(), period: s => isNaN(s.period) ? 1e6 : +s.period, days: s => s.days, "on-time": s => s["on-time"], late, absent: s => s.absent, pct: s => s["on-time"] / s.days}[sort.key];
    const list = [...d.students].sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : a.name.localeCompare(b.name)) * sort.dir);
    const cols = [["name", "Student"], ["period", "Period"], ["days", "Classes", 1], ["on-time", "On time", 1], ["late", "Late", 1], ["absent", "Absent", 1], ["pct", "% on time", 1]]
      .map(([key, label, num]) => ({key, label, num: !!num, sort: true}));
    body.replaceChildren(list.length ? h("div", {class: "scroll", style: "max-height:640px"}, table(cols, list.map(s => h("tr", null,
      h("td", {class: "name"}, s.name), h("td", null, "Period " + s.period), h("td", {class: "num"}, s.days), h("td", {class: "num"}, s["on-time"]),
      h("td", {class: "num", title: `${s.tardy} tardy, ${s["tardy-absent"]} tardy-absent`}, late(s)), h("td", {class: "num"}, s.absent), h("td", {class: "num"}, Math.round(100 * s["on-time"] / s.days) + "%"))),
      {sortKey: sort.key, sortDir: sort.dir, onSort: k => { sort = {key: k, dir: sort.key === k ? -sort.dir : k === "name" || k === "period" ? 1 : -1}; drawStudents(); }})) : empty("No check-ins in this range yet."));
  }
  async function load() {
    try { d = await api("/api/admin/attendance/trends?" + qs({...rangeOf(fTr), period: fTr.period})); }
    catch (e) { tiles.replaceChildren(h("div", {class: "errbox"}, errText(e))); return; }
    if (!alive()) return;
    const sum = k => d.daily.reduce((n, x) => n + x[k], 0), all = ORDER.reduce((n, k) => n + sum(k), 0);
    tiles.replaceChildren(...ORDER.map(k => { const t = stat(STATUS[k][0]); t.set(String(sum(k)), all ? `${Math.round(100 * sum(k) / all)}% of records` : ""); return t.el; }));
    drawChart(); drawStudents();
  }
  const exp = btn("Export CSV", async () => { try { await download("/api/admin/attendance.csv?" + qs({...rangeOf(fTr), period: fTr.period}), "attendance.csv"); } catch (e) { alert(errText(e)); } });
  const c1 = card("On time, by day"), c2 = card("Per student", exp); c1.append(chart); c2.append(body);
  view.append(pageHead("Attendance Data", "All data for this view is locally gathered. It will not reflect excused absences or any other office code. The school's official roll is the authoritative record for attendance. If you do not need attendance tracking, it can be turned off under PROCEDURES under SETTINGS."),
    await filterBar(fTr, load), tiles, c1, c2);
  current.redraws.push(drawChart);
  await load();
};

// ---------------------------------------------------------------- Detention
views.detention = async alive => {
  const view = $("view"), owed = card("To serve"), served = card("Served"), owedBody = h("div"), servedBody = h("div"), msg = h("span", {class: "help"});
  const roster = (await getRoster()).roster;
  if (!alive()) return;
  const act = async fn => { try { await fn(); msg.textContent = ""; } catch (e) { msg.textContent = errText(e); } await load(); };
  async function load() {
    const {rows} = await api("/api/admin/detentions");
    if (!alive()) return;
    const draw = (list, none) => list.length ? table([{label: "Student"}, {label: "Given"}, {label: "Reason"}, {label: ""}], list.map(r => h("tr", null,
      h("td", {class: "name"}, r.name), h("td", {class: "mono"}, r.day), h("td", null, r.reason || "—", r.served_day ? h("div", {class: "help"}, `Served ${r.served_day}`) : null),
      h("td", {class: "num"}, btn(r.served_day ? "Not served" : "Served", () => act(() => api(`/api/admin/detentions/${r.id}/served`, {method: "POST", body: {served: !r.served_day}})), r.served_day ? "sm" : "sm primary"), " ",
        btn("Remove", () => { if (confirm(`Remove this detention for ${r.name}?`)) act(() => api(`/api/admin/detentions/${r.id}`, {method: "DELETE"})); }, "sm danger"))))) : empty(none);
    owedBody.replaceChildren(draw(rows.filter(r => !r.served_day), "Nobody owes a detention."));
    servedBody.replaceChildren(draw(rows.filter(r => r.served_day), "None served yet."));
  }
  const pSel = h("select", {"aria-label": "Period"}, periodKeys(roster).map(p => h("option", {value: p}, "Period " + p))), nSel = h("select", {"aria-label": "Student"});
  const fill = () => nSel.replaceChildren(...(roster[pSel.value] || []).map(s => h("option", {value: s.name}, s.name)));
  pSel.onchange = fill; fill();
  const why = h("input", {placeholder: "Reason (optional)", "aria-label": "Reason", maxlength: 200, class: "grow"});
  const add = card("Add a detention", msg);
  add.append(h("div", {class: "body row"}, pSel, nSel, why, btn("Add", () => act(async () => {
    await api("/api/admin/detentions", {method: "POST", body: {period: pSel.value, name: nSel.value, reason: why.value}}); why.value = ""; }), "primary")));
  owed.append(owedBody); served.append(servedBody);
  view.append(pageHead("Detention", "Only the instructor can see this list. Detention status does not appear on the kiosk or hallway display."), add, owed, served);
  await load();
};

// ----------------------------------------------------------- Bell schedules
views.schedules = async alive => {
  const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const view = $("view"), list = h("div"), msg = h("div", {class: "help grow"}), todayText = h("span", {class: "help"});
  let items, dirty = false;
  // Edit a copy where classes are a list, so a half-typed period can't collide with another.
  const take = r => {
    items = r.schedules.map(s => ({...s, classes: Object.entries(s.periods).map(([period, p]) => ({period, ...p}))}));
    todayText.textContent = r.today ? `Today follows ${r.today}.` : "No schedule covers today, so there are no classes.";
    dirty = false; msg.textContent = ""; draw();
  };
  const touch = () => { dirty = true; msg.style.color = ""; msg.textContent = "Not saved yet"; save.disabled = undo.disabled = false; };
  const change = fn => { fn(); touch(); draw(); };
  const save = btn("Save changes", async () => {
    const seen = items.map(s => { const ps = s.classes.map(c => c.period.trim()); return ps.some((p, i) => !p || ps.indexOf(p) !== i) ? s.name || "A schedule" : null; }).find(Boolean);
    if (seen) { msg.style.color = "var(--over)"; msg.textContent = `${seen}: every class needs its own period`; return; }
    const body = {schedules: items.map(({classes, ...s}) => ({...s, periods: Object.fromEntries(classes.map(({period, ...c}) =>
      [period.trim(), {...c, name: !c.name || /^Period\s/.test(c.name) ? "" : c.name}]))}))};
    try { take(await api("/api/admin/schedules", {method: "PUT", body})); msg.style.color = "var(--green)"; msg.textContent = "Saved"; }
    catch (e) { msg.style.color = "var(--over)"; msg.textContent = errText(e); }
  }, "primary");
  const undo = btn("Undo changes", async () => take(await api("/api/admin/schedules")));
  const field = (label, el) => h("label", {class: "field"}, h("span", null, label), el);
  const lastEnd = s => s.classes.length ? s.classes[s.classes.length - 1].end : "08:00";
  const plus = (t, m) => { const [a, b] = t.split(":").map(Number), x = Math.min(1439, a * 60 + b + m); return `${pad(Math.floor(x / 60))}:${pad(x % 60)}`; };
  function draw() {
    save.disabled = undo.disabled = !dirty;
    list.replaceChildren(...items.map((s, i) => {
      const c = card(s.name || "New schedule",
        btn("Copy", () => change(() => items.splice(i + 1, 0, {...structuredClone(s), name: `${s.name} copy`, days_of_week: [], override_dates: []})), "sm"),
        btn("Remove", () => { if (confirm(`Remove ${s.name || "this schedule"}?`)) change(() => items.splice(i, 1)); }, "sm danger"));
      const dateIn = h("input", {type: "date", "aria-label": "Add a date"});
      const cell = (obj, key, props) => h("input", {...props, value: obj[key], oninput: e => { obj[key] = e.target.value; touch(); }});
      c.append(h("div", {class: "body"},
        h("div", {class: "row", style: "align-items:flex-end;margin-bottom:18px"}, field("Name", cell(s, "name", {})),
          field("Passing time (minutes)", cell(s, "passing_minutes", {type: "number", min: 0, max: 60, style: "width:120px"}))),
        h("div", {class: "field", style: "margin-bottom:18px"}, h("span", null, "Every week on"), h("div", {class: "days"}, DAYS.map(d => h("button", {type: "button", class: s.days_of_week.includes(d) ? "on" : "",
          "aria-pressed": String(s.days_of_week.includes(d)), onclick: () => change(() => {
            const had = s.days_of_week.includes(d);
            items.forEach(x => { x.days_of_week = x.days_of_week.filter(y => y !== d); });      // a day follows one schedule
            if (!had) s.days_of_week.push(d);
          })}, d.slice(0, 3))))),
        h("div", {class: "field", style: "margin-bottom:18px"}, h("span", null, "And on these dates, whatever the weekday"), h("div", {class: "row"},
          s.override_dates.map(d => h("button", {type: "button", class: "btn sm", title: "Remove this date", "aria-label": `Remove ${d}`, onclick: () => change(() => { s.override_dates = s.override_dates.filter(x => x !== d); })}, `${shortDate(d)}, ${d.slice(0, 4)}  ×`)),
          dateIn, btn("Add date", () => { const v = dateIn.value; if (v) change(() => {
            items.forEach(x => { x.override_dates = x.override_dates.filter(y => y !== v); });
            s.override_dates.push(v); s.override_dates.sort(); }); }, "sm"))),
        h("div", {class: "classes"}, ["Period", "Starts", "Ends", ""].map(t => h("div", {class: "label"}, t)),
          s.classes.flatMap((k, j) => [cell(k, "period", {"aria-label": "Period"}), cell(k, "start", {type: "time", "aria-label": "Starts"}), cell(k, "end", {type: "time", "aria-label": "Ends"}),
            btn("Remove", () => change(() => s.classes.splice(j, 1)), "sm danger")])),
        h("div", {style: "margin-top:12px"}, btn("Add a class", () => change(() => { const start = plus(lastEnd(s), +s.passing_minutes || 0); s.classes.push({period: "", name: "", start, end: plus(start, 50)}); }), "sm"))));
      return c;
    }));
  }
  view.append(pageHead("Bell Schedules", `${APP_NAME} will not function well without a complete list of bell schedules. It is worthwhile to have them set up ahead of time. If your install comes with the necessary bell schedules, manual adjustment may not be necessary. The current bell schedules will be indicated on the Live view or in the information carousel at the bottom.`, todayText),
    list, h("div", {class: "savebar"}, btn("Add a schedule", () => change(() => items.push({name: "", days_of_week: [], override_dates: [], passing_minutes: 5, classes: [{period: "1", name: "", start: "08:00", end: "08:50"}]}))), msg, undo, save));
  const r = await api("/api/admin/schedules");
  if (alive()) take(r);
};
