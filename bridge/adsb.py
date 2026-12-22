"""Pluggable live ADS-B data sources.

All sources produce a list of normalized AircraftState objects.
"""

import json
import logging
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import List, Optional

from .geo import MPS_TO_FPM, MPS_TO_KT, bounding_box, haversine_nm

LOG = logging.getLogger(__name__)


@dataclass
class AircraftState:
    hex: str
    callsign: str
    lat: float
    lon: float
    alt_ft: float
    ground_speed_kt: float
    track_deg: float
    vertical_rate_fpm: float
    aircraft_type: str = ""
    on_ground: bool = False
    timestamp: float = 0.0


def _num(value, default=None):
    if value is None or isinstance(value, bool):
        return default
    try:
        v = float(value)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def _http_json(url, config, headers=None):
    req_headers = {"User-Agent": config["user_agent"], "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=config["http_timeout_sec"]) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


class AdsbSource:
    """Base class for ADS-B feeds."""

    name = "base"

    def __init__(self, config):
        self.config = config

    def fetch(self, lat, lon, radius_nm):
        raise NotImplementedError


class AdsbLol(AdsbSource):
    """Free community ADS-B feed, no API key required (ODbL data)."""

    name = "adsb_lol"

    def fetch(self, lat, lon, radius_nm):
        radius = int(max(1, min(250, round(radius_nm))))
        url = f"https://api.adsb.lol/v2/lat/{lat:.5f}/lon/{lon:.5f}/dist/{radius}"
        data = _http_json(url, self.config)
        now = time.time()
        result = []
        for ac in data.get("ac", []):
            ac_lat = _num(ac.get("lat"))
            ac_lon = _num(ac.get("lon"))
            if ac_lat is None or ac_lon is None:
                continue
            alt_baro = ac.get("alt_baro")
            on_ground = alt_baro == "ground" or bool(ac.get("on_ground"))
            alt_geo = _num(ac.get("alt_geo"))
            alt_baro_ft = None if on_ground else _num(alt_baro)
            # Geometric altitude is closer to FlightGear's MSL altitude than
            # pressure altitude, but barometric is reported more often.
            alt_ft = alt_geo if alt_geo is not None else (alt_baro_ft or 0.0)
            rate = _num(ac.get("geom_rate"))
            if rate is None:
                rate = _num(ac.get("baro_rate"), 0.0)
            result.append(AircraftState(
                hex=str(ac.get("hex", "")).lower(),
                callsign=str(ac.get("flight", "")).strip(),
                lat=ac_lat,
                lon=ac_lon,
                alt_ft=alt_ft,
                ground_speed_kt=_num(ac.get("gs"), 0.0),
                track_deg=_num(ac.get("track"), 0.0),
                vertical_rate_fpm=rate,
                aircraft_type=str(ac.get("t", "")).strip().upper(),
                on_ground=on_ground,
                timestamp=now - _num(ac.get("seen_pos"), 0.0),
            ))
        return result


class OpenSky(AdsbSource):
    """OpenSky Network REST API (free account recommended for rate limits)."""

    name = "opensky"
    TOKEN_URL = "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token"
    STATES_URL = "https://opensky-network.org/api/states/all"

    def __init__(self, config):
        super().__init__(config)
        self._token = None
        self._token_expiry = 0.0

    def _auth_headers(self):
        cid = self.config.get("opensky_client_id", "")
        secret = self.config.get("opensky_client_secret", "")
        if not (cid and secret):
            return {}
        if self._token is None or time.time() >= self._token_expiry:
            body = urllib.parse.urlencode({
                "grant_type": "client_credentials",
                "client_id": cid,
                "client_secret": secret,
            }).encode("utf-8")
            req = urllib.request.Request(
                self.TOKEN_URL,
                data=body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            with urllib.request.urlopen(req, timeout=self.config["http_timeout_sec"]) as resp:
                token_data = json.loads(resp.read().decode("utf-8"))
            self._token = token_data["access_token"]
            self._token_expiry = time.time() + float(token_data.get("expires_in", 1800)) - 60
        return {"Authorization": f"Bearer {self._token}"}

    def fetch(self, lat, lon, radius_nm):
        # Pad the box slightly so the subsequent great-circle filter never clips
        # aircraft near the circle edge (meridian convergence at high latitudes).
        lamin, lomin, lamax, lomax = bounding_box(lat, lon, radius_nm + 5)
        url = self.STATES_URL + "?" + urllib.parse.urlencode({
            "lamin": f"{lamin:.5f}",
            "lomin": f"{lomin:.5f}",
            "lamax": f"{lamax:.5f}",
            "lomax": f"{lomax:.5f}",
        })
        data = _http_json(url, self.config, self._auth_headers())
        now = time.time()
        result = []
        for row in data.get("states") or []:
            if len(row) < 11:
                continue
            ac_lat = _num(row[6])
            ac_lon = _num(row[5])
            if ac_lat is None or ac_lon is None:
                continue
            if haversine_nm(lat, lon, ac_lat, ac_lon) > radius_nm + 2:
                continue
            on_ground = bool(row[8])
            alt_m = _num(row[13])  # geo_altitude
            if alt_m is None:
                alt_m = _num(row[7])  # baro_altitude
            result.append(AircraftState(
                hex=str(row[0] or "").lower(),
                callsign=str(row[1] or "").strip(),
                lat=ac_lat,
                lon=ac_lon,
                alt_ft=(alt_m or 0.0) / 0.3048,
                ground_speed_kt=(_num(row[9], 0.0)) * MPS_TO_KT,
                track_deg=_num(row[10], 0.0),
                vertical_rate_fpm=_num(row[11], 0.0) * MPS_TO_FPM,
                aircraft_type="",  # OpenSky state vectors don't include ICAO type
                on_ground=on_ground,
                timestamp=_num(row[4], now),
            ))
        return result


class LocalReadsb(AdsbSource):
    """Read aircraft.json from a local dumps1090 / readsb / piaware receiver."""

    name = "local_readsb"

    def fetch(self, lat, lon, radius_nm):
        url = self.config.get("local_adsb_url", "http://127.0.0.1:8080/data/aircraft.json")
        data = _http_json(url, self.config)
        now = time.time()
        result = []
        for ac in data.get("aircraft", []):
            ac_lat = _num(ac.get("lat"))
            ac_lon = _num(ac.get("lon"))
            if ac_lat is None or ac_lon is None:
                continue
            if haversine_nm(lat, lon, ac_lat, ac_lon) > radius_nm + 2:
                continue
            alt_baro = ac.get("alt_baro")
            on_ground = alt_baro == "ground" or bool(ac.get("on_ground"))
            alt_geo = _num(ac.get("alt_geom"))
            alt_baro_ft = None if on_ground else _num(alt_baro)
            alt_ft = alt_geo if alt_geo is not None else (alt_baro_ft or 0.0)
            rate = _num(ac.get("geom_rate"))
            if rate is None:
                rate = _num(ac.get("baro_rate"), 0.0)
            result.append(AircraftState(
                hex=str(ac.get("hex", "")).lower(),
                callsign=str(ac.get("flight", "")).strip(),
                lat=ac_lat,
                lon=ac_lon,
                alt_ft=alt_ft,
                ground_speed_kt=_num(ac.get("gs"), 0.0),
                track_deg=_num(ac.get("track"), 0.0),
                vertical_rate_fpm=rate,
                aircraft_type=str(ac.get("t", "")).strip().upper(),
                on_ground=on_ground,
                timestamp=now - _num(ac.get("seen_pos"), 0.0),
            ))
        return result


SOURCES = {
    AdsbLol.name: AdsbLol,
    OpenSky.name: OpenSky,
    LocalReadsb.name: LocalReadsb,
}


def make_source(name, config):
    cls = SOURCES.get(name)
    if cls is None:
        raise ValueError(f"Unknown ADS-B source '{name}'. Valid: {', '.join(SOURCES)}")
    return cls(config)
