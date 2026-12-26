"""转换参数与单位换算。"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict

PT2MM = 25.4 / 72.0  # 1 PDF 点 = 1/72 英寸 = 0.3527778 mm

# DXF $INSUNITS
INSUNITS = {"unitless": 0, "inch": 1, "mm": 4}
UNIT_SCALE_PER_PT = {"mm": PT2MM, "inch": 1.0 / 72.0, "unitless": 1.0}


def parse_pages(spec: str, count: int) -> list[int]:
    """'all' / '1' / '1-3,5' -> 0 基页索引列表（已裁剪到合法范围）。"""
    spec = (spec or "all").strip().lower().replace("，", ",")
    if spec in ("all", "*", "", "全部"):
        return list(range(count))
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            left, right = part.split("-", 1)
            try:
                start = int(left)
                end = int(right) if right.strip() else count
            except ValueError:
                continue
            out.extend(p - 1 for p in range(start, end + 1) if 1 <= p <= count)
        else:
            try:
                page = int(part)
            except ValueError:
                continue
            if 1 <= page <= count:
                out.append(page - 1)
    return sorted(set(out))


@dataclass
class Options:
    """一次转换任务的全部参数。"""

    out_dir: str = ""                 # 空 = 与源 PDF 同目录
    formats: tuple = ("dxf",)         # ("dxf",) / ("dxf","dwg") / ("dwg",)
    pages: str = "all"
    merge: bool = False               # 多页合并到一个 DXF（按 X 方向排布）

    scale: float = 0.0                # 0 = 按单位自动（1pt -> 单位）
    units: str = "mm"                 # mm / inch / unitless
    page_gap_mm: float = 20.0         # 合并时页间距

    layer_mode: str = "color"         # color / type / single
    text: bool = True                 # 提取文字
    text_font: str = "simhei.ttf"     # DXF 文字样式字体（中文用黑体）
    hatch: bool = False               # 实心填充转 HATCH

    raster: str = "auto"              # auto / off / force
    dpi: int = 300
    threshold: int = 128              # 0-255，低于该值视为线条
    invert: bool = False
    min_area_mm2: float = 0.30        # 描摹结果面积过滤

    simplify_tol_mm: float = 0.05      # 描摹轮廓 RDP 简化容差
    arc_fit: bool = True              # 贝塞尔 -> 圆弧凸度拟合

    dxf_version: str = "AC1027"       # AutoCAD 2013 格式，2014 可直接读
    dwg_version: str = "ACAD2013"     # 传给 ODA File Converter 的版本
    oda_path: str = ""                # 空 = 自动探测 ODAFileConverter.exe

    verbose: bool = False

    # ---------- 派生值 ----------
    def unit_factor(self) -> float:
        """每 PDF 点的输出单位数。"""
        if self.scale and self.scale > 0:
            return float(self.scale)
        return UNIT_SCALE_PER_PT.get(self.units, PT2MM)

    def insunits(self) -> int:
        return INSUNITS.get(self.units, 4)

    def fmt_list(self) -> list[str]:
        fmt = self.formats
        if isinstance(fmt, str):
            fmt = fmt.replace(" ", "").split(",")
        return [str(f).lower() for f in fmt if f]

    def out_dir_or(self, default: str) -> str:
        return self.out_dir or default

    def to_dict(self) -> dict:
        data = asdict(self)
        data["formats"] = list(self.formats)
        return data
