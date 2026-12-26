# PdfToCad · PDF 转 CAD 本地插件

[![tests](https://github.com/U-zheliuliu/PdfToCad/actions/workflows/tests.yml/badge.svg)](https://github.com/U-zheliuliu/PdfToCad/actions/workflows/tests.yml)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue.svg)](LICENSE)
![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D4)
![Python: 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB)

把 PDF 图纸转成可编辑的 **DXF / DWG**。纯本地运行，不联网、不上传、不依赖 AutoCAD。

![PDF转CAD 界面预览](docs/preview.png)

## 功能特性

- **矢量重建成 CAD 图元**：直线/折线 → `LWPOLYLINE`，圆 → `CIRCLE`，贝塞尔曲线 → 凸度圆弧或折线，文字 → `TEXT`，实心填充 → 真彩色 `HATCH`。
- **尺寸与单位可选**：支持毫米、英寸和 unitless。**命令行**默认按纸张实际尺寸输出毫米（`1 pt = 25.4/72 mm`），并写入 DXF 的 `$INSUNITS=4`；**图形界面**的初始 `mm + 1.0` 并不等于实际毫米，需要按下方「图形界面」的说明设置比例。
- **图层、颜色、线型**：可按原图颜色分层（如 `PDF_FF0000`），也可统一放到 `PDF_GEOM` 层；文字与扫描件轮廓分别放在 `PDF_TEXT`、`PDF_RASTER`。保留真彩色、线宽、虚线。
- **页面旋转**：`/Rotate` 0/90/180/270 统一映射到显示坐标，内容不会错位。
- **扫描件描摹**：没有可直接提取的矢量内容时，自动把扫描轮廓转换成 CAD 多段线。注意这是描摹不是 OCR，扫描文字不会变成可编辑文字。
- **图形界面**：tkinter GUI，支持拖入 PDF、添加文件夹、批量转换、日志和进度；高分屏自适应。
- **多种入口**：图形界面、命令行批量处理；源码目录还提供拖到 bat、右键「发送到」脚本。
- **DWG 真转换**：可选调用本机安装的 [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter) 把 DXF 转成真正的 DWG 文件（不是改后缀）。没装 ODA 时仍可正常输出 DXF。
- **可打包成 exe**：`打包exe.bat` 一键生成目录版和单文件版，目标机器无需 Python 环境。

## 下载与安装

想直接使用？前往 [Releases](https://github.com/U-zheliuliu/PdfToCad/releases/latest) 下载
`PdfToCad-v1.0.0-Windows-x64-portable.zip`，解压即用，无需安装 Python。

压缩包内包含两个版本：

- `PDF转CAD\PDF转CAD.exe`：目录版，启动快、最稳定，**推荐**；移动时必须带上同级的 `_internal` 文件夹。
- `PDF转CAD单文件.exe`：单文件版，方便单独分发；首次启动需要先解包，因此比目录版慢。

说明：

- 需要输出 DWG 时，请另行安装 [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter)（免费，不随本项目分发）；只输出 DXF 不需要它。
- 当前可执行文件**没有代码签名**，Windows SmartScreen 可能提示「未知发布者」。可以自行从源码构建，或在下载后核对 Release 页面公布的 SHA-256。
- Git 仓库只保存源码、文档和自测脚本，不提交 `dist\`、`build\`、`*.spec` 等构建产物。

## 快速开始

### 环境要求

- Windows 10 / 11（64 位）；源码也可在其他系统跑通核心转换逻辑，但界面和 bat 脚本面向 Windows；
- Python 3.10+；
- 可选：ODA File Converter（仅 DWG 输出需要）。

### 从源码运行

```powershell
git clone https://github.com/U-zheliuliu/PdfToCad.git
cd PdfToCad
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

也可以双击 `安装依赖.bat` 一次性安装依赖并做环境自检，然后双击 `启动界面.bat`。

### 图形界面

把 PDF 拖进窗口（或点「添加文件 / 添加文件夹」）→ 选输出目录、勾 DXF / DWG → 点「开始转换」。参数会自动记住（保存在 `%USERPROFILE%\.pdf2cad_gui.json`）。添加文件夹时只处理该文件夹直属的 PDF，不包含子文件夹。

**图形界面的「比例」不是打印缩放倍数。** 初始的 `mm + 1.0` 输出的坐标只是与 PDF 点数值相同，并不是实际毫米；需要按纸张实际毫米输出时，请选 `mm` 并在「比例」填 `0.352778`。实际英寸用 `inch + 0.0138889`，只保留相对比例可用 `unitless + 1.0`。完整说明见 [使用说明.md](使用说明.md)。

便携包用户请用 `PDF转CAD.exe` 或 `PDF转CAD单文件.exe`，以下命令行选项同样适用。

### 命令行

```powershell
python main.py 图纸.pdf
python main.py 图纸.pdf -o out --format "dxf,dwg"
python main.py 图纸.pdf --pages "1-3,5" --merge
python main.py D:\图纸目录 -o D:\输出
python main.py doctor
```

- 不带参数直接启动图形界面；带 PDF 路径默认走 `convert`。
- 目录输入会递归展开子目录里的 `*.pdf`。
- `doctor` 检查依赖与 ODA 转换器状态；`--json` 输出机器可读结果。

用户操作步骤、AutoCAD 用法、选项解释和已知边界见 [使用说明.md](使用说明.md)。`convert` 的完整参数如下，`python main.py convert --help`（或 `PDF转CAD.exe --help`）也会列出：

| 参数 | 默认 | 作用 |
| --- | --- | --- |
| `inputs` | 必填 | 一个或多个 PDF 文件或目录 |
| `-o, --out` | PDF 所在目录 | 输出目录；同名文件会被覆盖 |
| `--format` | `dxf` | 输出格式：`dxf`、`dwg` 或 `"dxf,dwg"` |
| `--pages` | `all` | 页码，如 `"1-3,5"` |
| `--merge` | 关 | 多页从左到右合并为一个文件；`--gap` 设页间距，默认 20 mm |
| `--scale` | `0` | 每 PDF 点的输出单位数；`0` 表示按 `--units` 自动换算 |
| `--units` | `mm` | `mm`、`inch` 或 `unitless`；自动换算时 mm 即实际尺寸 |
| `--layer` | `color` | `color` 按原色分层；`type`/`single` 目前都把图形合并到 `PDF_GEOM` |
| `--no-text` | 关（提取文字） | 不输出文字 |
| `--text-font` | `simhei.ttf` | 输出文字的字体样式 |
| `--hatch` | 关 | 将实心填充输出为真彩色 `HATCH` |
| `--raster` | `auto` | 扫描件描摹：`auto` 只在没有提取到图形/文字时启用，`off` 关闭，`force` 强制整页描摹 |
| `--dpi` | `300` | 描摹分辨率 |
| `--threshold` | `128` | 描摹二值阈值，0～255 |
| `--invert` | 关 | 反相，适合白线黑底图纸 |
| `--min-area` | `0.3` | 描摹时忽略小于该面积（mm²）的轮廓 |
| `--simplify` | `0.05` | 描摹轮廓的简化容差（mm） |
| `--no-arc` | 关（开启圆弧拟合） | 关闭圆弧拟合，所有曲线都以折线输出 |
| `--dxf-version` | `AC1027` | DXF 版本，AC1027 即 R2013 |
| `--dwg-version` | `ACAD2013` | DWG 版本；输出 DWG 需 ODA File Converter |
| `--oda` | 自动查找 | 指定 `ODAFileConverter.exe` 路径 |
| `--json` | 关 | 以 JSON 输出转换结果 |
| `-v, --verbose` | 关 | 输出更详细日志 |

## 测试

```powershell
python -X utf8 tests\selftest.py
```

测试会生成矢量样例和扫描样例 PDF，转换后用 `ezdxf` 回读校验实体数量、包围盒、`$INSUNITS`、文件头范围以及 DXF audit 结果。装了 ODA 时同时测试 DWG 输出；没装时会自动跳过 DWG 用例，也可以用 `--no-dwg` 显式跳过。

当前在 Windows + Python 3.12、未安装 ODA 的环境下，DXF 用例全部通过：矢量样例 15 个实体（11 条多段线 + 1 个圆 + 3 段文字，含中文与 90° 旋转）；扫描样例得到像素级闭合轮廓；还覆盖多页合并、按层分类、HATCH + 英寸。此时 DWG 用例会按设计自动跳过；安装 ODA 后去掉 `--no-dwg` 即可覆盖纯 DWG 输出。

GitHub Actions 会在 `windows-latest` 上运行同一套自测；CI 环境没有安装 ODA，因此同样只执行 DXF 用例。

## 自己打包 exe

```powershell
python -m pip install pyinstaller
.\打包exe.bat
```

产物：

| 产物 | 说明 |
| --- | --- |
| `dist\PDF转CAD\PDF转CAD.exe` + `_internal\` | 目录版（推荐），启动快；复制时要整个文件夹一起走 |
| `dist\PDF转CAD单文件.exe` | 单文件版，方便单独分发，首次启动需要解包，稍慢 |

PyInstaller 打包出来的程序是窗口程序（双击不弹黑框），在 cmd 里需要等待它结束时可使用 `start /wait`。

## DWG 依赖说明

DXF 由本插件直接写出，不依赖外部程序。DWG 是闭源格式，本插件通过调用本机安装的 **ODA File Converter** 完成真实转换，不捆绑、不再分发它的二进制文件。

查找顺序：`--oda` / 界面指定 → 环境变量 `PDF2CAD_ODA`、`ODA_CONVERTER` → `C:\Program Files\ODA\*\ODAFileConverter.exe` 等常见位置 → `PATH`。

没有安装 ODA 时，直接输出 DXF 即可，AutoCAD、DWG TrueView、LibreCAD 等都可以打开 DXF。

## 已知边界

- 扫描件是轮廓描摹，不是文字识别：文字会变成曲线，需要可编辑文字请使用矢量 PDF 或另配 OCR。
- PDF 中嵌入的位图默认不单独转（`--raster auto` 只对没有提取到图形或文字的页面自动描摹）；需要时用 `--raster force` 强制整页描摹，但已有矢量线的页面可能叠出重复轮廓。
- 图形界面与命令行的比例默认值不同：命令行默认为实际毫米；图形界面的 `mm + 1.0` 不是实际毫米，要输出实际毫米需手填 `0.352778`。
- 图层模式 `type` 和 `single` 目前都会把图形放进 `PDF_GEOM` 层；文字与描摹轮廓分别固定在 `PDF_TEXT`、`PDF_RASTER`。
- 带透明蒙版的渐变可能带出蒙版外的几何，建议生成 PDF 时先拼合透明度。
- Type3 位图字体无法还原成 `TEXT`。
- 大量线条的超大图纸建议用 `--pages` 分页转换，再用 `--merge` 合并。

更多细节见 [使用说明.md](使用说明.md)。

## 许可证

本项目以 **GNU Affero General Public License v3.0 (AGPL-3.0)** 开源，详见 [LICENSE](LICENSE)。

主要第三方依赖：

- [PyMuPDF](https://github.com/pymupdf/PyMuPDF) — AGPL-3.0 或 Artifex 商业许可（PDF 解析/渲染）；使用本项目时请同时遵守它的许可；
- [ezdxf](https://github.com/mozman/ezdxf) — MIT（DXF 读写）；
- [NumPy](https://numpy.org/) — BSD-3-Clause（数值与图像处理）；
- [tkinterdnd2](https://pypi.org/project/tkinterdnd2/) — MIT（拖拽支持）；
- [PyInstaller](https://pyinstaller.org/) — GPLv2-or-later 附打包分发例外（仅打包阶段使用）；
- **ODA File Converter** 是 Open Design Alliance 提供的独立软件，本项目只调用本机已安装的程序，不随仓库分发。

如果计划闭源或商业分发，请自行评估并取得所需的第三方商业授权（尤其是 PyMuPDF）。

## 贡献

欢迎提 Issue 和 Pull Request。提交前请先跑一遍自测；涉及转换行为的改动请附上样例 PDF 或测试说明。

版本变更见 [CHANGELOG.md](CHANGELOG.md)。

---

**English summary:** PdfToCad is a local, offline Windows tool that converts vector or scanned PDF drawings into DXF/DWG using PyMuPDF, ezdxf, NumPy and (optionally) ODA File Converter. It ships a tkinter GUI, CLI, batch mode and PyInstaller build scripts. Licensed under AGPL-3.0.
