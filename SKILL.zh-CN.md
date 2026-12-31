# `nice-sch` — 模拟 / 混合信号原理图与行业标准 Symbol「一次画对」全流程技能

[English](SKILL.md) · **简体中文** · [README](README.zh-CN.md)

本技能整合了**动笔前白盒分层规划**、**论文/网表/旧图结构恢复**、**多 PDK「一次画对」原理图引擎**、**行业标准矢量图形 Symbol 引擎**、**460 套人工电路先验检索与可读性硬门禁**，以及 **Cadence Virtuoso 双模式落地（`virtuoso-bridge-lite` 自动直写 / 零 Bridge 纯 `.il` 脚本导出）**。

> 配套 Python 引擎位于 [`scripts/sch_kit/`](scripts/sch_kit/__init__.py)，**100% 纯 Python 标准库（零第三方 pip 依赖）**；独立 JSON 连接比对脚本位于 [`scripts/compare_connectivity.py`](scripts/compare_connectivity.py)。
> 按需阅读下方对应 `references/*.md`，**不要整包通读所有参考文档**。

---

## 选择入口

所有命令在技能目录的 `scripts/` 下执行，路径含空格时加引号。首次使用先读 [README](README.zh-CN.md)。
只画 Symbol 进入 2B。仅比对或检查进入 3。实际写库前进入 4。未明确指定写入目标时仅导出脚本。
重绘以真实连接、体端、电源域、参数和层级为准，原有接口名优先于命名建议。已有视图默认拒绝覆盖。
不执行来源不明的原始 SKILL 或 `skill_override`。离线测试、CIW 读回、视觉复核与仿真分开报告。

### Phase 0（可选 · 多模块或新芯片立项）：白盒分层规划
从顶层 Spec 立项、动第一颗晶体管前，先阅读 [白盒分层规划与可视化规范](references/whitebox-blueprint.zh-CN.md)：
- 输出与未来 OA 层级 1:1 映射的四层拆解树（L0 顶层框图 / L1 功能块 / L2 模拟核 / L3 门族积木箱）与「模块总表」；
- 按需输出交互式 HTML/SVG 框图、功率级开关流向图或单模块晶体管标注图，确认架构与接口后再落图。

### Step 1：明确输入来源、恢复结构与检索拓扑参考
处理论文截图、指标描述、散管网表或已有 CAD 重绘前，阅读 [输入模式、意图记录与结构恢复](references/input-and-structure.zh-CN.md)：
- 建立 `electrical / evidence / structure / presentation` 四部分意图记录，动坐标前明确「布局承诺」；
- 用 460 套人工电路语料库即时检索最相近布局参考与母题指纹（从 `scripts/` 目录或设 `PYTHONPATH=<nice-sch>/scripts` 运行）：
  若要使用第二条命令，请先把待检索的网表保存为 `scripts/dut.scs`。
  ```bash
  python -m sch_kit.retriever "折叠共源共栅 共模反馈" -k 5
  python -m sch_kit.retriever --spice "dut.scs" -k 5
  ```

### Step 2A：绘制「一次画对」原理图（按目标 PDK 校准）
动笔写建图代码前，按需阅读：
- [六大电路族「一次画对」骨架与教学标注](references/schematic-architecture.zh-CN.md)
- [SchematicCanvas、母题 API 与多 PDK 接入指南](references/motif-and-pdk-api.zh-CN.md)
- [460 套人工电路布局规律与 4 步距规则](references/layout-patterns.zh-CN.md)

核心规则：
1. **新 PDK 先读真实引脚和 CDF，绝不凭印象猜坐标**：使用 `OA_QUERY_SYMBOL_PINS_SKILL` / `OA_QUERY_LIBRARY_SYMBOLS_SKILL` 读取目标工艺库 symbol 引脚，经 `symbol_spec_from_oa_query()` 转换并用 `save_pdk_profile()` 存为 JSON，通过 `SchematicCanvas(cell, pdk_preset="generic", pdk_profile="my_pdk.json")` 加载。唯一内置预设是 `generic`。自定义 PDK 数据仅在本地使用，不随公开包分发。
2. **严禁裸散管 `stub()` 草图**：单域优先顶 `VDD` / 底 `VSS`，多域或浮动电源按真实网络分轨不合并；模拟与小模块 `<= 4` 步距一律连续正交实线，共享偏置干线一线一标；差分对 `R0↔MY`、2 管电流镜 `MY(参考)↔R0(镜像)`、功率桥按电压层级左右对称。
3. **教学标注按需启用**：`TeachingAnnotator(sheet_w, sheet_h)` 自动锁死 IC617 `>= 5.5 px` 防吞字字高与纯 ASCII 校验。

