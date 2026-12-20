// "Create playlist": picks tracks from your Navidrome whose BPM matches your walking cadence.
// Talks only to this dashboard's own server, which talks to Navidrome. Never to the pad.
"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const dlg = $("pl");
  const st = { tol: 2 };
  try { st.tol = Number(localStorage.getItem("cp.pl.tol")) || 2; $("pl-count").value = localStorage.getItem("cp.pl.count") || 20; } catch (e) { /* ignore */ }

  const cadence = () => (window.cpLatest?.live?.music_bpm?.value) || null;
  const params = () => ({ bpm: Number($("pl-bpm").value), tol: st.tol, hd: $("pl-hd").checked ? 1 : 0 });

  function paintTol() {
    document.querySelectorAll("#pl-tol button").forEach((b) => b.setAttribute("aria-pressed", Number(b.dataset.tol) === st.tol));
  }
  function paintHd() {
    const b = Number($("pl-bpm").value);
    $("pl-hdval").textContent = b ? `(${Math.round(b / 2)} / ${b * 2})` : "";
  }

  let seq = 0, timer = null;
  async function refresh() {
    const p = params();
    paintHd();
    if (!(p.bpm >= 40 && p.bpm <= 220)) { $("pl-match").textContent = "Enter a tempo between 40 and 220."; return; }
    const my = ++seq;
    $("pl-match").className = "pl-msg";
    $("pl-match").textContent = "Looking in your library…";
    try {
      const r = await (await fetch(`/api/music/genres?bpm=${p.bpm}&tol=${p.tol}&hd=${p.hd}`)).json();
      if (my !== seq) return;
      if (!r.configured) return showSetup();
      if (r.error) { $("pl-match").className = "pl-msg bad"; $("pl-match").textContent = r.error; return; }
      const sel = $("pl-genre"), keep = sel.value;
      sel.innerHTML = `<option value="">Any genre (${r.matching})</option>` + r.genres
        .map((g) => `<option value="${esc(g.genre)}">${esc(g.genre)} (${g.count})</option>`).join("");
      if ([...sel.options].some((o) => o.value === keep)) sel.value = keep;
      showMatch(r);
    } catch (e) {
      if (my === seq) { $("pl-match").className = "pl-msg bad"; $("pl-match").textContent = "Dashboard server not reachable."; }
    }
  }
  let lastGenres = null;
  function showMatch(r) {
    if (r) lastGenres = r;
    r = lastGenres;
    if (!r) return;
    const g = $("pl-genre").value;
    const n = g ? (r.genres.find((x) => x.genre === g)?.count || 0) : r.matching;
    const want = Number($("pl-count").value) || 0;
    $("pl-match").className = n ? "pl-msg" : "pl-msg bad";
    $("pl-match").textContent = !n ? "No tracks match. Try ± 2, half & double, or another genre."
      : `${n.toLocaleString()} tracks match` + (want > n ? `, so the playlist will have ${n}.` : ".");
    $("pl-go").disabled = !n;
  }
  const later = () => { clearTimeout(timer); timer = setTimeout(refresh, 250); };

  function showSetup() {
    $("pl-fields").hidden = true;
    $("pl-go").hidden = true;
    $("pl-setup").hidden = false;
    $("pl-setup").innerHTML = "Navidrome isn't set up yet. Create <code>~/.config/cyberpad/navidrome.json</code> with "
      + "<code>url</code>, <code>user</code> and <code>password</code>, then try again. See the README.";
  }

  function open() {
    const c = cadence();
    $("pl-now").textContent = c ? `· your steps now: ${c}/min` : "· not walking right now";
    if (c || !$("pl-bpm").value) $("pl-bpm").value = c || 100;
    $("pl-result").hidden = true;
    $("pl-fields").hidden = false;
    $("pl-go").hidden = false;
    $("pl-setup").hidden = true;
    paintTol();
    dlg.showModal();
    refresh();
  }

  async function create(ev) {
    ev.preventDefault();
    const p = { ...params(), genre: $("pl-genre").value, count: Number($("pl-count").value) || 20 };
    try { localStorage.setItem("cp.pl.count", p.count); } catch (e) { /* ignore */ }
    $("pl-go").disabled = true;
    $("pl-go").textContent = "Creating…";
    try {
      const res = await fetch("/api/music/playlist", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(p) });
      const r = await res.json();
      if (!res.ok) throw new Error(r.error || "Failed");
      const mmss = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
      const total = r.tracks.reduce((a, t) => a + (t.duration || 0), 0);
      $("pl-result").hidden = false;
      $("pl-result").innerHTML = `✓ Created <b>${esc(r.name)}</b>, ${r.tracks.length} tracks, ${Math.round(total / 60)} min.`
        + (r.url ? ` <a href="${esc(r.url)}" target="_blank" rel="noopener">Open in Navidrome ↗</a>` : "")
        + `<ol>${r.tracks.map((t) => `<li><b>${esc(t.title)}</b> · ${esc(t.artist)} · ${t.bpm} BPM · ${mmss(t.duration || 0)}</li>`).join("")}</ol>`;
      $("pl-fields").hidden = true;
      $("pl-go").hidden = true;
    } catch (e) {
      $("pl-match").className = "pl-msg bad";
      $("pl-match").textContent = String(e.message || e);
    } finally {
      $("pl-go").disabled = false;
      $("pl-go").textContent = "Create playlist";
    }
  }

  $("pl-open").addEventListener("click", open);
  $("pl-close").addEventListener("click", () => dlg.close());
  $("pl-form").addEventListener("submit", create);
  $("pl-bpm").addEventListener("input", later);
  $("pl-hd").addEventListener("change", refresh);
  $("pl-genre").addEventListener("change", () => showMatch());
  $("pl-count").addEventListener("input", () => showMatch());
  document.querySelectorAll("#pl-tol button").forEach((b) => b.addEventListener("click", () => {
    st.tol = Number(b.dataset.tol);
    try { localStorage.setItem("cp.pl.tol", st.tol); } catch (e) { /* ignore */ }
    paintTol(); refresh();
  }));
  if (location.hash === "#playlist") setTimeout(open, 1200);
})();
