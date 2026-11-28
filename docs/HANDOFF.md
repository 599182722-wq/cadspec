# 交接：接手这个项目先读这一页

写这份文档的原因：项目做了很久，细节散在几十次对话里。新开一个会话、换一个人接手时，
读这一页能在五分钟内知道「这是什么、做到哪了、下一步做什么、哪些线不能踩」。

---

## 一、这是什么

`cadspec` 是一个中国建筑规范知识库 + DXF 合规校验器。

给它一张 `.dxf` 平面图，它按国标逐条检查，报出：哪里不符合、依据第几条、原文什么意思、
错在图纸的哪个实体上。

**最终目标不是"审图工具"，是"画图时的规范助手"**——让 AI 画 CAD 时会主动来问
「这个卧室最小要多大」「这个门洞该留多宽」，而不是画完了被挑错。

---

## 二、现在的状态（2026-11）

| 项 | 数字 |
|---|---|
| 条文 | 626 条，6 份规范，`interpret` 全齐 |
| 附表 | 7 张，逐格转录（楼梯踏步、疏散净宽、日照、退距、线宽组、厕所隔间、单出口规模） |
| 检查规则 | 25 条 |
| 能自动判的条文 | 20 / 626（3%） |
| 数值约束 | 50 条条文 / 114 项（M2） |
| 测试 | 171 passed |
| 命令 | `ask` 按意图查条文 / `doctor` 体检 / `check` 判定 / `kb` 覆盖统计 |
| 分发 | pip 包（wheel 里带 `data/`）+ 本地打包的 exe（**不进仓库**） |

**已经能跑通的闭环**：`doctor` 说图能不能读 → `check` 判 → 改图 → 再 `check` 直到 error 归零。
这条在 `1.dxf` 上验证过。

**单位守卫（2026-11）**：`$INSUNITS` 不是 4/0 时，字高与轴号圆直径先按
`model.UNIT_TO_MM` 折算再除以比例；房间/门窗的几何识别直接跳过（阈值写死是 mm），
规则抛 `rules.NotEvaluated`，`run_rules` 记成 `Finding(skipped=True)`。报告单列
「未判定」，不计入 error/warning/info，也不算「通过」；JSON 多一个 `skipped` 列表。
新规则只要用 mm 数值，开头先调 `_need_mm(ctx)`。

**DWG 输入（2026-11）**：ezdxf 只读 DXF，DWG 不解析、也不内置转换器。
`check` 和 GUI 在读取失败时按文件头（`AC10…`，不看扩展名）认出 DWG，
直接提示「另存为 DXF」或「先用 ODA File Converter 转一道」，不再抛
`DXFStructureError`。实现在 `src/cadspec/dwg.py`，测试 `tests/test_dwg.py`。

**L1 检索（2026-11，M1）**：`cadspec ask "住宅厨房最小面积"` 把一句人话落到条文上。
`src/cadspec/search.py` 零依赖：CJK 2~4 字 n-gram + BM25 简化长度归一，三路加权
（原文 > 解读 > 关键词 > 章节）；`data/synonyms.yaml` 做同义词扩展，扩展词只加整词，
不再拆 n-gram。两个话题信号：主体词出现在解读开头加权（只对房间/构件类主体），
查询提住宅、又没提公共/无障碍时优先 GB55038-2025、压无障碍专用条文。
`tests/test_search.py` 用 12 条真实提问锁 top-1。

**数值约束（2026-11，M2）**：`data/constraints.yaml` 收 50 条画图高频条文、114 项
数值约束（`machine.constraints`），覆盖 GB55038 第 4 章、GB55031 第 5 章、
GB55019 无障碍、GB55037 疏散。字段名自带单位；数值必须能在条文里找到，派生值
必须写 `basis`；有约束必须有 `checkable`。校验在 `src/cadspec/machine.py`，
`kb verify` 一起查，测试 `tests/test_machine.py`。`ask` 现在会打印「该取多少」。

**没做到的**：agent 在动手画之前不会来问规范。这是下一阶段的全部工作。

---

## 三、下一步做什么

看 [`docs/agent-integration.md`](agent-integration.md)。里面有完整的里程碑（M1–M5）、
接口设计、验收标准和明确不做什么。

一句话版本：**先做 L1 `ask`（按意图查条文），再做 L2 `constrain`（按构件取参数），
L3 `check` 这一阶段不加规则。**

M1（`ask` + 同义词 + 12 条回归）与 M2（`machine.constraints` 50 条 / 114 项）
已经在 2026-11 落地。下一步是 M3：`constrain` 按 subject 取参数，把
`machine.constraints` 接到 agent 画图前的调用上。M1 剩下的只是拿真实提问继续补同义词。

---

## 四、必读文件（按顺序）

