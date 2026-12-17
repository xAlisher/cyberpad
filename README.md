# CyberPad dashboard

A small app that runs on your own computer and shows what your UREVO CyberPad walking pad sends over Bluetooth, live, in a browser tab.

- **Listens, plus a few buttons.** Apart from **Pause**, **Start**, **speed** and **incline** it only listens. Pause takes one tap (or the Space key). Start needs a second tap within 3 seconds, so a stray click never starts the belt. Speed (±0.1 / ±0.5 km/h) and incline (±1 %) only work while the belt is moving, stay inside the pad's own range (1–6 km/h, 0–14 %), and change at most 1 km/h or 2 % per tap. Only the dashboard page itself can use the buttons, not other websites. Tests check all of this in the code.
- **Local only.** No cloud, no account, no telemetry. The page opens only on this computer (`127.0.0.1`). The one exception is optional: walking playlists talk to your own Navidrome server.

## Start

```
./run.sh
```

The first start sets things up, which takes about a minute. After that the dashboard opens at **http://127.0.0.1:8642/**.
Leave the terminal window open while you use it. Press **Ctrl+C** in that window to stop it.

For a narrow side window, just drag the browser window to about 360 px wide. The layout adapts.

## Start automatically

```
./autostart.sh
```

After that the dashboard starts by itself every time you log in, and restarts itself if it ever
crashes. It runs in the background: open http://127.0.0.1:8642/ (or run `./run.sh`, which just
opens the page when the dashboard is already running). `./autostart.sh off` turns it off again,
`./autostart.sh status` shows whether it is running.

It also puts today's distance in the top bar (e.g. `5.34 km`; green footprints while you walk,
grey when you don't, `– km` when the dashboard isn't running). Click it for today's time, steps
and calories, or to open the dashboard. The bar indicator only asks the dashboard on this
computer; it never talks to the pad itself.

Its menu also has **Pause** and **Resume**. Whenever the belt stops after at least a minute of
walking (paused from here, the dashboard or the remote, or the pad timing out), the speed and
incline you were holding are saved. Resume starts the belt and steps it back to them, 1 km/h /
2 % at a time, even if the pad reset itself in between. The saved values are in
`data/resume.json`.

The pad forgets a pause sooner when it came from this app (about 1–2 minutes) than from its
remote (about 9 minutes): after that it comes back flat and slow. Resume undoes that, incline
first, because the incline motor is the slow part.

## Install (once)

You need:
- Linux with Bluetooth turned on. The Bluetooth service ("BlueZ") comes with most desktop Linux.
- Python 3.10 or newer, which most Linux systems already have.

That's all. `run.sh` installs everything else into a private folder (`.venv`) inside this project.

## What you'll see

| Area | What it shows |
|---|---|
| Graphs (top) | **Day**: one bar per hour for distance and average incline (while walking). Use ‹ › to step through days. Hover or tap a bar to see distance, walking minutes, incline and average heart rate for that hour. **14 days**: distance per day; click a day to see its hours. |
| Top right | **♥ WHOOP** lights up when your heart-rate strap is connected. The pad's connection: *Looking for the pad* → *Connecting* → **Connected**. It shows *Pad asleep · waiting* when the pad turns off, and reconnects by itself when it wakes up. |
| Big tiles | Speed, time, distance, calories, steps. Pace is marked **calculated** because the app works it out from speed; the pad doesn't send it. Steps are marked **pad extra** because they come from a UREVO-specific addition, not the standard. Incline (and any other field) gets a tile once it is above zero. |
| Cadence & Music | Steps per minute over the last 30 s of walking, worked out from the pad's step counter (**calculated**). One step per beat, so the same number is the music tempo: a song at that BPM matches your walk. Songs at half or double that tempo fit too, and the tile shows both. |
| Small note | Fields the pad sends but that have only ever been 0, such as heart rate without a chest strap. |
| Today | Today's totals and a list of walks, with average and max heart rate when the WHOOP was connected. Walks are saved in `data/sessions.sqlite`. |
| Events | Pad events such as "Started by user", training status changes, connects and disconnects. |
| Device | Manufacturer, model, firmware, speed and incline range, and the feature list the pad advertises. |
| Raw | Click to open. Every Bluetooth characteristic with its latest raw bytes, including UREVO's own channels. |

## What the pad exposes

Measured on a URTM051 with firmware V90.08.15.

**Live:** speed (0.1 km/h steps), distance (10 m steps), calories (total), elapsed time, incline, steps (UREVO extra).
**Sent, but always 0 so far:** heart rate (would need a heart-rate strap paired to the pad), elevation gain and loss, calories per hour and per minute, ramp angle.
**Heart rate** comes from the WHOOP (see above), not from the pad.
**Not sent at all:** pace, average speed, MET, power, remaining time.
**Static:** speed range 1.0–6.0 km/h, incline range 0–14 % in 1 % steps, heart-rate range 40–240 bpm.
**UREVO's own channels** (`fee0`, `fff0`, `5833ff01…`): silent when only listened to. They probably answer only after the UREVO app sends them commands, and this app never does.

