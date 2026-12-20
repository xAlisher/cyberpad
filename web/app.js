// CyberPad dashboard. Receives full state snapshots over a WebSocket; sends nothing.
"use strict";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// Fields that get a tile as soon as the pad sends them; others only once they are non-zero.
const PRIMARY = ["speed_kmh", "hr_bpm", "elapsed_s", "distance_m", "energy_total_kcal", "steps", "cadence_spm", "music_bpm", "pace_calc"];
const ORDER = [...PRIMARY, "incline_pct", "heart_rate_bpm", "avg_speed_kmh", "pace_s", "avg_pace_s",
  "elev_gain_pos_m", "elev_gain_neg_m", "energy_per_hour_kcal", "energy_per_min_kcal", "met",
  "remaining_s", "ramp_angle_deg", "force_on_belt_n", "power_w"];

const CONN_TEXT = {
  starting: "Starting…", scanning: "Looking for the pad…", connecting: "Connecting…",
  connected: "Connected", reconnecting: "Pad asleep · waiting", replay: "Replay (test data)",
  "replay-ended": "Replay ended", offline: "Dashboard server stopped",
};

function clock(s) {
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}
function dist(m) { return m >= 1000 ? [(m / 1000).toFixed(2), "km"] : [String(Math.round(m)), "m"]; }
const num = (n) => Number(n).toLocaleString();

function fmt(key, f) {
  const v = f.value;
  switch (key) {
    case "speed_kmh": case "avg_speed_kmh": return [v.toFixed(1), "km/h"];
    case "distance_m": return dist(v);
    case "elapsed_s": case "remaining_s": return [clock(v), ""];
    case "pace_calc": case "pace_s": case "avg_pace_s": return [clock(v), "/km"];
    case "energy_total_kcal": return [num(v), "kcal"];
    case "steps": return [num(v), ""];
    case "cadence_spm": return [String(v), "steps/min"];
    case "music_bpm": return [String(v), "BPM"];
    case "incline_pct": return [v.toFixed(1), "%"];
    case "heart_rate_bpm": case "hr_bpm": return [String(v), "bpm"];
    default: return [String(v), f.unit || ""];
  }
}
const BADGE = { vendor: "pad extra", calculated: "calculated", whoop: "WHOOP" };

function renderTiles(s) {
  const live = s.live || {};
  const keys = ORDER.filter((k) => live[k]).concat(Object.keys(live).filter((k) => !ORDER.includes(k)));
  const shown = keys.filter((k) => PRIMARY.includes(k) || live[k].ever_nonzero);
  const zeros = keys.filter((k) => !shown.includes(k));

  const tiles = $("tiles");
  if (!shown.length) {
    tiles.innerHTML = `<div class="empty">Waiting for data from the pad…</div>`;
  } else {
    tiles.innerHTML = shown.map((k) => {
      const f = live[k];
      const [val, unit] = fmt(k, f);
      const badge = BADGE[f.source] ? `<span class="badge">${BADGE[f.source]}</span>` : "";
      return `<div class="tile${k === "speed_kmh" ? " hero" : ""}${f.stale ? " dim" : ""}">
        <div class="lab"><span>${esc(f.label)}</span>${badge}</div>
        <div class="val">${esc(val)}<span class="unit">${esc(unit)}</span></div>${f.note ? `<div class="note">${esc(f.note)}</div>` : ""}</div>`;
    }).join("");
  }
  $("zeros").hidden = !zeros.length;
  $("zeros").textContent = zeros.length ? `Also reported by the pad, but always 0 so far: ${zeros.map((k) => live[k].label.toLowerCase()).join(", ")}.` : "";

  const age = s.live_updated ? s.now - s.live_updated : null;
  const stale = age !== null && (age > 5 || !["connected", "replay"].includes(s.conn.state));
  $("live").classList.toggle("stale", stale);
  $("stale").hidden = !stale;
  if (stale) $("stale").textContent = age < 3600 ? `Last values from ${clock(age)} ago — not live.`
    : `Last values from ${when(s.live_updated)} — not live.`;
}

function when(t) {
  const d = new Date(t * 1000), today = new Date();
  const hm = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  return d.toDateString() === today.toDateString() ? hm : `${d.toLocaleDateString([], { month: "short", day: "numeric" })} ${hm}`;
}

