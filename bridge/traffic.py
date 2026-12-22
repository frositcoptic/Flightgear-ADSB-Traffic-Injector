"""Track live ADS-B aircraft and transmit them as FlightGear multiplayer traffic."""

import logging
import math
import socket
import time
from dataclasses import dataclass

from .adsb import make_source
from .fgnet import FGTelnet
from .geo import destination_point, haversine_nm, lerp_angle, wrap_deg
from .models import ModelResolver
from .mp import build_position_packet, sanitize_callsign

LOG = logging.getLogger(__name__)

STATUS_ROOT = "/addons/live-traffic"


@dataclass
class TrackedAircraft:
    hex: str
    callsign: str
    model: str
    lat: float
    lon: float
    alt_ft: float
    track_deg: float
    ground_speed_kt: float
    vertical_rate_fpm: float
    on_ground: bool
    last_update: float
    last_send: float = 0.0
    pitch_deg: float = 0.0
    roll_deg: float = 0.0

    def dead_reckon(self, now, max_age_sec):
        """Extrapolate position/altitude between ADS-B updates."""
        dt = min(max(0.0, now - self.last_update), max_age_sec)
        if dt <= 0.0:
            return
        dist_nm = self.ground_speed_kt * dt / 3600.0
        if dist_nm > 0.0001:
            self.lat, self.lon = destination_point(self.lat, self.lon, self.track_deg, dist_nm)
        self.alt_ft = max(0.0, self.alt_ft + self.vertical_rate_fpm * dt / 60.0)
        # Gently level the wings when no fresh turn information is arriving
        self.roll_deg *= 0.9

    def update(self, state, model, now):
        """Smooth new ADS-B observations into the current track."""
        dt = now - self.last_update
        if dt > 30.0:
            alpha_hdg, alpha_other = 1.0, 1.0
        else:
            alpha_hdg, alpha_other = 0.55, 0.65

        turn_rate = 0.0
        if dt > 0.5 and not state.on_ground:
            delta = wrap_deg(state.track_deg - self.track_deg)
            turn_rate = max(-6.0, min(6.0, delta / dt))  # deg/sec

        self.callsign = sanitize_callsign(state.callsign or self.hex[-7:], fallback=self.hex[-7:] or "ADSB")
        self.model = model
        self.track_deg = lerp_angle(self.track_deg, state.track_deg, alpha_hdg)
        self.ground_speed_kt += alpha_other * (state.ground_speed_kt - self.ground_speed_kt)
        self.vertical_rate_fpm += alpha_other * (state.vertical_rate_fpm - self.vertical_rate_fpm)
        self.alt_ft += alpha_other * (state.alt_ft - self.alt_ft)
        # Snap position on every fresh ADS-B report (no accumulating extrapolation error)
        self.lat, self.lon = state.lat, state.lon
        self.on_ground = state.on_ground
        self.last_update = now

        speed_mps = max(self.ground_speed_kt * 0.514444, 40.0)
        vs_mps = self.vertical_rate_fpm * 0.00508
        target_pitch = max(-15.0, min(15.0, math.degrees(math.atan2(vs_mps, speed_mps))))
        target_roll = max(-30.0, min(30.0, turn_rate * 3.0)) if not state.on_ground else 0.0
        self.pitch_deg += alpha_other * (target_pitch - self.pitch_deg)
        self.roll_deg += alpha_other * (target_roll - self.roll_deg)