### Step 2B：绘制行业标准图形 Symbol（严禁一刀切裸矩形）
创建或改版任何子单元 Symbol 前，阅读 [行业标准图形 Symbol 规范与 API](references/symbol-guide.zh-CN.md)：
- 使用 `sch_kit.symbols` 内置的 16 类矢量模板：
  - IEEE 逻辑门：`make_inv_buf`、`make_and_nand`、`make_or_nor`、`make_aoi_oai`、`make_schmitt`、`make_dff`、`make_sr_latch`
  - 模拟运放/比较器：`make_triangle_amp`（标准三角形 + 显式 `+`/`-`）
  - 开关与传输门：`make_switch_blade`（刀闸）、`make_switch_tgate`（无框领结传输门 + 低有效圆泡）
  - 混合信号/高压图标：`make_level_shifter`、`make_hv_level_shifter`、`make_waveform_icon`（延时/边沿/时钟）、`make_selector_trapezoid`、`make_analog_icon_block`（偏置/钳位/非交叠/驱动/阈值）
  - 多引脚子系统/数字/顶层块：`make_balanced_block`（自动约束 `H/W <= 1.8`，消灭细长“电线杆”，并支持 `left_y_override`/`right_y_override` 实现相邻模块 1:1 笔直平行总线）
- 全部 Symbol 遵循左入右出、上电源下地、0.125 in 栅格、纯 ASCII 标签、原生 `NLPLabel`/`normalLabel` 语义属性与单一选框；
- 写 OA 前必须运行 `drawing.validate()` 返回 `[]`，并通过 `drawing.to_symbol_spec(lib)` 直接注册到父级 `SchematicCanvas` 中实现零误差连线。

### Step 3：写 OA 前双重离线门禁与连接等价核对
规则与指标详见 [460 套分类门禁与连接等价核对](references/priors-and-lint.zh-CN.md)。写入 Virtuoso 前在 Python 内必须先通过预检：
```python
from sch_kit import build_5t_ota_example, check_collisions_offline, evaluate_readability, thresholds_for_category, format_lint_report

cv = build_5t_ota_example()  # 自己的设计请改用实际画布和类别
snap = cv.to_snapshot()
hits = check_collisions_offline(snap)
if hits:
    raise ValueError(f"Offline wire collisions: {hits[:10]}")
rep = evaluate_readability(snap, thresholds_for_category("3_opamp_ota_amp"))
print(format_lint_report(rep))
if not rep.passed:
    raise ValueError(format_lint_report(rep))
```
对已有电路重绘或层级封装时，另使用 `extract_connectivity_skill()` + `compare_oa_connectivity()` 或标准库脚本：
```bash
python compare_connectivity.py expected.json actual.json --require-pin-nets --report diff.json
```

### Step 4：双模式写入 Virtuoso OA 与四项独立验收
首次接入机器请按 [README](README.zh-CN.md) 在空白测试单元执行 `smoke.il`。每个版本单独报告 CIW 版本、返回值和参数比对，禁止将离线测试当作实机认证。

操作前阅读 [Virtuoso OA 双模式写入指南](references/virtuoso-oa-guide.zh-CN.md) 与 [原理图 & Symbol 人类审查清单](references/review-checklist.zh-CN.md)：
- **模式 A（已配置 `virtuoso-bridge-lite`）**：用 `client.schematic.create/modify` 与 `client.symbol.create/modify` 直接写入并自动校验；
- **模式 B（无 Bridge / 纯 SKILL 模式）**：调用 `cv.emit_standalone_il(lib, cell, annotator=ann)` 或 `drawing.emit_standalone_il(lib)` 生成独立 `.il` 文件，在 Virtuoso CIW 执行 `load("xxx.il")` 即可创建并验证。

四项验收必须分开报告（禁止用单一 PASS 掩盖未验证项）：
1. **来源/设计依据**：原图事实、推断与工程补充记录完整；重绘保留源备份（如 `schematic_bak_orig`）；
2. **工具检查与连接保持**：原理图 `schCheck = (0 0)` 并 `dbSave`；Symbol `schSymbolToPinList` 通过并读回验证 `terms/labels/selectionBoxes/portOrder`；重绘经读回连接与有效 CDF 参数零未解释差异；
3. **可读性与视觉终审**：离线门禁通过 + 导出真实高清截图（如 `1920×1100`）并亲自目视确认零吞字、零叠字、零压线、零穿框；
4. **电气性能**：仅引用实际仿真结果，连接等价与漂亮截图均不代表性能已达标。

---

## 快速自检工具包健康度
在 `nice-sch/scripts` 目录下运行（纯标准库，含端到端用例）：
```bash
python -B -S -m unittest discover -s sch_kit -t . -v
```
