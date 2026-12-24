// The theme chosen in Settings. Remembered so the next page load starts in it.
function setTheme(name) {
  if (!name || document.documentElement.dataset.theme === name) return;
  document.documentElement.dataset.theme = name;
  try { localStorage.setItem("theme", name); } catch (e) {}
}
try { setTheme(localStorage.getItem("theme")); } catch (e) {}

// Shared live-state client. Calls onState(state, secondsLeft()) on each tick.
// A kiosk says whether it has a touch screen, so Settings can warn when students are asked to tap without one.
const touchScreen = () => navigator.maxTouchPoints > 0 || matchMedia("(any-pointer: coarse)").matches;
function connect(onState, role) {
  let state = null, offset = 0;
  const left = () => state && state.out
    ? state.duration - (Date.now() / 1000 + offset - state.out.started_at) : null;
  function open() {
    const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws" + (role ? `?role=${role}&touch=${+touchScreen()}` : ""));
    ws.onmessage = e => { state = JSON.parse(e.data); offset = state.now - Date.now() / 1000; window.srvOffset = offset; setTheme(state.settings.theme); };
    ws.onclose = () => setTimeout(open, 1000);
  }
  open();
  setInterval(() => state && onState(state, left()), 250);
}
const fmt = s => { const a = Math.abs(Math.floor(s)); return (s < 0 ? "+" : "") + Math.floor(a / 60) + ":" + String(a % 60).padStart(2, "0"); };
const $ = id => document.getElementById(id);
// Colour for a countdown: green, amber in the last 2 minutes, red when over.
const warnAt = duration => Math.min(120, duration / 3);   // amber in the last 2 minutes (or last third of a short pass)
const tone = (s, duration) => s < 0 ? "red over" : s < warnAt(duration || 420) ? "amber" : "green";
function startClock(el) {
  const tick = () => el.textContent = new Date().toLocaleTimeString([], {hour: "numeric", minute: "2-digit", second: "2-digit"});
  tick(); setInterval(tick, 1000);
}
const clockText = ts => new Date(ts * 1000).toLocaleTimeString([], {hour: "numeric", minute: "2-digit"});
const passOn = s => s.settings.hall_pass === "on", attendanceOn = s => s.settings.attendance === "on";
// Passes are closed in the first and last minutes of class.
const closedText = c => c.opens_at ? `Passes open at ${clockText(c.opens_at)}` : `Passes are closed for the last ${c.minutes} minutes of class`;
function setPill(s) {
  const pill = $("pill");
  pill.style.visibility = passOn(s) ? "" : "hidden";
  pill.className = "pill" + (s.out || s.closed || s.settings.passes_suspended === "on" ? " out" : "");
  $("pillText").textContent = s.out ? "Pass out" : s.settings.passes_suspended === "on" ? "Passes suspended" : s.closed ? "Passes closed" : "Pass available";
}
