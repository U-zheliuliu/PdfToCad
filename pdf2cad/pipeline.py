"""转换流水线：PDF -> (页内容) -> DXF -> 可选 DWG。"""

from __future__ import annotations

import os
import time
import traceback
from dataclasses import dataclass, field

import pymupdf as fitz

from .dxfout import DxfWriter
from .dwg import dxf_to_dwg
from .extract import PageContent, extract_page
from .options import Options, parse_pages
from .raster import needs_raster, trace_page


@dataclass
class PageStat:
    page: int
    entities: int
    drawings: int
    traced: bool
    seconds: float


@dataclass
class JobResult:
    pdf: str
    outputs: list = field(default_factory=list)
    pages: list = field(default_factory=list)
    entities: int = 0
    seconds: float = 0.0
    ok: bool = True
    messages: list = field(default_factory=list)

    @property
    def name(self) -> str:
        return os.path.basename(self.pdf)

    def text(self) -> str:
        head = f"{'[OK]' if self.ok else '[FAIL]'} {self.name}"
        detail = f"页 {len(self.pages)} / 实体 {self.entities} / {self.seconds:.1f}s"
        lines = [f"{head}  {detail}"]
        for out in self.outputs:
            lines.append(f"       -> {out}")
        for msg in self.messages:
            lines.append(f"       ! {msg}")
        return "\n".join(lines)


def _expand(paths) -> list[str]:
    files: list[str] = []
    for path in paths:
        path = os.path.abspath(path)
        if os.path.isdir(path):
            # 递归展开目录下的 PDF；按路径排序，保证批量输出顺序稳定。
            for root, dirs, names in os.walk(path):
                dirs.sort()
                for name in sorted(names):
                    if name.lower().endswith(".pdf"):
                        files.append(os.path.join(root, name))
        elif os.path.isfile(path) and path.lower().endswith(".pdf"):
            files.append(path)
    seen = set()
    uniq = []
    for f in files:
        key = os.path.normcase(f)
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    return uniq


def convert_file(pdf_path: str, opts: Options, log=print, on_page=None) -> JobResult:
    """单个 PDF 转换。异常不外抛，失败信息装在 JobResult 里。"""
    start = time.time()
    result = JobResult(pdf=os.path.abspath(pdf_path))
    base = os.path.splitext(os.path.basename(pdf_path))[0]
    out_dir = opts.out_dir_or(os.path.dirname(os.path.abspath(pdf_path)))
    formats = opts.fmt_list() or ["dxf"]
    want_dwg = "dwg" in formats
    keep_dxf = "dxf" in formats or not want_dwg

    doc = None
    try:
        os.makedirs(out_dir, exist_ok=True)
        doc = fitz.open(pdf_path)
        if doc.needs_pass:
            doc.authenticate("")
        indexes = parse_pages(opts.pages, doc.page_count)
        if not indexes:
            raise ValueError(f"页面范围 '{opts.pages}' 未命中任何页（共 {doc.page_count} 页）")

        log(f"· {os.path.basename(pdf_path)}：{doc.page_count} 页，转换 {len(indexes)} 页")
        unit = opts.unit_factor()
        merged = opts.merge and len(indexes) > 1
        writer = DxfWriter(opts, base) if merged else None
        offset = 0.0
        page_files: list[tuple[str, DxfWriter]] = []
        total_entities = 0

        for idx in indexes:
            t_page = time.time()
            page = doc[idx]
            content = extract_page(page, opts, offset)
            traced = False
            if needs_raster(page, opts, content):
                traced = True
                content.extend(trace_page(page, opts, offset, log=log))
            if not content.entities():
                result.messages.append(f"第 {idx + 1} 页无可用图元（可能是纯图像且描摹关闭）")

            if merged:
                target = writer
            else:
                name = f"{base}.dxf" if len(indexes) == 1 else f"{base}_p{idx + 1}.dxf"
                target = DxfWriter(opts, base)
                page_files.append((os.path.join(out_dir, name), target))
            target.add_content(content)

            stat = PageStat(idx + 1, content.entities(), content.drawings, traced,
                            time.time() - t_page)
            result.pages.append(stat)
            total_entities += stat.entities
            log(f"    第 {idx + 1} 页：{stat.entities} 个实体"
                + ("（描摹）" if traced else "") + f"  {stat.seconds:.2f}s")
            if on_page:
                on_page(idx + 1, stat)

            if merged:
                offset += page.rect.width * unit + opts.page_gap_mm

        write_jobs = [(os.path.join(out_dir, f"{base}.dxf"), writer)] if merged else page_files
        for path, w in write_jobs:
            w.save(path)
            if keep_dxf or not want_dwg:
                result.outputs.append(path)
                log(f"    DXF -> {path}")

        if want_dwg:
            for path, _w in write_jobs:
                dwg_path = os.path.splitext(path)[0] + ".dwg"
                ok, msg = dxf_to_dwg(path, dwg_path, opts)
                if ok:
                    result.outputs.append(dwg_path)
                    log(f"    DWG -> {dwg_path}")
                else:
                    result.messages.append(f"DWG 失败：{msg}")
                    log(f"    DWG 失败：{msg}")
                if not keep_dxf and os.path.exists(path):
                    try:
                        os.remove(path)
                    except OSError:
                        pass

        result.entities = total_entities
        result.ok = bool(result.outputs)
        if not result.ok and not result.messages:
            result.messages.append("没有生成任何输出文件")
    except Exception as exc:  # noqa: BLE001
        result.ok = False
        result.messages.append(f"{type(exc).__name__}: {exc}")
        if opts.verbose:
            result.messages.append(traceback.format_exc(limit=3))
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass
        result.seconds = time.time() - start
    return result


def convert_paths(paths, opts: Options, log=print, on_page=None) -> list[JobResult]:
    files = _expand(paths)
    if not files:
        log("没有找到 PDF 文件")
        return []
    results = []
    for i, path in enumerate(files, 1):
        log(f"[{i}/{len(files)}] {os.path.basename(path)}")
        results.append(convert_file(path, opts, log=log, on_page=on_page))
    return results
