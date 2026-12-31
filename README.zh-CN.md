# Nice-sch

[English](README.md) · **简体中文**

**为 Cadence Virtuoso 生成可编辑的模拟与混合信号原理图和图形 Symbol。** 可以直接运行 Python，也可以把 Nice-sch 装进 AI 助手，用自然语言描述电路、整理网表或重绘旧图。

`1.1.1+public` · Python 3.10+ · 离线运行只用标准库 · 内置 `generic` · 支持本地自定义 PDK

[离线快速开始](#离线快速开始) · [安装为 AI Skill](#安装为-ai-skill) · [生成 5 管 OTA](#生成-5-管-ota) · [在 Virtuoso 中验证](#在-virtuoso-中验证) · [接入自定义 PDK](#接入自定义-pdk)

## 功能亮点

| 你想做什么 | Nice-sch 能帮你做什么 |
| --- | --- |
| 从指标、论文图或 SPICE 网表开始 | 用 AI 助手拆分模块、梳理端口和电源域，区分原图事实与待确认连接。用中英文关键词或网表检索 **460 条拓扑索引**。 |
| 画晶体管级原理图 | 组合差分对、电流镜、垂直支路、交叉耦合锁存器、Miller RC 和分压链。附 **5 个完整电路示例**。 |
| 给模块配图形 Symbol | 从 **16 类模板**中选择运放、逻辑门、触发器、电平转换器等，检查引脚、标签和选框。 |
| 检查重绘结果 | 离线排查穿过器件的导线、孤立 MOS 和四向交叉。写库后读回实例、端口、网络与参数，与独立基准比对。 |
| 移交到 Virtuoso | 可导出 `.il` 供 CIW 加载，也可通过 Bridge 写库。器件引脚、方向和 CDF 参数映射可保存在本地 JSON 配置中。 |

## 离线快速开始

先生成一个分压器及配套 Symbol。只需 **Python 3.10 或更高版本**，无需安装 pip 包、AI 助手或 Virtuoso。

```text
VDD ── R1 (10 kΩ) ── VOUT ── R2 (10 kΩ) ── VSS
```

**1. 打开项目目录。** 解压 ZIP，或下载 GitHub 仓库。在同时包含 `SKILL.md`、`scripts/` 和 `references/` 的目录打开终端。按系统选择下面一组命令。纯离线体验可直接使用 `myScratchLib`。准备上机时，请在运行前换成已有的可写测试库名。

**Windows PowerShell**

```powershell
Set-Location -LiteralPath ".\scripts"
python -B -m sch_kit.demo --lib myScratchLib --out "../demo-out"
```

**Linux / macOS**

```bash
cd scripts
python3 -B -m sch_kit.demo --lib myScratchLib --out "../demo-out"
```

**2. 确认结果。** 看到 `Offline PASS` 后，打开与 `scripts/` 同级的 `demo-out/`。这一步只生成本地文件，库名会写入脚本。

| 输出文件 | 用途 |
| --- | --- |
| `smoke.il` | 首次上机用这一个脚本即可。它会创建原理图和 Symbol，读回并检查连接与端口。 |
| `divider.il`、`divider_sym.il`、`readback.il` | 需要分步调试时按此顺序加载，和 `smoke.il` 二选一。 |
| `expected.json` | 独立声明两只电阻的阻值、端子网络以及三个端口，留在本地用于比对。 |
| `query.il` | 提供只读查询函数，用来采样目标库的引脚和 CDF。 |

**3. 检索参考电路并运行自测。** 后文所有终端命令都在 `scripts/` 下运行，无需设置 `PYTHONPATH`。若上一步用了 `python3`，后文也用 `python3`。

```bash
python -B -m sch_kit.retriever "折叠共源共栅 共模反馈" -k 3
python -B -S -m unittest discover -s sch_kit -t .
```

第一条列出 3 个相近电路及其结构统计，第二条在本版应显示 `Ran 56 tests` 和 `OK`。已有网表时，可把 `dut.sp` 放到当前目录，运行 `python -B -m sch_kit.retriever --spice "dut.sp" -k 3`。索引只包含题名、结构指纹与统计数据，不附原图或模型。

## 安装为 AI Skill

只用 Python 时可跳过本节。使用 AI 助手时，从下表选一处目录，把包含 `SKILL.md` 的整个文件夹复制进去，并将该文件夹命名为 `nice-sch`。项目目录相对于项目根目录，`~` 表示用户主目录。

| AI 助手及官方指南 | 仅当前项目 | 当前用户的所有项目 |
| --- | --- | --- |
| [Codex](https://learn.chatgpt.com/docs/build-skills) | `.agents/skills/` | `~/.agents/skills/` |
| [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/` | `~/.gemini/config/skills/` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` | `~/.claude/skills/` |
| [Cursor](https://cursor.com/docs/context/skills) | `.cursor/skills/` | `~/.cursor/skills/` |

例如，Codex 项目安装后的入口应为 `.agents/skills/nice-sch/SKILL.md`，旁边保留 `scripts/` 和 `references/`。打开项目并新建会话，复制下面任一条请求。

**生成原理图**

> 使用 nice-sch 的 generic 预设画一个两级 Miller 补偿运放。标出差分对、电流镜和补偿支路，先做碰线与可读性检查。把原理图和配套 Symbol 导出为 .il，报告检查结果，暂不写库。

**批量生成 Symbol**

> 使用 nice-sch 为 NAND4、带复位的 D 触发器和一个带偏置端的比较器生成图形 Symbol。先列出每个端口的名称和方向，逐个运行 validate()，只导出检查通过的版本。

**恢复论文电路**

> 使用 nice-sch 分析我附上的电路图。先列出器件、网络、体端和电源域，把无法确认的交叉点单独标出来。等我确认后再生成原理图。

<details>
<summary>更多用法 · 重绘旧图与白盒规划</summary>

**重绘旧图**

> 使用 nice-sch 重排现有带隙基准电路。先读回端口、实例、体端连接和 CDF 参数，保留原视图，只向新的测试单元导出。用原视图作基准，比对读回结果并逐条解释差异。

**规划多模块电路**

> 使用 nice-sch 按系统指标拆分 L0 到 L3 各层模块，列出接口和供电关系。先给我框图和待确认项，确认后再画晶体管级原理图。

</details>

## 生成 5 管 OTA

下面的例子用差分对、电流镜和尾电流源组成一个运算跨导放大器（OTA），再给三角形 Symbol 补上偏置端 `VBIAS`。导出前检查两张图的 **6 个端口名称和方向** 是否一致。

将代码保存为当前 `scripts/` 目录中的 `try_ota.py`，运行 `python -B try_ota.py`。

```python
from pathlib import Path
import sch_kit as sch

cv = sch.build_5t_ota_example("ota5_demo")
sym = sch.make_triangle_amp(
    cv.cell_name,
    badge="OTA",
    bot_pins=[("VSS", "inputOutput", 1.0), ("VBIAS", "input", 2.0)],
)

snapshot = cv.to_snapshot()
issues = sch.check_collisions_offline(snapshot) + sym.validate()
report = sch.evaluate_readability(snapshot)
if issues or not report.passed:
    raise ValueError(issues, report.findings)
if sym.pin_dirs != {p.name: p.direction for p in cv.ports.values()}:
    raise ValueError("Schematic and symbol ports differ")

out = Path("../demo-out-ota")
out.mkdir()  # 每次用新目录，避免覆盖已有结果
for filename, drawing in [("ota.il", cv), ("ota_sym.il", sym)]:
    script = drawing.emit_standalone_il("myScratchLib")
    (out / filename).write_text(script, encoding="utf-8", newline="\n")
print(f"OK: {len(cv.instances)} MOS, {len(sym.pin_dirs)} ports")
```

预期看到 `OK: 5 MOS, 6 ports`，并得到 `demo-out-ota/ota.il` 和 `ota_sym.il`。本例用库默认尺寸演示拓扑和布线。仿真前请按设计要求配置模型、尺寸、偏置和负载。

更多示例见 [motifs.py](scripts/sch_kit/motifs.py)，包括两级 Miller 运放、折叠共源共栅 OTA、带隙基准核心和迟滞比较器。

## 在 Virtuoso 中验证

| 选择 | 准备工作 | 执行方式 |
| --- | --- | --- |
| **模式 B · 免 Bridge** | Virtuoso CIW 和可写测试库 | 按下方步骤加载快速开始生成的 `smoke.il`。 |
| **模式 A · Bridge** | 另行配置 [virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite)，确认连接自己的会话 | 按[双模式指南](references/virtuoso-oa-guide.zh-CN.md)中的 Python 示例创建视图并读回。 |

### 第一次加载分压器

1. 确认脚本中的库名指向可写的个人测试库，库内还没有 `nice_divider` 单元。选择可写的 CIW 工作目录，确认其中没有 `nice_readback.json`。
2. 将 `demo-out/` 复制到 CIW 工作目录，在 Virtuoso 命令窗口执行下面一行。

```lisp
load("./demo-out/smoke.il")
```

3. 看到 `Nice-sch OA smoke PASS` 后，在测试库打开 `nice_divider` 的 `schematic` 和 `symbol` 视图。核对 `VOUT` 位于两只电阻之间，两个视图均有 `VDD`、`VSS` 和 `VOUT`。
4. 将 **CIW 工作目录** 中生成的 `nice_readback.json` 复制到本地 `demo-out/`。保留原来的 `expected.json`，回到本地 `scripts/` 执行以下命令检查实际参数与连接。

```bash
python -B -c "import json, pathlib, sch_kit; d = pathlib.Path('../demo-out'); raw = json.loads((d/'nice_readback.json').read_bytes()); (d/'actual.json').write_text(json.dumps(sch_kit.oa_to_manifest(raw), indent=2), encoding='utf-8')"
python -B compare_connectivity.py "../demo-out/expected.json" "../demo-out/actual.json" --require-pin-nets --report "../demo-out/diff.json"
```

在 `diff.json` 查看结果。`PASS`（退出码 0）表示基准声明的连接和参数一致。`FAIL`（1）时查看 `differences`，`ERROR`（2）时先检查输入文件与格式。详见[连接比对指南](references/priors-and-lint.zh-CN.md)。

> **写库前请确认目标。** 示例会创建真实视图，出错时可能留下部分结果。重试请用新的 `--cell`、`--out` 和干净的 CIW 工作目录。IC617、IC618 和各目标 PDK 需分别上机验证。离线通过不能代替实机检查和电路仿真。

## 接入自定义 PDK

公开版只内置 `generic`（`analogLib` 和 `basic`）。实际符号与预设不一致时，可用本地配置覆盖。下面以双端电阻替换分压器中的 `analogLib/res` 为例。

1. 按[引脚采样与 CDF 映射指南](references/motif-and-pdk-api.zh-CN.md)加载 `query.il`，读取真实引脚、坐标与可写参数，保存为 `my_pdk.json`。
2. 假设电阻的配置键为 `poly`，设置 `kind="res"`。若实际端子是 `A` 和 `B`，确认极性后用 `{"PLUS":"A","MINUS":"B"}` 映射。分压示例要求两个端点水平或垂直对齐。三端器件需另行处理衬底连接。
3. 将核实过的 CDF 字段按回调顺序写入 `res-cdf.json`，例如 `{"resistance":"10k"}`。把两个文件放在与项目根目录同级的 `pdk-local/` 中，按实际库名和路径运行。

```bash
python -B -m sch_kit.demo --lib myScratchLib --cell nice_pdk_check --profile "../../pdk-local/my_pdk.json" --res-master poly --res-cdf "../../pdk-local/res-cdf.json" --out "../demo-out-pdk"
```

按[上面的验证流程](#第一次加载分压器)把 `nice_divider` 换成 `nice_pdk_check`，把 `demo-out` 换成 `demo-out-pdk`，使用新生成的 `expected.json`。请将本地配置、网表、导出脚本和读回数据保存在受控环境中，避免提交到公共仓库。

## 常见问题

| 现象 | 处理方式 |
| --- | --- |
| `No module named sch_kit` | 先进入含有 `sch_kit/__init__.py` 的 `scripts/`。若从别处导入，请将该 `scripts/` 的完整路径加入 `PYTHONPATH`。 |
| `Choose a fresh output directory` | 输出文件已存在。改用 `--out "../demo-out-02"`，后续路径同步替换。 |
| `Create the scratch library first` | 在 Virtuoso 中创建个人测试库，或改用已有库名重新导出。 |
| 助手没有发现技能 | 检查目录是否重复嵌套，确认 `nice-sch/SKILL.md` 存在，并在安装对应的项目中重新打开会话。 |

## 进一步阅读

[技能入口](SKILL.zh-CN.md) · [白盒规划](references/whitebox-blueprint.zh-CN.md) · [读图与结构恢复](references/input-and-structure.zh-CN.md) · [原理图流程](references/schematic-architecture.zh-CN.md) · [布局模式](references/layout-patterns.zh-CN.md) · [Symbol 模板](references/symbol-guide.zh-CN.md)
