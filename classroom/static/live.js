"use strict";
// The Live page and the bar along the bottom of every admin page.
// Same rule as admin.js: every value goes into the page as text, never as HTML.

const serverNow = () => Date.now() / 1000 + (window.srvOffset || 0);
const ROLL_MINUTES = 5;     // how long Live opens on attendance when no pass buffer is set for the start of class

// ------------------------------------------------------- where the class is
// "start": taking roll. "middle": passes. "end": wrapping up. "none": no class right now.
// The Pass Buffer decides the times: passes opening ends "start", passes closing begins "end".
function phaseTimes(s) {
  const c = s.class, first = +s.settings.pass_block_first || ROLL_MINUTES, last = +s.settings.pass_block_last;
  return {middle: Math.min(c.start + first * 60, c.end), end: last ? Math.max(c.end - last * 60, c.start) : null};
}
function phaseOf(s) {
  if (!s.class) return "none";
  if (!passOn(s)) return "start";
  if (!attendanceOn(s)) return "middle";
  const t = phaseTimes(s), now = serverNow();
  if (t.end !== null && now >= t.end) return "end";
  return now < t.middle ? "start" : "middle";
}

// ---------------------------------------------- today's numbers, shared by Live and the bar
const today = {day: null, trips: 0, over: 0, mention: [], loans: [], version: 0, key: null, next: 0, retry: 0, busy: false};
// Runs on every page, all the time, so it doesn't wait for a sign-in: rawFetch shows the form and the next refresh catches up.
async function quietGet(path) {
  const r = await rawFetch(path, {}, false);
  if (!r.ok) throw new ApiError(r.status, null);
  return r.json();
}
async function refreshToday(s) {
  const key = JSON.stringify([s.attendance_version, s.class, s.roster_version, s.out && s.out.started_at, s.settings.attendance, s.settings.hall_pass, s.settings.on_time_minutes, s.settings.acknowledge, s.checkout, isoDay(new Date())]);
  if (today.busy || Date.now() < today.retry || (key === today.key && Date.now() < today.next)) return;
  today.busy = true; today.next = Date.now() + 30000;      // at once when something changed, otherwise every 30 seconds
  try {
    const [day, stats, praise, loans] = await Promise.all([quietGet("/api/admin/attendance/day"),
      passOn(s) ? quietGet("/api/admin/stats?" + qs(rangeOf({preset: "today"}))) : null,
      s.settings.acknowledge === "on" && s.class ? quietGet("/api/admin/acknowledgments?" + qs({period: s.class.period})) : null,
      s.checkout ? quietGet("/api/admin/checkouts/out") : null]);
    today.day = day; today.trips = stats ? stats.overall.trips : 0; today.over = stats ? stats.overall.over : 0; today.mention = praise ? praise.mention : []; today.loans = loans ? loans.rows : [];
    today.key = key; today.version++;
  } catch (e) { today.retry = Date.now() + 3000; }
  today.busy = false;
}
// Who is here in the class meeting now, or null when that isn't known.
function rollOf(s) {
  if (!today.day || !s.class || !attendanceOn(s)) return null;
  const rows = today.day.students.filter(r => r.period === s.class.period), pick = (...st) => rows.filter(r => st.includes(r.status)).map(r => r.name);
  return {total: rows.length, here: rows.filter(r => r.at || !["absent", "expected"].includes(r.status)).length,
    late: pick("tardy", "tardy-absent"), missing: pick("absent"), waiting: pick("expected")};
}
// The class meeting now. s.class is only sent while attendance is on, so fall back to today's bell schedule.
const classNow = s => s.class || (today.day && today.day.classes.find(c => serverNow() >= c.start && serverNow() < c.end)) || null;
// Items that should be back by the end of the class meeting now, late ones included. Things lent for days are left out until they are due.
const dueNow = s => { const end = s.class ? s.class.end : serverNow(); return today.loans.filter(r => r.due_at <= end + 60); };
const tripsText = () => `${plural(today.trips, "trip")} today, ${today.over || "none"} over time`;
const minutesLeft = c => Math.max(0, Math.ceil((c.end - serverNow()) / 60));
function nextClassText() {
  const d = today.day;
  if (!d) return "";
  if (!d.schedule) return "No bell schedule covers today";
  const next = d.classes.find(c => c.start > serverNow());
  return next ? `Next: ${next.name} at ${clockText(next.start)}` : "Classes are over for today";
}

