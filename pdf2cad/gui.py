"""图形界面：tkinter + 可选拖拽（tkinterdnd2）。

界面全部中文，转换在后台线程跑，日志通过队列回主线程，避免界面卡死。
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import APP_TITLE, __version__
from .dwg import oda_status
from .options import Options, parse_pages
from .pipeline import convert_file

try:                                    # 拖拽是可选的
    from tkinterdnd2 import DND_FILES, TkinterDnD

    _HAS_DND = True
except Exception:                       # pragma: no cover
    DND_FILES = "DND_Files"
    TkinterDnD = None                   # type: ignore[assignment]
    _HAS_DND = False

SETTINGS = os.path.join(os.path.expanduser("~"), ".pdf2cad_gui.json")
FONT = ("Microsoft YaHei UI", 9)


def _dpi_aware() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()  # type: ignore[attr-defined]
        except Exception:
            pass


def _open_dir(path: str) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(path)          # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as exc:            # pragma: no cover
        messagebox.showerror("打开目录失败", str(exc))


class App:
    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        self.files: list[str] = []
        self.queue: "queue.Queue[tuple]" = queue.Queue()
        self.worker: threading.Thread | None = None
        self.running = False
        self.outputs: list[str] = []
        self.failed = 0

        root.title(APP_TITLE)
        root.minsize(820, 600)
        try:
            root.option_add("*Font", FONT)
        except Exception:
            pass

        self._build()
        self._fit_window()
        self._load_settings()
        self._refresh_oda_label()
        self.log(f"{APP_TITLE} 已启动")
        self.log("提示：把 PDF 文件（或整个文件夹）拖进来，或点「添加文件」。")
        if not _HAS_DND:
            self.log("未安装 tkinterdnd2，拖拽功能关闭（pip install tkinterdnd2 可开启）。")

    def _fit_window(self) -> None:
        """按内容实际需要的大小开窗，并夹到屏幕范围内（高分屏 150%/200% 也不会溢出）。"""
        try:
            self.root.update_idletasks()
            rw = self.root.winfo_reqwidth()
            rh = self.root.winfo_reqheight()
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            w = min(max(900, rw + 16), max(900, sw - 80))
            h = min(max(660, rh + 16), max(660, sh - 96))
            x = max(0, (sw - w) // 2)
            y = max(0, (sh - h) // 3)
            self.root.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            pass

    # ---------------- 界面 ----------------
    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill="both", expand=True)

        # 文件区
        files_box = ttk.LabelFrame(outer, text=" 待转换的 PDF ", padding=8)
        files_box.pack(fill="both", expand=False)

        drop_hint = "把 PDF 拖到这里，或点下面的「添加文件」"
        self.drop_label = ttk.Label(files_box, text=drop_hint, anchor="center",
                                    foreground="#2b6cb0")
        self.drop_label.pack(fill="x", pady=(0, 6))

        list_wrap = ttk.Frame(files_box)
        list_wrap.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(list_wrap, height=6, selectmode="extended",
                                  activestyle="none")
        self.listbox.pack(side="left", fill="both", expand=True)
        bar = ttk.Scrollbar(list_wrap, orient="vertical", command=self.listbox.yview)
        bar.pack(side="right", fill="y")
        self.listbox.configure(yscrollcommand=bar.set)

        buttons = ttk.Frame(files_box)
        buttons.pack(fill="x", pady=(6, 0))
        ttk.Button(buttons, text="添加文件", command=self.add_files).pack(side="left")
        ttk.Button(buttons, text="添加文件夹", command=self.add_folder).pack(side="left", padx=6)
        ttk.Button(buttons, text="移除选中", command=self.remove_selected).pack(side="left")
        ttk.Button(buttons, text="清空", command=self.clear_files).pack(side="left", padx=6)

        if _HAS_DND:
            for widget in (self.listbox, self.drop_label):
                try:
                    widget.drop_target_register(DND_FILES)
                    widget.dnd_bind("<<Drop>>", self._on_drop)
                except Exception:
                    pass

        # 设置区
        opts = ttk.Frame(outer)
        opts.pack(fill="x", pady=8)

        out_box = ttk.LabelFrame(opts, text=" 输出 ", padding=8)
        out_box.pack(side="left", fill="both", expand=True)
        self.out_var = tk.StringVar()
        row = ttk.Frame(out_box)
        row.pack(fill="x")
        ttk.Label(row, text="目录：").pack(side="left")
        ttk.Entry(row, textvariable=self.out_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="浏览", width=6, command=self.browse_out).pack(side="left", padx=4)

        row2 = ttk.Frame(out_box)
        row2.pack(fill="x", pady=(6, 0))
        self.dxf_var = tk.BooleanVar(value=True)
        self.dwg_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(row2, text="DXF", variable=self.dxf_var).pack(side="left")
        ttk.Checkbutton(row2, text="DWG", variable=self.dwg_var).pack(side="left", padx=8)
        ttk.Label(row2, text="单位：").pack(side="left", padx=(12, 2))
        self.unit_var = tk.StringVar(value="mm")
        ttk.Combobox(row2, textvariable=self.unit_var, width=8, state="readonly",
                     values=("mm", "inch", "unitless")).pack(side="left")
        ttk.Label(row2, text="比例：").pack(side="left", padx=(12, 2))
        self.scale_var = tk.StringVar(value="1.0")
        ttk.Entry(row2, textvariable=self.scale_var, width=7).pack(side="left")

        row3 = ttk.Frame(out_box)
        row3.pack(fill="x", pady=(6, 0))
        ttk.Label(row3, text="页码：").pack(side="left")
        self.pages_var = tk.StringVar(value="all")
        ttk.Entry(row3, textvariable=self.pages_var, width=14).pack(side="left")
        ttk.Label(row3, text="（all 或 1-3,5）", foreground="#666").pack(side="left", padx=4)
        self.merge_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(row3, text="多页合并为一个文件", variable=self.merge_var).pack(
            side="left", padx=12)

        row4 = ttk.Frame(out_box)
        row4.pack(fill="x", pady=(6, 0))
        ttk.Label(row4, text="图层：").pack(side="left")
        self.layer_var = tk.StringVar(value="color")
        ttk.Combobox(row4, textvariable=self.layer_var, width=12, state="readonly",
                     values=("color", "type", "single")).pack(side="left")
        self.text_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(row4, text="提取文字", variable=self.text_var).pack(side="left", padx=10)
        self.hatch_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(row4, text="填充转 HATCH", variable=self.hatch_var).pack(side="left")
        self.arc_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(row4, text="圆弧拟合", variable=self.arc_var).pack(side="left", padx=10)

        scan_box = ttk.LabelFrame(opts, text=" 扫描件描摹 ", padding=8)
        scan_box.pack(side="left", fill="both", expand=True, padx=(8, 0))
        r1 = ttk.Frame(scan_box)
        r1.pack(fill="x")
        ttk.Label(r1, text="模式：").pack(side="left")
        self.raster_var = tk.StringVar(value="auto")
        ttk.Combobox(r1, textvariable=self.raster_var, width=8, state="readonly",
                     values=("auto", "off", "force")).pack(side="left")
        ttk.Label(r1, text="DPI：").pack(side="left", padx=(10, 2))
        self.dpi_var = tk.StringVar(value="300")
        ttk.Combobox(r1, textvariable=self.dpi_var, width=6,
                     values=("150", "200", "300", "400", "600")).pack(side="left")
        r2 = ttk.Frame(scan_box)
        r2.pack(fill="x", pady=(6, 0))
        ttk.Label(r2, text="阈值：").pack(side="left")
        self.thr_var = tk.StringVar(value="128")
        ttk.Entry(r2, textvariable=self.thr_var, width=6).pack(side="left")
        self.invert_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(r2, text="反相", variable=self.invert_var).pack(side="left", padx=6)
        ttk.Label(r2, text="最小面积 mm²：").pack(side="left", padx=(6, 2))
        self.minarea_var = tk.StringVar(value="0.3")
        ttk.Entry(r2, textvariable=self.minarea_var, width=6).pack(side="left")

        # ODA 行
        oda_row = ttk.Frame(outer)
        oda_row.pack(fill="x")
        self.oda_label = ttk.Label(oda_row, text="DWG 转换器：检测中…")
        self.oda_label.pack(side="left")
        ttk.Button(oda_row, text="指定 ODAFileConverter", command=self.ask_oda).pack(
            side="right")

        # 执行区
        run_row = ttk.Frame(outer)
        run_row.pack(fill="x", pady=(10, 4))
        self.run_btn = ttk.Button(run_row, text="开始转换", command=self.start)
        self.run_btn.pack(side="left")
        ttk.Button(run_row, text="打开输出目录", command=self.open_out).pack(side="left", padx=8)
        ttk.Button(run_row, text="清空日志", command=self.clear_log).pack(side="left")
        self.progress = ttk.Progressbar(run_row, mode="determinate", maximum=100)
        self.progress.pack(side="left", fill="x", expand=True, padx=(12, 0))
        self.status = ttk.Label(run_row, text="就绪", width=16)
        self.status.pack(side="right")

        # 日志
        log_box = ttk.LabelFrame(outer, text=" 日志 ", padding=6)
        log_box.pack(fill="both", expand=True, pady=(6, 0))
        self.log_text = tk.Text(log_box, height=10, wrap="none", font=("Consolas", 9),
                                state="disabled", background="#1e1e1e", foreground="#d4d4d4")
        self.log_text.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(log_box, orient="vertical", command=self.log_text.yview)
        sb.pack(side="right", fill="y")
        self.log_text.configure(yscrollcommand=sb.set)

    # ---------------- 文件 ----------------
    def _on_drop(self, event) -> None:
        try:
            paths = list(self.root.tk.splitlist(event.data))
        except Exception:
            paths = [event.data]
        self._add_paths(paths)

    def _add_paths(self, paths) -> None:
        added = 0
        for p in paths:
            p = p.strip().strip("{}")
            if os.path.isdir(p):
                for name in sorted(os.listdir(p)):
                    if name.lower().endswith(".pdf"):
                        full = os.path.join(p, name)
                        if full not in self.files:
                            self.files.append(full)
                            added += 1
            elif p.lower().endswith(".pdf") and os.path.isfile(p):
                if p not in self.files:
                    self.files.append(p)
                    added += 1
        self._refresh_list()
        if added:
            self.log(f"已添加 {added} 个 PDF，共 {len(self.files)} 个。")
        elif paths:
            self.log("没有新增文件（不是 PDF 或已在列表里）。")

    def add_files(self) -> None:
        paths = filedialog.askopenfilenames(title="选择 PDF",
                                            filetypes=[("PDF 文件", "*.pdf"), ("全部", "*.*")])
        if paths:
            self._add_paths(list(paths))

    def add_folder(self) -> None:
        path = filedialog.askdirectory(title="选择包含 PDF 的文件夹")
        if path:
            self._add_paths([path])

    def remove_selected(self) -> None:
        for idx in reversed(self.listbox.curselection()):
            if 0 <= idx < len(self.files):
                self.files.pop(idx)
        self._refresh_list()

    def clear_files(self) -> None:
        self.files.clear()
        self._refresh_list()

    def _refresh_list(self) -> None:
        self.listbox.delete(0, "end")
        for f in self.files:
            self.listbox.insert("end", os.path.basename(f))

    def browse_out(self) -> None:
        path = filedialog.askdirectory(title="选择输出目录")
        if path:
            self.out_var.set(path)

    def open_out(self) -> None:
        path = self.out_var.get().strip()
        if not path:
            path = os.path.dirname(self.files[0]) if self.files else ""
        if path and os.path.isdir(path):
            _open_dir(path)
        else:
            messagebox.showinfo("提示", "输出目录还不存在，转换后会创建。")

    def ask_oda(self) -> None:
        path = filedialog.askopenfilename(
            title="选择 ODAFileConverter.exe",
            filetypes=[("ODAFileConverter", "ODAFileConverter.exe"), ("可执行文件", "*.exe")])
        if path:
            os.environ["PDF2CAD_ODA"] = path
            self._refresh_oda_label()
            self.log(f"已指定 DWG 转换器：{path}")

    def _refresh_oda_label(self) -> None:
        ok, path = oda_status()
        if ok:
            self.oda_label.configure(text=f"DWG 转换器：已找到 {path}", foreground="#2f855a")
        else:
            self.oda_label.configure(
                text="DWG 转换器：未找到 ODAFileConverter（DWG 需要它，DXF 不受影响）",
                foreground="#c53030")

    # ---------------- 日志 ----------------
    def log(self, msg: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg.rstrip() + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    # ---------------- 参数 ----------------
    def collect(self) -> Options | None:
        if not self.files:
            messagebox.showwarning("没有文件", "请先添加要转换的 PDF。")
            return None
        formats = []
        if self.dxf_var.get():
            formats.append("dxf")
        if self.dwg_var.get():
            formats.append("dwg")
        if not formats:
            messagebox.showwarning("格式未选", "至少勾选 DXF 或 DWG。")
            return None
        try:
            scale = float(self.scale_var.get())
            if scale <= 0:
                raise ValueError
        except Exception:
            messagebox.showwarning("比例无效", "比例必须是大于 0 的数字。")
            return None
        try:
            dpi = int(float(self.dpi_var.get()))
            thr = int(float(self.thr_var.get()))
            min_area = float(self.minarea_var.get())
        except Exception:
            messagebox.showwarning("参数无效", "DPI / 阈值 / 最小面积需要是数字。")
            return None
        pages = (self.pages_var.get() or "all").strip()
        return Options(
            out_dir=self.out_var.get().strip() or None,
            formats=tuple(formats),
            pages=pages,
            merge=bool(self.merge_var.get()),
            scale=scale,
            units=self.unit_var.get(),
            layer_mode=self.layer_var.get(),
            text=bool(self.text_var.get()),
            hatch=bool(self.hatch_var.get()),
            raster=self.raster_var.get(),
            dpi=dpi,
            threshold=max(0, min(255, thr)),
            invert=bool(self.invert_var.get()),
            min_area_mm2=min_area,
            arc_fit=bool(self.arc_var.get()),
            oda_path=os.environ.get("PDF2CAD_ODA"),
            verbose=True,
        )

    # ---------------- 运行 ----------------
    def start(self) -> None:
        if self.running:
            return
        opts = self.collect()
        if opts is None:
            return
        try:
            parse_pages(opts.pages, 1)      # 先校验页码写法
        except Exception as exc:
            messagebox.showwarning("页码写法有误", str(exc))
            return
        self._save_settings()
        self.outputs.clear()
        self.failed = 0
        self.progress.configure(value=0, maximum=len(self.files))
        self.status.configure(text="转换中…")
        self.run_btn.configure(state="disabled")
        self.running = True
        self.worker = threading.Thread(target=self._worker, args=(opts, list(self.files)),
                                       daemon=True)
        self.worker.start()
        self.root.after(80, self._poll)

    def _worker(self, opts: Options, files: list[str]) -> None:
        q = self.queue
        try:
            for idx, path in enumerate(files, 1):
                q.put(("log", f"—— [{idx}/{len(files)}] {os.path.basename(path)}"))
                result = convert_file(
                    path, opts,
                    log=lambda m: q.put(("log", m)),
                    on_page=lambda page, stat: q.put(
                        ("log", f"    第 {page} 页：{stat.entities} 个实体  {stat.seconds:.2f}s")),
                )
                if result.ok:
                    self.outputs.extend(result.outputs)
                    for out in result.outputs:
                        q.put(("log", f"    输出：{out}"))
                else:
                    self.failed += 1
                    q.put(("log", f"    失败：{'; '.join(result.messages) or '未知错误'}"))
                q.put(("progress", idx))
        except Exception:
            q.put(("log", "线程异常：\n" + traceback.format_exc()))
            self.failed += 1
        finally:
            q.put(("done", None))

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "log":
                    self.log(payload)
                elif kind == "progress":
                    self.progress.configure(value=payload)
                elif kind == "done":
                    self._finish()
                    return
        except queue.Empty:
            pass
        if self.running:
            self.root.after(80, self._poll)

    def _finish(self) -> None:
        self.running = False
        self.run_btn.configure(state="normal")
        ok_count = len(self.outputs)
        if self.failed:
            self.status.configure(text=f"完成，{self.failed} 个失败")
            self.log(f"转换结束：成功 {ok_count} 个输出文件，失败 {self.failed} 个。")
        else:
            self.status.configure(text="完成")
            self.log(f"转换结束：共生成 {ok_count} 个文件。")
        if self.outputs:
            out_dir = os.path.dirname(self.outputs[0])
            if messagebox.askyesno("转换完成", f"已生成 {ok_count} 个文件。\n要打开输出目录吗？"):
                _open_dir(out_dir)

    # ---------------- 设置持久化 ----------------
    def _load_settings(self) -> None:
        try:
            with open(SETTINGS, "r", encoding="utf-8") as fp:
                data = json.load(fp)
        except Exception:
            return
        for key, var in (
            ("out_dir", self.out_var), ("units", self.unit_var), ("scale", self.scale_var),
            ("pages", self.pages_var), ("layer", self.layer_var), ("raster", self.raster_var),
            ("dpi", self.dpi_var), ("threshold", self.thr_var), ("min_area", self.minarea_var),
        ):
            if isinstance(data.get(key), str):
                var.set(data[key])
        for key, var in (
            ("dxf", self.dxf_var), ("dwg", self.dwg_var), ("merge", self.merge_var),
            ("text", self.text_var), ("hatch", self.hatch_var), ("invert", self.invert_var),
            ("arc", self.arc_var),
        ):
            if key in data:
                var.set(bool(data[key]))
        oda = data.get("oda")
        if oda and os.path.exists(oda):
            os.environ.setdefault("PDF2CAD_ODA", oda)

    def _save_settings(self) -> None:
        data = {
            "out_dir": self.out_var.get(), "units": self.unit_var.get(),
            "scale": self.scale_var.get(), "pages": self.pages_var.get(),
            "layer": self.layer_var.get(), "raster": self.raster_var.get(),
            "dpi": self.dpi_var.get(), "threshold": self.thr_var.get(),
            "min_area": self.minarea_var.get(), "dxf": self.dxf_var.get(),
            "dwg": self.dwg_var.get(), "merge": self.merge_var.get(),
            "text": self.text_var.get(), "hatch": self.hatch_var.get(),
            "invert": self.invert_var.get(), "arc": self.arc_var.get(),
            "oda": os.environ.get("PDF2CAD_ODA", ""),
        }
        try:
            with open(SETTINGS, "w", encoding="utf-8") as fp:
                json.dump(data, fp, ensure_ascii=False, indent=2)
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _dpi_aware()
    argv = list(sys.argv[1:] if argv is None else argv)
    selftest = "--gui-selftest" in argv
    argv = [a for a in argv if a != "--gui-selftest"]
    if _HAS_DND:
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()
    app = App(root)
    if argv:
        app._add_paths(argv)
    if selftest:                       # 打包后自检用：建窗、刷新、报状态、销毁
        root.update_idletasks()
        root.update()
        print(f"GUI_OK dnd={_HAS_DND} children={len(root.winfo_children())} "
              f"title={root.title()!r} geometry={root.winfo_width()}x{root.winfo_height()}")
        root.destroy()
        return 0
    root.mainloop()
    return 0


if __name__ == "__main__":              # pragma: no cover
    raise SystemExit(main())
