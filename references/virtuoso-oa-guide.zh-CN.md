# Step 4：Virtuoso OA 双模式写入指南（Bridge 自动模式 & 纯 `.il` SKILL 模式）

[English](virtuoso-oa-guide.md) · **简体中文** · [技能入口](../SKILL.zh-CN.md) · [README](../README.zh-CN.md)

> 本指南介绍在 Cadence Virtuoso 中创建、读取和核验 **Schematic** 与 **Symbol** 的流程。IC617 和 IC618 的各个版本需分别在目标环境验证。

---

## 一、选择适合你的落地模式

| 模式 | 适用场景 | 原理图写入方式 | Symbol 写入方式 |
| :--- | :--- | :--- | :--- |
| **模式 A · 自动直写** | 已安装开源 [`virtuoso-bridge-lite`](https://github.com/Arcadia-1/virtuoso-bridge-lite)（MIT） | `with client.schematic.create(lib, cell) as ed: ed.add(cv.emit_skill())` | `with client.symbol.create(lib, cell) as sym: sym.add(drawing.emit_skill())` |
| **模式 B · 免 Bridge 纯 `.il`** | 服务器无法配置 Bridge，仅能操作 Virtuoso CIW | `cv.emit_standalone_il(lib, cell, annotator=ann)` → CIW `load("xxx.il")` | `drawing.emit_standalone_il(lib)` → CIW `load("xxx_sym.il")` |

---

## 二、安全与共享 CIW 基本纪律（强制）

1. **绝不覆盖未备份的已有设计**：重绘或修改任何已有原理图/Symbol 前，先备份原视图（如 `schematic_bak_orig` / `symbol_bak_orig`）或写入独立的新目标 cell/view；`create()` 仅用于新视图或明确授权的替换，`modify()` 用于增量追加。
2. **绝不强写正在编辑的视图**：目标 cellview 若已在 Virtuoso 窗口中以可写状态打开，先关闭再写入（`emit_standalone_il` 会自动用 `dbFindOpenCellViewByName` 拦截）。
3. **共享 CIW 不自动盲点弹窗**：遇到来源不明的 GUI 模态对话框（例如 License 提示框）时不要自动按 Enter/Cancel，交由用户确认。
4. **先核目标进程与库名**：在多用户服务器上操作前，确认连上的是**自己的 Virtuoso CIW 进程**与目标个人工作库，绝不触碰他人进程或只读工艺/基准库。

---

## 三、模式 A：`virtuoso-bridge-lite` 原理图与 Symbol 常用 API 速查

以下两段代码在同一 Python 会话运行。先配置 Bridge，在 `scripts/` 下执行，替换已有测试库名，选择空白单元。两段都会写入真实视图。

### 1. 原理图写入与结构化校验
```python
from virtuoso_bridge import VirtuosoClient
from sch_kit.demo import build_demo
cv, cmp_sym = build_demo()

client = VirtuosoClient.from_env()

# 一次写入 sch_kit 生成的原理图 + 教学标注（退出上下文自动 schCheck + dbSave）
with client.schematic.create("myScratchLib", cv.cell_name) as sch:
    sch.add(cv.emit_skill(include_helpers=True))
    # 如需标注，可在此追加 ann.emit_skill()

# 获取结构化 schCheck / dbSave 诊断报告
report = client.schematic.check_and_save("myScratchLib", cv.cell_name)
assert report.ok and not report.warnings, [(d.severity, d.code, d.message) for d in report.diagnostics]

# 读回实例连接与实际存储/CDF 参数证据
readback = client.schematic.read("myScratchLib", cv.cell_name, include_positions=True, include_param_evidence=True)
```

### 2. Symbol 创建、自动生成与语义读回
```python
# 方式 1：用 sch_kit.symbols 生成行业标准矢量图形 Symbol（推荐）
with client.symbol.create("myScratchLib", cmp_sym.cell) as sym:
    sym.add(cmp_sym.emit_skill())

# 方式 2：需要快速生成默认矩形草稿时，也可用原生生成器
# res = client.symbol.generate_from_schematic("myLib", "myBlock", sort_pins="geometric", overwrite=False)

# 创建后务必读回核验语义标签、选框与 portOrder（不只看画面字符串！）
ports = client.symbol.read_ports("myScratchLib", cmp_sym.cell)
```
验收 `ports` 必查 4 项：
- 引脚名标签为 `pin/label + normalLabel`；
- `[@instanceName]` 为 `instance/label + NLPLabel`；
- `[@partName]` 为 `device/label + NLPLabel`；
- `selectionBoxes` 数量精确为 **1**，核对有效 `pinOrder` 与 `portOrder`，并逐项比对 schematic 端子名、方向和位宽。

### 3. 切勿混用 `schCheck` 与 `schSymbolToPinList`
- **`schCheck(cv)` 仅适用于 schematic**；
- **Symbol 校验使用 `schSymbolToPinList(lib cell view)`**（`client.symbol.create/modify` 与 `SymbolDrawing.emit_standalone_il` 均已自动调用）。

---

## 四、模式 B：免 Bridge 纯 `.il` 脚本工作流

```python
from pathlib import Path
from sch_kit.demo import build_demo
cv, sym = build_demo()
Path("build_div.il").write_text(cv.emit_standalone_il("myScratchLib"), encoding="utf-8")
Path("build_div_sym.il").write_text(sym.emit_standalone_il("myScratchLib"), encoding="utf-8")
```

将两个文件放入服务器的 CIW 工作目录，依次执行 `load("./build_div.il")` 和 `load("./build_div_sym.il")`。完整读回流程见 [README](../README.zh-CN.md)。两个模式请用不同空白测试单元或测试库。模式 A 的 `create` 不具备本包独立脚本的备份保护。

---

## 五、跨 PDK 参数与 CDF 回调防坑要点

本包使用实例 CDF。`cdfgForm` 在回调作用域内设为 `nil`，`formInitProc` 接受 CDF，`doneProc` 接受实例。仅对已信任工艺执行代码。可编辑性依赖 GUI、参数发生格式归一化或专有回调改写输入时，严格读回检查可能停止。先核实实际参数、单位和回调顺序，按现场规范配置。不要通过关闭检查规避报错。

模式 B 会在写入前核对符号，再检查回调后的实际 master。默认 `schCheck` 后、`dbSave` 前核对直接接触已命名线段的标量引脚。总线、实例阵列、未命名线、多级别名和显式 `skill_override` 仍须独立核对。`schSymbolToPinList` 在 Symbol 保存后读取，失败时须检查残留视图。

`smoke.il` 的使用和重试见 [README](../README.zh-CN.md)。每个环境记录 `getVersion(t)`、目标测试库、检查输出、读回差异和截图。它只验证一个分压器和一个 Symbol，不能覆盖其他 PDK 的 GUI 回调、所有模板、网表和仿真。

### 现场注意事项

1. **先读真实 CDF，再写参数**：不同 PDK 的可编辑参数名与派生关系完全不同（例如 `nf` vs `fingers`、`w` 是总宽还是单指宽、`m` vs `simM`、`fw` vs `Wfg`）。切勿把某一工艺的换算公式套用到另一工艺。
2. **必须触发回调**：只修改存储属性而不触发 CDF callback（`formInitProc` → 参数 `callback` → `doneProc`）会导致派生面积/周长/寄生参数陈旧，造成仿真或 LVS 异常。本包按参数顺序尝试执行回调。Bridge 的独立参数接口另有实现，不能假定回调环境完全相同。必须重开视图核实有效参数。
3. **保留原生类型**：写 `int` / `bool` 型 CDF 参数（如某些分段数、开关、PWL 点数）时保留原生 SKILL 整数与 `t/nil`，避免全部写成字符串引发 `CMI-2198` 等网表报错。
4. **导出原生高清截图用于视觉验收**：
   在 Virtuoso 中打开目标视图后可用 `schZoomFit(1.0 0.90)` + `hiExportImage(?fileName "out.png" ?window win ?width 1920 ?height 1100)` 导出高清图，再由工程师或 AI 目视核查。

### 核对依据

- 现场查阅 Cadence《Virtuoso Schematic Editor SKILL Functions Reference》6.1，第 167、171–172、178–180 页，或在 `cdsFinder` 检索 `schCreatePin`、`schCreateSymbolLabel` 和 `schCreateWire`。对照 [Symbol 生成代码](../scripts/sch_kit/symbols.py)。器件标签优先用 `device label`，未创建对象时才尝试 `logical label`，并检查实际属性。
- Cadence Community 讨论 31459 涉及实例 CDF、`cdfgForm` 和表单依赖。参见 [CDF 回调与参数读回](../scripts/sch_kit/builder.py)。
- Cadence Community 讨论 28124 涉及端子图形与坐标变换。参见 [引脚采样与方向变换](../scripts/sch_kit/pins.py)。
- 上述资料供接口审查使用。具体 ISR 以目标安装版本的帮助和 CIW 实测为准。