1. [`README.md`](../README.md) — 是什么、怎么用、边界在哪
2. [`docs/design.md`](design.md) — 14 个设计取舍，**为什么这么做**，改代码前必读
3. [`docs/agent-integration.md`](agent-integration.md) — 下一阶段策略
4. [`docs/roadmap.md`](roadmap.md) — 现状、语料优先级、不做什么
5. [`docs/corpus.md`](corpus.md) — 六份规范各自管什么、怎么进来的
6. [`docs/geometry.md`](geometry.md) — 几何识别怎么从墙线抠出房间
7. [`skills/cadspec/SKILL.md`](../skills/cadspec/SKILL.md) — 给 agent 的指令（不是说明书）

---

## 五、不能踩的线

这几条是反复讨论后定下来的，改之前先想清楚为什么当初这么定：

- **零依赖底线**：除 `ezdxf` + `pyyaml` 不加依赖。**不做向量检索**，关键词 + 同义词表够用。
  理由是这东西要能被学生 `pip install` 下来直接用。
- **完全离线**：不联网、不上传图纸、不要 API key。图纸是别人的成果。
- **不收图集**：国家建筑标准设计图集（22G101 类）有著作权，仓库里永远不放 PDF／截图／扫描件。
  只放条文的结构化转述 + 官方链接。
- **不做双线墙识别**：那是通用 CAD 解析器的活。改走「体检告诉人改哪几处」这条路。
- **exe 不进仓库**：可执行文件不该有 commit 历史，45MB 会让 clone 变慢。README 里写了自行打包命令。
- **不为让某张图变绿而加规则**：规则只照规范写，图不合格就报不合格。
- **级别一律以 `data/rules/*.yaml` 为准**，`check` 函数里的 severity 只是默认值。
- **`cite` 必须指向真实条文**，`validate_kb` 会拦。规则不许自己编依据挂个条号。

---

## 六、环境与踩过的坑

**环境**：Python 由 `uv` 管理（直接 `pip install` 会被 PEP 668 拦）。项目 venv 在
`.venv`，命令是 `.venv\Scripts\cadspec.exe`。git 用便携版 `D:\dsh\tools\mingit\cmd\git.exe`，
仓库配了代理 `http://127.0.0.1:7897`。

**踩过并修复的坑**（都写了测试，不要重犯）：

- **Windows 控制台编码**：英文系统代码页是 1252，`print` 中文会抛 `UnicodeEncodeError`。
  所有入口都要先调 `cadspec.console.fix_console()`。
- **PowerShell 管道给 JSON 加 BOM**：`json.load` 会报 `Unexpected UTF-8 BOM`。
  agent 消费 JSON 一律用 `-o` 写文件，不要走管道。
- **YAML 里 ASCII 冒号加空格**会把 plain scalar 截断：含 `:` 的字段一律用块标量 `|`。
- **MLINE 的 API**：顶点在 `e.vertices[i].location`，样式名是 `style_name`，墙厚是
  `scale_factor × 样式 offset 跨度`（不是 `scale_factor` 本身）。
- **几何 bug 不会在单张图上暴露**：补图前后房间数变化是最灵敏的探针。
  `GRID_MM` 必须是 1.0，太细的量化会让 `polygonize` 判不出闭合。
- **PyInstaller 打包后相对导入会失败**：入口脚本里用绝对导入 `from cadspec import ...`。
- **窗口化 exe 里 `sys.stdout` 是 `None`**：`--windowed` 没有控制台，`sys.stdout.isatty()`
  会抛 `AttributeError`，`report` 模块在 import 时就挂，GUI 只显示一句
  `'NoneType' object has no attribute 'isatty'`。颜色探测必须先判 `stream is None`；
  GUI 里再用 `report.set_color(False)` 关掉 ANSI（Text 控件不解释转义序列）。
  回归测试在 `tests/test_report.py`。
- **非 mm 单位不能硬套 mm 阈值**：`$INSUNITS=6`（米）的图，房间面积会差 1000 倍、
  门宽差 1000 倍，不换算还算"合规"比报错更危险。字高与轴号半径可以折算；
  几何识别（`GRID_MM`/`GAP_MAX` 和经验阈值写死 mm）直接跳过，宁可不下结论。
- **打包后数据路径一律走 `kb.DATA_DIR`**：`rooms.py` 曾写成
  `Path(__file__).parents[2] / "data"`，源码运行正常，PyInstaller 里 `__file__` 在
  `_MEIPASS` 下，严格档几何识别直接报 `FileNotFoundError: ...rooms/names.yaml`，
  报告里只剩一句「几何识别失败」。任何新数据文件都从 `kb.DATA_DIR` 拼。

---

## 七、这个项目的判断方式

留给接手人的一条经验：**遇到"要不要加功能"的分歧时，问三个问题**——

1. 这个功能是在补"画之前不知道该画多少"，还是在补"画完被挑错"？优先前者。
2. 它需要新依赖吗？需要就先怀疑。
3. 没有它，闭环还能转吗？能转就往后放。

条文从 626 补到 3600 不会让闭环更好用；让 agent 会问一句"厨房最小多大"会。
