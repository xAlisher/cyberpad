"""CyberPad dashboard server: BLE link + WebSocket + static page, bound to localhost only."""

import argparse
import asyncio
import json
import logging
import os
import time
import webbrowser

from aiohttp import WSMsgType, web

from .ble import HeartRateLink, PadLink, ReplayLink
from .hub import Hub
from . import music
from .control import ControlError
from .sessions import SessionLog

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
DATA = os.path.join(ROOT, "data")


def build_app(args) -> web.Application:
    os.makedirs(DATA, exist_ok=True)
    clients: set[web.WebSocketResponse] = set()
    dirty = asyncio.Event()
    sessions = SessionLog(args.db or os.path.join(DATA, "sessions.sqlite"))
    hub = Hub(sessions, on_change=dirty.set)
    hub.control.load(os.path.join(DATA, "resume.json"))   # speed/incline to go back to on Resume
    # Page version: changes when the web files change, so open tabs reload themselves.
    hub.version = str(int(max(os.path.getmtime(os.path.join(WEB, f)) for f in os.listdir(WEB))))

    async def broadcaster():
        while True:
            try:
                await asyncio.wait_for(dirty.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                pass
            dirty.clear()
            if clients:
                msg = json.dumps(hub.snapshot())
                for ws in list(clients):
                    try:
                        await ws.send_str(msg)
                    except Exception:  # noqa: BLE001
                        clients.discard(ws)
            await asyncio.sleep(0.25)  # at most 4 updates / second

    async def ws_handler(request):
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        clients.add(ws)
        await ws.send_str(json.dumps(hub.snapshot()))
        async for msg in ws:  # the page never sends commands; we just drain
            if msg.type == WSMsgType.ERROR:
                break
        clients.discard(ws)
        return ws

    async def index(_request):
        return web.FileResponse(os.path.join(WEB, "index.html"))

    async def state(_request):
        return web.json_response(hub.snapshot())

    async def series(request):
        sid = request.query.get("id", "current")
        sid = sessions.latest_id() if sid == "current" else int(sid)
        since = float(request.query.get("since", 0))
        return web.json_response({"id": sid, "points": sessions.series(sid, since) if sid else []})

    async def hourly(request):
        return web.json_response(sessions.hourly(request.query.get("day")))

    async def daily(request):
        return web.json_response(sessions.daily(int(request.query.get("days", 14))))

    # ---- walking playlists (Navidrome) — nothing here talks to the pad ----
    nd = music.Navidrome()

    def music_params(q):
        return (float(q.get("bpm", 0)), float(q.get("tol", 2)), q.get("hd", "1") in ("1", "true", True),
                str(q.get("genre", "")))

    async def music_genres(request):
        if not nd.configured:
            return web.json_response({"configured": False})
        try:
            songs = await nd.library()
        except Exception as e:  # noqa: BLE001
            return web.json_response({"configured": True, "error": f"Can't reach Navidrome: {e}"})
        bpm, tol, hd, _ = music_params(request.query)
        pool = music.candidates(songs, bpm, tol, hd) if bpm else [s for s in songs if s.get("bpm")]
        return web.json_response({"configured": True, "library": len(songs), "matching": len(pool),
                                  "genres": music.genre_counts(pool)})

    async def music_playlist(request):
        body = await request.json()
        bpm, tol, hd, genre = music_params(body)
        count = max(1, min(200, int(body.get("count", 20))))
        if not nd.configured or bpm <= 0:
            return web.json_response({"error": "Navidrome isn't set up, or no tempo given."}, status=400)
        try:
            pool = music.candidates(await nd.library(), bpm, tol, hd, genre)
            chosen = music.pick(pool, count)
            if not chosen:
                return web.json_response({"error": "No tracks match. Try ±2, half/double tempo, or any genre."}, status=404)
            name = f"Walk {round(bpm)} BPM · {genre or 'Any genre'} · {time.strftime('%-d %b %H:%M')}"
            pl = await nd.create_playlist(name, [s["id"] for s in chosen])
        except Exception as e:  # noqa: BLE001
            return web.json_response({"error": f"Navidrome: {e}"}, status=502)
        hub.add_event("music", f"♪ Playlist created: {pl['name']} ({len(chosen)} tracks)")
        return web.json_response({**pl, "matching": len(pool), "tracks": [
            {k: s.get(k) for k in ("title", "artist", "bpm", "duration")} for s in chosen]})

    # ---- pause / start: the only route that sends anything to the pad ----
    async def control(request):
        # Only this dashboard's own page may call this. A custom header can't be sent cross-site
        # without a CORS preflight (which we never answer), and the Origin must be ours.
        origin = request.headers.get("Origin")
        if request.headers.get("X-CyberPad") != "1" or (origin and origin not in (
                f"http://127.0.0.1:{args.port}", f"http://localhost:{args.port}")):
            return web.json_response({"error": "forbidden"}, status=403)
        body = await request.json()
        action, delta = body.get("action"), body.get("delta")
        label = {"start": "▶ Start", "pause": "❚❚ Pause", "speed": "Speed", "incline": "Incline",
                 "resume": "▶ Resume"}.get(action, str(action))
        if action == "pause":
            st = hub._control_state()
            if st["speed"]:   # pausing on purpose: this is the state to come back to
                hub.control.belt_stopped(on_purpose=True)

        try:
            target = await hub.control.command(action, delta)
        except ControlError as e:
            hub.add_event("control", f"{label} failed: {e}")
            return web.json_response({"error": str(e)}, status=409)
        except Exception as e:  # noqa: BLE001
            hub.add_event("control", f"{label} failed: {e}")
            return web.json_response({"error": f"Bluetooth: {e}"}, status=502)
        if isinstance(target, dict):
            hub.add_event("control", f"{label}: back to {target['speed']:g} km/h, {target['incline']:g} %")
            return web.json_response({"ok": True, **target})
        if target is None:
            hub.add_event("control", f"{label} sent from the dashboard")
        else:
            unit = " km/h" if action == "speed" else " %"
            hub.add_event("control", f"{label} → {target:g}{unit} (from the dashboard)")
        return web.json_response({"ok": True, "target": target})

    async def on_startup(app):
        link = ReplayLink(hub, args.replay, args.replay_speed) if args.replay else PadLink(hub, args.address)
        app["tasks"] = [asyncio.create_task(link.run()), asyncio.create_task(broadcaster())]
        if not args.no_hr and not args.replay:
            app["tasks"].append(asyncio.create_task(HeartRateLink(hub, args.hr_address).run()))
        if args.open:
            url = f"http://127.0.0.1:{args.port}/"
            asyncio.get_running_loop().call_later(0.8, lambda: webbrowser.open(url))

    async def on_shutdown(_app):
        for ws in list(clients):  # open tabs would otherwise hold shutdown for up to a minute
            await ws.close(code=1001, message=b"server stopping")

    async def on_cleanup(app):
        for t in app["tasks"]:
            t.cancel()
        await asyncio.wait(app["tasks"], timeout=5)  # give Bluetooth a moment to disconnect cleanly
        sessions.close()

    app = web.Application()
    app["hub"] = hub
    app.router.add_get("/", index)
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/api/state", state)
    app.router.add_get("/api/series", series)
    app.router.add_get("/api/daily", daily)
    app.router.add_get("/api/hourly", hourly)
    app.router.add_get("/api/music/genres", music_genres)
    app.router.add_post("/api/music/playlist", music_playlist)
    app.router.add_post("/api/control", control)
    app.router.add_static("/static/", WEB)
    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)
    app.on_cleanup.append(on_cleanup)
    return app


def main():
    ap = argparse.ArgumentParser(description="CyberPad live dashboard (read-only, plus pause/start buttons)")
    ap.add_argument("--port", type=int, default=8642)
    ap.add_argument("--address", help="Pad MAC address (skip auto-detect)")
    ap.add_argument("--hr-address", help="Heart-rate sensor MAC address (default: first WHOOP / 0x180D found)")
    ap.add_argument("--no-hr", action="store_true", help="Don't look for a heart-rate sensor")
    ap.add_argument("--open", action="store_true", help="Open the dashboard in the browser")
    ap.add_argument("--replay", help="Replay a discovery raw log instead of using Bluetooth (testing)")
    ap.add_argument("--replay-speed", type=float, default=1.0)
    ap.add_argument("--db", help="SQLite path (default data/sessions.sqlite)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    print(f"CyberPad dashboard → http://127.0.0.1:{args.port}/   (Ctrl+C to stop)")
    web.run_app(build_app(args), host="127.0.0.1", port=args.port, print=None, shutdown_timeout=3)


if __name__ == "__main__":
    main()
