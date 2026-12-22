"""Unit tests for protocol encoding, geodesy, ADS-B parsing and the traffic loop."""

import math
import struct
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bridge import adsb, config, geo, mp
from bridge.models import ModelResolver
from bridge.traffic import TrafficEngine


def rotvec_to_quat(rv):
    x, y, z = rv
    angle = math.sqrt(x * x + y * y + z * z)
    if angle < 1e-12:
        return (0.0, 0.0, 0.0, 1.0)
    s = math.sin(angle / 2.0) / angle
    return (x * s, y * s, z * s, math.cos(angle / 2.0))


def quat_rotate(q, v):
    qx, qy, qz, qw = q
    vx, vy, vz = v
    tx = 2.0 * (qy * vz - qz * vy)
    ty = 2.0 * (qz * vx - qx * vz)
    tz = 2.0 * (qx * vy - qy * vx)
    return (
        vx + qw * tx + (qy * tz - qz * ty),
        vy + qw * ty + (qz * tx - qx * tz),
        vz + qw * tz + (qx * ty - qy * tx),
    )


class TestPacket(unittest.TestCase):
    def test_packet_length_and_header(self):
        pkt = mp.build_position_packet(
            "BAW123", "AI/Aircraft/A320/A320-default.xml",
            51.47, -0.45, 35000, 270, timestamp=1234.5,
        )
        self.assertEqual(len(pkt), 232)
        self.assertEqual(mp.PACKET_LEN, 232)
        magic, ver, msg_id, msg_len, rng, reply, callsign = struct.unpack(mp.HEADER_FMT, pkt[:32])
        self.assertEqual(magic, mp.MSG_MAGIC)
        self.assertEqual(ver, mp.PROTO_VER)
        self.assertEqual(msg_id, mp.POS_DATA_ID)
        self.assertEqual(msg_len, len(pkt))
        self.assertEqual(rng, 100)
        self.assertEqual(reply, 0)
        self.assertEqual(callsign, b"BAW123\0\0")

    def test_payload_fields(self):
        ts = 1700000000.25
        pkt = mp.build_position_packet(
            "DLH4AB", "A320/A320-set.xml", 48.35, 11.79, 30000, 90,
            ground_speed_kt=450, vertical_rate_fpm=-500, timestamp=ts,
        )
        payload = pkt[32:]
        self.assertEqual(len(payload), 200)
        fields = struct.unpack(mp.POS_FMT, payload)
        model, ptime, lag = fields[0], fields[1], fields[2]
        self.assertEqual(model[:len("A320/A320-set.xml")], b"A320/A320-set.xml")
        self.assertIn(b"\0", model)
        self.assertAlmostEqual(ptime, ts)
        self.assertEqual(lag, 0.0)
        pos = fields[3:6]
        expected = geo.geodetic_to_ecef(48.35, 11.79, 30000 * geo.FT_TO_M)
        for a, b in zip(pos, expected):
            self.assertAlmostEqual(a, b, places=3)
        self.assertEqual(fields[-1], 0)  # pad word

    def test_sanitize_callsign(self):
        self.assertEqual(mp.sanitize_callsign("BAW 123"), "BAW123")
        self.assertEqual(mp.sanitize_callsign("aalo9082"), "AALO908")
        self.assertEqual(mp.sanitize_callsign("!!!"), "ADSB")
        self.assertEqual(mp.sanitize_callsign("", fallback="ABCDEF1"), "ABCDEF1")
        self.assertEqual(len(mp.fixed_string("X" * 120, 96)), 96)


class TestGeo(unittest.TestCase):
    def test_ecef_roundtrip(self):
        for lat, lon, alt in [(0, 0, 0), (51.47, -0.45, 10000), (-33.9, 151.2, 35000), (78, 15, 5000)]:
            x, y, z = geo.geodetic_to_ecef(lat, lon, alt)
            lat2, lon2, alt2 = geo.ecef_to_geodetic(x, y, z)
            self.assertAlmostEqual(lat2, lat, places=6)
            self.assertAlmostEqual(lon2, lon, places=6)
            self.assertAlmostEqual(alt2, alt, places=3)

    def test_orientation_matrix(self):
        for lat, lon, hdg, pitch, roll in [
            (0, 0, 0, 0, 0),
            (51.47, -0.45, 270, 3, -12),
            (-33.9, 151.2, 45, -2, 20),
        ]:
            rv = geo.orientation_rotvec(lat, lon, hdg, pitch, roll)
            q = rotvec_to_quat(rv)
            expected = geo.mat_mul(
                geo.ned_to_ecef_matrix(lat, lon),
                geo.body_to_ned_matrix(hdg, pitch, roll),
            )
            for axis in range(3):
                rotated = quat_rotate(q, tuple(1.0 if i == axis else 0.0 for i in range(3)))
                # expected is row-major: element (row, col) = expected[row*3 + col]
                col = (expected[0 * 3 + axis], expected[1 * 3 + axis], expected[2 * 3 + axis])
                for got, want in zip(rotated, col):
                    self.assertAlmostEqual(got, want, places=5)

    def test_velocity_and_destination(self):
        vx, vy, vz = geo.ecef_velocity(0, 0, 0, 100, 0)
        self.assertAlmostEqual(vx, 0)
        self.assertAlmostEqual(vy, 0)
        self.assertAlmostEqual(vz, 100 * geo.KT_TO_MPS, places=4)
        lat2, lon2 = geo.destination_point(51.47, -0.45, 90, 10)
        self.assertAlmostEqual(geo.haversine_nm(51.47, -0.45, lat2, lon2), 10, places=3)
        self.assertAlmostEqual(geo.bearing_deg(51.47, -0.45, lat2, lon2), 90, places=2)


