"""命令行入口：pdf2cad convert / batch / doctor。"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys

from . import APP_TITLE, __version__
from .dwg import find_oda, oda_status
from .options import Options, parse_pages
from .pipeline import convert_paths


def _options_from_args(args) -> Options:
    formats = tuple(f.strip().lower() for f in args.format.split(",") if f.strip())
    return Options(
        out_dir=args.out or "",
        formats=formats or ("dxf",),
        pages=args.pages,
        merge=args.merge,
        scale=float(args.scale or 0.0),
        units=args.units,
        page_gap_mm=float(args.gap),
        layer_mode=args.layer,
        text=not args.no_text,
        text_font=args.text_font,
        hatch=args.hatch,
        raster=args.raster,
        dpi=int(args.dpi),
        threshold=int(args.threshold),
        invert=args.invert,
        min_area_mm2=float(args.min_area),
        simplify_tol_mm=float(args.simplify),
        arc_fit=not args.no_arc,
        dxf_version=args.dxf_version,
        dwg_version=args.dwg_version,
        oda_path=args.oda or "",
        verbose=args.verbose,
    )


def _doctor() -> int:
    info = {
        "app": APP_TITLE,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
    }
    try:
        import pymupdf
        info["pymupdf"] = pymupdf.__version__
    except Exception as exc:  # noqa: BLE001
        info["pymupdf"] = f"MISSING ({exc})"
    try:
        import ezdxf
        info["ezdxf"] = ezdxf.__version__
    except Exception as exc:  # noqa: BLE001
        info["ezdxf"] = f"MISSING ({exc})"
    try:
        import numpy
        info["numpy"] = numpy.__version__
    except Exception as exc:  # noqa: BLE001
        info["numpy"] = f"MISSING ({exc})"
    ok, path = oda_status()
    info["oda"] = path if ok else path
    info["dwg_ready"] = ok
    try:
        import tkinter
        info["tkinter"] = str(tkinter.TkVersion)
    except Exception as exc:  # noqa: BLE001
        info["tkinter"] = f"MISSING ({exc})"

    print(f"{APP_TITLE}")
    for key, value in info.items():
        print(f"  {key:<10} {value}")
    return 0 if info["dwg_ready"] and "MISSING" not in str(info["pymupdf"]) else 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        from .gui import main as gui_main
        return gui_main()

    # 不带子命令时默认 convert：pdf2cad 图纸.pdf -o out 直接可用
    if argv[0] not in ("convert", "batch", "doctor", "-h", "--help") and not argv[0].startswith("-"):
        argv.insert(0, "convert")

    parser = argparse.ArgumentParser(
        prog="pdf2cad",
        description=f"{APP_TITLE} —— PDF 转 DXF/DWG（纯本地）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  pdf2cad 图纸.pdf\n"
            "  pdf2cad 图纸.pdf -o out --format dxf,dwg\n"
            "  pdf2cad D:\\pdf目录 -o D:\\out --pages 1-3 --merge\n"
            "  pdf2cad doctor\n"
        ),
    )
    sub = parser.add_subparsers(dest="cmd")
    parser.add_argument("-V", "--version", action="version", version=APP_TITLE)

    def add_common(p):
        p.add_argument("inputs", nargs="+", help="PDF 文件或目录")
        p.add_argument("-o", "--out", default="", help="输出目录（默认与 PDF 同目录）")
        p.add_argument("--format", default="dxf", help="输出格式：dxf / dwg / dxf,dwg")
        p.add_argument("--pages", default="all", help="页面范围，如 1-3,5（默认 all）")
        p.add_argument("--merge", action="store_true", help="多页合并到一个 DXF")
        p.add_argument("--gap", default="20", help="合并时页间距（mm，默认 20）")
        p.add_argument("--scale", default="0", help="每 PDF 点的输出单位数（0=按单位自动）")
        p.add_argument("--units", default="mm", choices=["mm", "inch", "unitless"])
        p.add_argument("--layer", default="color", choices=["color", "type", "single"],
                       help="图层划分方式（默认 color）")
        p.add_argument("--no-text", action="store_true", help="不提取文字")
        p.add_argument("--text-font", default="simhei.ttf", help="文字样式字体")
        p.add_argument("--hatch", action="store_true", help="闭合轮廓生成实心 HATCH")
        p.add_argument("--raster", default="auto", choices=["auto", "off", "force"],
                       help="扫描件描摹：auto/off/force")
        p.add_argument("--dpi", default="300", help="描摹分辨率（默认 300）")
        p.add_argument("--threshold", default="128", help="二值阈值 0-255（默认 128）")
        p.add_argument("--invert", action="store_true", help="反相（白线黑底图纸）")
        p.add_argument("--min-area", default="0.3", help="描摹面积过滤 mm²")
        p.add_argument("--simplify", default="0.05", help="描摹简化容差 mm")
        p.add_argument("--no-arc", action="store_true", help="关闭圆弧拟合（全部转折线）")
        p.add_argument("--dxf-version", default="AC1027", help="DXF 版本（默认 AC1027=R2013）")
        p.add_argument("--dwg-version", default="ACAD2013", help="DWG 版本（默认 ACAD2013）")
        p.add_argument("--oda", default="", help="ODAFileConverter.exe 路径")
        p.add_argument("--json", action="store_true", help="以 JSON 输出结果")
        p.add_argument("-v", "--verbose", action="store_true")

    add_common(sub.add_parser("convert", help="转换 PDF（默认命令）"))
    add_common(sub.add_parser("batch", help="批量转换目录"))
    sub.add_parser("doctor", help="环境自检")

    args = parser.parse_args(argv)
    if args.cmd == "doctor":
        return _doctor()
    if args.cmd is None:  # 允许省略 convert
        args = parser.parse_args(["convert"] + argv)

    opts = _options_from_args(args)
    logs: list[str] = []

    def log(msg: str):
        print(msg)
        logs.append(msg)

    results = convert_paths(args.inputs, opts, log=log)
    ok = sum(1 for r in results if r.ok)
    print("-" * 60)
    print(f"完成：{ok}/{len(results)} 个文件成功；DXF 版本 {opts.dxf_version}，单位 {opts.units}")
    failed = [r for r in results if not r.ok]
    for r in failed:
        print(f"  失败 {r.name}: {'; '.join(r.messages) or '未知原因'}")
    if args.json:
        print(json.dumps(
            [{"pdf": r.pdf, "ok": r.ok, "outputs": r.outputs,
              "entities": r.entities, "seconds": round(r.seconds, 2),
              "messages": r.messages} for r in results],
            ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
