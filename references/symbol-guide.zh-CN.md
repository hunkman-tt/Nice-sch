# Step 2B：行业标准图形 Symbol 设计规范与 `sch_kit.symbols` API 速查

[English](symbol-guide.md) · **简体中文** · [技能入口](../SKILL.zh-CN.md) · [README](../README.zh-CN.md)

本指南用于彻底消除“一刀切裸矩形”和“细长电线杆（`H/W > 2.2`）”式难看 Symbol，通过纯 Python 标准库模块 [`sch_kit.symbols`](../scripts/sch_kit/symbols.py) 一键生成可识别的 IEEE / Analog IC 矢量图形 Symbol，并无缝对接 `SchematicCanvas` 实现顶层零误差连线。

---

## 一、行业标准图形 Symbol 视觉红线（强制规范）

1. **按电路角色选用一眼可辨的行业标准图形（禁止全员裸矩形）**：
   - **标准逻辑门**：`INV/BUF` 三角形（反相带圆泡）、`AND/NAND` IEEE D 形、`OR/NOR` IEEE 二次贝塞尔盾形曲弧、`AOI/OAI` 迷你复合门（`AND->NOR` / `OR->NAND` + 圆泡）、`Schmitt` 三角形+滞回环、`DFF` 带动态时钟三角 `>`、`SR` 锁存带 `QB` 圆泡；
   - **运放 / OTA / 比较器 / 差分级**：标准三角形，并在内部明确绘制 `+` / `-` 输入极性符；
   - **模拟 / 功率开关**：直观刀闸开关或无框 IEEE 领结（bowtie）传输门图形（低有效控端配反相圆泡）；
   - **电平转换 / 延时 / 脉冲 / 选择器 / 偏置**：压域阶跃五边形、高压虚线分域框、上升/下降沿/时钟波形图标、梯形 `MAX/MIN/MUX` 选择器、电流源双圆/钳位二极管/驱动缓冲徽标；
   - **复杂子系统 / 数字子页 / 芯片顶层**：使用 `make_balanced_block()` 自动约束长宽比 **`H/W <= 1.8`（硬上限 `2.2`）**，按需内嵌功能示意徽标（`bridge` / `mux_cmp` / `sar_dac`）。
2. **引脚方位与三段分组**：
   - **左输入、右输出、上电源、下地**（多电源域如 `VDDL/VDDH` 在顶部按域左→右分区，`VSS/PGND` 在底部对应分区）；
   - 左/右引脚自上而下推荐按 **【静态参考压流（模拟）→ 动态信号（模拟）→ 动态数字信号】** 三段分组；
   - 全部引脚严格落在 **`0.125 in`（或 `0.0625 in`）** 标准 Virtuoso 栅格上。
3. **工业级 Pin 命名防呆**：
   - **模拟信号全大写**，区分镜栅偏置电压（`VBN_*`/`VBP_*`）与真实电流支路（`IBN_*`/`IBP_*`），参考压带量值（`VREF_1P0`），差分对统一 `_P`/`_N`，电源域明标 `AVDD`/`DVDD`/`PVDD`/`AVSS`/`DVSS`/`PGND`；
   - **新数字接口优先小写**（已有接口和门库保留原名），低有效强制加 `_n` 或 `_b`（如 `rst_n`、`en_b`）；数模接口统一 `a2d_*` 与 `d2a_*`；
   - 严禁仅靠大小写区分两个不同网络（防 CDL/LVS 撞网），严禁使用 Spectre 保留常量作网/端口名（`M_PI`、`M_E`、`M_LN2`、`M_SQRT2`）；
   - 所有 Symbol 文本必须为**纯 ASCII**（防 IC617 `stick` 字体静默吞字）。
4. **Cadence 原生语义属性完整性（缺一不可）**：
   - 引脚名：`pin/label` + `normalLabel`（经 `schCreateSymbolLabel(..., "pin name", ...)` 创建）；
   - 实例名：`instance/label` + `NLPLabel`（`[@instanceName]`）；
   - 单元名：`device/label` + `NLPLabel`（`[@partName]`）；
   - 选框：有且仅有 **1 个** 贴合图形边界的 `instance/drawing` 矩形；
   - 端口顺序：写入 `cv~>portOrder` 并通过 `schGetPinOrder(cv)` 核对。保留原仿真器 CDF 设置，与原理图核对名字、方向、位宽。Spectre 等还须检查目标仿真器的 CDF simInfo.termOrder 和实际网表，视图属性不能替代此检查。

