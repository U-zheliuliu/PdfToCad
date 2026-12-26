"""光栅页面描摹：二值化 -> Marching Squares 亚像素轮廓 -> 连接 -> RDP 简化。"""

from __future__ import annotations

import math

import numpy as np
import pymupdf as fitz

from . import geom
from .extract import PageContent, Poly, grow, layer_for
from .options import Options

# Marching Squares：角点顺序 a=左上 b=右上 c=右下 d=左下，bit 1/2/4/8
# 边代号：T=上 R=右 B=下 L=左
_CASES = {
    1: (("L", "T"),),
    2: (("T", "R"),),
    3: (("L", "R"),),
    4: (("R", "B"),),
    5: (("L", "T"), ("R", "B")),
    6: (("T", "B"),),
    7: (("L", "B"),),
    8: (("B", "L"),),
    9: (("T", "B"),),
    10: (("T", "R"), ("B", "L")),
    11: (("R", "B"),),
    12: (("L", "R"),),
    13: (("T", "R"),),
    14: (("L", "T"),),
}


def _marching_squares(f: np.ndarray, thr: float) -> list:
    """返回线段列表 [((x1,y1),(x2,y2)), ...]，坐标单位=像素（亚像素）。"""
    h, w = f.shape
    pad = np.pad(f, 1, mode="edge")
    a = pad[:-1, :-1]
    b = pad[:-1, 1:]
    c = pad[1:, 1:]
    d = pad[1:, :-1]

    ia = a < thr
    ib = b < thr
    ic = c < thr
    id_ = d < thr
    code = (
        ia.astype(np.uint8)
        | (ib.astype(np.uint8) << 1)
        | (ic.astype(np.uint8) << 2)
        | (id_.astype(np.uint8) << 3)
    )

    def t_of(v1, v2):
        den = v2 - v1
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (thr - v1) / den
        t = np.where(np.isfinite(t), t, 0.5)
        return np.clip(t, 0.0, 1.0)

    tt = t_of(a, b)   # 上边：x = j + t
    tr = t_of(b, c)   # 右边：y = i + t
    tb = t_of(d, c)   # 下边：x = j + t
    tl = t_of(a, d)   # 左边：y = i + t

    def point(edge: str, ii, jj):
        if edge == "T":
            return jj + tt[ii, jj], ii.astype(np.float64)
        if edge == "R":
            return jj + 1.0, ii + tr[ii, jj]
        if edge == "B":
            return jj + tb[ii, jj], ii + 1.0
        return jj.astype(np.float64), ii + tl[ii, jj]

    segs: list = []
    for case, pairs in _CASES.items():
        ii, jj = np.where(code == case)
        if ii.size == 0:
            continue
        for e1, e2 in pairs:
            x1, y1 = point(e1, ii, jj)
            x2, y2 = point(e2, ii, jj)
            segs.extend(zip(zip(x1.tolist(), y1.tolist()), zip(x2.tolist(), y2.tolist())))
    return segs


def _link(segs: list, nd: int = 4) -> list:
    """把散乱线段连成折线/闭环。"""
    from collections import defaultdict

    def key(p):
        return (round(p[0], nd), round(p[1], nd))

    adj = defaultdict(list)
    for i, (p, q) in enumerate(segs):
        adj[key(p)].append((i, q))
        adj[key(q)].append((i, p))

    used = [False] * len(segs)
    loops: list = []
    for start in range(len(segs)):
        if used[start]:
            continue
        used[start] = True
        p, q = segs[start]
        path = [p, q]
        cur = q
        while True:
            step = None
            for idx, other in adj[key(cur)]:
                if not used[idx]:
                    step = (idx, other)
                    break
            if step is None:
                break
            used[step[0]] = True
            cur = step[1]
            path.append(cur)
            if key(cur) == key(path[0]):
                break
        cur = p
        while True:
            step = None
            for idx, other in adj[key(cur)]:
                if not used[idx]:
                    step = (idx, other)
                    break
            if step is None:
                break
            used[step[0]] = True
            cur = step[1]
            path.insert(0, cur)
            if key(cur) == key(path[-1]):
                break
        loops.append(path)
    return loops


def trace_page(page, opts: Options, offset_x: float = 0.0, log=None) -> PageContent:
    content = PageContent()
    dpi = max(72, int(opts.dpi))
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
    w, h = pix.width, pix.height
    if w * h > 60_000_000:
        if log:
            log(f"  页面像素过大 ({w}x{h})，描摹跳过，请降低 DPI")
        return content

    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(h, w).astype(np.float32) / 255.0
    if opts.invert:
        img = 1.0 - img

    segs = _marching_squares(img, opts.threshold / 255.0)
    if not segs:
        return content
    loops = _link(segs)

    pt_per_px_x = page.rect.width / w
    pt_per_px_y = page.rect.height / h
    unit = opts.unit_factor()
    fx = pt_per_px_x * unit
    fy = pt_per_px_y * unit
    tol_px = max(0.35, opts.simplify_tol_mm / max(fx, 1e-9))
    layer = layer_for(opts, (0, 0, 0), "raster")

    heavy = len(loops) > 4000
    kept = 0
    for loop in loops:
        if len(loop) < 4:
            continue
        closed = geom.near(loop[0], loop[-1], 1e-6) or len(loop) > 8
        pts = loop[:-1] if geom.near(loop[0], loop[-1], 1.0) else loop
        if closed and len(pts) > 3:
            simple = geom.rdp(pts + [pts[0]], tol_px)[:-1]
        else:
            simple = geom.rdp(pts, tol_px)
        if len(simple) < 2:
            continue
        if closed and len(simple) >= 3:
            area_px = abs(geom.polygon_area(simple))
            if area_px * fx * fy < opts.min_area_mm2:
                continue
            if heavy and len(simple) > 4000:
                simple = geom.rdp(simple, tol_px * 3.0)
        out_pts = [(x * fx + offset_x, (page.rect.height - y * pt_per_px_y) * unit) for x, y in simple]
        content.polys.append(
            Poly(out_pts, [0.0] * len(out_pts), bool(closed), layer, (0, 0, 0), None, False)
        )
        grow(content, geom.bbox_of(out_pts))
        kept += 1
    content.drawings = 0
    content.images = len(page.get_images(full=True))
    if log:
        log(f"  描摹：{len(segs)} 条等值线段 -> 保留 {kept} 条轮廓")
    return content


def needs_raster(page, opts: Options, content: PageContent) -> bool:
    if opts.raster == "off":
        return False
    if opts.raster == "force":
        return True
    return content.entities() == 0 and content.images >= 0
