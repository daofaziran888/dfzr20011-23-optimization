"""地理工具：球面距离、路线走廊距离和经纬度格式换算。

巡护现场确认、归线确认都依赖这些换算，统一放在这里避免各服务各写一份。
"""
from __future__ import annotations

import math

EARTH_RADIUS_M = 6_371_000.0
METERS_PER_DEG_LAT = 111_320.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """两点球面距离（米）。"""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def point_to_segment_m(lat: float, lon: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    """点到线段的距离（米），等距圆柱近似，适用于巡护路线这种公里级范围。"""
    lat0 = math.radians((a[0] + b[0]) / 2)
    kx = METERS_PER_DEG_LAT * math.cos(lat0)
    ky = METERS_PER_DEG_LAT
    ax, ay = a[1] * kx, a[0] * ky
    bx, by = b[1] * kx, b[0] * ky
    px, py = lon * kx, lat * ky
    dx, dy = bx - ax, by - ay
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq == 0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / seg_len_sq
    t = max(0.0, min(1.0, t))
    proj_x, proj_y = ax + t * dx, ay + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def decimal_to_dms(lat: float, lon: float) -> str:
    """十进制度数转度分秒字符串，与界桩「经纬度」字段既有格式保持一致。"""

    def fmt(value: float, pos: str, neg: str) -> str:
        hemi = pos if value >= 0 else neg
        absolute = abs(value)
        degrees = int(absolute)
        minutes_f = (absolute - degrees) * 60
        minutes = int(minutes_f)
        seconds = round((minutes_f - minutes) * 60)
        if seconds == 60:
            seconds, minutes = 0, minutes + 1
        if minutes == 60:
            minutes, degrees = 0, degrees + 1
        return f"{hemi}{degrees}°{minutes:02d}'{seconds:02d}\""

    return f"{fmt(lat, 'N', 'S')} {fmt(lon, 'E', 'W')}"