class TrafficEngine:
    def __init__(self, config, source=None, telnet=None, sock=None):
        self.config = config
        self.source = source or make_source(config["source"], config)
        self.resolver = ModelResolver(config)
        self.telnet = telnet or FGTelnet(config["fg_host"], config["telnet_port"])
        self.sock = sock or socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.tracked = {}
        self.user_lat = None
        self.user_lon = None
        self.own_callsign = ""
        self.fg_connected = False
        self.mp_clock_base = 0.0
        self.mp_clock_wall = time.monotonic()
        self.last_fg_poll = 0.0
        self.last_source_poll = 0.0
        self.last_status_write = 0.0
        self.last_error = ""
        self.last_update = ""
        self.running = False

    def mp_clock_now(self):
        """Current FlightGear MP protocol clock (works with or without simple-time)."""
        return self.mp_clock_base + (time.monotonic() - self.mp_clock_wall)

    def sync_fg(self, now=None):
        """Read user position and MP clock from FlightGear via telnet."""
        now = now if now is not None else time.monotonic()
        try:
            lat = self.telnet.get_number("/position/latitude-deg")
            lon = self.telnet.get_number("/position/longitude-deg")
            if lat is None or lon is None:
                raise ConnectionError("User position unavailable (still loading aircraft?)")
            mp_clock = self.telnet.get_number("/sim/time/mp-clock-sec", self.mp_clock_now())
            own = self.telnet.get_string("/sim/multiplay/callsign", "")
            self.user_lat, self.user_lon = lat, lon
            self.own_callsign = sanitize_callsign(own.split()[0] if own else "", fallback="__NONE__")
            self.mp_clock_base = mp_clock
            self.mp_clock_wall = now
            self.fg_connected = True
            self.last_fg_poll = now
            self.last_error = ""
            return True
        except (OSError, ConnectionError) as exc:
            if self.fg_connected:
                LOG.warning("FlightGear telnet disconnected: %s", exc)
            self.fg_connected = False
            self.last_error = f"FlightGear telnet: {exc}"
            self.telnet.close()
            return False

    def poll_adsb(self, now=None):
        """Fetch current aircraft from the configured ADS-B source."""
        now = now if now is not None else time.monotonic()
        if self.user_lat is None or self.user_lon is None:
            return 0
        try:
            states = self.source.fetch(self.user_lat, self.user_lon, self.config["radius_nm"])
        except Exception as exc:  # network errors must not kill the send loop
            LOG.warning("ADS-B fetch failed (%s): %s", self.source.name, exc)
            self.last_error = f"{self.source.name}: {exc}"
            self.last_source_poll = now
            return 0

        max_age = self.config["max_age_sec"]
        radius = self.config["radius_nm"]
        used_callsigns = set()
        for state in states:
            if not state.hex:
                continue
            if state.on_ground and not self.config.get("include_ground", False):
                continue
            if time.time() - state.timestamp > max_age:
                continue
            if haversine_nm(self.user_lat, self.user_lon, state.lat, state.lon) > radius + 5:
                continue

            model = self.resolver.resolve(state.aircraft_type)
            callsign = sanitize_callsign(state.callsign or state.hex[-7:], fallback=state.hex[-7:] or "ADSB")
            if callsign == self.own_callsign or callsign in used_callsigns:
                callsign = sanitize_callsign(state.hex[-7:], fallback="ADSB")
            if callsign in used_callsigns:
                continue
            used_callsigns.add(callsign)

            track = self.tracked.get(state.hex)
            if track is None:
                track = TrackedAircraft(
                    hex=state.hex,
                    callsign=callsign,
                    model=model,
                    lat=state.lat,
                    lon=state.lon,
                    alt_ft=state.alt_ft,
                    track_deg=state.track_deg,
                    ground_speed_kt=state.ground_speed_kt,
                    vertical_rate_fpm=state.vertical_rate_fpm,
                    on_ground=state.on_ground,
                    last_update=now,
                )
                self.tracked[state.hex] = track
            else:
                track.update(state, model, now)

        # Keep the closest aircraft up to max_aircraft
        ordered = sorted(
            self.tracked.items(),
            key=lambda kv: haversine_nm(self.user_lat, self.user_lon, kv[1].lat, kv[1].lon),
        )
        self.tracked = dict(ordered[: self.config["max_aircraft"]])
        self.last_source_poll = now
        self.last_update = time.strftime("%H:%M:%S", time.gmtime())
        self.last_error = ""
        LOG.debug("ADS-B poll: %d states in range, %d tracked", len(states), len(self.tracked))
        return len(self.tracked)

    def prune(self, now):
        """Drop aircraft that are stale or have flown outside the radius."""
        max_age = self.config["max_age_sec"] + self.config["poll_interval_sec"] * 2
        for key in list(self.tracked):
            ac = self.tracked[key]
            if now - ac.last_update > max_age:
                del self.tracked[key]
            elif haversine_nm(self.user_lat, self.user_lon, ac.lat, ac.lon) > self.config["radius_nm"] + 15:
                del self.tracked[key]

    def send_due(self, now, mp_time):
        """Send an MP position packet for every aircraft due for an update."""
        interval = 1.0 / max(0.1, self.config["send_hz"])
        target = (self.config["fg_host"], self.config["mp_port"])
        sent = 0
        for ac in self.tracked.values():
            if now - ac.last_send < interval:
                continue
            ac.dead_reckon(now, self.config["max_age_sec"])
            pkt = build_position_packet(
                callsign=ac.callsign,
                model_path=ac.model,
                lat_deg=ac.lat,
                lon_deg=ac.lon,
                alt_ft=ac.alt_ft,
                heading_deg=ac.track_deg,
                pitch_deg=ac.pitch_deg,
                roll_deg=ac.roll_deg,
                ground_speed_kt=ac.ground_speed_kt,
                vertical_rate_fpm=ac.vertical_rate_fpm,
                timestamp=mp_time,
            )
            try:
                self.sock.sendto(pkt, target)
                ac.last_send = now
                sent += 1
            except OSError as exc:
                LOG.warning("MP send failed: %s", exc)
        return sent

    def publish_status(self, now, force=False):
        """Write bridge status into FlightGear's property tree."""
        if not self.fg_connected:
            return
        if not force and now - self.last_status_write < 2.0:
            return
        values = [
            ("enabled", 1),
            ("connected", 1),
            ("source", f"'{self.source.name}'"),
            ("aircraft-count", len(self.tracked)),
            ("last-update", f"'{self.last_update}'"),
            ("last-error", f"'{self.last_error.replace(chr(39), '')}'"),
            ("user-latitude-deg", f"{self.user_lat:.6f}" if self.user_lat is not None else "0"),
            ("user-longitude-deg", f"{self.user_lon:.6f}" if self.user_lon is not None else "0"),
        ]
        for name, value in values:
            try:
                self.telnet.set(f"{STATUS_ROOT}/{name}", value)
            except (OSError, ConnectionError):
                self.fg_connected = False
                break
        self.last_status_write = now

    def step(self):
        """Perform one iteration of the main loop. Returns True on success."""
        now = time.monotonic()
        if not self.fg_connected or now - self.last_fg_poll >= 1.0:
            self.sync_fg(now)
        if self.fg_connected:
            if now - self.last_source_poll >= self.config["poll_interval_sec"]:
                self.poll_adsb(now)
            self.prune(now)
            self.send_due(now, self.mp_clock_now())
            self.publish_status(now)
        return self.fg_connected

    def run(self, stop_event=None):
        self.running = True
        LOG.info("Bridge started: source=%s radius=%s NM -> %s:%d",
                 self.source.name, self.config["radius_nm"],
                 self.config["fg_host"], self.config["mp_port"])
        try:
            while self.running and (stop_event is None or not stop_event.is_set()):
                try:
                    self.step()
                except Exception as exc:
                    LOG.exception("Unexpected bridge error: %s", exc)
                    self.last_error = str(exc)
                if stop_event is not None:
                    stop_event.wait(0.05)
                else:
                    time.sleep(0.05)
        finally:
            self.running = False
            if self.fg_connected:
                try:
                    self.telnet.set(f"{STATUS_ROOT}/connected", 0)
                    self.telnet.set(f"{STATUS_ROOT}/enabled", 0)
                    self.telnet.set_string(f"{STATUS_ROOT}/status", "Bridge stopped")
                except (OSError, ConnectionError):
                    pass
            self.telnet.close()
            self.sock.close()
            LOG.info("Bridge stopped")
