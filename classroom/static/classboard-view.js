"use strict";
// Draws the Classboard. Student names and the teacher's words only go into the page as text.
const ENTRY_SECONDS = 5 * 60, POST_SECONDS = 15, SOON_SECONDS = 60 * 60, MOST_SEGMENTS = 60;
// How each style writes the headline, and whether the hall pass card is one solid color.
const STYLES = {classic: {}, mission: {number: true}, circuit: {solid: true}, pixels: {number: true}, signal: {solid: true}};
const root = document.documentElement;
const mk = (tag, cls, ...kids) => { const e = document.createElement(tag); e.className = cls || ""; e.append(...kids.filter(k => k != null)); return e; };
const put = (id, text) => { if ($(id).textContent !== text) $(id).textContent = text; };
const hour = ts => clockText(ts).replace(/\s?[AP]M$/i, "");      // a school day needs no AM or PM
const day = iso => new Date(iso + "T12:00:00");
const NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs, ...kids) { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); e.append(...kids); return e; }
let style = "classic";

// ---------------------------------------------------------------- dot numbers
const DOTS = {0: "01110 10001 10011 10101 11001 10001 01110", 1: "00100 01100 00100 00100 00100 00100 01110", 2: "01110 10001 00001 00010 00100 01000 11111",
  3: "11110 00001 00001 01110 00001 00001 11110", 4: "00010 00110 01010 10010 11111 00010 00010", 5: "11111 10000 11110 00001 00001 10001 01110",
  6: "01110 10000 10000 11110 10001 10001 01110", 7: "11111 00001 00010 00100 01000 01000 01000", 8: "01110 10001 10001 01110 10001 10001 01110",
  9: "01110 10001 10001 01111 00001 00001 01110", ":": "0 1 1 0 1 1 0", "+": "000 000 010 111 010 000 000"};
function dotText(text) {
  const g = svg("g", {fill: "currentColor"});
  let x = 0;
  for (const ch of text) {
    const rows = (DOTS[ch] || DOTS[0]).split(" ");
    rows.forEach((row, r) => [...row].forEach((v, c) => { if (v === "1") g.append(svg("rect", {x: x + c, y: r, width: .86, height: .86, rx: .16})); }));
    x += rows[0].length + 1;
  }
  return svg("svg", {viewBox: `0 0 ${x - 1.14} 6.86`, preserveAspectRatio: "xMinYMid meet"}, g);
}
function setCount(el, text, cls) {
  el.className = "count " + cls;
  if (el.dataset.t === text) return;
  el.dataset.t = text;
  if (style === "pixels") { el.setAttribute("aria-label", text); el.setAttribute("role", "img"); el.replaceChildren(dotText(text)); }
  else el.textContent = text;
}

// ---------------------------------------------------------------- cards
// Fill a card only when what it says changes, then shrink its text until it fits.
const drawn = {};
const layoutKey = () => [root.dataset.theme, style, innerWidth, innerHeight, ...[...document.querySelectorAll(".c")].map(c => c.hidden)].join();
function fill(id, key, build) {
  const box = $(id).querySelector(".in");
  $(id).hidden = !build;
  key = JSON.stringify([key, layoutKey()]);
  if (!build || drawn[id] === key) return;
  drawn[id] = key;
  box.replaceChildren(...build().filter(Boolean));
  const wide = () => box.scrollWidth > box.clientWidth + 1;      // a word that doesn't fit on its line
  box.classList.remove("split");
  for (let f = 1; f >= .55; f -= .05) { box.style.setProperty("--f", f.toFixed(2)); if (!wide() && box.scrollHeight <= box.clientHeight + 4) break; }
  box.classList.toggle("split", wide());
}
document.fonts.ready.then(() => { for (const k in drawn) delete drawn[k]; });      // measured again in the real fonts