function renderSessions(s) {
  const t = s.sessions.today;
  const [dv, du] = dist(t.distance_m);
  const cells = [[`${dv} ${du}`, "distance"], [clock(t.duration_s), "time"], [num(t.kcal), "kcal"]];
  if (t.steps != null) cells.push([num(t.steps), "steps"]);
  $("walks").textContent = t.count ? `· ${t.count} ${t.count === 1 ? "walk" : "walks"}` : "";
  $("today").innerHTML = cells.map(([v, l]) => `<div><b>${esc(v)}</b><span>${l}</span></div>`).join("");

  const rows = s.sessions.list;
  $("sessions").innerHTML = rows.length ? rows.map((r) => {
    const [d, u] = dist(r.distance_m);
    const live = r.id === s.sessions.current_id;
    const bits = [`${d} ${u}`, clock(r.duration_s), `${r.kcal} kcal`];
    if (r.steps != null) bits.push(`${num(r.steps)} steps`);
    if (r.max_incline) bits.push(`max ${r.max_incline.toFixed(1)}%`);
    if (r.avg_hr) bits.push(`♥ ${r.avg_hr} avg · ${r.max_hr} max`);
    return `<li class="${live ? "live" : ""}"><span class="when">${live ? "now" : when(r.start)}</span>
      <span class="stats">${bits.map((b) => `<span>${esc(b)}</span>`).join("")}</span></li>`;
  }).join("") : `<li class="muted">No walks logged yet.</li>`;
}

const kmStr = (m) => (m >= 1000 ? `${(m / 1000).toFixed(m >= 100000 ? 0 : m >= 10000 ? 1 : 2)} km` : `${Math.round(m)} m`);

