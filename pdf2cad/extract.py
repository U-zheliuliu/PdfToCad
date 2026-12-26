"""从 PDF 页面提取矢量图元与文字（PyMuPDF）。

要点：
1. PyMuPDF 对描边路径常输出往返段（A->B->A），需去重，否则线画两遍；
2. 路径首尾重合即视为闭合（closePath 标志并不总是可靠）；
3. 圆检测必须校验面积，否则矩形四角也共圆，会把方框变成大圆。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pymupdf as fitz

from . import geom
from .options import Options, PT2MM

TEXT_HEIGHT_FACTOR = 0.72   # PDF 字号(em) -> DXF 字高(接近大写字高)
ARC_TOL_PT = 0.06           # 圆弧拟合容差（页面点）
FLAT_TOL_PT = 0.05          # 贝塞尔展平容差（页面点）
CLOSE_EPS = 1e-3


@dataclass
class Poly:
    pts: list
    bulges: list
    closed: bool
    layer: str
    rgb: tuple | None = None
    lw_mm: float | None = None
    dashed: bool = False
    filled: bool = False      # 该轮廓在 PDF 里是实心填充区域
    stroked: bool = True      # 该轮廓还有描边


@dataclass
class Circle:
    center: tuple
    radius: float
    layer: str
    rgb: tuple | None = None
    lw_mm: float | None = None
    dashed: bool = False
    filled: bool = False
    stroked: bool = True


@dataclass
class TextEnt:
    text: str
    x: float
    y: float
    height: float
    rotation: float
    layer: str
    rgb: tuple | None = None


@dataclass
class PageContent:
    polys: list = field(default_factory=list)
    circles: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    drawings: int = 0
    images: int = 0
    bbox: tuple | None = None

    def extend(self, other: "PageContent"):
        self.polys.extend(other.polys)
        self.circles.extend(other.circles)
        self.texts.extend(other.texts)
        self.drawings += other.drawings
        self.images += other.images
        self.bbox = merge_bbox(self.bbox, other.bbox)

    def entities(self) -> int:
        return len(self.polys) + len(self.circles) + len(self.texts)


def merge_bbox(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def grow(content: PageContent, bb):
    content.bbox = merge_bbox(content.bbox, bb)


def to_rgb(value):
    """PyMuPDF 颜色（float 三元组 或 sRGB 整数）-> (r,g,b)。"""
    if value is None:
        return None
    if isinstance(value, int):
        return ((value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF)
    if isinstance(value, (list, tuple)):
        if len(value) >= 3:
            return tuple(max(0, min(255, int(round(c * 255.0)))) for c in value[:3])
        if len(value) == 1:
            v = max(0, min(255, int(round(float(value[0]) * 255.0))))
            return (v, v, v)
    return None


def layer_for(opts: Options, rgb, kind: str = "geom") -> str:
    if kind == "text":
        return "PDF_TEXT"
    if kind == "raster":
        return "PDF_RASTER"
    if opts.layer_mode in ("single", "type"):
        return "PDF_GEOM"
    if rgb is None:
        return "PDF_GEOM"
    return "PDF_%02X%02X%02X" % rgb


def _is_dashed(dashes) -> bool:
    if not dashes:
        return False
    if isinstance(dashes, str):
        return dashes.strip().lower() not in ("", "[] 0", "[]0", "[] 0.0")
    try:
        return any(abs(float(v)) > 1e-9 for v in dashes)
    except Exception:
        return False


def _circle_from_poly(mpts, bulges):
    """闭合多段线是否等价于一个圆；是则返回 (cx, cy, r)。"""
    n = len(mpts)
    if n < 2:
        return None
    if n == 2 and all(abs(abs(b) - 1.0) < 0.02 for b in bulges):
        cx = (mpts[0][0] + mpts[1][0]) * 0.5
        cy = (mpts[0][1] + mpts[1][1]) * 0.5
        return (cx, cy, geom.dist(mpts[0], mpts[1]) * 0.5)
    if n == 4 and all(abs(abs(b) - 0.41421356) < 0.03 for b in bulges):
        cx = sum(p[0] for p in mpts) / 4.0
        cy = sum(p[1] for p in mpts) / 4.0
        radii = [geom.dist(p, (cx, cy)) for p in mpts]
        if max(radii) - min(radii) < max(1e-6, 0.002 * radii[0]):
            return (cx, cy, sum(radii) / 4.0)
        return None
    if n >= 8 and all(abs(b) < 1e-9 for b in bulges):
        fit = geom.circle_from_points(mpts)
        if not fit:
            return None
        cx, cy, r, spread = fit
        if r <= 0 or spread > max(1e-6, r * 0.01):
            return None
        area = abs(geom.polygon_area(mpts))
        ratio = area / (math.pi * r * r)
        if 0.88 <= ratio <= 1.12:
            return (cx, cy, r)
    return None


def page_frame(page):
    """返回 (旋转矩阵或 None, 裁剪原点(x0,y0), 页面高)。

    get_drawings() / get_text() 给的是"未旋转"的 PDF 用户坐标，
    而 page.rect 是"已旋转"的显示矩形（/Rotate 90 时宽高互换）。
    直接混用会让内容错位，所以统一先用 rotation_matrix 映射到显示坐标，
    再按 cropbox 原点平移，最后做 Y 翻转。
    """
    rect = page.rect
    rot = (page.rotation or 0) % 360
    mat = page.rotation_matrix if rot else None
    return mat, (rect.x0, rect.y0), rect.height


def _apply_pt(p, mat):
    if mat is None:
        return (p[0], p[1])
    return (p[0] * mat.a + p[1] * mat.c + mat.e, p[0] * mat.b + p[1] * mat.d + mat.f)


def _apply_dir(d, mat):
    if mat is None:
        return (d[0], d[1])
    return (d[0] * mat.a + d[1] * mat.c, d[0] * mat.b + d[1] * mat.d)


class _Emitter:
    """页面点 -> 输出坐标：旋转对齐、裁剪平移、Y 轴翻转、单位缩放、凸度变号。"""

    def __init__(self, opts: Options, page_h_pt: float, offset_x: float = 0.0,
                 mat=None, origin=(0.0, 0.0)):
        self.scale = opts.unit_factor()
        self.h = page_h_pt
        self.ox = offset_x
        self.opts = opts
        self.mat = mat
        self.ox0, self.oy0 = origin

    def pt(self, p):
        x, y = _apply_pt(p, self.mat)
        x -= self.ox0
        y -= self.oy0
        return (x * self.scale + self.ox, (self.h - y) * self.scale)

    def handle(self, pts, bulges, closed, layer, rgb, lw, dashed, out: PageContent,
               filled: bool = False, stroked: bool = True):
        if len(pts) < 2:
            return
        if geom.near(pts[0], pts[-1], CLOSE_EPS):
            closed = True
        mpts = [self.pt(p) for p in pts]
        mbul = [-b for b in bulges]
        if closed and len(mpts) > 2 and geom.near(mpts[0], mpts[-1], 1e-9):
            mpts.pop()
            mbul = mbul[: len(mpts)]
        while len(mbul) < len(mpts):
            mbul.append(0.0)
        if len(mpts) < 2:
            return

        if closed:
            circle = _circle_from_poly(mpts, mbul)
            if circle:
                cx, cy, r = circle
                out.circles.append(Circle((cx, cy), r, layer, rgb, lw, dashed, filled, stroked))
                grow(out, (cx - r, cy - r, cx + r, cy + r))
                return

        out.polys.append(
            Poly(mpts, mbul[: len(mpts)], bool(closed), layer, rgb, lw, dashed, filled, stroked)
        )
        grow(out, geom.bbox_of(mpts))


def extract_vector(page, opts: Options, offset_x: float = 0.0) -> PageContent:
    content = PageContent()
    scale = opts.unit_factor()
    mat, origin, height = page_frame(page)
    em = _Emitter(opts, height, offset_x, mat, origin)
    drawings = page.get_drawings()
    content.drawings = len(drawings)
    try:
        content.images = len(page.get_images(full=True))
    except Exception:
        content.images = 0

    for d in drawings:
        fill_only = (d.get("type") == "f")
        if fill_only and not opts.hatch:
            continue   # 纯填充区域默认跳过，避免与描边路径重复
        fill_rgb = to_rgb(d.get("fill"))
        stroke_rgb = to_rgb(d.get("color"))
        filled = fill_rgb is not None or fill_only
        stroked = stroke_rgb is not None and not (stroke_rgb == (255, 255, 255) and fill_only)
        rgb = stroke_rgb or fill_rgb
        layer = layer_for(opts, rgb, "geom")
        width = float(d.get("width") or 0.0)
        lw = width * scale if width > 0 else None
        dashed = _is_dashed(d.get("dashes"))
        closed_path = bool(d.get("closePath"))

        pts: list = []
        bulges: list = []

        def flush():
            nonlocal pts, bulges
            if len(pts) >= 2:
                em.handle(pts, bulges, closed_path, layer, rgb, lw, dashed, content,
                          filled, stroked)
            pts = []
            bulges = []

        for item in d.get("items", ()):
            op = item[0]
            if op == "l":
                a, b = item[1], item[2]
                if not pts:
                    pts = [a, b]
                    bulges = [0.0, 0.0]
                    continue
                if geom.near(pts[-1], a, CLOSE_EPS):
                    if len(pts) >= 2 and geom.near(pts[-2], b, CLOSE_EPS):
                        continue  # A->B->A 往返段，跳过
                    pts.append(b)
                    bulges.append(0.0)
                else:
                    flush()
                    pts = [a, b]
                    bulges = [0.0, 0.0]
            elif op in ("re", "qu"):
                flush()
                if op == "re":
                    r = item[1]
                    corners = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
                else:
                    q = item[1]
                    corners = [tuple(q.ul), tuple(q.ur), tuple(q.lr), tuple(q.ll)]
                em.handle(corners, [0.0] * 4, True, layer, rgb, lw, dashed, content,
                          filled, stroked)
            elif op == "c":
                p0, p1, p2, p3 = item[1], item[2], item[3], item[4]
                if not pts:
                    pts = [p0]
                    bulges = [0.0]
                elif geom.near(pts[-1], p0, CLOSE_EPS):
                    if len(pts) >= 2 and geom.near(pts[-2], p3, CLOSE_EPS):
                        continue
                else:
                    flush()
                    pts = [p0]
                    bulges = [0.0]
                fitted = geom.fit_cubic_arc(p0, p1, p2, p3, ARC_TOL_PT) if opts.arc_fit else None
                if fitted is not None:
                    bulges[-1] = fitted[0]
                    pts.append(p3)
                    bulges.append(0.0)
                else:
                    for q in geom.flatten_cubic(p0, p1, p2, p3, FLAT_TOL_PT):
                        pts.append(q)
                        bulges.append(0.0)
        flush()
    return content


def extract_text(page, opts: Options, offset_x: float = 0.0) -> list:
    if not opts.text:
        return []
    scale = opts.unit_factor()
    mat, (cx0, cy0), h_pt = page_frame(page)
    out: list = []
    try:
        data = page.get_text("dict")
    except Exception:
        return out
    for block in data.get("blocks", ()):
        if block.get("type", 0) != 0:
            continue
        for line in block.get("lines", ()):
            for span in line.get("spans", ()):
                text = span.get("text") or ""
                if not text.strip():
                    continue
                size = float(span.get("size") or 0.0)
                if size <= 0:
                    continue
                org = span.get("origin") or (0.0, 0.0)
                direction = span.get("dir") or (1.0, 0.0)
                px, py = _apply_pt(org, mat)
                dx, dy = _apply_dir(direction, mat)
                rotation = -math.degrees(math.atan2(dy, dx)) % 360.0
                rgb = to_rgb(span.get("color"))
                out.append(
                    TextEnt(
                        text=text,
                        x=(px - cx0) * scale + offset_x,
                        y=(h_pt - (py - cy0)) * scale,
                        height=max(size * scale * TEXT_HEIGHT_FACTOR, 1e-6),
                        rotation=rotation,
                        layer=layer_for(opts, rgb, "text"),
                        rgb=rgb,
                    )
                )
    return out


def extract_page(page, opts: Options, offset_x: float = 0.0) -> PageContent:
    content = extract_vector(page, opts, offset_x)
    content.texts = extract_text(page, opts, offset_x)
    return content