function drawPass(s, left, now) {
  const line = s.queue.slice(s.called ? 1 : 0), names = line.slice(0, 3).map(q => q.student).join(", ") + (line.length > 3 ? ` and ${line.length - 3} more` : "");
  const waiting = line.length ? mk("div", "line", mk("div", "text soft", "Waiting"), mk("div", "text", names)) : null;
  const suspended = s.settings.passes_suspended === "on";
  const time = s.out ? fmt(left) : s.called && s.called.expires_at ? fmt(Math.max(0, s.called.expires_at - now)) : null, cls = s.out ? tone(left, s.duration) : "green";
  const count = () => { const c = mk("div"); setCount(c, time, cls); return c; };
  $("pass").dataset.tone = s.out ? {"red over": "over", amber: "warn", green: "go"}[cls] : suspended ? "over" : s.closed ? "off" : "go";
  if (s.out) fill("pass", ["out", s.out.student, names, time.length], () => [mk("div", "name", s.out.student), count(), mk("div", "meter", mk("div")), waiting]);
  else if (suspended) fill("pass", "suspended", () => [mk("div", "huge red", "Suspended"), mk("div", "text", "See your teacher")]);
  else if (s.closed) fill("pass", ["closed", s.closed, names], () => [mk("div", "huge", "Closed"), mk("div", "text", s.closed.opens_at ? `Passes open at ${hour(s.closed.opens_at)}` : closedText(s.closed)), waiting]);
  else if (s.called) fill("pass", ["called", s.called.student, names, time && time.length], () => [mk("div", "name green", s.called.student), mk("div", "text", "Your turn. Scan your ID to start."), time ? count() : null, waiting]);
  else fill("pass", ["free", names], () => [mk("div", "huge green", "Available"), waiting]);
  const el = $("pass").querySelector(".count"), bar = $("pass").querySelector(".meter div");
  if (el && time) setCount(el, time, cls);
  if (bar) bar.style.width = (left < 0 ? 100 : Math.min(100, left / s.duration * 100)) + "%";
}

function when(iso) {
  const days = Math.round((day(iso) - day(info.date)) / 864e5);
  return days === 0 ? "Today" : days < 7 ? day(iso).toLocaleDateString([], {weekday: "short"}) : day(iso).toLocaleDateString([], {month: "short", day: "numeric"});
}

// ---------------------------------------------------------------- the bell schedule
function drawDay(classes, now, on) {
  const el = $("day");
  el.hidden = !classes.length;
  if (!classes.length) return;
  const first = classes[0].start, span = Math.max(...classes.map(c => c.end)) - first;
  const key = JSON.stringify([classes, classes.map(c => c.end <= now), on && on.start]);      // on: meeting now, or being walked to
  if (drawn.day !== key) {
    drawn.day = key;
    el.replaceChildren(...classes.map(c => {
      const li = mk("li", c === on ? "on" : c.end <= now ? "past" : "", mk("b", "", c.name), mk("span", "", hour(c.start)), c === on ? mk("i") : null);
      li.style.setProperty("--l", 100 * (c.start - first) / span + "%");
      li.style.setProperty("--w", `calc(${100 * (c.end - c.start) / span}% - ${c.end - first < span ? ".4rem" : "0rem"})`);
      if (c === on) li.setAttribute("aria-current", "time");
      return li;
    }));
  }
  const bar = el.querySelector("i");
  if (bar) bar.style.width = Math.max(0, 100 * (now - on.start) / (on.end - on.start)) + "%";
}

