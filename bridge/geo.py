"""Geodesy and attitude math (WGS-84, NED/ECEF, quaternions).

Pure standard library so the bridge runs anywhere Python 3.10+ is available.
"""

import math

WGS84_A = 6378137.0
WGS84_E2 = 6.69437999014e-3
WGS84_B = WGS84_A * math.sqrt(1.0 - WGS84_E2)
WGS84_EP2 = (WGS84_A ** 2 - WGS84_B ** 2) / WGS84_B ** 2

FT_TO_M = 0.3048
M_TO_FT = 1.0 / FT_TO_M
KT_TO_MPS = 0.514444
MPS_TO_KT = 1.0 / KT_TO_MPS
FPM_TO_MPS = 0.00508
MPS_TO_FPM = 1.0 / FPM_TO_MPS
NM_TO_M = 1852.0
EARTH_R_NM = 3440.065


def geodetic_to_ecef(lat_deg, lon_deg, alt_m):
    """Convert WGS-84 geodetic coordinates to ECEF (metres)."""
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sin_lat = math.sin(lat)
    n = WGS84_A / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    x = (n + alt_m) * math.cos(lat) * math.cos(lon)
    y = (n + alt_m) * math.cos(lat) * math.sin(lon)
    z = (n * (1.0 - WGS84_E2) + alt_m) * sin_lat
    return x, y, z


def ecef_to_geodetic(x, y, z):
    """Convert ECEF (metres) to WGS-84 geodetic (degrees, degrees, metres)."""
    p = math.hypot(x, y)
    th = math.atan2(WGS84_A * z, WGS84_B * p)
    sin_th, cos_th = math.sin(th), math.cos(th)
    lon = math.atan2(y, x)
    lat = math.atan2(
        z + WGS84_EP2 * WGS84_B * sin_th ** 3,
        p - WGS84_E2 * WGS84_A * cos_th ** 3,
    )
    cos_lat = math.cos(lat)
    if abs(cos_lat) > 1e-12:
        n = WGS84_A / math.sqrt(1.0 - WGS84_E2 * math.sin(lat) ** 2)
        alt = p / cos_lat - n
    else:
        alt = abs(z) - WGS84_B
    return math.degrees(lat), math.degrees(lon), alt


