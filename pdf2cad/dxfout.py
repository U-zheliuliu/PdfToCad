"""DXF 写出（ezdxf）：图层、线型、文字样式、LWPOLYLINE 凸度、圆、HATCH。"""

from __future__ import annotations

import os

import ezdxf

from .extract import Circle, PageContent, Poly, TextEnt
from .options import Options

VALID_LW = (0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90,
            100, 106, 120, 140, 158, 200, 211, 300, 500, 800)
TEXT_STYLE = "PDFTEXT"


def snap_lineweight(mm: float) -> int:
    value = int(round(mm * 100.0))
    return min(VALID_LW, key=lambda v: abs(v - value))


class DxfWriter:
    def __init__(self, opts: Options, name: str = "pdf2cad"):
        self.opts = opts
        self.name = name
        self.doc = ezdxf.new(opts.dxf_version, setup=True)
        self.doc.header["$INSUNITS"] = opts.insunits()
        self.doc.header["$MEASUREMENT"] = 1 if opts.units == "mm" else 0
        self.doc.header["$LUNITS"] = 2
        self.msp = self.doc.modelspace()
        self._layers: set[str] = set()
        self._dash_linetype = self._ensure_linetype()
        self._style = self._ensure_style()
        self.bounds = None
        self.count = 0

    # ---------- 基础设施 ----------
    def _ensure_linetype(self) -> str:
        for name in ("PDF_DASHED",):
            try:
                if name in self.doc.linetypes:
                    return name
            except Exception:
                pass
        for pattern in ([1.0, 0.6, -0.4], [0.6, 0.4, -0.4]):
            try:
                self.doc.linetypes.add("PDF_DASHED", pattern=pattern, description="PDF dashed")
                return "PDF_DASHED"
            except Exception:
                continue
        return "CONTINUOUS"

    def _ensure_style(self) -> str:
        try:
            if TEXT_STYLE in self.doc.styles:
                return TEXT_STYLE
            self.doc.styles.add(TEXT_STYLE, font=self.opts.text_font or "txt.shx")
            return TEXT_STYLE
        except Exception:
            return "Standard"

    def layer(self, name: str, rgb=None) -> str:
        if name in self._layers:
            return name
        try:
            if name not in self.doc.layers:
                layer = self.doc.layers.add(name)
            else:
                layer = self.doc.layers.get(name)
            layer.dxf.color = 7
            if rgb and not (rgb == (0, 0, 0) and name.startswith("PDF_RASTER")):
                try:
                    layer.rgb = rgb
                except Exception:
                    pass
        except Exception:
            pass
        self._layers.add(name)
        return name

    def _grow(self, bb):
        if bb is None:
            return
        if self.bounds is None:
            self.bounds = list(bb)
        else:
            self.bounds[0] = min(self.bounds[0], bb[0])
            self.bounds[1] = min(self.bounds[1], bb[1])
            self.bounds[2] = max(self.bounds[2], bb[2])
            self.bounds[3] = max(self.bounds[3], bb[3])

    # ---------- 实体 ----------
    def _new_solid_hatch(self, layer: str, rgb):
        """建一个实心 HATCH：ACI 色号写 7（实体填充），真彩色单独设。

        注意：set_solid_fill(color=...) 只接受 ACI 整数，传 (r,g,b) 元组会抛
        TypeError，且此时边界还没写进去，会留下一个没有边界的废 HATCH。
        """
        hatch = self.msp.add_hatch(dxfattribs={"layer": layer})
        hatch.set_solid_fill(color=7)
        if rgb and max(rgb) >= 40:      # 近黑的填充留白色，打开图纸时看得见
            try:
                hatch.rgb = rgb
            except Exception:
                pass
        return hatch

    def add_poly(self, poly: Poly):
        if len(poly.pts) < 2:
            return
        layer = self.layer(poly.layer, poly.rgb)
        attribs = {"layer": layer}
        if poly.lw_mm:
            attribs["lineweight"] = snap_lineweight(poly.lw_mm)
        if poly.dashed:
            attribs["linetype"] = self._dash_linetype
        hatch_done = False
        if self.opts.hatch and poly.filled and poly.closed and len(poly.pts) >= 3:
            hatch = None
            try:
                hatch = self._new_solid_hatch(layer, poly.rgb)
                hatch.paths.add_polyline_path(
                    [(float(p[0]), float(p[1])) for p in poly.pts], is_closed=True)
                self.count += 1
                hatch_done = True
            except Exception:
                hatch_done = False
                if hatch is not None:
                    try:
                        self.msp.delete_entity(hatch)
                    except Exception:
                        pass
        if hatch_done and not poly.stroked:
            xs = [p[0] for p in poly.pts]
            ys = [p[1] for p in poly.pts]
            self._grow((min(xs), min(ys), max(xs), max(ys)))
            return
        points = [(float(x), float(y), float(b)) for (x, y), b in zip(poly.pts, poly.bulges)]
        try:
            self.msp.add_lwpolyline(points, format="xyb", close=poly.closed, dxfattribs=attribs)
        except Exception:
            self.msp.add_lwpolyline([(p[0], p[1]) for p in poly.pts], close=poly.closed,
                                    dxfattribs=attribs)
        self.count += 1
        xs = [p[0] for p in poly.pts]
        ys = [p[1] for p in poly.pts]
        self._grow((min(xs), min(ys), max(xs), max(ys)))

    def add_circle(self, c: Circle):
        layer = self.layer(c.layer, c.rgb)
        attribs = {"layer": layer}
        if c.lw_mm:
            attribs["lineweight"] = snap_lineweight(c.lw_mm)
        if c.dashed:
            attribs["linetype"] = self._dash_linetype
        hatch_done = False
        if self.opts.hatch and c.filled:
            hatch = None
            try:
                hatch = self._new_solid_hatch(layer, c.rgb)
                hatch.paths.add_edge_path().add_arc(
                    center=(float(c.center[0]), float(c.center[1])),
                    radius=float(c.radius), start_angle=0, end_angle=360)
                self.count += 1
                hatch_done = True
            except Exception:
                hatch_done = False
                if hatch is not None:
                    try:
                        self.msp.delete_entity(hatch)
                    except Exception:
                        pass
        try:
            if hatch_done and not c.stroked:
                self._grow((c.center[0] - c.radius, c.center[1] - c.radius,
                            c.center[0] + c.radius, c.center[1] + c.radius))
                return
            self.msp.add_circle((float(c.center[0]), float(c.center[1])), float(c.radius),
                                dxfattribs=attribs)
            self.count += 1
            self._grow((c.center[0] - c.radius, c.center[1] - c.radius,
                        c.center[0] + c.radius, c.center[1] + c.radius))
        except Exception:
            pass

    def add_text(self, t: TextEnt):
        text = t.text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
        if not text.strip():
            return
        layer = self.layer(t.layer, t.rgb)
        try:
            entity = self.msp.add_text(
                text,
                dxfattribs={
                    "layer": layer,
                    "height": max(t.height, 1e-4),
                    "rotation": t.rotation,
                    "style": self._style,
                    "insert": (t.x, t.y),
                },
            )
            if t.rgb:
                try:
                    entity.rgb = t.rgb
                except Exception:
                    pass
            self.count += 1
            self._grow((t.x, t.y, t.x + t.height * 0.6 * max(len(text), 1), t.y + t.height))
        except Exception:
            pass

    def add_content(self, content: PageContent):
        for poly in content.polys:
            self.add_poly(poly)
        for circle in content.circles:
            self.add_circle(circle)
        for text in content.texts:
            self.add_text(text)

    # ---------- 输出 ----------
    def save(self, path: str) -> str:
        if self.bounds:
            x0, y0, x1, y1 = self.bounds
            self.doc.header["$EXTMIN"] = (x0, y0, 0.0)
            self.doc.header["$EXTMAX"] = (x1, y1, 0.0)
            self.doc.header["$LIMMIN"] = (x0, y0)
            self.doc.header["$LIMMAX"] = (x1, y1)
        self.doc.header["$INSBASE"] = (0.0, 0.0, 0.0)
        self.doc.header["$TILEMODE"] = 1
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        self.doc.saveas(path)
        if self.bounds:
            _patch_header_extents(path, self.bounds)
        return path


