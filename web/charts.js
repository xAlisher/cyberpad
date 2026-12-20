// Graphs at the top of the dashboard. Plain SVG, no libraries, nothing leaves this computer.
//   Day view:   bars per hour — distance, and average incline (two charts, one y-axis each).
//   14 days:    distance per day; click a day to open it in the day view.
"use strict";

(() => {
  const NS = "http://www.w3.org/2000/svg";
  const $ = (id) => document.getElementById(id);
  const el = (tag, attrs = {}, parent) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (parent) parent.appendChild(n);
    return n;
  };
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const todayIso = () => iso(new Date());
  const dateOf = (s) => new Date(`${s}T12:00:00`);
  const mins = (s) => (s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min` : `${Math.round(s / 60)} min`);
  const km = (m, scaleMax) => (m >= 1000 || scaleMax >= 2000
    ? `${(m / 1000).toFixed(m >= 10000 ? 0 : Math.round(m) % 100 ? 2 : 1)} km` : `${Math.round(m)} m`);

  function niceMax(v, minimum) {
    v = Math.max(v, minimum);
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
    return 10 * p;
  }

  // ---- state ------------------------------------------------------------------------
  const st = { mode: "day", day: todayIso(), hourly: null, days: [] };
  try { st.mode = localStorage.getItem("cp.graph2") || "day"; } catch (e) { /* storage blocked */ }
  if (location.hash === "#days") st.mode = "days";

  // ---- generic bar chart --------------------------------------------------------------
  // items: [{value, label?, tip, highlight?, faint?, onClick?}], o: {title, height, fmtTick, minMax, xLabels}
  function bars(host, items, o) {
    host.innerHTML = "";
    const W = Math.max(200, host.clientWidth), H = o.height, L = 38, R = 4, T = 8, B = o.xLabels ? 18 : 4;
    const svg = el("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": o.title }, host);
    const yMax = niceMax(Math.max(...items.map((d) => d.value || 0), 0), o.minMax);
    const Y = (v) => T + (1 - v / yMax) * (H - T - B);
    for (const v of [0, yMax / 2, yMax]) {
      el("line", { x1: L, x2: W - R, y1: Y(v), y2: Y(v), class: v === 0 ? "axis" : "grid" }, svg);
      const t = el("text", { x: L - 6, y: Y(v) + 4, class: "tick", "text-anchor": "end" }, svg);
      t.textContent = o.fmtTick(v, yMax);
    }
    const slot = (W - L - R) / items.length, bw = Math.max(3, slot - 2);   // 2px gap between bars
    const tip = document.createElement("div");
    tip.className = "tip"; tip.hidden = true; host.appendChild(tip);

    items.forEach((d, i) => {
      const x = L + i * slot + 1;
      if (d.value > 0) {
        const y = Y(d.value), h = Y(0) - y, r = Math.min(4, bw / 2, h);
        // rounded data end, square at the baseline
        el("path", { class: `bar${d.faint ? " faint" : ""}`,
          d: `M${x},${Y(0)}V${y + r}Q${x},${y} ${x + r},${y}H${x + bw - r}Q${x + bw},${y} ${x + bw},${y + r}V${Y(0)}Z` }, svg);
      }
      if (o.xLabels && d.label) {
        const t = el("text", { x: x + bw / 2, y: H - 4, class: `tick${d.highlight ? " strong" : ""}`, "text-anchor": "middle" }, svg);
        t.textContent = d.label;
      }
      const hit = el("rect", { x: L + i * slot, y: 0, width: slot, height: H, fill: "transparent", class: d.onClick ? "click" : "" }, svg);
      const show = () => {
        tip.hidden = false;
        tip.innerHTML = d.tip;
        tip.style.left = `${Math.min(Math.max(x + bw / 2 - tip.offsetWidth / 2, 0), W - tip.offsetWidth)}px`;
      };
      hit.addEventListener("pointerenter", show);
      hit.addEventListener("pointerleave", () => { tip.hidden = true; });
      hit.addEventListener("pointerdown", show);
      if (d.onClick) hit.addEventListener("click", d.onClick);
    });
  }

  // ---- day view ---------------------------------------------------------------------
  function renderDay() {
    const h = st.hourly;
    const isToday = st.day === todayIso();
    $("g-next").disabled = isToday;
    $("g-dayname").textContent = isToday ? "Today"
      : dateOf(st.day).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
    if (!h || h.day !== st.day) return;

    const active = h.hours.filter((b) => b.distance_m > 0 || b.walk_s > 0);
    const totalM = active.reduce((a, b) => a + b.distance_m, 0);
    const totalS = active.reduce((a, b) => a + b.walk_s, 0);
    $("g-daysum").textContent = active.length ? `${km(totalM, 0)} · ${mins(totalS)} walking` : "";
    $("g-dayempty").hidden = active.length > 0;
    $("g-daycharts").hidden = active.length === 0;
    if (!active.length) return;

    // Show working hours 8–20, widened to include any hour with walking (and the current hour).
    const nowH = new Date().getHours();
    const from = Math.min(8, ...active.map((b) => b.hour));
    const to = Math.min(24, Math.max(20, ...active.map((b) => b.hour + 1), isToday ? nowH + 1 : 0));
    const span = h.hours.slice(from, to);
    const every = span.length > 14 ? 3 : 2;
    const anyIncline = active.some((b) => b.avg_incline);

    const tipFor = (b) => {
      const head = `${String(b.hour).padStart(2, "0")}:00–${String((b.hour + 1) % 24).padStart(2, "0")}:00`;
      if (!b.distance_m && !b.walk_s) return `No walking<span>${head}</span>`;
      const bits = [`<b>${km(b.distance_m, 0)}</b>`, mins(b.walk_s)];
      if (b.avg_incline != null) bits.push(`incline ${b.avg_incline.toFixed(1)}%`);
      if (b.avg_hr != null) bits.push(`♥ ${b.avg_hr}`);
      return `${bits.join(" · ")}${b.estimated ? " · estimated" : ""}<span>${head}</span>`;
    };
    const items = (val) => span.map((b) => ({
      value: val(b), tip: tipFor(b), highlight: isToday && b.hour === nowH, faint: b.estimated,
      label: (b.hour - from) % every === 0 || (isToday && b.hour === nowH) ? String(b.hour) : "",
    }));

    bars($("c-hdist"), items((b) => b.distance_m), {
      title: "Distance per hour", height: anyIncline ? 110 : 130, minMax: 500, xLabels: !anyIncline,
      fmtTick: (v, max) => (v === 0 ? "0" : km(v, max)),
    });
    $("r-hincl").hidden = !anyIncline;
    if (anyIncline) {
      bars($("c-hincl"), items((b) => b.avg_incline || 0), {
        title: "Average incline per hour", height: 90, minMax: 2, xLabels: true,
        fmtTick: (v) => `${Number.isInteger(v) ? v : v.toFixed(1)}%`,
      });
    }
  }

  // ---- 14 days ----------------------------------------------------------------------
  function renderDays() {
    const days = st.days;
    if (!days.length) return;
    const yMax = niceMax(Math.max(...days.map((d) => d.distance_m), 0), 500);
    bars($("c-days"), days.map((d, i) => {
      const date = dateOf(d.day), last = i === days.length - 1;
      const label = date.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
      return {
        value: d.distance_m,
        highlight: last,
        label: last ? "today" : i === 0 || date.getDay() === 1 ? date.toLocaleDateString([], { day: "numeric", month: "short" }) : "",
        tip: d.walks
          ? `<b>${km(d.distance_m, yMax)}</b> · ${mins(d.duration_s)} · ${d.kcal} kcal${d.steps != null ? ` · ${d.steps.toLocaleString()} steps` : ""}<span>${label} · click for hours</span>`
          : `No walk<span>${label}</span>`,
        onClick: d.walks ? () => openDay(d.day) : null,
      };
    }), { title: "Distance per day, last 14 days", height: 150, minMax: 500, xLabels: true,
      fmtTick: (v, max) => (v === 0 ? "0" : km(v, max)) });
  }

  // ---- render / data ----------------------------------------------------------------
  function render() {
    $("g-day").hidden = st.mode !== "day";
    $("g-daynav").style.visibility = st.mode === "day" ? "visible" : "hidden";
    $("g-days").hidden = st.mode !== "days";
    document.querySelectorAll("#graphs .seg button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.mode === st.mode));
    if (st.mode === "day") renderDay(); else renderDays();
  }

  async function loadDay() {
    try {
      const want = st.day;
      const r = await (await fetch(`/api/hourly?day=${want}`)).json();
      if (want === st.day) { st.hourly = r; if (st.mode === "day") render(); }
    } catch (e) { /* server restarting; next tick */ }
  }
  async function loadDays() {
    try {
      st.days = await (await fetch("/api/daily?days=14")).json();
      if (st.mode === "days") render();
    } catch (e) { /* ignore */ }
  }

  function setMode(m) {
    st.mode = m;
    try { localStorage.setItem("cp.graph2", m); } catch (e) { /* ignore */ }
    render();
  }
  function openDay(day) { st.day = day; setMode("day"); loadDay(); }
  function shiftDay(n) {
    const d = dateOf(st.day); d.setDate(d.getDate() + n);
    if (iso(d) > todayIso()) return;
    st.day = iso(d); render(); loadDay();
  }

  document.querySelectorAll("#graphs .seg button").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
  $("g-prev").addEventListener("click", () => shiftDay(-1));
  $("g-next").addEventListener("click", () => shiftDay(1));
  new ResizeObserver(() => render()).observe($("graphs"));

  render(); loadDay(); loadDays();
  // Follow the calendar: if the view was on "today" when the date changed (midnight, or the laptop
  // waking up the next morning), move it to the new today. A past day you opened on purpose stays.
  let shownToday = todayIso();
  setInterval(() => {
    const now = todayIso();
    if (now !== shownToday) {
      if (st.day === shownToday) { st.day = now; st.hourly = null; render(); }
      shownToday = now;
      loadDays();
    }
    if (st.day === now) loadDay();
  }, 10000);
  setInterval(loadDays, 30000);
})();
