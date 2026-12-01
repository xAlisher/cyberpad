"""Walking playlists from your own Navidrome: tracks whose BPM matches your step cadence.

Talks only to the Navidrome server named in the config file below (Subsonic API, token auth).
Nothing here touches the pad. The config lives outside the project, so the password never
ends up in the repo:

    ~/.config/cyberpad/navidrome.json   {"url": "https://host:4533", "user": "...", "password": "..."}
"""

import hashlib
import json
import pathlib
import random
import re
import secrets
import time
from collections import Counter, defaultdict

import aiohttp

CONFIG = pathlib.Path.home() / ".config" / "cyberpad" / "navidrome.json"
CACHE_S = 6 * 3600       # re-read the library this often
PAGE = 500


def genre_key(name: str) -> str:
    """'Trip Hop', 'Trip-Hop' and 'trip hop' are the same genre."""
    return re.sub(r"[^0-9a-zа-яё]+", "", (name or "").lower())


def song_genres(s: dict) -> list[str]:
    names = [g.get("name", "") for g in s.get("genres") or []] or ([s["genre"]] if s.get("genre") else [])
    return [n for n in names if n.strip()]


def matches(bpm: float, target: float, tol: float, half_double: bool) -> bool:
    tempos = [target, target / 2, target * 2] if half_double else [target]
    return any(abs(bpm - t) <= tol + 1e-9 for t in tempos)


def candidates(songs, target, tol, half_double, genre=""):
    g = genre_key(genre)
    return [s for s in songs if s.get("bpm") and matches(s["bpm"], target, tol, half_double)
            and (not g or g in {genre_key(n) for n in song_genres(s)})]


def genre_counts(songs) -> list[dict]:
    """[{genre, count}] — spelling variants merged, shown under their most common spelling."""
    spell, count = defaultdict(Counter), Counter()
    for s in songs:
        for n in {genre_key(x): x for x in song_genres(s)}.values():
            k = genre_key(n)
            spell[k][n] += 1
            count[k] += 1
    return [{"genre": spell[k].most_common(1)[0][0], "count": c} for k, c in count.most_common()]


def pick(pool, count, rng=None):
    """Random, with artists spread out: shuffle, then take one track per artist in turn."""
    rng = rng or random.Random()
    pool = pool[:]
    rng.shuffle(pool)
    seen, by_artist = set(), defaultdict(list)
    for s in pool:
        artist, title = genre_key(s.get("artist", "")), genre_key(s.get("title", ""))
        if (artist, title) in seen and title:
            continue                                  # the same song in two albums / two copies
        seen.add((artist, title))
        by_artist[artist].append(s)
    queues = list(by_artist.values())
    rng.shuffle(queues)
    out = []
    while len(out) < count and queues:
        for q in queues:
            if q and len(out) < count:
                out.append(q.pop())
        queues = [q for q in queues if q]
    return out


class Navidrome:
    def __init__(self, config=CONFIG):
        self.config_path = pathlib.Path(config)
        self.songs, self.loaded_at, self.error = [], 0.0, None

    def _cfg(self):
        if not self.config_path.exists():
            return None
        return json.loads(self.config_path.read_text())

    @property
    def configured(self) -> bool:
        return self.config_path.exists()

    async def _call(self, http, method, params):
        c = self._cfg()
        salt = secrets.token_hex(6)
        q = {"u": c["user"], "t": hashlib.md5((c["password"] + salt).encode()).hexdigest(), "s": salt,
             "v": "1.16.1", "c": "cyberpad", "f": "json"}
        pairs = list(q.items()) + [(k, str(v)) for k, v in (params.items() if isinstance(params, dict) else params)]
        async with http.post(f"{c['url'].rstrip('/')}/rest/{method}", data=pairs) as r:
            body = (await r.json(content_type=None))["subsonic-response"]
        if body.get("status") != "ok":
            raise RuntimeError(body.get("error", {}).get("message", "Navidrome error"))
        return body

    async def library(self, force=False):
        if self.songs and not force and time.time() - self.loaded_at < CACHE_S:
            return self.songs
        songs, off = [], 0
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as http:
            while True:
                b = await self._call(http, "search3", {"query": "", "songCount": PAGE, "songOffset": off,
                                                       "artistCount": 0, "albumCount": 0})
                batch = b.get("searchResult3", {}).get("song", [])
                songs += [{k: s.get(k) for k in ("id", "title", "artist", "album", "genre", "genres", "bpm", "duration")}
                          for s in batch]
                off += PAGE
                if len(batch) < PAGE:
                    break
        self.songs, self.loaded_at = songs, time.time()
        return songs

    async def create_playlist(self, name, song_ids) -> dict:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as http:
            b = await self._call(http, "createPlaylist", [("name", name)] + [("songId", i) for i in song_ids])
        pl = b.get("playlist", {})
        return {"id": pl.get("id"), "name": pl.get("name", name), "count": pl.get("songCount", len(song_ids)),
                "url": f"{self._cfg()['url'].rstrip('/')}/app/#/playlist/{pl.get('id')}/show" if pl.get("id") else None}