The full technical findings are in `docs/ble-findings.md`.

## Journeys (the fun part)

Your walking distance moves you along famous walks and journeys:

- **Today**: real walks between landmarks in cities around the world, starting with Louvre → Eiffel Tower (3.75 km). A walk stays your target until you've covered its distance, even if that takes a few days. Then the next one starts, and extra metres carry over. There are 135 walks in 90+ cities, about 360 km in total, shuffled so the same city never comes twice in a row and nothing repeats for months.
- **Overall**: your lifetime distance climbs a ladder of 50 famous distances, from a 5 km parkrun and a marathon up through Hadrian's Wall, the Camino Francés and Route 66 to the Great Wall and the Earth's equator.
- When you finish a walk or a journey, its card lights up for a moment and the event log notes it.

The distances are real. City walks are walking routes on OpenStreetMap paths (worked out once by `tools/build_short_routes.py`). Long journeys use published lengths, and each one has a source link in `cyberpad/journeys_long.json`.

## Walking playlists (Navidrome)

The **♪ Create playlist** button under the tiles makes a playlist on your own
[Navidrome](https://www.navidrome.org/) server from tracks whose BPM tag matches your steps:

- **Tempo:** filled in with your cadence right now. You can change it.
- **Match:** ± 1 or ± 2 BPM.
- **Also half & double tempo** (on by default): at 85 steps/min, a 170 BPM drum & bass track also fits.
- **Genre:** only genres that have matching tracks are listed, with how many there are. Spellings
  like "Trip Hop" and "Trip-Hop" count as one.
- **Tracks:** how many to put in. They're picked at random, with artists spread out and duplicate
  copies of the same song skipped.

The playlist appears in Navidrome as e.g. "Walk 87 BPM · Trip Hop · 1 Dec 15:20", ready on any player
connected to it. Tracks without a BPM tag are never picked.

Setup, once: create `~/.config/cyberpad/navidrome.json` (it stays outside the project folder, so the
password never lands in the repo):

```json
{"url": "https://your-navidrome:4533", "user": "you", "password": "your password"}
```

This is the only thing the app sends over the network, and only when you open the dialog or press
Create. It goes to your own server and never touches the pad.

## Heart rate from WHOOP

The dashboard reads your heart rate straight from the WHOOP over Bluetooth, read-only. It needs no WHOOP account and nothing goes to the cloud.
1. In the WHOOP app, turn on **Broadcast Heart Rate**. It's in the device or strap settings.
2. Start the dashboard. **♥ WHOOP** lights up within about 10 seconds, and a Heart rate tile and graph appear.

- It shows heart rate (once a second) and the strap's battery level, which appears under Device.
- If the strap is off your wrist or out of range, the tile dims. No made-up value is shown.
- Any other standard Bluetooth heart-rate strap works the same way. To pick one by address: `./run.sh --hr-address AA:BB:CC:DD:EE:FF`.
- If you don't want heart rate: `./run.sh --no-hr`

## Problems

**"Looking for the pad…" never changes (device not found)**
1. Make sure the pad is switched on. It may need a press on the remote to wake up.
2. **Close the UREVO app on your phone**, or turn off the phone's Bluetooth. The pad accepts only one connection at a time and stops being visible while the phone holds it.
3. Make sure Bluetooth is on for this computer: `bluetoothctl show` should say `Powered: yes`.
   If it doesn't, run `bluetoothctl power on`.
4. Still nothing? Switch the pad off, wait 10 seconds, and switch it on again.

**"Already connected" / it connects and then drops straight away**
Another app, or an earlier run, still holds the pad. Close the phone app first. Then release the pad from this computer's side:

```
bluetoothctl disconnect AA:BB:CC:DD:EE:FF
```

Use your pad's address, which is shown under **Device → Address** on the dashboard. It reconnects by itself within a few seconds.

**Two dashboards / "Port 8642 is used by another program"**
If CyberPad is already running, `./run.sh` just opens it again. If something else uses that port, start on another one: `./run.sh --port 8643`.

**More than one walking pad nearby**
Choose yours by address (shown under **Device → Address** on the dashboard): `./run.sh --address AA:BB:CC:DD:EE:FF`

## For later / technical notes

- `./run.sh --replay tests/fixtures/sample-walk.log` replays a recorded walk without the pad, for testing.
- `.venv/bin/python -m pytest` runs the tests. They cover the FTMS parser (checked against the Bluetooth SIG FTMS spec and its GATT Supplement, using packets captured from this pad), session logging, and the safety guard (only pause, start and small in-range speed/incline steps can ever be sent, from one file: `cyberpad/control.py`).
- `discovery/discover.py` is the original read-only Bluetooth explorer.
- Code: `cyberpad/` (Bluetooth link, parser, sessions, server), `web/` (the page).