class TestSources(unittest.TestCase):
    def test_adsb_lol_normalisation(self):
        sample = {"ac": [
            {"hex": "abc123", "flight": "BAW123 ", "lat": 51.5, "lon": -0.4,
             "alt_baro": "ground", "gs": 12, "track": 270, "t": "A320"},
            {"hex": "def456", "flight": "DLH4AB", "lat": 51.6, "lon": -0.3,
             "alt_baro": 33000, "alt_geo": 35000, "gs": 460, "track": 85,
             "geom_rate": -512, "seen_pos": 1.0, "t": "A320"},
        ]}
        original = adsb._http_json
        adsb._http_json = lambda url, cfg, headers=None: sample
        try:
            states = adsb.AdsbLol({"user_agent": "test", "http_timeout_sec": 5}).fetch(51.47, -0.45, 60)
        finally:
            adsb._http_json = original
        self.assertEqual(len(states), 2)
        self.assertTrue(states[0].on_ground)
        self.assertEqual(states[0].callsign, "BAW123")
        self.assertEqual(states[1].alt_ft, 35000)
        self.assertEqual(states[1].vertical_rate_fpm, -512)
        self.assertEqual(states[1].aircraft_type, "A320")


class FakeTelnet:
    def __init__(self, lat=51.47, lon=-0.45, mp_clock=1000.0):
        self.values = {
            "/position/latitude-deg": str(lat),
            "/position/longitude-deg": str(lon),
            "/sim/time/mp-clock-sec": str(mp_clock),
            "/sim/multiplay/callsign": "MYOWN",
        }
        self.writes = {}

    def get_number(self, prop, default=None):
        return float(self.values.get(prop, default)) if prop in self.values else default

    def get_string(self, prop, default=""):
        return self.values.get(prop, default)

    def set(self, prop, value):
        self.writes[prop] = value
        if prop in self.values:
            self.values[prop] = str(value).strip("'")

    def close(self):
        pass


class FakeSource:
    name = "fake"

    def fetch(self, lat, lon, radius_nm):
        now = time.time()
        return [
            adsb.AircraftState("aaa111", "BAW123", lat + 0.01, lon, 35000, 450, 90, 0, "A320", False, now),
            adsb.AircraftState("bbb222", "UAE456", lat, lon + 0.01, 37000, 480, 270, -300, "B77W", False, now),
        ]


class FakeSocket:
    def __init__(self):
        self.packets = []

    def sendto(self, data, addr):
        self.packets.append((data, addr))

    def close(self):
        pass


class TestTrafficEngine(unittest.TestCase):
    def test_end_to_end_simulation(self):
        cfg = config.load_config()
        telnet, sock = FakeTelnet(), FakeSocket()
        engine = TrafficEngine(cfg, source=FakeSource(), telnet=telnet, sock=sock)
        start = time.monotonic() - 10
        self.assertTrue(engine.sync_fg(start))
        count = engine.poll_adsb(start)
        self.assertEqual(count, 2)
        sent = engine.send_due(time.monotonic(), engine.mp_clock_now())
        self.assertEqual(sent, 2)
        self.assertEqual(len(sock.packets), 2)
        for data, addr in sock.packets:
            self.assertEqual(len(data), 232)
            self.assertEqual(addr, ("127.0.0.1", 5000))
            self.assertGreater(struct.unpack(mp.HEADER_FMT, data[:32])[3], 0)
        self.assertGreaterEqual(engine.mp_clock_now(), 1009.0)
        engine.publish_status(time.monotonic(), force=True)
        self.assertEqual(telnet.writes["/addons/live-traffic/aircraft-count"], 2)
        self.assertEqual(telnet.writes["/addons/live-traffic/source"], "'fake'")


class TestModels(unittest.TestCase):
    def test_resolves_fgdata_ai_models(self):
        cfg = config.load_config()
        if not cfg["fg_data_dir"]:
            self.skipTest("FG_DATA not found on this machine")
        resolver = ModelResolver(cfg)
        self.assertEqual(resolver.resolve("A320"), "AI/Aircraft/A320/A320-default.xml")
        self.assertEqual(resolver.resolve("B738"), "AI/Aircraft/738/738-default.xml")
        self.assertEqual(resolver.resolve("ZZZZ"), "AI/Aircraft/A320/A320-default.xml")


if __name__ == "__main__":
    unittest.main()