def _fmt_num(v: float) -> str:
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def _patch_header_extents(path: str, bounds) -> int:
    """在文件层回填 $EXTMIN/$EXTMAX/$LIMMIN/$LIMMAX。

    ezdxf 1.4 认为 EXTMIN/EXTMAX 是派生量，写文件时一律落成哨兵值
    (1e20 / -1e20)，读回来也只能拿到哨兵。这样在 AutoCAD、DWG TrueView、
    LibreCAD 里首次打开视野和「ZOOM E」会落到错误的范围上，所以保存后按
    DXF 组码对把真实范围写回去（只动这 4 个变量的第 2/3 个值，其余字节原样保留）。
    """
    x0, y0, x1, y1 = bounds
    want = {
        "$EXTMIN": {"10": x0, "20": y0},
        "$EXTMAX": {"10": x1, "20": y1},
        "$LIMMIN": {"10": x0, "20": y0},
        "$LIMMAX": {"10": x1, "20": y1},
    }
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return 0

    lines = text.split("\n")
    hits = 0
    for i, line in enumerate(lines):
        key = line.strip().upper()
        if key not in want:
            continue
        # 只吃这个变量自己的 2~3 对 (10/20/30)，绝不能越界：
        # DXF 里组码全是纯数字行，一旦放开 while 会一路吃进 ENTITIES 段，
        # 把所有实体的 10/20 坐标全改掉（曾经踩过，实体全塌到一个点）。
        j = i + 1
        for _ in range(3):
            if j + 1 >= len(lines):
                break
            code = lines[j].strip()
            if code not in ("10", "20", "30"):
                break
            if code in want[key]:
                old = lines[j + 1]
                suffix = "\r" if old.endswith("\r") else ""
                lines[j + 1] = _fmt_num(want[key][code]) + suffix
                hits += 1
            j += 2
    if hits:
        try:
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write("\n".join(lines))
        except OSError:
            return 0
    return hits
