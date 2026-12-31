# Step 2A：`SchematicCanvas`、6 大通用母题 API 与自定义 PDK 接入指南

[English](motif-and-pdk-api.md) · **简体中文** · [技能入口](../SKILL.zh-CN.md) · [README](../README.zh-CN.md)

源码位于 [`scripts/sch_kit/`](../scripts/sch_kit/__init__.py)（100% Python 标准库，零外部依赖）。

---

## 一、采样和适配

在 `scripts` 运行 `python -m sch_kit.demo --lib myScratchLib --out "../sample"` 取得 `query.il`。将 `sample` 文件夹放在 CIW 工作目录下。只加载该文件不会写 OA。库名和器件名按现场替换。

```lisp
load("./sample/query.il")
_schKitWriteJson("pins.json" _schKitQueryLibraryPins("yourPdkLib" '("nch" "pch" "poly" "cap_demo")))
_schKitQueryCdf("yourPdkLib" "nch")
```

CIW 工作目录下的 `pins.json` 是关联列表数组，复制到 Python 工作目录。CDF 查询依次显示字段名、类型、可编辑表达式、默认值、回调标志。不要外发含工艺信息的文件。

```python
from dataclasses import replace
from sch_kit import load_pdk_profile, save_pdk_profile, SchematicCanvas
specs = load_pdk_profile("pins.json")
# 示例映射，按现场查询结果修改。键为逻辑角色，值为 OA 原名。
specs["nch"] = replace(specs["nch"], kind="nmos",
    roles={"G":"G", "D":"D", "S":"S"},
    cdf_map={"w":"wf","nf":"fingers"}, cdf_types={"fingers":"int"},
    cdf_order=("l","fingers","wf"), cdf_readonly=("area",))
# 若要试跑 README 中的分压器，示例假设双端电阻的实际端名为 A 和 B。
# 实际端名不同，请按查询结果改写。端名已是 PLUS/MINUS 时可以省略 roles。
specs["poly"] = replace(specs["poly"], kind="res", roles={"PLUS":"A","MINUS":"B"})
save_pdk_profile(specs, "my_pdk.json")
cv = SchematicCanvas("my_ota", pdk_preset="generic", pdk_profile="my_pdk.json")
cv.place_inst("nch", "M1", (0,0))  # 首次只检查符号和放置，使用目标库默认参数
```

- Bridge 返回的每项先 `sp = symbol_spec_from_oa_query(item)`，再按 `sp.cell` 登记。引脚大小写保留。普通 MOS 自适配 `g/d/s/b` 和三端器件，电阻电容兼容 `1/2`。其他命名用 `roles` 映射。多访问点、离开 0.0625 网格或方向不兼容时停止并单独适配。
- `cdf` 使用真实字段名和原生标量，按给定顺序执行。普通参数才按 `cdf_map` 和 `cdf_order` 转换。派生字段列入 `cdf_readonly`。不自动换算总宽和单指宽。依赖 GUI 或专有库的回调须单独验证。
- 镜像母题要求 R0 栅在左、D/S 竖直，默认四端体接源只适用于已确认此策略的新设计。重绘须保持原体端，必要时用 `place_inst` 逐管放置。`place_miller_rc` 支持 `r_master/c_master` 及 `r_cdf/c_cdf`，未传参数时使用器件默认值，实际设计须显式提供参数。
- `body_tie("M1", rail_y=y, net="VSS")` 要先建覆盖目标抽头的母线。辅助端必须按目标库明确定义。如需将已映射的 `SUB` 接到衬底偏置，可调用 `cv.iso_ties("R1", ties={"SUB":"VSS"})`。调用前确认端子和偏置网络，禁止将信号端作为衬底。

### 映射行为与边界

- 唯一内置预设为 `generic`。省略 `pdk_preset` 时自动使用它。`pdk_profile` 可以追加器件或在当前画布覆盖同名键，不改变全局预设。
- 支持单个引脚查询或整库查询 JSON。优先用 `device/drawing` 图形范围作为器件边界。自动识别的 `kind` 和端子角色需与目标工艺核对，重名 master 用不同 profile 键区分。
- `cv.place_res("R1", (0,0), cdf={"r":"10k"})` 和 `cv.place_cap("C1", (1,0), cdf={"c":"1p"})` 可用于通用预设。不同库请指定 `master`，按真实字段替换。分段电阻的 `seg_w/seg_l/segs` 依次对应逻辑键 `width/length/segments`，在 `cdf_map` 中映射到实际字段，或直接传入 `cdf`。垂直支路保留使用者给定的参数，省略时采用器件默认值。
- `place_diff_pair(..., body_to_tail=False)` 同时取消尾管自动体接源，可用 `tail_body_to_source` 单独指定。`place_cross_coupled_latch(..., body_to_source=False)` 亦可关闭自动体接源。需要独立衬底的器件请另外接线。
- 一键检查双端电阻的方法见 [README](../README.zh-CN.md)。引脚方向、坐标、类型或 CDF 有变化后要重新采样。