// --------------------------------------------------------------------- Live
views.live = async alive => {
  const roster = await getRoster();
  if (!alive()) return;
  let peek = null, peekFrom = null;      // a part of the class the teacher tapped to look at; dropped when the class moves on
  const act = async (path, opts) => { try { return await api(path, opts); } catch (e) { alert(errText(e)); } };
  const suspend = v => act("/api/admin/settings", {method: "PUT", body: {passes_suspended: v}});
  const markBack = () => btn("Mark returned", () => {
    if (confirm("Mark the pass as returned? Use this only if the sensor missed it.")) act("/api/admin/pass/return", {method: "POST"});
  });
  const names = (list, cls) => h("div", {class: "names"}, list.map(n => badge(n, cls)));
  const group = (label, list, cls) => list.length ? h("div", null, h("div", {class: "label"}, `${label} (${list.length})`), names(list, cls)) : null;
  const openAttendance = () => h("a", {class: "btn", href: "#attendance"}, "Open attendance");

  // Heading, the red switch, and the parts of the class
  const title = h("h2"), when = h("div", {class: "when"});
  const stop = btn("Suspend all passes", () => suspend("on"), "stop");
  stop.title = "Turns passes off for everyone until you turn them back on. A student who is already out can still return.";
  const stopped = h("div", {class: "kill on"}, h("div", {class: "kt"}, "All passes are suspended"),
    h("div", {class: "help grow", style: "color:var(--red-ink)"}, "Every scan or tap gets \"All passes have been suspended. Please see your teacher.\" The line is paused. A student who is already out can still return."),
    btn("Resume passes", () => suspend("off"), "primary"));
  const parts = h("div", {class: "parts", role: "group", "aria-label": "Parts of the class"});

  // The main area. Everything stays in the page and is shown or hidden, so a half-filled form survives a change.
  const roll = h("div", {class: "card roll"}), pass = h("div", {class: "card hero"}), after = h("div", {class: "card roll"}), loans = h("div", {class: "card", hidden: true});
  const queueBody = h("div"), clearBtn = btn("Clear queue", () => {
    const n = latest ? latest.queue.length : 0;
    if (n && confirm(`Remove all ${plural(n, "student")} from the queue?`)) act("/api/admin/queue/clear", {method: "POST"});
  }, "danger sm");
  const queueCard = card("Waiting", clearBtn); queueCard.classList.add("line"); queueCard.append(queueBody);
  const queueTitle = queueCard.querySelector(".label");

  // Pass status in one line, and the teacher override: add or start a student by name (a forgotten or lost ID card).
  const status = h("div", {class: "grow row"}), addMsg = h("span", {class: "help", role: "status"});
  const pSel = h("select", {"aria-label": "Period"}, periodKeys(roster.roster).map(p => h("option", {value: p}, "Period " + p)));
  const nSel = h("select", {"aria-label": "Student"});
  const fillNames = () => nSel.replaceChildren(...(roster.roster[pSel.value] || []).map(x => h("option", {value: x.name}, x.name)));
  pSel.onchange = fillNames;
  const doAdd = async start => {
    try {
      await api("/api/admin/queue/add", {method: "POST", body: {period: pSel.value, student: nSel.value, start}});
      addMsg.textContent = start ? `Started ${nSel.value}.` : `Added ${nSel.value}.`;
    } catch (e) { addMsg.textContent = errText(e); }
    setTimeout(() => { addMsg.textContent = ""; }, 4000);
  };
  const startBtn = btn("Start trip now", () => doAdd(true));
  const form = h("div", {class: "body", hidden: true}, h("div", {class: "row"}, pSel, nSel, btn("Add to queue", () => doAdd(false), "primary"), startBtn, addMsg),
    h("div", {class: "help", style: "margin-top:10px"}, "For a forgotten or lost ID card. These trips are logged as added by a teacher."));
  const addBtn = h("button", {class: "btn", type: "button", "aria-expanded": "false", onclick: () => {
    form.hidden = !form.hidden; addBtn.setAttribute("aria-expanded", String(!form.hidden));
    if (!form.hidden && latest && latest.class && roster.roster[latest.class.period]) pSel.value = latest.class.period;
    if (!form.hidden) { fillNames(); form.scrollIntoView({block: "nearest"}); }
  }}, "Add a student");
  const strip = h("div", {class: "card strip"}, h("div", {class: "body row"}, status, addBtn), form);

  $("view").replaceChildren(h("div", {class: "live"}, h("div", {class: "row"}, title, when, h("div", {class: "grow"}), stop), stopped, parts,
    roll, h("div", {class: "duo"}, pass, queueCard), loans, after, strip));
  const duo = pass.parentNode;

  const countdown = () => { const e = h("div", {class: "big"}); clocks.push(left => { e.textContent = left < 0 ? "+" + mmss(-left) : mmss(left); e.className = "big " + tone(left, latest.duration); }); return e; };
  let clocks = [], key = null;

  function drawParts(s, now, shown) {
    parts.hidden = !s.class || !passOn(s) || !attendanceOn(s);
    if (parts.hidden) return;
    const t = phaseTimes(s), list = [["start", "Taking roll", s.class.start], ["middle", +s.settings.pass_block_first ? "Passes open" : "Class time", t.middle]];
    if (t.end !== null) list.push(["end", "Wrapping up", t.end]);
    parts.replaceChildren(...list.map(([k, label, at], i) => {
      const len = Math.max(1, (i + 1 < list.length ? list[i + 1][2] : s.class.end) - at);
      return h("button", {type: "button", class: (k === shown ? "on " : "") + (k === now ? "now" : ""), style: `flex-grow:${Math.max(.25, len / (s.class.end - s.class.start))}`,
        "aria-pressed": String(k === shown), onclick: () => { peek = k === now ? null : k; peekFrom = now; current.onState(latest, window.leftNow); }},
        h("span", null, label, k === now && shown !== now ? h("b", null, "Now") : null), h("span", null, clockText(at)));
    }));
  }
  function drawRoll(s) {
    const r = rollOf(s);
    if (!r) return setKids(roll, empty(s.class ? "Loading attendance…" : nextClassText() || "No class right now."));
    const none = !r.waiting.length && !r.missing.length;
    setKids(roll, h("div", {class: "body"},
      h("div", {class: "row"}, h("div", {class: "big green"}, r.here), h("div", {class: "who grow"}, `here of ${r.total}`), openAttendance()),
      h("div", {class: "meter"}, h("i", {style: `width:${r.total ? 100 * r.here / r.total : 0}%`})),
      none && r.total ? h("div", {class: "who"}, "Everyone is here") : null,
      h("div", {class: r.waiting.length + r.missing.length > 12 ? "many" : "large"}, group("Not here yet", r.waiting, "wait"), group("Missing", r.missing, "over")), group("Late", r.late, "tardy")));
  }
  function drawAfter(s) {
    const r = rollOf(s);
    if (!r) return setKids(after, empty("Loading attendance…"));
    setKids(after, h("div", {class: "body"}, h("div", {class: "row"}, h("div", {class: "who grow"}, `${r.here} here of ${r.total}`), openAttendance()),
      h("div", {class: "groups"}, group("Not here yet", r.waiting, "wait"), group("Missing", r.missing, "over"), group("Late", r.late, "tardy"))));
  }
  function drawLoans(s) {
    const rows = dueNow(s);
    loans.hidden = !rows.length;
    if (!rows.length) return;
    setKids(loans, h("div", {class: "body"}, h("div", {class: "row"}, h("div", {class: "who grow"}, `${plural(rows.length, "item")} still out`), h("a", {class: "btn", href: "#resources"}, "Open resources"),
      btn("Mark all returned", async () => {
        if (!confirm(`Mark ${plural(rows.length, "item")} as returned? Use this only if you have them.`)) return;
        await act("/api/admin/checkouts/return", {method: "POST", body: {ids: rows.map(r => r.id)}});
      })), h("div", {class: "names", style: "margin-top:14px"}, rows.map(r => badge(`${r.item}: ${r.name}${r.late ? ", late" : ""}`, r.late ? "over" : "wait")))));
  }
  function drawPass(s, shown) {
    const block = (label, who, ...rest) => setKids(pass, h("div", {class: "body"}, h("div", {class: "label"}, label), h("div", {class: "who"}, who), ...rest));
    if (s.out) {
      const bar = h("i");
      block("Out now", s.out.student, countdown(), h("div", {class: "meter"}, bar),
        h("div", {class: "row"}, h("div", {class: "help grow"}, `Period ${s.out.period}, left at ${clockText(s.out.started_at)} for ${mmss(s.duration)}`), markBack()));
      clocks.push(left => { bar.style.width = `${Math.max(0, Math.min(100, 100 * left / s.duration))}%`; bar.className = tone(left, s.duration); });
    } else if (s.closed && !s.closed.opens_at) block("Passes are closed for the last " + plural(s.closed.minutes, "minute"), "Nobody is out on a pass", h("div", {class: "help"}, "The line was cleared when passes closed."));
    else if (shown === "end") block("Passes close at " + clockText(phaseTimes(s).end), "Nobody is out on a pass", h("div", {class: "help"}, "The line is cleared when passes close."));
    else if (s.closed) block("Pass", closedText(s.closed));
    else if (s.settings.passes_suspended === "on") block("Pass", "Passes are suspended");
    else block("Pass", "The pass is available", s.called ? h("div", {class: "help"}, `${s.called.student} has been called.`) : null);
  }
  function drawQueue(s) {
    queueTitle.textContent = `Waiting (${s.queue.length})`;
    clearBtn.disabled = !s.queue.length;
    setKids(queueBody, s.queue.length ? h("ol", null, s.queue.map(q => h("li", null, h("div", {class: "grow"}, h("b", null, q.student), h("small", null, "Period " + q.period)),
      s.settings.identify === "scan" && !s.out ? btn("Start now", () => act("/api/admin/queue/start", {method: "POST", body: {period: q.period, student: q.student}}), "sm primary") : null,
      btn("Remove", () => act(`/api/admin/queue/${encodeURIComponent(q.period)}/${encodeURIComponent(q.student)}`, {method: "DELETE"}), "sm")))) : empty("Nobody is waiting."));
  }
  function drawStatus(s, shown) {
    const trips = h("div", {class: "help"}, tripsText());
    if (shown !== "start") return setKids(status, trips);
    if (s.out) {
      const left = h("span", {class: "mono"});
      clocks.push(l => { left.textContent = l < 0 ? "+" + mmss(-l) : mmss(l); left.className = "mono " + tone(l, s.duration); });
      return setKids(status, h("div", {class: "who"}, `${s.out.student} is out`), left, markBack(), trips);
    }
    setKids(status, h("div", {class: "who"}, s.settings.passes_suspended === "on" ? "Passes are suspended" : s.closed ? closedText(s.closed) : "The pass is available"),
      h("div", {class: "help"}, (s.queue.length ? `${plural(s.queue.length, "student")} waiting. ` : "") + tripsText()));
  }

  current.onState = (s, left) => {
    const now = phaseOf(s);
    if (peek && peekFrom !== now) peek = null;
    const shown = peek || now, c = classNow(s);
    title.textContent = c ? c.name : "No class right now";
    when.textContent = !c ? nextClassText() : `${clockText(c.start)} to ${clockText(c.end)}, ` + (serverNow() < c.start ? `starts in ${plural(Math.ceil((c.start - serverNow()) / 60), "minute")}` : `${plural(minutesLeft(c), "minute")} left`);
    startBtn.disabled = !!s.out;
    const k = JSON.stringify([shown, now, s.out, s.queue, s.closed, s.called && s.called.student, s.class, s.settings, s.duration, today.version]);
    if (k !== key) {
      key = k; clocks = [];
      const susp = s.settings.passes_suspended === "on", on = passOn(s);
      stop.hidden = !on || susp; stopped.hidden = !on || !susp;
      roll.hidden = shown !== "start" && on;
      duo.hidden = !on || shown === "start"; queueCard.hidden = shown === "end" && !s.queue.length;
      pass.classList.toggle("short", shown === "end");      // leaves room for attendance below
      after.hidden = shown !== "end"; strip.hidden = !on;
      drawParts(s, now, shown); drawQueue(s);
      if (s.checkout && (shown === "end" || parts.hidden)) drawLoans(s); else loans.hidden = true;
      if (!roll.hidden) drawRoll(s);
      if (!after.hidden) drawAfter(s);
      if (!duo.hidden) drawPass(s, shown);
      if (on) drawStatus(s, shown);
    }
    if (s.out) clocks.forEach(f => f(left));
  };
  if (latest) current.onState(latest, window.leftNow);
};