function renderJourneys(s) {
  const j = s.journeys || {};
  $("journeys").hidden = !j.today && !j.overall;
  const cheer = s.just_completed && s.now - s.just_completed.t < 90 ? s.just_completed : null;

  const t = j.today;
  if (t) {
    const w = t.walk;
    const done = t.completed_today.map((d) => `<span>✓ ${esc(d.flag)} ${esc(d.to)}</span>`).join("");
    $("j-today").classList.toggle("celebrate", !!(cheer && cheer.kind === "walk"));
    $("j-today").innerHTML = `
      <div class="jhead"><h2>Today</h2><span class="muted">${kmStr(t.today_m)} walked</span></div>
      ${cheer && cheer.kind === "walk" ? `<div class="jcheer">🎉 You walked ${esc(cheer.title)}</div>` : ""}
      <div class="jwhere">${esc(w.flag)} ${esc(w.city)} · walk ${t.number}</div>
      <div class="jtitle">${esc(w.from)} <span class="arrow">→</span> ${esc(w.to)}</div>
      <div class="jbar" role="progressbar" aria-valuenow="${Math.floor(t.pct)}" aria-valuemin="0" aria-valuemax="100"><i style="width:${t.pct.toFixed(1)}%"></i></div>
      <div class="jstat"><span><b>${Math.floor(t.pct)}%</b></span><span class="muted">${kmStr(t.done_m)} of ${kmStr(t.total_m)} · ${kmStr(t.total_m - t.done_m)} to go</span></div>
      ${done ? `<div class="jdone">${done}</div>` : ""}
      <div class="jnote">Next: ${esc(t.next.flag)} ${esc(t.next.city)} · ${esc(t.next.from)} → ${esc(t.next.to)}</div>`;
  }

  const o = j.overall;
  if (o) {
    const g = o.journey;
    const done = o.done.map((d) => `<span>✓ ${esc(d.emoji || "")} ${esc(d.name)}</span>`).join("");
    const laps = o.laps ? ` · ${o.laps}× done` : "";
    $("j-overall").classList.toggle("celebrate", !!(cheer && cheer.kind === "journey"));
    $("j-overall").innerHTML = `
      <div class="jhead"><h2>Overall</h2><span class="muted">${kmStr(o.lifetime_m)} in total</span></div>
      ${cheer && cheer.kind === "journey" ? `<div class="jcheer">🏆 You've walked ${esc(cheer.title)}</div>` : ""}
      <div class="jwhere">${esc(g.emoji || "")} ${esc(g.where || "")} · journey ${o.done_count + 1} of ${o.of}${laps}</div>
      <div class="jtitle">${esc(g.name)}</div>
      <div class="jbar" role="progressbar" aria-valuenow="${Math.floor(o.pct)}" aria-valuemin="0" aria-valuemax="100"><i style="width:${Math.min(100, o.pct).toFixed(2)}%"></i></div>
      <div class="jstat"><span><b>${o.pct < 10 ? o.pct.toFixed(1) : Math.floor(o.pct)}%</b></span><span class="muted">${kmStr(o.laps ? o.lifetime_m - o.laps * g.km * 1000 : Math.min(o.lifetime_m, g.km * 1000))} of ${kmStr(g.km * 1000)}</span></div>
      ${g.blurb ? `<div class="jnote">${esc(g.blurb)}</div>` : ""}
      ${done ? `<div class="jdone">${done}</div>` : ""}`;
  }
}

function renderEvents(s) {
  const ev = [...s.events].reverse();
  $("events").innerHTML = ev.length ? ev.map((e) =>
    `<li><span class="t">${new Date(e.t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false })}</span><span>${esc(e.text)}</span></li>`
  ).join("") : `<li class="muted">Nothing yet.</li>`;
}

function renderDevice(s) {
  const i = s.info, r = s.ranges;
  const rows = [
    ["Manufacturer", i.manufacturer], ["Model", i.model], ["Firmware", i.firmware],
    ["Software", i.software], ["Hardware", i.hardware], ["Serial", i.serial],
    ["Address", s.conn.address],
    ["Speed range", r.speed && `${r.speed.min_kmh.toFixed(1)}–${r.speed.max_kmh.toFixed(1)} km/h, step ${r.speed.step_kmh.toFixed(1)}`],
    ["Incline range", r.incline && `${r.incline.min_pct}–${r.incline.max_pct} %, step ${r.incline.step_pct}`],
    ["Heart-rate range", r.heart_rate && `${r.heart_rate.min_bpm}–${r.heart_rate.max_bpm} bpm`],
  ];
  const h = s.hr_info || {};
  if (s.hr_conn && s.hr_conn.device) {
    rows.push(["Heart rate", [s.hr_conn.device, h.firmware && `fw ${h.firmware}`, h.battery != null && `battery ${h.battery}%`].filter(Boolean).join(" · ")]);
  }
  rows.splice(0, rows.length, ...rows.filter(([, v]) => v));
  $("info").innerHTML = rows.length ? rows.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("") : `<dt class="muted">Not read yet</dt><dd></dd>`;
  const f = s.features;
  $("features").innerHTML = f ? `
    <div class="flabel">Reports (feature flags)</div>
    <div class="chips">${f.machine.map((x) => `<span class="chip">${esc(x)}</span>`).join("")}</div>
    <div class="flabel">Could be controlled (not used — this app is read-only)</div>
    <div class="chips">${f.target.map((x) => `<span class="chip ctl">${esc(x)}</span>`).join("") || "<span class='muted'>none</span>"}</div>` : "";
}

function renderRaw(s) {
  if (!document.querySelector(".raw").open) return;
  $("raw").innerHTML = s.raw.map((r) => {
    const fresh = r.t && s.now - r.t < 2;
    const age = r.t ? `${clock(s.now - r.t)} ago · ${r.count}×` : "no value";
    return `<div class="rawrow${fresh ? " fresh" : ""}">
      <div class="h"><span class="n">${esc(r.name)}</span><span class="m">${esc(r.short)} · ${esc((r.props || []).join(", "))}</span></div>
      <div class="m">${esc(r.service)} · ${age}</div>
      <code>${esc(r.hex ?? "—")}</code></div>`;
  }).join("");
}

let last = null, version = null;
function render(s) {
  window.cpLatest = s;
  if (s.version && version && s.version !== version) { location.reload(); return; }
  version = version || s.version;
  last = s;
  const c = $("conn");
  c.dataset.state = s.conn.state;
  $("conntext").textContent = CONN_TEXT[s.conn.state] || s.conn.state;
  $("devname").textContent = s.info.model || s.conn.device || "";
  const hc = $("hrconn"), hs = (s.hr_conn || {}).state || "off";
  hc.dataset.state = hs;
  hc.title = `Heart rate: ${{ off: "off", scanning: "looking for WHOOP / heart-rate strap", connecting: "connecting", connected: `connected to ${s.hr_conn.device}`, reconnecting: "strap out of range · waiting" }[hs] || hs}`;
  $("hrtext").textContent = hs === "connected" ? "♥ WHOOP" : "♥";
  renderTiles(s); renderJourneys(s); renderSessions(s); renderEvents(s); renderDevice(s); renderRaw(s);
}
if (location.hash === "#raw") document.querySelector(".raw").open = true;
document.querySelector(".raw").addEventListener("toggle", () => last && renderRaw(last));

// Keep "x ago" labels moving between server pushes.
setInterval(() => { if (last) { last.now += 1; renderTiles(last); renderRaw(last); } }, 1000);

let delay = 500;
function connect() {
  const ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onmessage = (e) => { delay = 500; render(JSON.parse(e.data)); };
  ws.onclose = () => {
    if (last) render({ ...last, conn: { ...last.conn, state: "offline" }, hr_conn: { ...last.hr_conn, state: "offline" } });
    else { $("conn").dataset.state = "offline"; $("conntext").textContent = CONN_TEXT.offline; }
    setTimeout(connect, delay);
    delay = Math.min(delay * 2, 5000);
  };
}
connect();