def wrap_deg(angle):
    """Normalise an angle in degrees to (-180, 180]."""
    a = (angle + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 else a


def angle_diff_deg(target, current):
    """Shortest signed rotation from `current` to `target`, in degrees."""
    return wrap_deg(target - current)


def lerp_angle(current, target, alpha):
    """Circular exponential smoothing of an angle in degrees."""
    return wrap_deg(current + alpha * angle_diff_deg(target, current))


def haversine_nm(lat1, lon1, lat2, lon2):
    """Great-circle distance in nautical miles."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * EARTH_R_NM * math.asin(min(1.0, math.sqrt(a)))


def destination_point(lat_deg, lon_deg, bearing_deg, dist_nm):
    """Point `dist_nm` along `bearing_deg` from (lat, lon)."""
    ang = dist_nm / EARTH_R_NM
    brg = math.radians(bearing_deg)
    p1 = math.radians(lat_deg)
    l1 = math.radians(lon_deg)
    sin_p1, cos_p1 = math.sin(p1), math.cos(p1)
    sin_ang, cos_ang = math.sin(ang), math.cos(ang)
    p2 = math.asin(sin_p1 * cos_ang + cos_p1 * sin_ang * math.cos(brg))
    l2 = l1 + math.atan2(
        math.sin(brg) * sin_ang * cos_p1,
        cos_ang - sin_p1 * math.sin(p2),
    )
    return math.degrees(p2), wrap_deg(math.degrees(l2))


def bearing_deg(lat1, lon1, lat2, lon2):
    """Initial great-circle bearing in degrees from point 1 to point 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return wrap_deg(math.degrees(math.atan2(y, x)))


def bounding_box(lat_deg, lon_deg, radius_nm):
    """Lat/lon bounding box enclosing a circle of `radius_nm`."""
    dlat = math.degrees(radius_nm / EARTH_R_NM)
    cos_lat = math.cos(math.radians(lat_deg))
    dlon = math.degrees(radius_nm / (EARTH_R_NM * cos_lat)) if cos_lat > 1e-6 else 180.0
    return (
        max(-90.0, lat_deg - dlat),
        max(-180.0, lon_deg - dlon),
        min(90.0, lat_deg + dlat),
        min(180.0, lon_deg + dlon),
    )


def mat_mul(a, b):
    """Multiply two row-major 3x3 matrices."""
    return tuple(
        sum(a[r * 3 + k] * b[k * 3 + c] for k in range(3))
        for r in range(3)
        for c in range(3)
    )


def mat_vec(m, v):
    """Multiply a row-major 3x3 matrix by a 3-vector."""
    return tuple(sum(m[r * 3 + k] * v[k] for k in range(3)) for r in range(3))


def ned_to_ecef_matrix(lat_deg, lon_deg):
    """Rotation matrix whose columns are ECEF North, East and Down unit vectors."""
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sl, cl = math.sin(lat), math.cos(lat)
    so, co = math.sin(lon), math.cos(lon)
    return (
        -sl * co, -so, -cl * co,
        -sl * so,  co, -cl * so,
         cl,       0.0, -sl,
    )


def body_to_ned_matrix(heading_deg, pitch_deg, roll_deg):
    """Aerospace 3-2-1 body (X fwd, Y right, Z down) to NED rotation."""
    psi = math.radians(heading_deg)
    theta = math.radians(pitch_deg)
    phi = math.radians(roll_deg)
    cp, sp = math.cos(psi), math.sin(psi)
    ct, st = math.cos(theta), math.sin(theta)
    cr, sr = math.cos(phi), math.sin(phi)
    return (
        ct * cp, sr * st * cp - cr * sp, cr * st * cp + sr * sp,
        ct * sp, sr * st * sp + cr * cp, cr * st * sp - sr * cp,
        -st,     sr * ct,                cr * ct,
    )


def mat_to_quat(m):
    """Convert a row-major 3x3 rotation matrix to a (x, y, z, w) quaternion."""
    m00, m01, m02, m10, m11, m12, m20, m21, m22 = m
    tr = m00 + m11 + m22
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        w = 0.25 * s
        x = (m21 - m12) / s
        y = (m02 - m20) / s
        z = (m10 - m01) / s
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        w = (m21 - m12) / s
        x = 0.25 * s
        y = (m01 + m10) / s
        z = (m02 + m20) / s
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        w = (m02 - m20) / s
        x = (m01 + m10) / s
        y = 0.25 * s
        z = (m12 + m21) / s
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        w = (m10 - m01) / s
        x = (m02 + m20) / s
        y = (m12 + m21) / s
        z = 0.25 * s
    return x, y, z, w


def quat_to_rotvec(q):
    """Convert (x, y, z, w) quaternion to an axis-angle rotation vector."""
    x, y, z, w = q
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm <= 0.0:
        return 0.0, 0.0, 0.0
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    if w < 0.0:  # shortest arc
        x, y, z, w = -x, -y, -z, -w
    vn = math.sqrt(x * x + y * y + z * z)
    if vn < 1e-12:
        return 0.0, 0.0, 0.0
    angle = 2.0 * math.atan2(vn, w)
    scale = angle / vn
    return x * scale, y * scale, z * scale


def orientation_rotvec(lat_deg, lon_deg, heading_deg, pitch_deg=0.0, roll_deg=0.0):
    """FlightGear MP v2 orientation vector (body -> ECEF, axis-angle in radians)."""
    rot = mat_mul(
        ned_to_ecef_matrix(lat_deg, lon_deg),
        body_to_ned_matrix(heading_deg, pitch_deg, roll_deg),
    )
    return quat_to_rotvec(mat_to_quat(rot))


def ecef_velocity(lat_deg, lon_deg, heading_deg, speed_kt, vertical_rate_fpm):
    """Body velocity expressed in ECEF (m/s)."""
    m = ned_to_ecef_matrix(lat_deg, lon_deg)
    h = math.radians(heading_deg)
    gs = speed_kt * KT_TO_MPS
    vs = vertical_rate_fpm * FPM_TO_MPS
    return mat_vec(m, (gs * math.cos(h), gs * math.sin(h), -vs))
