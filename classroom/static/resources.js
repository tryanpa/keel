"use strict";
// The Resources and Checkout Log pages of the admin app.
// Same rule as admin.js: every value goes into the page as text, never as HTML.

const DUE = [["class", "End of class"], ["day", "End of the day"], ["1", "After 1 day"], ["2", "After 2 days"], ["7", "After 1 week"], ["14", "After 2 weeks"], ["30", "After 30 days"]];
const dueName = d => (DUE.find(x => x[0] === d) || [d, `After ${d} days`])[1];
const dueSelect = value => h("select", {"aria-label": "Due back"}, (DUE.some(x => x[0] === value) ? DUE : [...DUE, [value, dueName(value)]]).map(([v, t]) => h("option", {value: v, selected: v === value}, t)));
// Midnight is the end of the day before, so it is shown as that day.
const dueWhen = ts => {
  const d = new Date(ts * 1000), midnight = !d.getHours() && !d.getMinutes(), day = isoDay(new Date(ts * 1000 - 1000));
  return midnight ? (day === isoDay(new Date()) ? "Today" : shortDate(day)) : (day === isoDay(new Date()) ? "" : shortDate(day) + ", ") + clockText(ts);
};
const field = (label, el, hint) => h("label", {class: "field"}, h("span", null, label), el, hint ? h("div", {class: "help", style: "max-width:260px"}, hint) : null);
const lines = text => text.split(/[\r\n]+/).map(x => x.trim()).filter(Boolean);
const labelsUrl = id => "labels.html" + (id ? "?resource=" + id : "");

