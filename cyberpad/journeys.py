"""Gamified journeys, derived purely from distance walked (no extra state to corrupt).

Today track — short city walks, chained: the current walk stays the target until its distance is
covered (even across days), then the next one starts and the extra distance carries over. The order
is a fixed shuffle of the catalogue (starting with Louvre → Eiffel Tower, never the same city twice
in a row), so walks don't repeat until the whole catalogue is done; then a new round begins.

Overall track — famous long journeys as a ladder: lifetime distance vs. each journey's length,
smallest first. The current rung is the first one not yet reached.

Distances: short walks are OpenStreetMap walking routes (tools/build_short_routes.py); long
journeys are published lengths with a source URL per item (journeys_long.json).
"""

import json
import pathlib
import random

HERE = pathlib.Path(__file__).resolve().parent
FIRST = ("Louvre", "Eiffel Tower")
SEED = 20261130


def _load(name):
    p = HERE / name
    return json.loads(p.read_text()) if p.exists() else []


def order_short(routes, seed=SEED):
    """Fixed pseudo-random order; FIRST walk leads; no city twice in a row (when avoidable)."""
    rng = random.Random(seed)
    pool = routes[:]
    rng.shuffle(pool)
    first = [r for r in pool if (r["from"], r["to"]) == FIRST]
    rest = [r for r in pool if (r["from"], r["to"]) != FIRST]
    out = first[:1]
    while rest:
        i = next((k for k, r in enumerate(rest) if not out or r["city"] != out[-1]["city"]), 0)
        out.append(rest.pop(i))
    return out


class Journeys:
    def __init__(self, short=None, long=None):
        self.short = order_short(short if short is not None else _load("journeys_short.json"))
        self.long = sorted(long if long is not None else _load("journeys_long.json"), key=lambda j: j["km"])
        self._short_cum = []
        acc = 0.0
        for r in self.short:
            acc += r["km"] * 1000
            self._short_cum.append(acc)  # metres at which walk i is completed (within one round)

    # ---- today track ------------------------------------------------------------------
    def _short_pos(self, m: float):
        """(round, index, metres into that walk) for a lifetime distance m."""
        total = self._short_cum[-1]
        rnd, within = divmod(m, total)
        start = 0.0
        for i, end in enumerate(self._short_cum):
            if within < end:
                return int(rnd), i, within - start
            start = end
        return int(rnd) + 1, 0, 0.0

    def today(self, lifetime_m: float, today_m: float) -> dict | None:
        if not self.short:
            return None
        rnd, i, into = self._short_pos(lifetime_m)
        cur = self.short[i]
        # walks completed today: those whose finishing point lies in (lifetime - today, lifetime]
        done, n = [], len(self.short)
        r0, i0, _ = self._short_pos(max(0.0, lifetime_m - today_m))
        k, idx = r0 * n + i0, rnd * n + i
        while k < idx and len(done) < 50:
            done.append(self.short[k % n])
            k += 1
        nxt = self.short[(i + 1) % n]
        return {
            "walk": cur, "number": rnd * n + i + 1, "of": n, "round": rnd + 1,
            "done_m": round(into), "total_m": round(cur["km"] * 1000),
            "pct": min(99.9, 100 * into / (cur["km"] * 1000)),
            "completed_today": done, "next": nxt, "today_m": round(today_m),
        }

    # ---- overall track ----------------------------------------------------------------
    def overall(self, lifetime_m: float) -> dict | None:
        if not self.long:
            return None
        km = lifetime_m / 1000
        done = [j for j in self.long if j["km"] <= km]
        todo = [j for j in self.long if j["km"] > km]
        if todo:
            cur = todo[0]
            return {"journey": cur, "pct": 100 * km / cur["km"], "lifetime_m": round(lifetime_m),
                    "done": done[-3:][::-1], "done_count": len(done), "of": len(self.long), "next": todo[1] if len(todo) > 1 else None}
        top = self.long[-1]  # beyond the biggest: count laps of it
        laps = km / top["km"]
        return {"journey": top, "pct": 100 * (laps % 1), "laps": int(laps), "lifetime_m": round(lifetime_m),
                "done": done[-3:][::-1], "done_count": len(done), "of": len(self.long), "next": None}

    def state(self, lifetime_m: float, today_m: float) -> dict:
        return {"today": self.today(lifetime_m, today_m), "overall": self.overall(lifetime_m)}
