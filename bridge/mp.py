"""FlightGear 2024.x multiplayer (XDR) position packet encoder.

Based on the FlightGear multiplayer protocol (wiki.flightgear.org/Multiplayer_protocol)
and the reference Python implementation in zayamatias/FGRandomMultiplayer.

Wire format (big-endian / XDR):
    Header (32 bytes): '!6I8s'
        magic      0x46474653 ('FGFS')
        version    0x00010001
        msg_id     7 (POS_DATA)
        msg_len    total packet length in bytes
        range      requested range (NM)
        reply_port 0
        callsign   8 bytes, NUL-padded
    Payload (200 bytes): '!96s2d3d3f3f3f3f3fI'
        model_name   96 bytes, NUL-padded (e.g. 'A320/A320-set.xml')
        timestamp    double (FlightGear MP clock seconds)
        lag          double
        position     3 doubles, ECEF metres
        orientation  3 floats, axis-angle body->ECEF
        linear_vel   3 floats, ECEF m/s
        angular_vel  3 floats
        linear_acc   3 floats
        angular_acc  3 floats
        pad          uint32 (0; non-zero V2_PAD_MAGIC signals V2 properties)
    Optional v2 property block follows the pad -- omitted here.
"""

import struct
import time

from .geo import FT_TO_M, ecef_velocity, geodetic_to_ecef, orientation_rotvec

MSG_MAGIC = 0x46474653
PROTO_VER = 0x00010001
POS_DATA_ID = 7
HEADER_FMT = "!6I8s"
POS_FMT = "!96s2d3d3f3f3f3f3fI"
HEADER_LEN = struct.calcsize(HEADER_FMT)
PACKET_LEN = HEADER_LEN + struct.calcsize(POS_FMT)


def fixed_string(value, size):
    """ASCII string truncated to `size - 1` and NUL-padded to `size`."""
    raw = str(value or "").encode("ascii", errors="ignore")
    return raw[: size - 1].ljust(size, b"\0")


def sanitize_callsign(callsign, fallback="ADSB"):
    """Make an ADS-B callsign safe for the 8-byte FlightGear MP callsign field."""
    cleaned = "".join(
        c for c in str(callsign or "").upper() if (c.isascii() and c.isalnum()) or c == "-"
    )
    return cleaned[:7] or fallback[:7]


def build_position_packet(
    callsign,
    model_path,
    lat_deg,
    lon_deg,
    alt_ft,
    heading_deg,
    pitch_deg=0.0,
    roll_deg=0.0,
    ground_speed_kt=0.0,
    vertical_rate_fpm=0.0,
    timestamp=None,
    lag=0.0,
):
    """Encode one MP v2 position packet for a single aircraft."""
    if timestamp is None:
        timestamp = time.time()
    x, y, z = geodetic_to_ecef(lat_deg, lon_deg, alt_ft * FT_TO_M)
    rotvec = orientation_rotvec(lat_deg, lon_deg, heading_deg, pitch_deg, roll_deg)
    vx, vy, vz = ecef_velocity(lat_deg, lon_deg, heading_deg, ground_speed_kt, vertical_rate_fpm)

    payload = struct.pack(
        POS_FMT,
        fixed_string(model_path, 96),
        float(timestamp),
        float(lag),
        x, y, z,
        *rotvec,
        vx, vy, vz,
        0.0, 0.0, 0.0,  # angular velocity
        0.0, 0.0, 0.0,  # linear acceleration
        0.0, 0.0, 0.0,  # angular acceleration
        0,              # pad: 0 => V1-only position message
    )
    header = struct.pack(
        HEADER_FMT,
        MSG_MAGIC,
        PROTO_VER,
        POS_DATA_ID,
        HEADER_LEN + len(payload),
        100,
        0,
        fixed_string(callsign, 8),
    )
    return header + payload
