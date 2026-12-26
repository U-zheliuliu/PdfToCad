"""自测：生成样例 PDF -> 转换 -> 用 ezdxf 读回校验。"""

from __future__ import annotations

import os
import sys

import pymupdf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pdf2cad.options import Options  # noqa: E402
from pdf2cad.pipeline import convert_file  # noqa: E402
from pdf2cad.dwg import oda_status  # noqa: E402

OUT = os.path.join(ROOT, "out_selftest")


def make_vector_pdf(path: str) -> str:
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=297)  # A3，单位 pt

    shape = page.new_shape()
    shape.draw_rect(pymupdf.Rect(20, 20, 400, 277))
    shape.finish(color=(0, 0, 0), width=1.2)
    shape.draw_rect(pymupdf.Rect(35, 35, 250, 150))
    shape.finish(color=(0, 0, 0), width=0.5)
    for i in range(6):
        x = 45 + i * 32
        shape.draw_line((x, 45), (x, 140))
        shape.finish(color=(0, 0, 1), width=0.3)
    shape.draw_circle((320, 90), 45)
    shape.finish(color=(1, 0, 0), width=0.9)
    shape.draw_bezier((300, 180), (300, 210), (360, 210), (360, 180))
    shape.finish(color=(0, 0.6, 0), width=1.0)
    shape.draw_line((40, 165), (200, 165))
    shape.finish(color=(0, 0, 0), width=0.5, dashes="[4 3] 0")
    shape.draw_polyline([(40, 230), (90, 255), (140, 215), (200, 250)])
    shape.finish(color=(0.4, 0, 0.6), width=1.4)
    # 实心填充块（用于 --hatch）
    shape.draw_rect(pymupdf.Rect(300, 240, 380, 270))
    shape.finish(color=None, fill=(0.8, 0.8, 0.8))
    shape.commit()

    page.insert_text((40, 200), "PDF TO CAD TEST 1:1", fontsize=14,
                     fontname="helv", color=(0, 0, 0))
    page.insert_text((40, 220), "图纸测试 A3", fontsize=12,
                     fontname="china-s", color=(0, 0, 0))
    page.insert_text((300, 120), "ROTATED", fontsize=10, fontname="helv",
                     rotate=90, color=(0, 0, 0))

    pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 160, 120), False)
    pix.clear_with(255)
    pix.set_rect(pymupdf.IRect(20, 20, 140, 45), (0,))
    pix.set_rect(pymupdf.IRect(20, 20, 45, 100), (0,))
    page.insert_image(pymupdf.Rect(280, 210, 400, 270), pixmap=pix)

    doc.save(path)
    doc.close()
    return path


def make_scan_pdf(path: str) -> str:
    """纯图像页：模拟扫描件。"""
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=200)
    pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 600, 400), False)
    pix.clear_with(255)
    pix.set_rect(pymupdf.IRect(60, 60, 540, 100), (0,))
    pix.set_rect(pymupdf.IRect(60, 60, 100, 340), (0,))
    pix.set_rect(pymupdf.IRect(400, 150, 540, 340), (0,))
    page.insert_image(page.rect, pixmap=pix)
    doc.save(path)
    doc.close()
    return path


def read_header_extents(path: str) -> dict:
    """从 DXF 文本里直接读 $EXTMIN/$EXTMAX/$LIMMIN/$LIMMAX（绕开 ezdxf 的哨兵化）。"""
    out: dict[str, tuple] = {}
    try:
        lines = open(path, encoding="utf-8", errors="ignore").read().splitlines()
    except OSError:
        return out
    keys = ("$EXTMIN", "$EXTMAX", "$LIMMIN", "$LIMMAX")
    for i, line in enumerate(lines):
        k = line.strip()
        if k not in keys:
            continue
        vals: dict[str, float] = {}
        j = i + 1
        for _ in range(3):                      # 只读这个变量自己的 10/20/30
            if j + 1 >= len(lines):
                break
            code = lines[j].strip()
            if code not in ("10", "20", "30"):
                break
            if code in ("10", "20"):
                try:
                    vals[code] = float(lines[j + 1])
                except ValueError:
                    pass
            j += 2
        if "10" in vals and "20" in vals:
            out[k] = (vals["10"], vals["20"])
    return out


