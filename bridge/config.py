"""Configuration loading and defaults."""

import json
import os
import sys
from pathlib import Path


def _base_dir():
    # When packaged as a standalone exe (PyInstaller), keep config/models next to the exe.
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = _base_dir()

DEFAULT_CONFIG = {
    # "adsb_lol", "opensky", "local_readsb"
    "source": "adsb_lol",
    "radius_nm": 60,
    "max_aircraft": 80,
    "poll_interval_sec": 4.0,
    "send_hz": 2.0,
    "max_age_sec": 35.0,
    "fg_host": "127.0.0.1",
    "telnet_port": 5503,
    "mp_port": 5000,
    "fg_data_dir": "",
    "aircraft_dirs": [],
    "model_map_file": "models.json",
    "local_adsb_url": "http://127.0.0.1:8080/data/aircraft.json",
    "opensky_client_id": "",
    "opensky_client_secret": "",
    "user_agent": "FG-LiveTraffic-Injector/0.1",
    "http_timeout_sec": 8.0,
    "log_level": "INFO",
}


def load_config(path=None):
    """Return a config dict with defaults filled in from config.json."""
    cfg = dict(DEFAULT_CONFIG)
    path = Path(path) if path else BASE_DIR / "config.json"
    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            user_cfg = json.load(fh)
        cfg.update(user_cfg)

    # Auto-detect FG_DATA if not configured
    if not cfg["fg_data_dir"]:
        candidates = [
            os.environ.get("FG_ROOT", ""),
            str(BASE_DIR / "fgdata"),
            r"C:\Users\adria\FlightGear\Downloads\fgdata_2024_1",
        ]
        for cand in candidates:
            if cand and (Path(cand) / "Aircraft").is_dir():
                cfg["fg_data_dir"] = cand
                break

    # Include FG_DATA roots and the bundled fallback model dir in the search path.
    # FG_DATA itself is needed for AI/Aircraft/... multiplayer model paths.
    dirs = [str(Path(d)) for d in cfg["aircraft_dirs"] if d]
    if cfg["fg_data_dir"]:
        fg_root = Path(cfg["fg_data_dir"])
        for candidate in (fg_root, fg_root / "Aircraft", fg_root / "AI"):
            cand = str(candidate)
            if candidate.is_dir() and cand not in dirs:
                dirs.append(cand)
    bundled_models = str(BASE_DIR / "addon" / "Models")
    if bundled_models not in dirs:
        dirs.append(bundled_models)
    cfg["aircraft_dirs"] = dirs

    return cfg


def load_model_map(path=None):
    """Load the ICAO-type -> FlightGear model mapping."""
    path = Path(path) if path else BASE_DIR / (DEFAULT_CONFIG["model_map_file"])
    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    return {"families": {}, "exact": {}}