---

## 二、`sch_kit.symbols` 全部 16 类工厂函数速查

所有工厂函数均返回 `SymbolDrawing` 对象（内置 `.validate()`、`.to_symbol_spec(lib)`、`.emit_skill()`、`.emit_standalone_il(lib)`）：

| 类别 | 函数 | 说明与关键参数 |
| :--- | :--- | :--- |
| **反相/缓冲** | `make_inv_buf(cell, inverted=True, in_pin="A", out_pin="Y", vdd_pin="VDD", vss_pin="VSS", tag="")` | IEEE 三角形 + 可选输出圆泡 |
| **与/与非** | `make_and_nand(cell, in_pins=("A","B"), out_pin="Y", inverted=True, ...)` | 支持 2/3/4 输入 IEEE D 形 |
| **或/或非** | `make_or_nor(cell, in_pins=("A","B"), out_pin="Y", inverted=True, ...)` | 支持 2/3/4 输入贝塞尔盾形 |
| **复合门** | `make_aoi_oai(cell, variant="AOI21", in_pins=None, out_pin="Y", ...)` | 真实两级迷你图形：`AOI21/22/211`、`OAI21/22/211` |
| **施密特** | `make_schmitt(cell, inverted=True, in_pin="A", out_pin="Y", tag="")` | 三角形 + 滞回环（可选反相圆泡） |
| **触发器** | `make_dff(cell, d_pin="D", clk_pin="CK", q_pin="Q", qn_pin=None, rst_pin=None, set_pin=None, ...)` | IEEE 动态时钟三角 `>`，可选 `QN` 圆泡及异步 `SET`/`RST` |
| **锁存器** | `make_sr_latch(cell, s_pin="S", r_pin="R", q_pin="Q", qb_pin="QB", note="R>S")` | SR 锁存 + `QB` 圆泡 |
| **运放/比较器** | `make_triangle_amp(cell, inp="VINP", inn="VINN", out_pins=(("VOUT",0.0),), top_pins=..., bot_pins=..., badge="AMP")` | 标准三角形 + `+`/`-`，支持单端/差分输出及顶部/底部偏置时钟脚 |
| **刀闸开关** | `make_switch_blade(cell, top_pin="A", bot_pin="B", ctrl_pin="CTRL", right_pin=None, badge="SW")` | 垂直触点圆环 + 刀片 + 栅控推杆 |
| **传输门** | `make_switch_tgate(cell, a_pin="A", b_pin="B", top_pins=..., bot_pins=..., bubble_pins=("ENB",), badge="TG")` | 无框 IEEE 领结传输门 + 低有效圆泡 |
| **低压电平转换** | `make_level_shifter(cell, in_pin="IN", out_pin="OUT", step_up=True, vdd_lo="VDDL", vdd_hi="VDDH", badge=None)` | 方向五边形 + 电压阶跃波形 |
| **高压电平转换** | `make_hv_level_shifter(cell, in_pin="IN", out_pin="OUT", top_pins=..., bot_pins=..., clamp_pin=None, badge="HV_LS")` | 虚线高压/低压分域线 + 上升箭头 |
| **波形图标块** | `make_waveform_icon(cell, mode="dly", in_pin="IN", out_pin="OUT", bias_pin=None, badge="DLY")` | `mode` 可选 `dly`（延时）/ `rise`（上升沿）/ `fall`（下降沿）/ `clk`（振荡时钟） |
| **梯形选择器** | `make_selector_trapezoid(cell, in_pins=("A","B"), out_pin="Y", top_label="MAX", badge="SEL", ...)` | 2~4 输入左宽右窄梯形（MAX/MIN/MUX/衬底选择） |
| **模拟图标块** | `make_analog_icon_block(cell, kind, left_pins, right_pins, badge="BLK")` | `kind` 可选 `ibias`（电流源）/ `vclamp`（钳位二极管）/ `nonov`（非交叠时钟）/ `driver`（驱动）/ `vx`（阈值检测） |
| **平衡多引脚块** | `make_balanced_block(cell, left_pins, right_pins, top_pins=(), bot_pins=(), title=..., max_hw=1.8, emblem=None, left_y_override=None, right_y_override=None)` | 自动保证 `H/W <= max_hw`；可选内部徽标 `mux_cmp`/`bridge`/`sar_dac`；支持引脚 Y 精确对齐 |