// ---------------------------------------------------------------- the headline and its picture
/** What is happening: {name, left, big, unit, caption} for the headline; total and mins (left) for the picture. */
function moment(classes, now) {
  const on = classes.find(c => c.start <= now && now < c.end), next = classes.find(c => c.start > now), mins = t => Math.max(1, Math.ceil((t - now) / 60));
  if (on) return {on, next, name: on.name, left: `${mins(on.end)} min left`, big: String(mins(on.end)), unit: "min left",
    caption: `${mins(on.end) === 1 ? "minute" : "minutes"} left in ${on.name}`, mins: mins(on.end), total: Math.round((on.end - on.start) / 60)};
  if (next && next.start - now <= SOON_SECONDS) {
    const before = classes.filter(c => c.end <= now).pop(), n = mins(next.start);
    return {on, next, name: next.name, left: `starts in ${n} min`, big: String(n), unit: "min until class", caption: `${n === 1 ? "minute" : "minutes"} until ${next.name}`,
      mins: n, total: Math.max(n, before ? Math.min(60, Math.round((next.start - before.end) / 60)) : 60)};
  }
  if (next) return {on, next, name: next.name, left: `starts at ${hour(next.start)}`, big: hour(next.start), unit: "start time", caption: `is when ${next.name} starts`, mins: 0, total: 50};
  const none = classes.length ? "No more classes today" : "No classes today";
  return {on, next, name: none, left: "", big: "", unit: "", caption: none, mins: 0, total: 50};
}
function drawHero(m) {
  const number = STYLES[style].number, h1 = document.querySelector("h1");
  put("what", style === "pixels" ? m.caption : m.name); put("big", number ? m.big : m.left); put("unit", style === "mission" ? m.unit : "");
  h1.classList.toggle("plain", !m.big);
  $("big").classList.toggle("long", m.big.length > 2);
  if (number) h1.setAttribute("aria-label", `${m.name} ${m.left}`); else h1.removeAttribute("aria-label");
  const key = [style, m.big, m.mins, m.total].join();
  if (drawn.viz === key) return;
  drawn.viz = key;
  // One segment a minute. A very long class shares them out.
  const n = Math.min(m.total, MOST_SEGMENTS), lit = Math.ceil(m.mins / m.total * n), VIZ = {mission: ring, pixels: squares, signal: bars};
  $("viz").replaceChildren(...(VIZ[style] ? VIZ[style](n, n - lit, m) : []));
}
function ring(n, gone) {
  const at = (r, a) => `${(366 + r * Math.sin(a)).toFixed(1)} ${(366 - r * Math.cos(a)).toFixed(1)}`, turn = 2 * Math.PI / n;
  return [svg("svg", {viewBox: "0 0 732 732"},
    svg("circle", {cx: 366, cy: 366, r: 366, fill: "var(--bg)"}), svg("circle", {cx: 366, cy: 366, r: 356, fill: "none", stroke: "var(--border)", "stroke-width": 3, "stroke-dasharray": "2 14"}),
    ...Array.from({length: n}, (_, i) => { const a = turn * i + .018, b = turn * (i + 1) - .018; return svg("path", {d: `M${at(330, a)} A330 330 0 0 1 ${at(330, b)} L${at(262, b)} A262 262 0 0 0 ${at(262, a)} Z`, fill: i < gone ? "var(--panel2)" : "var(--green)"}); }),
    svg("circle", {cx: 366, cy: 366, r: 240, fill: "var(--panel)"}))];
}
function squares(n, gone, m) {
  if (!m.big) return [];
  const rows = Math.ceil(n / 10);
  return [dotText(m.big), m.mins ? svg("svg", {viewBox: `0 0 ${Math.min(n, 10) * 51 - 9} ${Math.max(rows, 3) * 59 - 9}`, preserveAspectRatio: "xMaxYMid meet"},
    ...Array.from({length: n}, (_, i) => svg("rect", {x: i % 10 * 51, y: Math.floor(i / 10) * 59, width: 42, height: 50, rx: 7, fill: i < gone ? "var(--gone)" : "var(--ink)"}))) : mk("span")];
}
function bars(n, gone, m) {
  const w = 1808 / n;
  return [svg("svg", {viewBox: "0 0 1808 256", preserveAspectRatio: "none"}, ...Array.from({length: n}, (_, i) => {
    const h = Math.max(34, .74 * (110 + 70 * Math.sin(i * .42) + 45 * Math.sin(i * .95 + 1) + 26 * Math.sin(i * 2.1))), now = m.mins && i === gone, box = {x: i * w, width: w * .72, rx: 4};
    return svg("g", {}, svg("rect", {...box, y: 196 - h, height: h, fill: i < gone ? "var(--panel2)" : now ? "#ffffff" : "var(--green)"}), svg("rect", {...box, y: 204, height: h * .26, fill: i < gone ? "var(--mirror-off)" : now ? "#7d8f98" : "var(--mirror)"}));
  }))];
}
/** Circuit board: the trace, a pad where each class starts, and the wires from now to the cards. Drawn from where things are on the page. */
function drawWires(classes, now) {
  const el = $("wires");
  if (style !== "circuit") { if (el.firstChild) el.replaceChildren(); drawn.wires = ""; return; }
  const o = $("stage").getBoundingClientRect(), d = $("day").getBoundingClientRect(), r = o.width && parseFloat(getComputedStyle(root).fontSize);
  const first = classes.length && classes[0].start, last = classes.length && Math.max(...classes.map(c => c.end));
  const x = classes.length ? Math.round(d.left + d.width * Math.min(1, Math.max(0, (now - first) / (last - first)))) : 0;
  const key = [x, layoutKey(), classes.map(c => c.start), classes.map(c => c.start <= now)].join();
  if (drawn.wires === key) return;
  drawn.wires = key;
  const y = d.top - o.top + 1.2 * r, dim = "var(--trace)", line = (path, stroke, w) => svg("path", {d: path, fill: "none", stroke, "stroke-width": w * r});
  const kids = [[73.75, "v3.75 l3.75 3.75 h16.25 l3.1 3.1 h40"], [81.25, "v1.9 l3.1 3.1 h16.25 l3.75 3.75 h30"], [88.75, "l3.75 3.75 h12.5 l4.4 4.4 h30"]].map(([a, p]) =>
    line(`M${a * r} 0 ` + p.replace(/-?[\d.]+/g, v => (v * r).toFixed(1)), dim, .44));
  for (const [a, b] of [[106.2, 7.3], [110.6, 5.2]]) kids.push(svg("circle", {cx: a * r, cy: b * r, r: .8 * r, fill: "var(--bg)", stroke: "var(--pad)", "stroke-width": .44 * r}));
  if (classes.length) {
    const tops = [...document.querySelectorAll(".c:not([hidden])")].map(c => c.getBoundingClientRect()), top = tops.length ? tops[0].top - o.top - 1.4 * r : 0, bus = d.bottom - o.top + .5 * r;
    for (const c of tops) {
      const to = c.left + c.width / 2, k = Math.sign(to - x) * Math.min(1.8 * r, Math.abs(to - x) / 2);
      kids.push(line(`M${x} ${y} V${bus - Math.abs(k)} L${x + k} ${bus} H${to - k} L${to} ${bus + Math.abs(k)} V${top}`, "var(--mid)", .5));
    }
    kids.push(line(`M0 ${y} H${d.right}`, "var(--border)", 1), line(`M0 ${y} H${x}`, "var(--green)", 1));
    for (const c of classes) {
      const on = c.start <= now, s = 2.5 * r, cx = d.left + d.width * (c.start - first) / (last - first) + s / 2;
      kids.push(svg("rect", {x: cx - s / 2, y: y - s / 2, width: s, height: s, fill: on ? "var(--green)" : "var(--bg)", stroke: on ? "var(--green)" : "#ffffff", "stroke-width": .44 * r}));
    }
    kids.push(svg("circle", {cx: x, cy: y, r: 2.2 * r, fill: "var(--mid)", "fill-opacity": .6}), svg("circle", {cx: x, cy: y, r: 1.3 * r, fill: "#ffffff"}));
  }
  el.replaceChildren(...kids);
}

