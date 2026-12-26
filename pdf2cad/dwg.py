"""DWG 导出：调用 ODA File Converter（本地已安装则直接可用）。"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

from .options import Options

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_SEARCH_ROOTS = (
    r"C:\Program Files\ODA",
    r"C:\Program Files (x86)\ODA",
    r"D:\Program Files\ODA",
    r"C:\ODA",
    r"D:\ODA",
)


def find_oda(explicit: str = "") -> str | None:
    """按顺序查找 ODAFileConverter.exe。"""
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    for env in ("PDF2CAD_ODA", "ODA_CONVERTER"):
        value = os.environ.get(env)
        if value:
            candidates.append(value)
    for root in _SEARCH_ROOTS:
        if not os.path.isdir(root):
            continue
        try:
            names = sorted(os.listdir(root), reverse=True)
        except OSError:
            continue
        for name in names:
            exe = os.path.join(root, name, "ODAFileConverter.exe")
            if os.path.isfile(exe):
                candidates.append(exe)
    found = shutil.which("ODAFileConverter")
    if found:
        candidates.append(found)
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def dxf_to_dwg(dxf_path: str, dwg_path: str, opts: Options) -> tuple[bool, str]:
    """DXF -> DWG（同目录、同名）。返回 (成功, 说明)。"""
    oda = find_oda(opts.oda_path)
    if not oda:
        return False, "未找到 ODAFileConverter.exe（可设置 --oda 或环境变量 PDF2CAD_ODA）"

    work = tempfile.mkdtemp(prefix="pdf2cad_")
    in_dir = os.path.join(work, "in")
    out_dir = os.path.join(work, "out")
    os.makedirs(in_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)
    src = os.path.join(in_dir, os.path.basename(dxf_path))
    try:
        shutil.copy2(dxf_path, src)
        cmd = [oda, in_dir, out_dir, opts.dwg_version, "DWG", "0", "1", "*.DXF"]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600,
            creationflags=_CREATE_NO_WINDOW,
        )
        produced = [f for f in os.listdir(out_dir) if f.lower().endswith(".dwg")]
        if not produced:
            detail = ((proc.stdout or "") + (proc.stderr or "")).strip()
            return False, "ODA 未产出 DWG" + (f"：{detail[-400:]}" if detail else f"（exit={proc.returncode}）")
        os.makedirs(os.path.dirname(os.path.abspath(dwg_path)) or ".", exist_ok=True)
        shutil.move(os.path.join(out_dir, produced[0]), dwg_path)
        return True, os.path.basename(oda) + f" -> {opts.dwg_version}"
    except subprocess.TimeoutExpired:
        return False, "ODA 转换超时（600s）"
    except Exception as exc:  # noqa: BLE001
        return False, f"ODA 调用异常：{exc}"
    finally:
        shutil.rmtree(work, ignore_errors=True)


def oda_status(explicit: str = "") -> tuple[bool, str]:
    path = find_oda(explicit)
    if path:
        return True, path
    return False, "未检测到 ODAFileConverter.exe（DWG 输出将不可用，DXF 不受影响）"