def inspect(path: str, expect_dwg: bool = False) -> dict:
    import ezdxf
    from ezdxf import bbox

    doc = ezdxf.readfile(path)
    audit = doc.audit()
    msp = doc.modelspace()
    counts: dict[str, int] = {}
    for e in msp:
        counts[e.dxftype()] = counts.get(e.dxftype(), 0) + 1
    ext = bbox.extents(msp)
    print(f"   {os.path.basename(path)}: {sum(counts.values())} 实体 {counts}")
    print(f"   范围 {ext.extmin.round(2)} ~ {ext.extmax.round(2)}  单位码={doc.header['$INSUNITS']}")
    assert sum(counts.values()) > 0, "没有实体"
    assert not audit.errors, f"DXF 校验失败：{audit.errors[:3]}"
    # ezdxf 读文件时会把 EXTMIN/EXTMAX 换成哨兵值，这里直接查文件里的组码
    raw_ext = read_header_extents(path)
    print(f"   文件头 EXTMIN={raw_ext.get('$EXTMIN')} EXTMAX={raw_ext.get('$EXTMAX')}")
    assert raw_ext.get("$EXTMIN", (0, 0))[0] < 1e19, "文件头 EXTMIN 仍是哨兵值（回填没生效）"
    print(f"   $INSUNITS={doc.header['$INSUNITS']}")
    if expect_dwg:
        dwg = os.path.splitext(path)[0] + ".dwg"
        assert os.path.exists(dwg) and os.path.getsize(dwg) > 1024, f"DWG 缺失 {dwg}"
        print(f"   DWG 存在 {os.path.getsize(dwg)} 字节")
    return counts


def case(title: str, sub: str) -> str:
    folder = os.path.join(OUT, sub)
    os.makedirs(folder, exist_ok=True)
    print(f"== {title} ==")
    return folder


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    vec_pdf = make_vector_pdf(os.path.join(OUT, "样例-矢量.pdf"))
    scan_pdf = make_scan_pdf(os.path.join(OUT, "样例-扫描.pdf"))
    log = print
    # DWG 用例需要本机安装 ODA File Converter；没装（或 --no-dwg）时自动跳过，
    # 只跑 DXF 部分，方便在 CI / 新机器上贡献代码。
    has_oda = oda_status()[0] and "--no-dwg" not in sys.argv
    if not has_oda:
        print("[跳过] 未检测到 ODAFileConverter（或指定了 --no-dwg），跳过 DWG 用例")

    folder = case("1. 矢量 PDF -> DXF" + (" + DWG" if has_oda else ""), "case1")
    formats = ("dxf", "dwg") if has_oda else ("dxf",)
    opts = Options(out_dir=folder, formats=formats, units="mm")
    r1 = convert_file(vec_pdf, opts, log=log)
    counts = inspect(r1.outputs[0], expect_dwg=has_oda)
    assert counts.get("TEXT", 0) >= 3, "文字未提取"
    assert counts.get("CIRCLE", 0) >= 1, "圆未识别"

    folder = case("2. 多页合并 + 页面范围", "case2")
    opts2 = Options(out_dir=folder, formats=("dxf",), merge=True, pages="1")
    r2 = convert_file(vec_pdf, opts2, log=log)
    inspect(r2.outputs[0])

    folder = case("3. 扫描件描摹", "case3")
    opts3 = Options(out_dir=folder, formats=("dxf",), raster="force", dpi=200)
    r3 = convert_file(scan_pdf, opts3, log=log)
    counts3 = inspect(r3.outputs[0])
    assert counts3.get("LWPOLYLINE", 0) >= 2

    folder = case("4. 按类型分图层 + 不提取文字", "case4")
    opts4 = Options(out_dir=folder, formats=("dxf",), layer_mode="type", text=False)
    r4 = convert_file(vec_pdf, opts4, log=log)
    counts4 = inspect(r4.outputs[0])
    assert counts4.get("TEXT", 0) == 0

    folder = case("5. HATCH 填充 + 英寸单位", "case5")
    opts5 = Options(out_dir=folder, formats=("dxf",), hatch=True, units="inch")
    r5 = convert_file(vec_pdf, opts5, log=log)
    counts5 = inspect(r5.outputs[0])
    assert counts5.get("HATCH", 0) >= 1, "HATCH 未生成"

    if has_oda:
        folder = case("6. DWG 单格式（DXF 不保留）", "case6")
        opts6 = Options(out_dir=folder, formats=("dwg",))
        r6 = convert_file(vec_pdf, opts6, log=log)
        print("   输出：", [os.path.basename(o) for o in r6.outputs])
        assert any(o.lower().endswith(".dwg") for o in r6.outputs)
        assert not os.path.exists(os.path.join(folder, "样例-矢量.dxf"))

    print("\n全部自测通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
