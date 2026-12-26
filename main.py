"""统一入口：双击运行 = 图形界面；带参数运行 = 命令行。

    python main.py                     # 打开图形界面
    python main.py 图纸.pdf -o out     # 命令行转换
    python main.py --help              # 查看全部参数
"""

from __future__ import annotations

import os
import sys

# 打包成 --windowed exe 后 sys.stdout/stderr 是 None，print() 会直接抛
# AttributeError，命令行模式因此崩掉。这里换成空写入器兜底。
for _name in ("stdout", "stderr"):
    if getattr(sys, _name, None) is None:
        try:
            setattr(sys, _name, open(os.devnull, "w", encoding="utf-8"))
        except Exception:
            pass

from pdf2cad.cli import main as cli_main   # noqa: E402
from pdf2cad.gui import main as gui_main   # noqa: E402


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("--gui", "-g", "--gui-selftest"):
        return gui_main(argv)
    return cli_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
