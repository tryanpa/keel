"use strict";
// Admin → Dashboard: what the teacher puts on the classroom dashboard (dashboard.html).
views.dashboard = async alive => {
  const view = $("view"), events = card("Calendar"), posts = card("Announcements"), entry = card("As students come in");
  const eBody = h("div", {class: "body"}), pBody = h("div", {class: "body"}), sBody = h("div", {class: "body"}), msg = h("div", {class: "help grow", role: "status"});
  events.append(eBody); posts.append(pBody); entry.append(sBody);
  let d, dirty = false;
  const say = (text, color) => { msg.style.color = color || ""; msg.textContent = text; };
  const take = r => { d = r; dirty = false; say(""); draw(); };
  const touch = () => { dirty = true; say("Not saved yet"); save.disabled = undo.disabled = false; };
  const change = fn => { fn(); touch(); draw(); };
  const attempt = async fn => { try { take(await fn()); return true; } catch (e) { say(errText(e), "var(--over)"); return false; } };
  const save = btn("Save changes", async () => {
    if (await attempt(() => api("/api/admin/board", {method: "PUT", body: {events: d.events, posts: d.posts, entry: d.entry}}))) say("Saved", "var(--green)");
  }, "primary");
  const undo = btn("Undo changes", () => attempt(() => api("/api/admin/board")));
  const cell = (obj, key, label, props) => h("input", {...props, "aria-label": label, value: obj[key], oninput: e => { obj[key] = e.target.value; touch(); }});
  const remove = (list, i) => btn("Remove", () => change(() => list.splice(i, 1)), "sm danger");
  const lines = (list, draw1, none) => h("div", {style: "display:flex;flex-direction:column;gap:12px;margin-bottom:14px"}, list.length ? list.map(draw1) : h("div", {class: "help"}, none));
  function draw() {
    save.disabled = undo.disabled = !dirty;
    setKids(eBody, lines(d.events, (e, i) => h("div", {class: "row"}, cell(e, "date", "Date", {type: "date"}),
      cell(e, "text", "Description", {class: "grow", maxlength: 45, placeholder: "Quiz: chapter 4"}), remove(d.events, i)), "No calendar items."),
      btn("Add an item", () => change(() => d.events.push({date: d.today, text: ""})), "sm"));
    setKids(pBody, lines(d.posts, (p, i) => h("div", {class: "row"}, cell(p, "title", "Title", {maxlength: 80, placeholder: "Title", style: "flex:1 1 220px"}),
      cell(p, "text", "Details", {maxlength: 200, placeholder: "Details (optional)", style: "flex:2 1 320px"}),
      h("label", {class: "row help"}, "Last day", cell(p, "until", "Last day (optional)", {type: "date"})),
      p.until && p.until < d.today ? badge("Ended") : null, remove(d.posts, i)), "No announcements."),
      d.posts.length < 10 ? btn("Add an announcement", () => change(() => d.posts.push({title: "", text: "", until: ""})), "sm") : null);
    setKids(sBody, lines(d.entry, (s, i) => h("div", {class: "row"}, h("b", {class: "mono"}, i + 1),
      cell(d.entry, i, `Step ${i + 1}`, {class: "grow", maxlength: 60, placeholder: "Take your seat"}), remove(d.entry, i)), "No steps. The calendar stays up instead."),
      d.entry.length < 5 ? btn("Add a step", () => change(() => d.entry.push("")), "sm") : null);
  }
  view.append(pageHead("Dashboard", "The classroom dashboard is intended for a large screen that the entire class can see. It displays the bell schedule, the hall pass, and the content entered here. Entry steps replace the calendar from passing time until five minutes after the bell. Multiple announcements will rotate. The page does not require a password; do not enter student information.",
    h("a", {class: "btn sm", href: "dashboard.html", target: "_blank", style: "text-decoration:none"}, "Open the dashboard")),
    events, posts, entry, h("div", {class: "savebar"}, msg, undo, save));
  const r = await api("/api/admin/board");
  if (alive()) take(r);
};
