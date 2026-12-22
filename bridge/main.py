"""Entry point for the FlightGear Live ADS-B Traffic bridge.

Usage:
    python -m bridge.main [--config config.json] [--source adsb_lol] [--radius 60]
"""

import argparse
import logging
import signal
import sys
import threading
from pathlib import Path

from .config import BASE_DIR, load_config
from .traffic import TrafficEngine


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Inject live ADS-B traffic into FlightGear via multiplayer UDP")
    p.add_argument("--config", default=None, help="Path to config.json")
    p.add_argument("--source", choices=("adsb_lol", "opensky", "local_readsb"), help="Override ADS-B source")
    p.add_argument("--radius", type=float, help="Override search radius (NM)")
    p.add_argument("--max-aircraft", type=int, help="Override maximum number of injected aircraft")
    p.add_argument("--poll-interval", type=float, help="Override ADS-B poll interval (seconds)")
    p.add_argument("--send-hz", type=float, help="Override MP packet rate per aircraft")
    p.add_argument("--fg-host", help="FlightGear host (default 127.0.0.1)")
    p.add_argument("--telnet-port", type=int, help="FlightGear telnet port (default 5503)")
    p.add_argument("--mp-port", type=int, help="FlightGear multiplayer input port (default 5000)")
    p.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), help="Logging level")
    p.add_argument("--log-file", default=None, help="Write logs to this file (default: bridge.log next to app)")
    p.add_argument("--no-log-file", action="store_true", help="Do not write a log file")
    return p.parse_args(argv)


def setup_logging(level_name, log_file=None):
    level = getattr(logging, str(level_name).upper(), logging.INFO)
    handlers = []
    stream = getattr(sys, "stdout", None) or getattr(sys, "stderr", None)
    if stream is not None:
        handlers.append(logging.StreamHandler(stream))
    if log_file:
        try:
            handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
        except OSError:
            # Fall back to console-only if file can't be opened.
            pass
    if not handlers:
        handlers.append(logging.NullHandler())
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def main(argv=None):
    args = parse_args(argv)
    cfg = load_config(args.config)

    log_file = None
    if not args.no_log_file:
        log_file = args.log_file or str(BASE_DIR / "bridge.log")
    setup_logging(args.log_level or cfg.get("log_level", "INFO"), log_file)

    overrides = {
        "source": args.source,
        "radius_nm": args.radius,
        "max_aircraft": args.max_aircraft,
        "poll_interval_sec": args.poll_interval,
        "send_hz": args.send_hz,
        "fg_host": args.fg_host,
        "telnet_port": args.telnet_port,
        "mp_port": args.mp_port,
        "log_level": args.log_level,
    }
    cfg.update({k: v for k, v in overrides.items() if v is not None})

    stop_event = threading.Event()
    engine = TrafficEngine(cfg)

    def _handle_signal(signum, frame):
        log = logging.getLogger(__name__)
        log.info("Received signal %s, shutting down", signum)
        stop_event.set()

    if hasattr(signal, "SIGINT"):
        signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    try:
        engine.run(stop_event)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