views.resources = async alive => {
  const view = $("view"), body = h("div"), counts = h("div", {class: "counts"}), one = h("div"), formBox = h("div"), msg = h("div", {role: "status"});
  let list = [], openId = null, version = null, timer = null;
  const say = (text, bad) => { msg.className = bad ? "errbox toast" : "okbox toast"; msg.textContent = text; msg.hidden = false; clearTimeout(timer); timer = setTimeout(() => { msg.hidden = true; }, bad ? 8000 : 3000); };
  msg.hidden = true;
  async function load() { const r = await api("/api/admin/resources"); if (!alive()) return; list = r.resources; draw(); }
  // One change: send it, say so, and show the page as it is now.
  async function act(path, opts, done) { try { const r = await api(path, opts); if (done) say(done); await load(); return r || true; } catch (e) { say(errText(e), true); return null; } }

  // ---- add one, or a list
  let kind = "numbered";
  const KINDS = [["numbered", "Number them for me", "Each item gets an ID such as CALC-01 and a label to print. For calculators, headphones and tablets"],
    ["own", "Use barcodes they have", "Scan the barcode already on each item. For textbooks and items with an asset tag"],
    ["counted", "Only count them", "No item IDs, only how many are out. One barcode is kept at the kiosk. For rulers and markers"]];
  function closeForm() { formBox.replaceChildren(); }
  function kindPicker(kinds, onPick) {
    const opts = h("div", {class: "opts", role: "radiogroup", "aria-label": "How the items are identified"});
    const paint = () => opts.querySelectorAll(".opt").forEach(o => { o.classList.toggle("on", o.dataset.v === kind); o.setAttribute("aria-checked", o.dataset.v === kind); });
    kinds.forEach(([v, t, sub]) => {
      const pick = () => { kind = v; paint(); onPick(); };
      opts.append(h("div", {class: "opt", role: "radio", tabindex: "0", "data-v": v, onclick: pick, onkeydown: e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } }}, h("div", null, h("b", null, t), h("small", null, sub))));
    });
    paint();
    return opts;
  }
  function openAdd() {
    openId = null; drawOne();
    const name = h("input", {maxlength: 60, placeholder: "e.g. Calculator", "aria-label": "Name"}), count = h("input", {type: "number", min: 1, max: 500, value: 30, "aria-label": "How many"});
    const prefix = h("input", {maxlength: 10, size: 10, placeholder: "Automatic", "aria-label": "IDs start with"}), codes = h("textarea", {"aria-label": "Barcodes, one per line", spellcheck: "false"}), due = dueSelect("class");
    const howMany = field("How many", count), starts = field("IDs start with", prefix, "Letters and numbers, such as CALC. Left blank, it is taken from the name."), scanned = field("Barcodes, one per line", codes, "Click here, then scan each item once.");
    scanned.style.flex = "1 1 320px";
    const paint = () => { howMany.hidden = kind === "own"; starts.hidden = kind !== "numbered"; scanned.hidden = kind !== "own"; };
    const save = btn("Add resource", async () => {
      save.disabled = true;
      const r = await act("/api/admin/resources", {method: "POST", body: {name: name.value, kind, count: Math.trunc(+count.value) || 0, due: due.value, prefix: prefix.value, codes: lines(codes.value)}}, `Added ${name.value.trim()}.`);
      save.disabled = false;
      if (r) { closeForm(); openId = kind === "own" ? null : r.id; drawOne(); }
    }, "primary");
    const c = card("Add a resource", btn("Close", closeForm, "sm"));
    c.append(h("div", {class: "body"}, kindPicker(KINDS, paint), h("div", {class: "resform"}, field("Name", name), howMany, starts, field("Due back", due), scanned), h("div", {class: "row", style: "margin-top:18px"}, save)));
    paint(); formBox.replaceChildren(c); name.focus();
  }
  function openList() {
    openId = null; drawOne();
    if (kind === "own") kind = "numbered";
    const text = h("textarea", {"aria-label": "List of resources", spellcheck: "false", placeholder: "Calculator, 30\nHeadphones, 12, day\nNovel set, 28, 14"});
    const save = btn("Add these", async () => { save.disabled = true; const r = await act("/api/admin/resources/list", {method: "POST", body: {text: text.value, kind}}); save.disabled = false; if (r) { say(`Added ${plural(r.added, "resource")}.`); closeForm(); } }, "primary");
    const c = card("Paste a list", btn("Close", closeForm, "sm"));
    c.append(h("div", {class: "body"}, kindPicker(KINDS.filter(k => k[0] !== "own"), () => {}), h("div", {class: "resform", style: "display:block"}, text),
      h("div", {class: "help", style: "margin:8px 0 16px"}, "One resource per line: name, how many, and when it is due back. Due back can be class, day, or a number of days; left out, it is the end of class. Columns copied from a spreadsheet work too."), save));
    formBox.replaceChildren(c); text.focus();
  }

  // ---- the list
  const idsText = r => r.kind === "counted" ? "Counted" : !r.items.length ? "—" : r.items.length === 1 ? r.items[0].code : `${r.items[0].code} to ${r.items[r.items.length - 1].code}`;
  function holders(r) {
    const late = r.out.filter(x => x.late).length, names = r.out.slice(0, 3).map(x => x.name).join(", ");
    return [r.out.length ? names + (r.out.length > 3 ? ` and ${r.out.length - 3} more` : "") : "—", late ? [" ", badge(`${late} late`, "over")] : null];
  }
  function draw() {
    const out = list.flatMap(r => r.out), late = out.filter(x => x.late).length, lost = list.flatMap(r => r.items).filter(i => i.lost).length;
    setKids(counts, h("span", null, h("b", null, list.length), " resources"), h("span", null, h("b", null, out.length), " out"),
      late ? h("span", null, h("b", {class: "red"}, late), " late") : null, lost ? h("span", null, h("b", null, lost), " lost") : null);
    setKids(body, list.length ? h("div", {class: "scroll", style: "max-height:none"}, table([{label: "Resource"}, {label: "IDs"}, {label: "Here", num: true}, {label: "Out with"}, {label: "Due back"}, {label: ""}], list.map(r => h("tr", null,
      h("td", {class: "name"}, r.name), h("td", {class: "mono"}, idsText(r)), h("td", {class: "num"}, `${Math.max(0, r.total - r.out.length)} of ${r.total}`), h("td", null, holders(r)), h("td", null, dueName(r.due)),
      h("td", {class: "num"}, btn(openId === r.id ? "Close" : "Open", () => { openId = openId === r.id ? null : r.id; closeForm(); draw(); if (openId) one.scrollIntoView({block: "nearest"}); }, "sm"))))))
      : empty("No resources yet. Press Add resource to begin."));
    drawOne();
  }

  // ---- one resource: who has it, its items, and changes to it
  let drawn = null;
  function drawOne() {
    const r = list.find(x => x.id === openId);
    if (!r) { drawn = null; return one.replaceChildren(); }
    const key = JSON.stringify(r);
    if (key === drawn) return;         // keep what is half typed
    drawn = key;
    const url = `/api/admin/resources/${r.id}`, parts = [];
    const c = card(r.name, r.kind === "own" ? null : h("a", {class: "btn sm", href: labelsUrl(r.id), target: "_blank", style: "text-decoration:none"}, r.kind === "counted" ? "Print barcode" : "Print labels"),
      btn("Close", () => { openId = null; draw(); }, "sm"));
    if (r.out.length) parts.push(table([{label: "Out with"}, {label: "Item"}, {label: "Period"}, {label: "Since"}, {label: "Due"}, {label: ""}], r.out.map(x => h("tr", null, h("td", {class: "name"}, x.name), h("td", null, x.item), h("td", null, "Period " + x.period),
      h("td", {class: "mono"}, dstr(x.out_at) + " " + clockText(x.out_at)), h("td", null, dueWhen(x.due_at), x.late ? [" ", badge("Late", "over")] : null),
      h("td", {class: "num"}, btn("Mark returned", () => act("/api/admin/checkouts/return", {method: "POST", body: {ids: [x.id]}}, `${x.item} is marked returned.`), "sm"))))));
    const name = h("input", {value: r.name, maxlength: 60, "aria-label": "Name"}), due = dueSelect(r.due), total = r.kind === "counted" ? h("input", {type: "number", min: 1, max: 500, value: r.total, "aria-label": "How many"}) : null;
    const more = r.kind === "numbered" ? h("input", {type: "number", min: 1, max: 500, value: 1, "aria-label": "Items to add"}) : r.kind === "own" ? h("textarea", {"aria-label": "Barcodes to add, one per line", spellcheck: "false"}) : null;
    parts.push(h("div", {class: "body"}, h("div", {class: "resform", style: "margin-top:0;align-items:flex-end"}, field("Name", name), field("Due back", due), total ? field("How many", total) : null,
      btn("Save", () => act(url, {method: "PUT", body: {name: name.value, due: due.value, total: total ? Math.trunc(+total.value) || 0 : undefined}}, "Saved"), "primary"),
      btn("Remove resource", async () => { if (confirm(`Remove ${r.name}${r.items.length ? ` and its ${plural(r.items.length, "item")}` : ""}? The checkout log is kept.`) && await act(url, {method: "DELETE"}, `Removed ${r.name}.`)) { openId = null; draw(); } }, "danger")),
      more ? h("div", {class: "resform", style: "align-items:flex-end"}, field(r.kind === "own" ? "Barcodes to add, one per line" : "Add more items", more),
        btn("Add items", () => act(url + "/items", {method: "POST", body: r.kind === "own" ? {codes: lines(more.value)} : {count: Math.trunc(+more.value) || 0}}, "Items added"))) : null));
    if (r.items.length) {
      const out = new Map(r.out.map(x => [x.item_id, x]));
      parts.push(h("div", {class: "scroll", style: "max-height:420px"}, table([{label: "Item"}, {label: "Status"}, {label: "Last with"}, {label: ""}], r.items.map(i => {
        const loan = out.get(i.id), at = `/api/admin/resources/items/${i.id}`;
        return h("tr", null, h("td", {class: "mono"}, i.code), h("td", null, i.lost ? badge("Lost", "over") : loan ? badge("Out", "out") : badge("Here", "ok")),
          h("td", null, i.last ? `${i.last.name}, period ${i.last.period}` : "—", i.last ? h("small", null, `${dstr(i.last.out_at)} ${clockText(i.last.out_at)}`) : null),
          h("td", {class: "num"}, btn(i.lost ? "Found" : "Mark lost", () => act(at + "/lost", {method: "POST", body: {lost: !i.lost}}, i.lost ? `${i.code} is back in use.` : `${i.code} is marked lost.`), "sm"), " ",
            btn("Remove", () => { if (confirm(`Remove ${i.code}? The checkout log is kept.`)) act(at, {method: "DELETE"}, `Removed ${i.code}.`); }, "sm danger")));
      }))));
    }
    c.append(...parts); one.replaceChildren(c);
  }

  const listCard = card("Resources"); listCard.append(body);
  view.append(pageHead("Resources", () => "Items students can borrow at the kiosk. To borrow, a student scans the item and then their ID. An item with its own ID is returned by scanning it once. A counted resource is scanned with an ID both ways. " +
      "Labels print on standard sheets of 30."),
    h("div", {class: "filters"}, btn("Add resource", openAdd, "primary"), btn("Paste a list", openList), h("a", {class: "btn", href: labelsUrl(), target: "_blank", style: "text-decoration:none"}, "Print all labels")),
    counts, formBox, one, listCard, msg);
  current.onState = s => { const v = s.checkout && s.checkout.version; if (version !== null && v !== version) load().catch(() => {}); version = v; };
  await load();
};