## 二、通用预设（`pdk_preset`）

所有坐标遵循 Virtuoso `0.0625 in` 栅格，支持全部 8 种 OA 方向变换（`R0/R90/R180/R270/MX/MY/MXR90/MYR90`）。

### `pdk_preset="generic"`（通用 `analogLib` / `basic` 起点）
内置 `nmos4`、`pmos4`、`res`、`cap`、`ind`、`pnp`、`npn`、`vdc`、`idc`、`vpulse`、`ipulse`、`vsin`、`gnd`、`vdd`、`basic/noConn`。（不同 Cadence 版本 `analogLib` 偶有细微差异，首次建图前建议用 `_schKitQuerySymbolPins` 抽检确认。）

---

## 三、`SchematicCanvas` 核心方法（[builder.py](../scripts/sch_kit/builder.py)）

- **注册与放置**：
  - `register_symbol(key, spec)`、`register_pdk_profile(path_or_dict)`
  - `place_inst(symbol_key, name, xy, orient="R0", params=..., skill_override=...)`
  - 便捷封装：`place_mos(...)`、`place_res(...)`、`place_cap(...)`、`place_pnp(...)`、`place_gnd(...)`、`iso_ties(...)`
  - `add_port(name, xy, direction, orient, lead_to=...)`、`add_note(text, xy)`
- **连续正交走线**：
  - `connect(a, b, net=..., label=..., route="auto", via_x=..., via_y=...)`：自动避开无关器件本体框的 L/Z 路由；
  - `connect_bus(pins, axis="horizontal", coord=..., net=..., label=...)`：一线一标共享干线；
  - `rail(net, y, pins, overhang=0.375, port_side="left")`：贯通顶/底电源轨 + 端头独立单 Port（防压接点）；
  - `local_closure(inst, "G", "D")`：紧贴参考管的二极管闭合；
  - `body_tie(inst_name, target="source")` 或 `body_tie(inst_name, rail_y=y, net=net)`：清晰体端连接；
  - `distant_stub(pin_ref, net)`：**4 步距铁律保护**，若同名 stub 距已有端 `<= 4P` 默认抛 `ValueError`；
- **预检与导出**：
  - `to_snapshot()`：供 `check_collisions_offline()` 和 `evaluate_readability()` 预检；
  - `emit_skill(include_helpers=True)`：供 `virtuoso-bridge-lite` 的 `client.schematic.create/modify` 执行；
  - `emit_standalone_il(lib, cell=None, view="schematic", annotator=None, check_and_save=True, backup_view=None)`：生成免 Bridge 独立 `.il` 文件，在 Virtuoso CIW 执行 `load("...")`。保留默认检查。兼容参数 `check_and_save=False` 会跳过检查，仍然保存。

---

## 四、6 个通用拓扑母题与 5 套示例（[motifs.py](../scripts/sch_kit/motifs.py)）

### 6 大通用模拟母题（需满足上文几何与参数条件）
| 母题函数 | 拓扑作用与内置经验规则 |
| :--- | :--- |
| `place_diff_pair` | 左 `R0` / 右 `MY` 镜像对齐（`R0+MY` 占比 60.8%）、外向栅极、对称尾横梁 + 居中 3 向 T-join 下垂至尾管 |
| `place_current_mirror` | 2 管自动 `MY+R0` 栅对向；`>= 3` 支路在 PMOS 下方或 NMOS 上方引出偏置干线和短抽头 |
| `place_vertical_branch` | 串联堆叠器件严格同 X 共轴（`1.5 H` 步距），自动生成 S–D 直连线 |
| `place_cross_coupled_latch` | `MY+R0` 栅极向内（88.4% 人类习惯）+ 错层正交交叉反馈（0 四向十字） |
| `place_miller_rc` | 按端点方向选择旋转角度，水平串联调零电阻 + Miller 电容跨接两增益节点 |
| `place_divider_chain` | 垂直串联分压电阻链 + 侧向抽头标签 |

### 5 个离线示例

`build_5t_ota_example`、`build_two_stage_miller_example`、`build_folded_cascode_example`、`build_banba_bgr_core_example` 和 `build_hyst_comparator_example` 均使用 `generic`。示例展示原理图的拓扑与布线。MOS 使用库默认尺寸，阻容值仅供演示。仿真前请按项目要求补齐模型、偏置和参数。
