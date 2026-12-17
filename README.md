# cadspec

中国建筑制图规范知识库 + DXF 合规审查工具。

cadspec 把国家建筑规范整理成可检索的条文库，把其中的数值要求整理成可调用约束，并把能从 DXF 图纸里识别的内容写成自动检查规则。画图前查「该取多少」，画完后查「哪里不合规」，两步都落在同一条条文的原文上。

## 现在能做什么

| 能力 | 状态 |
| - | - |
| 条文检索（`ask`） | 626 条条文、6 份规范，输入一句中文即可返回原文、解读和数值 |
| 数值约束 | 50 条条文、114 项，字段名自带单位，可直接读入脚本 |
| 图纸体检（`doctor`） | 11 项检查，说明图纸能不能被自动审查、要改哪几处 |
| 合规审查（`check`） | 25 条规则，覆盖 15 条条文，报告定位到具体图元 |
| 自动判定 | 66 条条文声明了 `checkable`：8 条 `full`、58 条 `partial` |

语料包括 GB 55037 建筑防火、GB 55031 民用建筑通用、GB 55038 住宅项目、GB 55019 无障碍、GB/T 50001 制图标准、SJD-2016 施工图设计深度规定。

## 安装与运行

完全离线运行：条文、规则、几何计算都在本地完成，不联网，不上传图纸，不需要 API key。Python 3.10 及以上。

```bash
pip install -e ".[dev]"
```

仓库未发布到 PyPI，克隆后本地安装即可。版本 0.2.0，测试 171 条。

需要图形界面时，用 tkinter 写的 [`gui.py`](src/cadspec/gui.py) 可以自行打包为单文件可执行程序：

```bash
pip install pyinstaller
pyinstaller --noconfirm --onefile --windowed --name cadspec \
  --add-data "data;cadspec/_data" --collect-data ezdxf src/cadspec/gui.py
```

产物在 `dist/cadspec.exe`，约 45 MB。可执行文件不进入仓库。

## 查条文

```bash
cadspec ask "住宅厨房最小使用面积"
cadspec ask "卫生间最小面积" --format json --limit 3
```

50 条高频条文带有数值约束，`ask` 会直接列出「该取多少」：

```
1. ! GB55038-2025/4.1.1   相关度 52.77   GB55038-2025《住宅项目规范》 4.1 套内空间
   依据 卧室的使用面积应符合下列规定：1 卧室使用面积不应小于5㎡；2 兼起居室的卧室使用面积不应小于9㎡;3 卧室短边净宽不应小于1.80m。
   解读 卧室使用面积不小于5㎡，兼起居室的卧室不小于9㎡，且卧室短边净宽不小于1.80m。
   该取多少
     · 卧室 使用面积 ≥ 5 m²
     · 卧室 使用面积 ≥ 9 m²（兼起居室的卧室）
     · 卧室 短边净宽 ≥ 1.8 m
   机器可读 {"checkable": "full"}
```

`--format json` 返回结构化约束，字段名带单位，例如 `min_area_m2`、`min_short_side_mm`、`max_slope: "1:12"`。每个数值都能在条文原文中找到；原文没有、由条文推算出的数值会附 `basis` 说明依据。`--standard`、`--section` 用于收窄检索范围，查不到时返回空结果。

## 检查图纸

图纸检查分两步。先体检，再审查。

![一张住宅一层平面图](docs/images/6-2-plan.png)

示例图 `docs/images/6-2-plan.png` 画了墙、门窗、家具和尺寸标注，但没有独立的文字对象说明房间用途，墙体用双线绘制，图纸单位没有声明。`cadspec doctor` 的作用就是把这类问题提前暴露出来，因为后续的房间识别和尺度计算依赖这些条件。

```bash
cadspec doctor 图纸.dxf
```

体检给出图层的完整程度、是否有多线墙体、文字对象是否存在、单位是否声明等信息，并说明这张图可以执行哪几类检查：图纸表达、几何识别、房间尺度、尺寸标注。

```bash
cadspec check 图纸.dxf --scale 100 --level strict --format json -o report.json
```