// --------------------------------------------------- the bar along the bottom
// Views the teacher can choose in Settings. when(s): is there anything to show now? key: rebuild when it changes.
const barItem = (label, ...kids) => h("div", {class: "bi"}, h("div", {class: "label"}, label), h("div", {class: "bt"}, ...kids));
const barNames = (n, label, list, cls) => h("div", {class: "bn"}, h("div", {class: "v " + cls}, n), h("div", {class: "bi"}, h("div", {class: "label"}, label), h("div", {class: "bt", title: list.join(", ")}, list.join(", ") || "Nobody")));
const BAR_VIEWS = {
  time: {label: "Date and time left", hint: "Today's date, with the time gone and the time left in this class", when: () => true,
    key: s => [classNow(s), new Date().getDate(), today.version, !!s.class && serverNow() < s.class.start],
    build(s) {
      const c = classNow(s), date = barItem("Today", new Date().toLocaleDateString([], {weekday: "long", month: "long", day: "numeric"}));
      if (!c) return [[date, barItem("Class", nextClassText() || "No class right now")]];
      const gone = h("span", {class: "mono"}), left = h("span", {class: "mono"}), fill = h("i");
      if (serverNow() < c.start) return [[date, barItem(`${c.name} starts in`, left)], () => { left.textContent = mmss(c.start - serverNow()); }];
      return [[date, barItem("Class", c.name), barItem("Time gone", gone), h("div", {class: "meter grow"}, fill), barItem("Time left", left)], () => {
        const t = Math.min(c.end, serverNow());
        gone.textContent = mmss(t - c.start); left.textContent = mmss(c.end - t); fill.style.width = `${100 * (t - c.start) / (c.end - c.start)}%`;
      }];
    }},
  attendance: {label: "Attendance", hint: "Who is here, missing and late. Skipped while the Live page is already showing it, at the start and end of class",
    when: s => !!rollOf(s) && (phaseOf(s) === "middle" || !passOn(s)), key: s => [s.class, today.version],
    build(s) {
      const r = rollOf(s);
      return [[barNames(r.here, "Here", [`of ${r.total}`], "green"), barNames(r.missing.length + r.waiting.length, r.waiting.length ? "Not here yet" : "Missing", [...r.waiting, ...r.missing], "red"),
        barNames(r.late.length, "Late", r.late, "amber"), h("a", {class: "btn sm", href: "#attendance"}, "Open attendance")]];
    }},
  day: {label: "Today's classes", hint: "Every class today in order, with the one you are in filled in", when: () => !!(today.day && today.day.classes.length),
    key: s => [s.class, today.version, Math.floor(serverNow() / 60)],
    build() {
      const now = serverNow();
      return [[h("ol", {class: "daymap", "aria-label": "Today's classes"}, today.day.classes.map(c => {
        const on = now >= c.start && now < c.end;
        return h("li", {class: on ? "on" : now >= c.end ? "past" : "", "aria-current": on ? "time" : null, style: `flex-grow:${c.end - c.start}`},
          on ? h("i", {style: `width:${100 * (now - c.start) / (c.end - c.start)}%`}) : null, h("b", null, c.name), h("span", null, clockText(c.start)));
      }))]];
    }},
  passes: {label: "Hall pass", hint: "Who is out, who is waiting and today's trips. Useful when you are on another page", when: passOn,
    key: s => [s.out, s.queue, s.closed, s.settings.passes_suspended, today.version],
    build(s) {
      const left = h("span", {class: "mono"});
      return [[barItem(s.out ? "Out now" : "Pass", s.out ? [s.out.student + " ", left] : s.settings.passes_suspended === "on" ? "Suspended" : s.closed ? closedText(s.closed) : "Available"),
        barItem(`Waiting (${s.queue.length})`, s.queue.map(q => q.student).join(", ") || "Nobody"), barItem("Trips", tripsText())],
        l => { if (s.out) { left.textContent = l < 0 ? "+" + mmss(-l) : mmss(l); left.className = "mono " + tone(l, s.duration); } }];
    }},
  checkout: {label: "Resources out", hint: "What is checked out and who has it. Skipped while nothing is out", when: s => !!s.checkout && today.loans.length > 0, key: () => [today.version],
    build() {
      const late = today.loans.filter(r => r.late);
      return [[barNames(today.loans.length, "Checked out", today.loans.map(r => `${r.item}: ${r.name}`), "amber"), late.length ? barNames(late.length, "Late", late.map(r => `${r.item}: ${r.name}`), "red") : null,
        h("a", {class: "btn sm", href: "#resources"}, "Open resources")].filter(Boolean)];
    }},
  mention: {label: "Worth a mention", hint: "Students in this class who earned a badge in the last week, until you mark it mentioned",
    when: s => s.settings.acknowledge === "on" && !!s.class && today.mention.length > 0, key: s => [s.class, today.version],
    build() {
      const all = today.mention, shown = all.slice(0, 3);
      return [[...shown.map(m => h("div", {class: "bn", style: "--art:44px"}, badgeArt(m.badge, true), barItem(m.badge.name, m.name))),
        all.length > shown.length ? h("div", {class: "help"}, `and ${all.length - shown.length} more`) : null, h("a", {class: "btn sm", href: "#streaks"}, "Open badges")]];
    }},
};
const barState = {view: "time", since: 0, key: null, tick: null, shown: null, paused: store.get("bar-paused") === "1", hold: false};
// A new view slides in as the old one slides out, or just appears for someone who has asked their computer for less motion.
function slideBar(old, main, back) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) { old.classList.add("leaving"); queueMicrotask(() => old.remove()); return; }
  old.classList.add("leaving"); old.inert = true;
  old.style.animationName = back ? "bar-out-right" : "bar-out-left"; main.style.animationName = back ? "bar-in-left" : "bar-in-right";
  old.addEventListener("animationend", () => old.remove());
}
function drawBar(s, left) {
  const el = $("status"), b = barState, chosen = Object.keys(BAR_VIEWS).filter(k => s.settings["footer_" + k] === "on");
  let views = chosen.filter(k => BAR_VIEWS[k].when(s));
  if (chosen.length && !views.length) views = ["time"];      // e.g. only attendance is chosen, and it isn't needed right now
  const every = +s.settings.footer_seconds;
  if (!views.length) { if (b.key !== "") { b.key = ""; b.shown = null; setKids(el, "Admin"); el.classList.remove("info"); } return; }
  const go = (k, back) => { b.view = k; b.since = Date.now(); b.back = !!back; };
  if (!views.includes(b.view)) go(views[0]);
  else if (every && !b.paused && !b.hold && Date.now() - b.since >= every * 1000) go(views[(views.indexOf(b.view) + 1) % views.length]);
  const v = BAR_VIEWS[b.view], key = JSON.stringify([b.view, views, every, b.paused, v.key(s)]);
  if (key !== b.key) {
    const focused = el.contains(document.activeElement) ? document.activeElement.dataset.k : null;
    b.key = key;
    const [kids, tick] = v.build(s);
    b.tick = tick;
    el.classList.add("info");
    const main = h("div", {class: "bar-main"}, kids), old = b.shown && b.shown !== b.view ? el.querySelector(".bar-main:not(.leaving)") : null;
    b.shown = b.view;
    if (old) slideBar(old, main, b.back);
    setKids(el, h("div", {class: "bar-window"}, old, main), views.length < 2 ? null : h("div", {class: "bar-nav"},
      views.map(k => h("button", {type: "button", class: "bdot" + (k === b.view ? " on" : ""), "data-k": k, "aria-label": BAR_VIEWS[k].label, title: BAR_VIEWS[k].label, "aria-pressed": String(k === b.view),
        onclick: () => { go(k, views.indexOf(k) < views.indexOf(b.view)); drawBar(latest, window.leftNow); }})),
      every ? h("button", {type: "button", class: "bplay" + (b.paused ? " paused" : ""), "data-k": "pause", title: b.paused ? "Play" : "Pause",
        "aria-label": b.paused ? "Play: change views by itself" : "Pause: stay on this view", onclick: () => {
        b.paused = !b.paused; b.since = Date.now(); store.set("bar-paused", b.paused ? "1" : ""); drawBar(latest, window.leftNow);
      }}, h("i")) : null));
    if (focused) { const f = el.querySelector(`[data-k="${focused}"]`); if (f) f.focus(); }
  }
  if (b.tick) b.tick(left);
}
// Hold still while someone is pointing at it or using its buttons from the keyboard.
$("status").addEventListener("mouseenter", () => { barState.hold = true; });
$("status").addEventListener("mouseleave", () => { barState.hold = false; barState.since = Date.now(); });