// ------------------------------------------------------------ Checkout Log
const fOut = {preset: "7", start: "", end: "", period: "", q: "", page: 0};
views.checkouts = async alive => {
  const view = $("view"), PAGE = 50, body = h("div"), pager = h("div", {class: "pager"}), listCard = card("Checkouts");
  let rows = [], total = 0;
  async function load() {
    listCard.classList.add("loading");
    try {
      const r = await api("/api/admin/checkouts?" + qs({...rangeOf(fOut), period: fOut.period, q: fOut.q, limit: PAGE, offset: fOut.page * PAGE}));
      if (!alive()) return;
      rows = r.rows; total = r.total; draw();
    } catch (e) { body.replaceChildren(h("div", {class: "errbox", style: "margin:16px"}, errText(e))); }
    listCard.classList.remove("loading");
  }
  function draw() {
    body.replaceChildren(rows.length ? h("div", {class: "scroll"}, table([{label: "Date"}, {label: "Item"}, {label: "Student"}, {label: "Period"}, {label: "ID"}, {label: "Out"}, {label: "Due"}, {label: "In"}, {label: "Result"}], rows.map(r => h("tr", null,
      h("td", {class: "mono"}, dstr(r.out_at)), h("td", {class: "name"}, r.item), h("td", null, r.name), h("td", null, "Period " + r.period), h("td", {class: "mono"}, idText(r.student_id)),
      h("td", {class: "mono"}, clockText(r.out_at)), h("td", {class: "mono"}, dueWhen(r.due_at)),
      h("td", {class: "mono"}, r.in_at == null ? "—" : (dstr(r.in_at) === dstr(r.out_at) ? "" : shortDate(dstr(r.in_at)) + ", ") + clockText(r.in_at)),
      h("td", null, r.status === "lost" ? badge("Lost", "over") : r.status === "out" ? badge(r.late ? "Out, late" : "Out now", r.late ? "over" : "out") : r.late ? badge("Late", "warn") : badge("On time", "ok"),
        r.ended_by === "teacher" ? [" ", badge("Teacher", "warn", "Marked returned by a teacher")] : null))))) : empty("No checkouts in this range."));
    const pages = Math.max(1, Math.ceil(total / PAGE));
    pager.replaceChildren(btn("← Prev", () => { fOut.page--; load(); }, "sm"), h("span", null, `Page ${fOut.page + 1} of ${pages} · ${plural(total, "checkout")}`), btn("Next →", () => { fOut.page++; load(); }, "sm"));
    pager.children[0].disabled = fOut.page === 0; pager.children[2].disabled = fOut.page + 1 >= pages;
  }
  listCard.querySelector("header").append(btn("Export CSV", async () => { try { await download("/api/admin/checkouts.csv?" + qs({...rangeOf(fOut), period: fOut.period, q: fOut.q}), "checkouts.csv"); } catch (e) { alert(errText(e)); } }));
  listCard.append(body, pager);
  view.append(pageHead("Checkout Log", "Every item borrowed and returned. The search box also finds an item, such as Calculator 07."), await filterBar(fOut, load, {search: true}), listCard);
  current.onIds = draw;
  let version = null;
  current.onState = s => { const v = s.checkout && s.checkout.version; if (version !== null && v !== version) load(); version = v; };
  await load();
};
