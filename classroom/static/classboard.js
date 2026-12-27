"use strict";
// Admin → Classboard: the look of the Classboard (classboard.html) and what the teacher puts on it.
views.classboard = async alive => {
  const view = $("view"), events = card("Calendar"), posts = card("Announcements"), entry = card("As students come in");
  const eBody = h("div", {class: "body"}), pBody = h("div", {class: "body"}), sBody = h("div", {class: "body"}), msg = h("div", {class: "help grow", role: "status"});
  events.append(eBody); posts.append(pBody); entry.append(sBody);
  // The look applies at once, like the choices in Settings. The thumbnails are drawn in the theme's colors (see admin.css).
  const thumb = inner => { const s = h("div", {class: "prev"}); s.innerHTML = `<svg viewBox="0 0 92 52" width="92" height="52" aria-hidden="true"><rect width="92" height="52" rx="3" fill="var(--th-bg)"/><rect width="92" height="7" fill="var(--th-bar)"/>${inner}</svg>`; return s; };
  const G = "var(--th-main)", S = "var(--th-card)", box = (x, y, w, t, c) => `<rect x="${x}" y="${y}" width="${w}" height="${t}" fill="${c}"/>`;
  const STYLES = [
    ["classic", "Classic", "Three cards below the bell schedule", thumb(box(4, 10, 36, 7, G) + [4, 26, 48, 70].map((x, i) => box(x, 20, 18, 7, i === 1 ? G : S)).join("") + [4, 33, 62].map(x => box(x, 31, 26, 18, S)).join(""))],
    ["mission", "Mission control", "A ring counts down the minutes", thumb(box(4, 11, 22, 27, S) + box(66, 11, 22, 12, S) + box(66, 26, 22, 12, S) + `<circle cx="46" cy="24.5" r="11" fill="none" stroke="${G}" stroke-width="4" stroke-dasharray="2 1"/>` + [4, 26, 48, 70].map((x, i) => box(x, 42, 18, 7, i === 1 ? G : S)).join(""))],
    ["circuit", "Circuit board", "The bell schedule is a lit trace", thumb(box(4, 10, 36, 7, G) + box(0, 22, 92, 2, S) + box(0, 22, 40, 2, G) + '<circle cx="40" cy="23" r="3" fill="#fff"/>' + box(4, 32, 24, 17, G) + box(34, 32, 24, 17, S) + box(64, 32, 24, 17, S))],
    ["pixels", "Pixel blocks", "Blocks of color with dot numbers", thumb(box(0, 7, 60, 21, G) + box(60, 7, 32, 21, "#fff") + [0, 1, 2, 3, 4, 5].map(i => box(30 + i % 3 * 8, 11 + (i > 2 ? 8 : 0), 6, 6, "var(--th-bg)")).join("") + box(0, 34, 40, 18, S) + box(40, 34, 52, 18, "var(--th-deep)"))],
    ["signal", "Signal", "A bar for every minute of class", thumb([5, 9, 12, 8, 4, 6, 11, 14, 10, 6, 4, 8, 12, 9].map((t, i) => box(4 + i * 6.1, 25 - t, 4, t, i < 5 ? S : G)).join("") + box(4, 32, 26, 17, G) + box(33, 32, 26, 17, S) + box(62, 32, 26, 17, "#fff"))]];
  const looks = card("Style"), memphis = h("div", {class: "help", hidden: true, style: "margin-top:12px"}, "The Memphis theme uses the Classic style. Select another theme in Settings to use the others.");
  const picks = STYLES.map(([key, title, text, pic]) => h("button", {class: "opt", type: "button", "aria-pressed": "false", "data-v": key, onclick: async () => {
    try { await api("/api/admin/settings", {method: "PUT", body: {classboard_style: key}}); } catch (e) { say(errText(e), "var(--over)"); } }}, pic, h("div", null, h("b", null, title), h("small", null, text))));
  looks.append(h("div", {class: "body"}, h("div", {class: "opts"}, picks), memphis));
  current.onState = s => {
    const only = s.settings.theme === "memphis", chosen = only ? "classic" : s.settings.classboard_style;
    memphis.hidden = !only;
    picks.forEach(p => { const on = p.dataset.v === chosen; p.classList.toggle("on", on); p.setAttribute("aria-pressed", on); p.disabled = only && !on; p.classList.toggle("disabled", p.disabled); });
  };
  // Posts from the teacher's website. Saved by its own button, because it goes and looks at the site.
  const site = card(["Website posts", ...info("Website posts", "This option displays the newest posts from a class website alongside the announcements. It requires internet access on the computer that runs the server, and a website that publishes a feed (RSS or Atom), as most do. The website is checked every 15 minutes, and the last posts are kept if the connection is lost. Only text is displayed; pictures are not.")]), on = h("input", {type: "checkbox"}), address = h("input", {class: "grow", type: "url", "aria-label": "Website address", placeholder: "www.example.com", maxlength: 500});
  const count = h("select", {"aria-label": "How many posts"}, [1, 2, 3, 4, 5].map(n => h("option", {value: n}, n === 1 ? "Newest post" : `Newest ${n} posts`))), state = h("div", {class: "help", role: "status", style: "margin-top:12px"});
  const showSite = f => {
    on.checked = f.on; address.value = f.address; count.value = f.count;
    state.style.color = f.on && f.error ? "var(--over)" : "";
    const have = f.posts.length ? `${plural(f.posts.length, "post")} saved from ${f.title || f.address}, last read ${dstr(f.checked) === isoDay(new Date()) ? "today" : longDate(dstr(f.checked))} at ${clockText(f.checked)}.` : "";
    state.textContent = !f.on ? "Off. The Classboard displays only the announcements entered here." : [f.error, have].filter(Boolean).join(" ") || "No posts were found.";
  };
  const connectSite = btn("Save and check", async () => {
    connectSite.disabled = true; state.style.color = ""; state.textContent = "Checking the website…";
    try { showSite(await api("/api/admin/feed", {method: "PUT", body: {on: on.checked, address: address.value, count: +count.value}})); }
    catch (e) { state.style.color = "var(--over)"; state.textContent = errText(e); }
    connectSite.disabled = false;
  }, "primary");
  site.append(h("div", {class: "body"}, h("div", {class: "checks"}, h("label", null, on, h("span", null, "Display posts from a website"))), h("div", {class: "row"}, address, count, connectSite), state));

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
  view.append(pageHead("Classboard", "The Classboard is intended for a large screen that the entire class can see. It displays the bell schedule, the hall pass, and the content entered here. Entry steps replace the calendar from passing time until five minutes after the bell. Multiple announcements will rotate. The page does not require a password; do not enter student information.",
    h("a", {class: "btn sm", href: "classboard.html", target: "_blank", style: "text-decoration:none"}, "Open the Classboard")),
    looks, events, posts, site, entry, h("div", {class: "savebar"}, msg, undo, save));
  const [r, f] = await Promise.all([api("/api/admin/board"), api("/api/admin/feed")]);
  if (alive()) { take(r); showSite(f); }
};