// ---------------------------------------------------------------- putting it together
// The schedule and the teacher's content are fetched when the server says they changed, and on a new day.
let info = null, have = "", asking = false;
async function refresh(key) {
  if (asking || have === key) return;
  asking = true;
  try { const r = await fetch("/api/classboard"); if (r.ok) { info = await r.json(); have = key; } } catch (e) {}
  setTimeout(() => { asking = false; }, 1000);
}
function setStyle(s) {
  const want = s.settings.theme === "memphis" ? "classic" : s.settings.classboard_style;
  style = STYLES[want] ? want : "classic";
  root.dataset.style = style;
  root.classList.toggle("tech", style !== "classic"); root.classList.toggle("solid", !!STYLES[style].solid);
}

connect((s, left) => {
  const now = Date.now() / 1000 + (window.srvOffset || 0), today = new Date(now * 1000);
  setStyle(s);
  refresh([s.classboard_version, s.attendance_version, today.toDateString()].join());
  put("time", hour(now));
  put("date", today.toLocaleDateString([], {weekday: "long", month: "short", day: "numeric"}));
  const g = s.class_goal;
  $("goal").hidden = !g;
  if (g) { put("goal", `${g.percent}% on time this week`); $("goal").classList.toggle("met", g.percent >= g.target); }
  if (!info) return;

  const classes = info.classes, m = moment(classes, now), {on, next} = m;
  drawHero(m);
  drawDay(classes, now, on || (next && now >= next.opens ? next : null));

  const entering = info.entry.length && (on ? now < on.start + ENTRY_SECONDS : next && now >= next.opens);
  const posts = info.posts, n = posts.length ? Math.floor(now / POST_SECONDS) % posts.length : 0;
  // Which cards are there is settled first, because it sets how wide each one is.
  $("pass").hidden = !passOn(s); $("coming").hidden = !entering && !info.events.length; $("news").hidden = !posts.length;
  if (passOn(s)) drawPass(s, left, now);
  put("comingTitle", entering ? "As you come in" : "Coming up");
  fill("coming", entering ? info.entry : info.events, entering
    ? () => [mk("div", "rows steps", ...info.entry.flatMap((t, i) => [mk("b", "", String(i + 1)), mk("span", "", t)]))]
    : info.events.length ? () => [mk("div", "rows", ...info.events.flatMap(e => [mk("b", "", when(e.date)), mk("span", "", e.text)]))] : null);
  if (posts.length) put("newsTitle", posts[n].from ? `From ${posts[n].from}` : "Announcements");
  fill("news", [posts, n], posts.length ? () => [mk("div", "name", posts[n].title), posts[n].text ? mk("div", "text", posts[n].text) : null,
    posts.length > 1 ? mk("div", "dots", ...posts.map((_, i) => mk("i", i === n ? "on" : ""))) : null] : null);
  drawWires(classes, now);
});
// Students would trust a frozen countdown, so say when the server is gone.
let missed = 0;
setInterval(async () => { try { await fetch("/api/classboard"); missed = 0; } catch (e) { missed++; } $("lost").hidden = missed < 2; }, 10000);