---

## 三、开箱用法：离线校验 + 1:1 并行总线对接顶层原理图

从 `scripts/` 运行。此例仅导出比较器的 `COMP_MAIN_sym.il`，两块总线模块在父级画布中离线注册。上机前请替换目标测试库名，写父级前需先创建两个子模块视图。Bridge 示例见 [Virtuoso 指南](virtuoso-oa-guide.zh-CN.md)。

```python
from pathlib import Path
from sch_kit import (
    SchematicCanvas,
    make_triangle_amp,
    make_balanced_block,
    check_collisions_offline,
)

# 1. 创建带 +/- 的三角比较器 Symbol 并做离线预检
cmp_sym = make_triangle_amp(
    "COMP_MAIN",
    inp="VINP", inn="VINN",
    out_pins=(("VOP", 0.375), ("VON", -0.375)),
    top_pins=(("AVDD", "inputOutput", 1.25), ("clk", "input", 2.0)),
    bot_pins=(("AVSS", "inputOutput", 1.25), ("en", "input", 2.0)),
    badge="CMP",
)
assert cmp_sym.validate() == []

# 2. 创建两个引脚 Y 1:1 对齐的相邻模块，实现顶层 0 拐点平行总线
bus_ys = {"d0": 0.75, "d1": 0.25, "d2": -0.25, "d3": -0.75}
tx_sym = make_balanced_block("TX_BLK", [("clk", "input")], [(k, "output") for k in bus_ys],
                             [("DVDD", "inputOutput")], [("DVSS", "inputOutput")],
                             right_y_override=bus_ys, title="TX CORE")
rx_sym = make_balanced_block("RX_BLK", [(k, "input") for k in bus_ys], [("done", "output")],
                             [("DVDD", "inputOutput")], [("DVSS", "inputOutput")],
                             left_y_override=bus_ys, title="RX CORE")
assert tx_sym.validate() == [] and rx_sym.validate() == []

# 3A. 模式 A（virtuoso-bridge-lite）写入 OA
# with client.symbol.create("myLib", "COMP_MAIN") as sym:
#     sym.add(cmp_sym.emit_skill())

# 3B. 模式 B（免 Bridge）导出独立 .il 脚本，在 CIW 执行 load("COMP_MAIN_sym.il")
Path("COMP_MAIN_sym.il").write_text(cmp_sym.emit_standalone_il("myLib"), encoding="utf-8")

# 4. 直接把 Symbol 精确引脚注册到父级原理图画布，0 坐标猜测！
cv = SchematicCanvas("top_chip", pdk_preset="generic")
cv.register_symbol("TX_BLK", tx_sym.to_symbol_spec("myLib"))
cv.register_symbol("RX_BLK", rx_sym.to_symbol_spec("myLib"))
x_tx = cv.place_inst("TX_BLK", "X_TX", (0.0, 0.0))
x_rx = cv.place_inst("RX_BLK", "X_RX", (8.0, 0.0))
for sig in bus_ys:
    cv.connect(x_tx.pin_ref(sig), x_rx.pin_ref(sig), net=sig, label=sig)
assert check_collisions_offline(cv.to_snapshot()) == []
```

## 四、写入后的 OA 读回校验与 DAG 同步
1. **读回语义校验**：使用 `client.symbol.read_ports(lib, cell)` 或 `sch_kit.OA_READ_SYMBOL_PORTS_SKILL` 确认：
   - 所有引脚标签为 `pin/label + normalLabel`；
   - `[@instanceName]` 为 `instance/label + NLPLabel`，`[@partName]` 为 `device/label + NLPLabel`；
   - 仅存在 **1 个** `selectionBoxes` 记录；
   - 端子名、方向和位宽与 schematic 匹配，端口顺序按接口约定核对。
2. **DAG 同步更新**：修改底层 Symbol 引脚坐标后，必须按**自底向上（叶 → 子模块 → 顶层）**顺序同步更新引用它的父级原理图连线并重新 `schCheck` / `dbSave`，消除 `SCH-2162` 过期标记。
