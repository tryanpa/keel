"use strict";
// Badge art and the calendar of days, shared by the kiosk and the admin pages. Colours come from the theme (see theme.css).
// Names and texts are put in as text, never as HTML.

// One outline for each kind of badge: on time in a row, on time altogether, back on time with the pass.
const BADGE_SHAPES = {
  streak: "M50 4 L62 13 L77 11 L82 25 L95 33 L91 48 L97 62 L85 71 L82 86 L67 86 L56 96 L44 96 L33 86 L18 86 L15 71 L3 62 L9 48 L5 33 L18 25 L23 11 L38 13 Z",
  total: "M50 4 L90 20 V52 C90 74 72 88 50 96 C28 88 10 74 10 52 V20 Z",
  pass: "M50 4 L96 50 L50 96 L4 50 Z",
};
function badgeArt(b, earned) {
  const NS = "http://www.w3.org/2000/svg", mk = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
  const kind = b.procedure === "hall_pass" ? "pass" : b.kind;
  const svg = mk("svg", {viewBox: "0 0 100 100", class: `art ${kind}${earned ? "" : " locked"}`, "aria-hidden": "true"});
  const n = mk("text", {x: 50, y: 51, "text-anchor": "middle", "dominant-baseline": "central", "font-size": b.need > 99 ? 28 : 36});
  n.textContent = b.need;
  svg.append(mk("path", {d: BADGE_SHAPES[kind], "stroke-linejoin": "round"}), n);
  return svg;
}

// A calendar like GitHub's: one column per week, oldest first, filled on the days that counted. Days that didn't count all
// look the same, whatever the reason. Weekends appear only when something counted on one.
function dayGrid(days, today, weeks) {
  const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const have = new Set(days), end = new Date(today + "T12:00:00"), start = new Date(end);
  start.setDate(end.getDate() - (end.getDay() + 6) % 7 - 7 * (weeks - 1));      // the Monday of the first week
  const weekend = days.some(d => d >= iso(start) && [0, 6].includes(new Date(d + "T12:00:00").getDay()));
  const box = document.createElement("div"), grid = document.createElement("div"), rows = weekend ? 7 : 5;
  let shown = 0, month = -1;
  box.className = "daygrid"; grid.className = "dg"; grid.style.gridTemplateRows = `auto repeat(${rows}, 1fr)`;
  grid.style.gridTemplateColumns = `repeat(${weeks}, 1fr)`;
  for (let w = 0; w < weeks; w++) {
    for (let r = 0; r < rows; r++) {
      const d = new Date(start); d.setDate(start.getDate() + 7 * w + r);
      if (!r) {
        const m = document.createElement("span");
        if (d.getMonth() !== month && w < weeks - 1) { m.textContent = d.toLocaleDateString([], {month: "short"}); month = d.getMonth(); }
        grid.append(Object.assign(m, {className: "dm"})); m.style.gridArea = `1 / ${w + 1}`;
      }
      const c = document.createElement("i"), day = iso(d);
      c.className = have.has(day) ? "on" : day > today ? "later" : ""; c.style.gridArea = `${r + 2} / ${w + 1}`;
      c.title = d.toLocaleDateString([], {weekday: "short", month: "short", day: "numeric"});
      if (have.has(day)) shown++;
      grid.append(c);
    }
  }
  box.setAttribute("role", "img"); box.setAttribute("aria-label", `${shown} days in the last ${weeks} weeks`);
  box.append(grid);
  return box;
}
// What the filled squares mean: the grid shows attendance, or the pass when attendance is off.
const gridLabel = card => card.procedures.attendance ? "Days on time" : "Days back on time";
