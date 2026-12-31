# Step 4：Virtuoso 原理图、Symbol 与教学标注人类审查总清单

[English](review-checklist.md) · **简体中文** · [技能入口](../SKILL.zh-CN.md) · [README](../README.zh-CN.md)

每次新建、重绘或交付任何 DUT / TB 原理图与 Symbol 前，逐项自检。

---

## 一、原理图布局与走线（DUT & TB）
- [ ] **供电与地域清晰**：单域优先顶部 `VDD`、底部 `VSS`；浮动供电与多电源域按真实网络分别画轨，绝不擅自合并不同电源/地/参考。
- [ ] **经典结构镜像对称**：差分对 `R0↔MY`、2 管电流镜 `MY(参)↔R0(镜)` 直连栅干线、功率 H 桥按电压层级左右对称。
- [ ] **4 步距连续导线铁律**：模拟/小模块 `<= 4` 步距内一律连续正交实线（`>= 85%`、孤岛 MOS = `0`、共享偏置干线一线一标）；大数字（`> 30` 门）同排逻辑链连续直连、跨块长线用清晰短标、内排间距 `>= 2.75 in`；层级顶层对齐相邻模块引脚 Y 偏置形成笔直平行总线。
- [ ] **交点、端口与穿越无歧义**：有意汇接全为 3 向 T 型接点，**0 个 4 向十字汇接**、**0 个 Port 压接点**、**0 处碰线（`check_collisions_offline(snap) == []`）**、**0 条导线穿符号体**；自翻转 DFF `Q` 桩取 `0.4375`、`QN` 回环竖线 `>= 0.875`。
- [ ] **体端、衬底与命名网络明确**：4 端/隔离阱 MOS 体端与实际阱端和衬底端明确连接；TB 接地统一用 `analogLib/gnd`；需保留网名的内部连线同时传 `net=X, label=X`；带名 `noConn` 经 `0.375–0.4375 in` 短线挂接。
- [ ] **真实 PDK 引脚与 CDF 回调**：器件坐标来自目标 PDK 实库查询（绝不盲猜）；触发完整 CDF 回调并读回核对有效参数。

---

## 二、行业标准图形 Symbol 封装
- [ ] **消灭一刀切裸矩形**：逻辑门（`INV/BUF/AND/NAND/OR/NOR/AOI/OAI/Schmitt/DFF/SR`）、运放/比较器（带 `+`/`-` 三角形）、开关/传输门（刀闸/领结 + 低有效圆泡）、电平转换/延时脉冲/选择器采用一眼可辨的行业标准图形。
- [ ] **长宽比与引脚方位合理**：左输入、右输出、上电源、下地（多电源域按域分区）；多引脚模块 `H/W <= 1.8`（硬上限 `2.2`），无细长“电线杆”；所有引脚对齐 `0.125 in`（或 `0.0625 in`）标准栅格。
- [ ] **工业级 Pin 命名与三段分组**：
  - 模拟全大写，区分偏置电压（`VBN_*`/`VBP_*`）与真实电流（`IBN_*`/`IBP_*`），差分统一 `_P`/`_N`，电源域明标；
  - 新数字接口优先小写，已有接口保持原名，低有效强制 `_n`/`_b`；数模接口统一 `a2d_*`/`d2a_*`；
  - 禁止仅靠大小写区分网络，禁止用 Spectre 保留常量（`M_PI`/`M_E`/`M_LN2`/`M_SQRT2`）；
  - 左/右引脚推荐自上而下按【静态参考（模拟）→ 动态信号（模拟）→ 动态数字】分组。
- [ ] **原生语义与属性完整**：`SymbolDrawing.validate() == []`；写 OA 后读回确认 `pin/label normalLabel`、`instance/label NLPLabel`（`[@instanceName]`）、`device/label NLPLabel`（`[@partName]`）、**唯一 1 个** `instance/drawing` 选框，且核对端子与 schematic，并单独检查 CDF simInfo.termOrder；改引脚后按自底向上 DAG 顺序同步父级连线消除 `SCH-2162`。

---

## 三、教学标注（选用 `TeachingAnnotator` 时）
- [ ] **纯 ASCII & 防吞字**：所有 `stick` 文本 100% 纯 ASCII（无 `‾`/`—`/`±`/`→`/`≤`/`µ`）；字高满足 IC617 Zoom-Fit `>= 5.5 px` 防吞字公式（大画幅网标按实际尺寸重算）。
- [ ] **零遮挡布局**：虚线框落于 `VDD`/`VSS` 轨内侧，文字严格落框内、不压符号/导线/引脚/CDF 参数。

---

## 四、四项独立验收（分项报告，不混为一谈）
- [ ] **A. 来源与基准**：论文提取区分 `observed / inferred / unresolved / added`；重绘先留 `schematic_bak_orig` / `symbol_bak_orig` 备份。
- [ ] **B. 工具检查与连接保持**：离线 `check_collisions_offline(snap) == []` 且 `evaluate_readability(snap).passed == True`；Virtuoso 侧原理图 `schCheck = (0 0)` 并 `dbSave`，Symbol `schSymbolToPinList` 通过；重绘/封装经 `compare_oa_connectivity()` 或 [`scripts/compare_connectivity.py`](../scripts/compare_connectivity.py) 证明 0 未解释差异。
- [ ] **C. 视觉终审**：导出真实高清截图（`1920×1100`）并亲自目视复核，沿布局承诺逐项追踪主路径、对称结构与关键回路，确认零吞字、零叠字、零贴框、零压线。
- [ ] **D. 性能口径独立**：纯绘图与连接等价 PASS 不等于电路指标通过；性能仅以实际仿真条件与结果为据。
