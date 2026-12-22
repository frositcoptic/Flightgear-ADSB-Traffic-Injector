# FlightGear Live ADS-B Traffic

Injects **real-world aircraft** from live ADS-B feeds into FlightGear as multiplayer
traffic, so you see actual airliners and general aviation around your aircraft.

```
Live ADS-B feed --> Python bridge --(local MP UDP :5000)--> FlightGear
        ^                   |
        |                   +--(telnet :5503)--> position + MP clock + status properties
   adsb.lol / OpenSky / local readsb
```

## Easiest way to use (Windows, no Python)

1. **Download** `LiveTrafficBridge.zip` from the [Releases](https://github.com/frositcoptic/Flightgear-ADSB-Traffic-Injector/releases) page and unzip it somewhere (e.g. your Desktop).
2. **Add FlightGear launch options.** In the FlightGear launcher go to **Settings → Additional Settings** and paste this (change the path to where you unzipped it):

   ```text
   --addon="C:\PATH\TO\LiveTrafficBridge\addon" --multiplay=in,10,127.0.0.1,5000 --telnet=socket,bi,60,127.0.0.1,5503,tcp
   ```

   Example:
   ```text
   --addon="C:\Users\YOU\Desktop\LiveTrafficBridge\addon" --multiplay=in,10,127.0.0.1,5000 --telnet=socket,bi,60,127.0.0.1,5503,tcp
   ```

3. **Start FlightGear** and load your aircraft as normal.
4. **Start the bridge.** Double-click `Start Live Traffic Bridge.bat` in the unzipped folder.
   - No window will appear (it runs in the background). This is normal.
   - No Python install needed.
5. **Check it’s working.** In FlightGear open **Live Traffic → ADS-B Traffic Status**. Real nearby aircraft should appear around you.

**To stop:** open Task Manager and end `LiveTrafficBridge.exe`.

**Notes / troubleshooting (quick):**
- Windows SmartScreen may warn because the app is unsigned - click **More info -> Run anyway**.
- Needs an internet connection (for live ADS-B data).
- Defaults are conservative: 15 NM radius / 20 aircraft. Edit `config.json` to change.
- Logs are written to `bridge.log` next to the exe.
- If you see no traffic, make sure you started FlightGear with the launch options above and that your aircraft is loaded.

## Easiest way to use (macOS / Linux)

macOS and Linux use the same bridge (it's pure Python, no compile needed). You just need **Python 3** installed (most Linux distros have it; on macOS install from python.org or `brew install python`).

1. **Download** `FlightGear-Live-Traffic-source.zip` (or `.tar.gz`) from the [Releases](https://github.com/frositcoptic/Flightgear-ADSB-Traffic-Injector/releases/latest) page and unzip it somewhere (e.g. your Desktop).
2. **Add FlightGear launch options.** In the FlightGear launcher go to **Settings -> Additional Settings** and paste this (change the path to where you unzipped it):

   ```text
   --addon="/full/path/to/FlightGear-Live-Traffic/addon" --multiplay=in,10,127.0.0.1,5000 --telnet=socket,bi,60,127.0.0.1,5503,tcp
   ```

   Example (Linux):
   ```text
   --addon="/home/you/Desktop/FlightGear-Live-Traffic/addon" --multiplay=in,10,127.0.0.1,5000 --telnet=socket,bi,60,127.0.0.1,5503,tcp
   ```

   Example (macOS):
   ```text
   --addon="/Users/you/Desktop/FlightGear-Live-Traffic/addon" --multiplay=in,10,127.0.0.1,5000 --telnet=socket,bi,60,127.0.0.1,5503,tcp
   ```

3. **Start FlightGear** and load your aircraft as normal.
4. **Start the bridge:**
   - **macOS (easy):** double-click `Start Live Traffic Bridge.command`. (If macOS blocks it, right-click -> Open once, or run `chmod +x "Start Live Traffic Bridge.command" run_bridge.sh` in Terminal first.)
   - **Linux / Terminal:**
     ```bash
     cd /path/to/FlightGear-Live-Traffic
     chmod +x run_bridge.sh "Start Live Traffic Bridge.sh"
     ./run_bridge.sh
     ```
5. **Check it's working.** In FlightGear open **Live Traffic -> ADS-B Traffic Status**. Real nearby aircraft should appear around you.

**To stop:** press `Ctrl+C` in the terminal running the bridge (or close that terminal).

**Notes:**
- Needs an internet connection (for live ADS-B data).
- Defaults are conservative: 15 NM radius / 20 aircraft. Edit `config.json` to change.

## Run from source (Python / developers)

### Requirements

- **FlightGear 2024.1.x** (tested against 2024.1 on Windows; also works on Linux/macOS)
- **Python 3.10+** (standard library only — no `pip install` needed)
- Internet access for the ADS-B feed (or a local readsb/dump1090 receiver)

### Quick start

1. Start FlightGear with local multiplayer input and the telnet interface enabled:

   ```bat
   "C:\Program Files\FlightGear 2024.1\bin\fgfs.exe" ^
     --addon="C:\PATH\TO\flightgear-live-traffic\addon" ^
     --multiplay=in,10,127.0.0.1,5000 ^
     --telnet=socket,bi,60,127.0.0.1,5503,tcp
   ```

   - `--multiplay=in,10,127.0.0.1,5000` opens a **local-only** MP receive port. Nothing is transmitted to public MP servers.
   - `--telnet=socket,bi,60,127.0.0.1,5503,tcp` lets the bridge read your position and FlightGear's MP clock, and write status properties.
   - `--addon=...` loads the in-sim status UI without copying files. To install permanently instead, copy the contents of `addon/` into `%APPDATA%\flightgear.org\Addons\flightgear-live-traffic\` and omit `--addon`.

2. Once your aircraft is loaded, start the bridge in a separate terminal:

   ```bat
   cd C:\PATH\TO\flightgear-live-traffic
   run_bridge.bat
   ```

   Or with options:

   ```bat
   python -m bridge.main --source adsb_lol --radius 80 --max-aircraft 100
   ```

3. In FlightGear, open **Live Traffic → ADS-B Traffic Status** to see the bridge status, active source, injected aircraft count and last update time.

## How it works

- Every `poll_interval_sec` (default 5 s), the bridge fetches aircraft within `radius_nm` of your **current** position (so traffic follows you as you fly).
- Between polls, aircraft positions are dead-reckoned from groundspeed/track and vertical rate, with heading/speed smoothed to avoid jumps.
- Each aircraft is transmitted at `send_hz` (default 1 Hz) as a FlightGear multiplayer v1/v2 position packet (232 bytes, XDR big-endian) with ECEF position, body->ECEF orientation quaternion axis-angle, ECEF velocity, and a model path resolved from `models.json`.
- Packet timestamps use FlightGear's own `/sim/time/mp-clock-sec` clock so interpolation works whether or not *simple-time* mode is enabled.
- Callsigns are sanitized to at most 7 uppercase `[A-Z0-9-]` characters and never collide with your own MP callsign.

## ADS-B sources

Set `"source"` in `config.json` or pass `--source`:

| Source | Value | Notes |
| --- | --- | --- |
| adsb.lol (default) | `adsb_lol` | Free, no key, ODbL data; `https://api.adsb.lol/v2/lat/.../lon/.../dist/...` |
| OpenSky Network | `opensky` | Anonymous ~400 requests/day; set `opensky_client_id` / `opensky_client_secret` in `config.json` for 4000/day |
| Local receiver | `local_readsb` | Reads `http://127.0.0.1:8080/data/aircraft.json` from readsb / dump1090-fa / piaware |

## Configuration (`config.json`)

| Key | Default | Meaning |
| --- | --- | --- |
| `source` | `adsb_lol` | ADS-B data source |
| `radius_nm` | `15` | Search radius around your aircraft (NM) |
| `max_aircraft` | `20` | Maximum number of injected aircraft (closest first) |
| `poll_interval_sec` | `5.0` | ADS-B polling interval (seconds) |
| `send_hz` | `1.0` | MP position packets per second per aircraft |
| `max_age_sec` | `45.0` | Drop ADS-B reports older than this |
| `include_ground` | `false` | Also inject aircraft on the ground |
| `fg_host` | `127.0.0.1` | FlightGear host |
| `telnet_port` | `5503` | FlightGear telnet port |
| `mp_port` | `5000` | FlightGear local multiplayer input port |
| `fg_data_dir` | auto | Path to FG_DATA (auto-detected when possible) |
| `aircraft_dirs` | `[]` | Extra directories containing aircraft `-set.xml` files |
| `opensky_client_id`, `opensky_client_secret` | `""` | Optional OpenSky OAuth2 credentials |
| `log_level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |

### Aircraft models

`models.json` maps ICAO type codes (e.g. `A320`, `B738`, `B77W`, `E190`) to
FlightGear's lightweight AI traffic models shipped in `FG_DATA/AI/Aircraft/...`.
Unknown types use the `fallback` A320 model, and
`addon/Models/GenericAirliner/GenericAirliner.xml` is the last-resort visual.

To use your own airliner add-ons, add their parent directories to `aircraft_dirs`
and edit `models.json` to point at the desired `-set.xml` paths. Note that
FlightGear will only show a model that the receiving client can actually find on
disk; the built-in `AI/Aircraft` models work out of the box.

## Troubleshooting

- **"FlightGear telnet" error in the bridge console**: FlightGear is not running, the telnet port does not match, or your aircraft is still loading.
- **Bridge connected, 0 aircraft**: check internet connectivity, try `--log-level DEBUG`, or check the ADS-B source's rate limits (OpenSky anonymous quotas are low). Nearby traffic also depends on where you spawn.
- **Traffic appears but freezes/jumps wildly**: ensure you launched FlightGear with the flags above, and do not use different `--telnet-port` / `--mp-port` values without updating `config.json` to match.
- **Aircraft are invisible**: verify the model path in `models.json` exists under `FG_DATA` or one of `aircraft_dirs`; run with `--log-level DEBUG`.
- **No console window / how to stop the exe**: the standalone bridge runs in the background; stop it with Task Manager (`LiveTrafficBridge.exe`) and check `bridge.log`.

## Running tests

```bat
python -m unittest discover -s tests -v
```

## Why not Flightradar24 directly?

Flightradar24's Terms of Service prohibit automated scraping of their website,
and their official API (`https://fr24api.flightradar24.com/`) requires a paid
subscription. Free community ADS-B feeds (adsb.lol, OpenSky Network) publish the
same live flights under open data licences, so this project uses them by default.
The source layer is pluggable if you later obtain an official FR24 API key.

## Licence

GPL-3.0. ADS-B data courtesy of the community feed providers (adsb.lol / OpenSky Network).