`--scale` 必须明确提供。规范中的 2.5mm 字高、8~10mm 轴号圆指打印成品尺寸，模型空间通常按 1:1 绘制，需要结合出图比例换算，例如 1:100 的图使用 `--scale 100`。

`--level strict` 会启用房间和门窗尺度检查，前提是墙体用多线（MLINE）绘制、房间内有用途标注。条件不满足时降级到 `basic`，报告会说明原因。示例报告见 [`examples/`](examples/README.md)。

## 检查范围

| 检查方向 | 内容 |
| - | - |
| 图纸表达 | 图层命名、线宽、文字高度、轴号方向与序号、比例标注 |
| 图形完整 | 外轮廓是否有门洞、尺寸标注数量、空图层 |
| 房间尺度 | 卧室面积与短边、厨房面积、卫生间面积 |
| 门窗 | 洞口宽度，以及按通行净宽折算的门宽 |

以下内容目前不能自动判断：

| 类型 | 原因 |
| - | - |
| 定性要求 | 采光、通风、使用便利性等，图形数据不足 |
| 依赖外部条件的条文 | 耐火等级、建筑高度、使用人数需要额外输入 |
| 跨楼层关系 | 需要结合多层图纸 |
| 给排水、电气、暖通 | 不属于图纸本身 |
| 材料与构造 | 防火门等级、保温做法无法从平面几何读出 |

图纸单位是前置条件。`$INSUNITS` 不是毫米时，字高与轴号圆直径先折算再判定，房间面积、短边、门窗净宽等几何判定直接跳过，报告单列「未判定」，不计入「通过」。

输入格式为 DXF。DWG 是二进制格式，cadspec 不解析；传入 DWG 时按文件头识别，提示另存为 DXF 或先用 ODA File Converter 转换。

报告中的「未发现问题」指现有规则没有发现问题，未覆盖的条文和需要设计判断的内容仍需人工复核。

## 与 AI agent 配合

[`skills/cadspec/SKILL.md`](skills/cadspec/SKILL.md) 说明了 agent 的调用方式：

1. 运行 `doctor`，确认图纸的检查前提；
2. 运行 `check`，获取规则检查结果；
3. 用 Python 计算几何与数值，模型负责房间用途等语义判断；
4. 把结论对应到具体条文。

cadspec 是无状态的命令行工具，不需要 MCP server。用 `--format json` 获取结构化结果，其中包含房间多边形、门窗类型和相邻关系。

一次端到端测试中，agent 处理一张图约 33 分钟，产出 7 条机器发现和 7 条人工补充。规则检查本身约 8 秒，其余时间用于读图和语义分析。

## 打包

```bash
.venv\Scripts\pyinstaller.exe cadspec.spec --noconfirm
```

`cadspec.spec` 负责收集 `data/` 和 ezdxf 数据。重新打包后，`cadspec kb verify` 和一次严格级别检查都需要重跑，确认数据路径和几何识别在冻结环境中可用。

## 文档

- [docs/corpus.md](docs/corpus.md)：数据来源与录入规范
- [docs/design.md](docs/design.md)：技术设计与取舍
- [docs/geometry.md](docs/geometry.md)：几何识别原理
- [docs/agent-integration.md](docs/agent-integration.md)：检索、约束与检查接口
- [docs/roadmap.md](docs/roadmap.md)：现状与后续计划
- [docs/HANDOFF.md](docs/HANDOFF.md)：项目交接
- [skills/cadspec/SKILL.md](skills/cadspec/SKILL.md)：Agent 调用说明

## 许可与声明

代码采用 [MIT License](LICENSE)，`data/` 目录见 [`data/LICENSE`](data/LICENSE)。

本仓库不包含标准全文、图集 PDF、扫描件或截图。条文只保留判定所需的极短摘录，并逐条附官方来源链接。正式施工图审查以国家正式出版版本为准。

补充条文时参考 [`docs/corpus.md`](docs/corpus.md)，补齐 `clause_id`、`verbatim`、`severity_hint`、`source_url` 四个字段。
