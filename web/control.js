// Pause / start / speed / incline. Pause: one tap (or Space). Start: tap twice within 3 s, so a
// stray click never starts the belt. Speed and incline: small steps, only while the belt moves;
// the server enforces the pad's range and at most 1 km/h / 2 % per press.
"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const msg = (t, bad) => { $("ctl-msg").textContent = t || ""; $("ctl-msg").className = bad ? "ctlmsg bad" : "ctlmsg"; };
  let armed = null, busy = false;

  function paint() {
    const s = window.cpLatest;
    const ok = !!(s && s.control && s.control.available && s.conn.state === "connected");
    $("ctl").hidden = !(s && s.control);
    $("ctl-pause").disabled = !ok || busy;
    $("ctl-start").disabled = !ok || busy;
    const sp = s?.live?.speed_kmh?.value, inc = s?.live?.incline_pct?.value;
    const moving = ok && sp > 0 && !s?.live?.speed_kmh?.stale;
    document.querySelectorAll(".adj button").forEach((b) => { b.disabled = !moving || busy; });
    const tg = s?.control?.targets || {};
    const show = (now, target, unit, digits) => (now == null ? "–"
      : `${now.toFixed(digits)}<small> ${unit}</small>` + (target != null && Math.abs(target - now) > 0.05 ? `<small> → ${target.toFixed(digits)}</small>` : ""));
    $("adj-speed-v").innerHTML = show(sp, tg.speed, "km/h", 1);
    $("adj-incline-v").innerHTML = show(inc, tg.incline, "%", 0);
    if (!ok && !busy) msg(s && s.control ? "Buttons work while the pad is connected." : "");
    else if ($("ctl-msg").textContent === "Buttons work while the pad is connected.") msg("");
  }

  function disarm() {
    clearTimeout(armed); armed = null;
    $("ctl-start").classList.remove("armed");
    $("ctl-start").textContent = "▶ Start";
  }

  async function send(action, delta) {
    busy = true; paint();
    msg({ pause: "Pausing…", start: "Starting…" }[action] || "");
    try {
      const r = await fetch("/api/control", { method: "POST", headers: { "Content-Type": "application/json", "X-CyberPad": "1" },
        body: JSON.stringify({ action, delta }) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || "failed");
      msg({ pause: "Paused.", start: "Started. The belt may count down first." }[action]
        || `${action === "speed" ? "Speed" : "Incline"} set to ${j.target}${action === "speed" ? " km/h" : " %"}.`);
    } catch (e) {
      msg(`${{ pause: "Pause", start: "Start", speed: "Speed", incline: "Incline" }[action]} didn't work: ${e.message}`, true);
    } finally {
      busy = false; paint();
    }
  }

  $("ctl-pause").addEventListener("click", () => { disarm(); send("pause"); });
  document.querySelectorAll(".adj button").forEach((b) => b.addEventListener("click", () => { disarm(); send(b.dataset.a, Number(b.dataset.d)); }));
  $("ctl-start").addEventListener("click", () => {
    if (!armed) {
      $("ctl-start").classList.add("armed");
      $("ctl-start").textContent = "Tap again";
      armed = setTimeout(disarm, 3000);
      return;
    }
    disarm();
    send("start");
  });
  document.addEventListener("keydown", (e) => {
    const typing = /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName || "") || document.querySelector("dialog[open]");
    if (e.code === "Space" && !typing && !$("ctl-pause").disabled) { e.preventDefault(); disarm(); send("pause"); }
  });
  setInterval(paint, 500);
  paint();
})();
