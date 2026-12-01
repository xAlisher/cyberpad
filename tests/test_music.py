import random

from cyberpad import music

SONGS = [
    {"id": "1", "artist": "A", "bpm": 87, "genre": "Trip Hop"},
    {"id": "2", "artist": "A", "bpm": 88, "genre": "Trip-Hop"},
    {"id": "3", "artist": "B", "bpm": 90, "genre": "Ambient"},
    {"id": "4", "artist": "C", "bpm": 174, "genre": "Drum & Bass"},
    {"id": "5", "artist": "D", "bpm": 44, "genres": [{"name": "Ambient"}, {"name": "Dub"}]},
    {"id": "6", "artist": "E", "bpm": None, "genre": "Ambient"},
    {"id": "7", "artist": "F", "bpm": 85, "genre": "Jazz"},
]


def ids(xs):
    return sorted(s["id"] for s in xs)


def test_tolerance_and_half_double():
    assert ids(music.candidates(SONGS, 87, 1, False)) == ["1", "2"]
    assert ids(music.candidates(SONGS, 87, 2, False)) == ["1", "2", "7"]
    assert ids(music.candidates(SONGS, 87, 1, True)) == ["1", "2", "4", "5"]   # 174 = double, 44 ≈ half (43.5)


def test_genre_spellings_merge():
    assert ids(music.candidates(SONGS, 87, 1, False, "trip hop")) == ["1", "2"]
    g = music.genre_counts(music.candidates(SONGS, 87, 2, True))
    assert {"genre": "Trip Hop", "count": 2} in g or {"genre": "Trip-Hop", "count": 2} in g
    assert ids(music.candidates(SONGS, 87, 1, True, "Dub")) == ["5"]


def test_pick_spreads_artists_and_caps_count():
    pool = [{"id": f"{a}{i}", "artist": a} for a in "ABC" for i in range(5)]
    out = music.pick(pool, 6, random.Random(1))
    assert len(out) == 6 and len({s["id"] for s in out}) == 6
    assert all(out[i]["artist"] != out[i + 1]["artist"] for i in range(5))
    assert len(music.pick(pool[:2], 10)) == 2


def test_pick_skips_duplicate_copies():
    pool = [{"id": "1", "artist": "Laika", "title": "Coming Down Glass"},
            {"id": "2", "artist": "laika", "title": "Coming Down Glass"},
            {"id": "3", "artist": "Laika", "title": "Other"}]
    out = music.pick(pool, 10)
    assert len(out) == 2 and {s["title"] for s in out} == {"Coming Down Glass", "Other"}
