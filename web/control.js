// Pause / start buttons. Pause: one tap (or Space). Start: tap twice within 3 s, so a stray
// click never starts the belt. Speed and incline can't be changed from here at all.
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
    if (!ok && !busy) msg(s && s.control ? "Buttons work while the pad is connected." : "");
    else if ($("ctl-msg").textContent === "Buttons work while the pad is connected.") msg("");
  }

  function disarm() {
    clearTimeout(armed); armed = null;
    $("ctl-start").classList.remove("armed");
    $("ctl-start").textContent = "▶ Start";
  }

  async function send(action) {
    busy = true; paint();
    msg(action === "pause" ? "Pausing…" : "Starting…");
    try {
      const r = await fetch("/api/control", { method: "POST", headers: { "Content-Type": "application/json", "X-CyberPad": "1" },
        body: JSON.stringify({ action }) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || "failed");
      msg(action === "pause" ? "Paused." : "Started. The belt may count down first.");
    } catch (e) {
      msg(`${action === "pause" ? "Pause" : "Start"} didn't work: ${e.message}`, true);
    } finally {
      busy = false; paint();
    }
  }

  $("ctl-pause").addEventListener("click", () => { disarm(); send("pause"); });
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
