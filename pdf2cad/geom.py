"""几何工具：三次贝塞尔展平、三点圆弧拟合、凸度、RDP 简化、圆拟合。"""

from __future__ import annotations

import math
from typing import Iterable, Sequence

Point = tuple
TWO_PI = 2.0 * math.pi


def mid(a, b):
    return ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def near(a, b, tol=1e-3):
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def cubic_at(p0, p1, p2, p3, t: float):
    mt = 1.0 - t
    a = mt * mt * mt
    b = 3.0 * mt * mt * t
    c = 3.0 * mt * t * t
    d = t * t * t
    return (
        a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
        a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1],
    )


def pt_line_dist(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    if dx == 0.0 and dy == 0.0:
        return dist(p, a)
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def flatten_cubic(p0, p1, p2, p3, tol: float = 0.05, max_depth: int = 16) -> list:
    """德卡斯尔乔递归细分，返回不含起点的点序列。"""
    out: list = []

    def rec(a, b, c, d, depth):
        if depth >= max_depth or (
            pt_line_dist(b, a, d) <= tol and pt_line_dist(c, a, d) <= tol
        ):
            out.append(d)
            return
        ab = mid(a, b)
        bc = mid(b, c)
        cd = mid(c, d)
        abc = mid(ab, bc)
        bcd = mid(bc, cd)
        m = mid(abc, bcd)
        rec(a, ab, abc, m, depth + 1)
        rec(m, bcd, cd, d, depth + 1)

    rec(p0, p1, p2, p3, 0)
    return out


def circle_from_3(p0, p1, p2):
    """过三点的外接圆 -> (cx, cy, r)，共线返回 None。"""
    ax, ay = p0
    bx, by = p1
    cx, cy = p2
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return None
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    if r <= 1e-9:
        return None
    return (ux, uy, r)


def arc_bulge(a, b, center, ccw: bool) -> float:
    """返回 a->b 的 LWPOLYLINE 凸度（bulge = tan(θ/4)）。"""
    a1 = math.atan2(a[1] - center[1], a[0] - center[0])
    a2 = math.atan2(b[1] - center[1], b[0] - center[0])
    if ccw:
        theta = (a2 - a1) % TWO_PI
        if theta < 1e-9:
            theta = TWO_PI
    else:
        theta = -((a1 - a2) % TWO_PI)
        if theta > -1e-9:
            theta = -TWO_PI
    return math.tan(theta / 4.0)


def fit_cubic_arc(p0, p1, p2, p3, tol: float):
    """三次贝塞尔若近似一段圆弧，返回 (bulge, center, r)，否则 None。"""
    m = cubic_at(p0, p1, p2, p3, 0.5)
    circle = circle_from_3(p0, m, p3)
    if not circle:
        return None
    cx, cy, r = circle
    for i in range(1, 8):
        q = cubic_at(p0, p1, p2, p3, i / 8.0)
        if abs(math.hypot(q[0] - cx, q[1] - cy) - r) > tol:
            return None
    a1 = math.atan2(p0[1] - cy, p0[0] - cx)
    am = math.atan2(m[1] - cy, m[0] - cx)
    a3 = math.atan2(p3[1] - cy, p3[0] - cx)
    d1 = (am - a1) % TWO_PI
    d3 = (a3 - a1) % TWO_PI
    ccw = d1 < d3
    bulge = arc_bulge(p0, p3, (cx, cy), ccw)
    if not math.isfinite(bulge) or abs(bulge) > 8.0:
        return None
    return (bulge, (cx, cy), r)


def rdp(points: Sequence, tol: float) -> list:
    """Ramer-Douglas-Peucker 折线简化。"""
    n = len(points)
    if n < 3 or tol <= 0:
        return list(points)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        dmax = 0.0
        idx = -1
        for k in range(i + 1, j):
            d = pt_line_dist(points[k], points[i], points[j])
            if d > dmax:
                dmax = d
                idx = k
        if dmax > tol and idx > 0:
            keep[idx] = True
            stack.append((i, idx))
            stack.append((idx, j))
    return [p for p, k in zip(points, keep) if k]


def circle_from_points(points: Sequence):
    """最小二乘圆拟合 -> (cx, cy, r, 半径极差)，退化返回 None。"""
    n = len(points)
    if n < 3:
        return None
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    uu = uv = vv = uuu = vvv = uvv = vuu = 0.0
    for x, y in points:
        u = x - mx
        v = y - my
        uu += u * u
        uv += u * v
        vv += v * v
        uuu += u * u * u
        vvv += v * v * v
        uvv += u * v * v
        vuu += v * u * u
    det = uu * vv - uv * uv
    if abs(det) < 1e-12:
        return None
    rhs1 = (uuu + uvv) * 0.5
    rhs2 = (vvv + vuu) * 0.5
    uc = (rhs1 * vv - rhs2 * uv) / det
    vc = (uu * rhs2 - uv * rhs1) / det
    cx = mx + uc
    cy = my + vc
    radii = [math.hypot(x - cx, y - cy) for x, y in points]
    r = sum(radii) / n
    if r <= 0:
        return None
    return (cx, cy, r, max(radii) - min(radii))


def polygon_area(points: Iterable) -> float:
    pts = list(points)
    if len(pts) < 3:
        return 0.0
    s = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        s += x1 * y2 - x2 * y1
    return s * 0.5


def bbox_of(points: Iterable):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))
