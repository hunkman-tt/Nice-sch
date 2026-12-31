# Step 2A：六大电路族「一次画对」原理图架构与教学标注手册

[English](schematic-architecture.md) · **简体中文** · [技能入口](../SKILL.zh-CN.md) · [README](../README.zh-CN.md)

目标：让**每一次新建或重构原理图从第 1 笔落图就达到人类 10 秒可读标准**，彻底告别“先凑散管 `stub()` 跑仿真再事后重绘”。

---

## 一、动笔前 30 秒架构预规划（写第一行代码前必做）

在写任何建图脚本前，先在草稿或注释里定死 5 件事：

1. **定电路族（6 选 1）**：判断目标属于「A 模拟核心 / B 电阻梯与开关树 / C 功率桥与驱动 / D 位片数字通路 / E 随机逻辑与 FSM / F 层级总控与芯片顶层」，直接套用下方对应骨架。
2. **锁供电带极性**：单电源域整张图只允许 **1 条顶轨 `VDD` + 1 条底轨 `VSS`**，并行子支路水平左右并排而非上下叠层；多电源域、浮动电源与高压隔离接口按真实网络分别划轨，绝不为拉通合并不同域。
3. **划功能框与 X 走廊**：自左向右按信号流切出 `2..5` 个竖向功能区 `[1]..[N]`（留 `1.5–2.5 in` 框间间隙放前向流箭头与跨块连线）；闭环反馈线走**顶轨上方的虚线反馈走廊**。
4. **先对齐 Symbol 引脚与镜像方向**：
   - 电流镜/偏置镜/二极管钳位对：左参考管固定 **`MY`（栅极朝右）**、右镜像管固定 **`R0`（栅极朝左）**，水平栅线一拉到底；
   - 差分对：`R0`（左）+ `MY`（右）；
   - 功率 H 桥：按电压层级严格水平对齐（顶最高压、中中间轨、底 `VSS`），左半桥 `R0` 面对右半桥 `MY`；
   - 层级顶层图：用 `make_balanced_block(..., left_y_override=..., right_y_override=...)` 或平移子模块 `Y` 坐标，让跨块多 bit 总线变成**笔直平行横线**。
5. **预估画布尺寸 `(sheet_w, sheet_h)` 并实例化 `TeachingAnnotator`**（如需教学/评审级标注）：自动锁死 IC617 `>= 5.5 px` 防吞字字高与纯 ASCII 校验。

---

## 二、六大电路族「首次落图」骨架蓝图

| 电路族 | 标准首次摆放骨架 | 硬规范与关键技巧 |
| :--- | :--- | :--- |
| **A. 模拟核心**<br>BGR / OTA / 比较器 / 检流 / 振荡器 | 单带左→右：`启动与偏置镜 → 差分对/核心级 → 负载与补偿 → 输出缓冲` | 差分对 `R0↔MY`；2 管电流镜 `MY(参考)↔R0(镜像)` 直连栅线；独立支路水平并排不叠层；底栏写偏置电流、镜像比、过驱动与失调预算 |
| **B. 电阻梯与二进制开关树**<br>DAC / 分压选择矩阵 | 左：垂直蛇形 **100% 连续电阻链**；右：按 bit 分列的 `MY` 成对 2:1 模拟开关树 | 开关对共用垂直 `S/SB` 栅极总线 + 居中 `VSS` 衬底脊柱；串联电阻零孤岛 |
| **C. 功率桥与级联驱动**<br>H 桥 / Buck-Boost / Gate Driver | 驱动器左→右标放大倍数（`1x->4x->16x`）；H 桥左半桥 `R0` 面对右半桥 `MY` 跨外部电感 | 严格电压层级对称（顶最高压、中中间轨、底 `VSS`）；底栏附开关相态真值表与隔离阱/保护环版图注意事项 |
| **D. 位片数字数据通路**<br>NCO / 加法器 / 移位 / 计数器 | 左：译码/控制区；中→右：**水平对齐位片 `b0`(底)→`bN`(顶)**（行距 `4.25–4.50 in`） | 同 bit 流水线左→右直线贯通；进位链逐位向上走阶梯实线；左侧显式标 `b0..bN` |
| **E. 中大型随机逻辑 / FSM**<br>`30 ~ 1,500+` 门数字模块 | 4–5 个竖向虚线大框；每框 3–5 排逻辑链，同排连续直连、跨块长线用清晰短标；`>100` 门建议由声明式门级 IR 生成 | 顶排直连顶轨 `VDD`、底排直连底轨 `VSS`、内排用 `0.25 in` 短电源标（**排间距 `>= 2.75 in`**防碰线）；每排上方标路标 `(1A)..(5D)` 与核心锁存/FF 徽标；底栏配 `2×2` 学习手册 |
| **F. 层级总控与芯片顶层**<br>子系统总成 / 顶层封装 | 3–4 分区左→右排列；外部端口按功能分块置左/右两侧 | 先用 `sch_kit.symbols` 集中登记全部子模块 `SymbolSpec`，相邻模块锁定 1:1 相同引脚 Y 坐标与 `0.375–0.50 in` 节距形成笔直平行主总线；闭环反馈走顶栏平行走廊；片外无源件用右侧虚线呼出框标明 |

---

## 三、`TeachingAnnotator` 四层教学级标注用法

在 `scripts/` 运行。以下示例检查通用比较器，并用大画布演示标注 API。标注框、坐标与标题仅为示意，实际加载前请根据真实电路调整。

```python
from sch_kit import (
    SchematicCanvas,
    TeachingAnnotator,
    check_collisions_offline,
    evaluate_readability,
    format_lint_report,
    thresholds_for_category,
)

# 1. 此例使用 generic。自定义器件请用 SchematicCanvas("my_new_block", pdk_profile="my_pdk.json") 按实际器件建图。
from sch_kit import build_hyst_comparator_example
cv = build_hyst_comparator_example("my_new_block")
snap = cv.to_snapshot()

# 2. 写 Virtuoso 前离线硬门禁
hits = check_collisions_offline(snap)
rep = evaluate_readability(snap, thresholds_for_category("4_comparator_latch", strict=False))
assert not hits, f"Offline wire collisions: {hits[:10]}"
assert rep.passed, format_lint_report(rep)

# 3. 四层教学标注（自动防 IC617 吞字 + 强制纯 ASCII）
ann = TeachingAnnotator(sheet_w=120.0, sheet_h=70.0)
ann.title(-2.0, 22.0, "CHIP | my_new_block - Purpose & Key Spec", "Flow: [1] Bias -> [2] Core -> [3] Out")
ann.box(2.0, -10.0, 38.0, 16.0, "[1] Bias & Startup")
ann.flow_arrow(38.5, 41.5, 17.5)
ann.box(42.0, -10.0, 88.0, 16.0, "[2] Core Stage")
ann.feedback_arrow([(82.0, 18.5), (82.0, 19.8), (18.0, 19.8), (18.0, 18.5)], label="Feedback Loop")
ann.sub_banner(3.0, 13.5, "(1A) Mirror MY(ref) <-> R0(copy)")
ann.guide_grid_2x2(
    -2.0, -13.0, 90.0, -35.0,
    [
        ("GUIDE 1: TRUTH / BIAS TABLE", ["..."]),
        ("GUIDE 2: SIGNAL FLOW STORY",  ["..."]),
        ("GUIDE 3: ASCII TIMING WAVE",  ["CLK: ___/---\\___"]),
        ("GUIDE 4: DESIGN WHY & RISKS", ["..."]),
    ],
)

# 4A. 模式 A（virtuoso-bridge-lite）
# with client.schematic.create("myLib", "my_new_block") as ed:
#     ed.add(cv.emit_skill(include_helpers=True))
#     ed.add(ann.emit_skill())

# 4B. 模式 B（免 Bridge 独立 .il）
il_code = cv.emit_standalone_il("myLib", "my_new_block", annotator=ann)
```

### 默认图层规范（Cadence Virtuoso `display.drf`）
- **虚线分块框 & 顶部反馈箭头**：`text/drawing1`（框体严格落在 `Y_VDD` 与 `Y_VSS` 内侧，绝不骑压电源轨）；
- **黄色标题、块名、前向流箭头、排内路标 `(1A)..(5D)`**：`annotate/drawing4`；
- **清晰正文、真值表、公式、ASCII 波形**：`text/drawing`。

---

## 四、Virtuoso IC617 / IC618 渲染与防坑硬红线

1. **Zoom-Fit `< 5 px` 吞字防线（含大画幅内部网标）**：
   - `1920×1100` 下 `schZoomFit(1.0 0.90)` 可用区约 `1728×990 px`，每英寸像素 `px_per_in = min(1728 / sheet_w, 990 / sheet_h)`。
   - 任何 `stick` 字高满足 `h * px_per_in < 5.0 px` 会被 IC617 **静默隐藏**！一律使用 `TeachingAnnotator` 或 `min_legible_height(sheet_w, sheet_h, min_px=5.5)`（正文 `>= 5.5 px`、路标 `>= 5.5 px`、标题 `>= 6.0 px`），并按 `char_w ≈ 0.94 * h` 控行宽不越虚线框。
   - 当 `sheet_h >= 35 in`（大型顶层或 90+ 门数字块）时，内部导线网名标签字高按 `min_legible_height` 重算。
2. **`stick` 字体纯 ASCII 铁律**：
   - IC617 `stick` 会静默丢弃 Unicode（`‾`、`—`、`±`、`→`、`≤`、`µ`）。一律用纯 ASCII（`-`, `_`, `+/-`, `->`, `<=`, `u`）；`TeachingAnnotator(strict_ascii=True)` 自动拦截违规字符。
3. **零右悬挑电源轨（0 `schCheck` Floating Warning）**：
   - 顶轨 `VDD` 与底轨 `VSS` 的右端严格截止于 `max(pin_x)` 或挂接端口处，不留悬空线段。
4. **显式命名内部线 & 带名 `noConn`**：
   - 需保留网名的两点直连线同时传 `net="X", label="X"`（不拉悬空侧桩，防 `Floating net` 警告）。
   - 挂在有名网络上的 `basic/noConn` 经 `0.375–0.4375 in` 带标短线连接，避免符号重叠警告。
5. **自翻转 DFF（`QN -> D`）碰线净距**：
   - `Q` 桩取 `dx = +0.4375..0.50`，`QN` 回环竖线取 `dx >= +0.875..+1.125`，彻底避开末端短接。
6. **SKILL 保留字防坑**：
   - SKILL 中 `t` 是布尔真保留字，严禁写 `foreach(mapcar t ...)`（应写 `tm` 或 `trm`）。
7. **强制视觉复核**：
   - 自动门禁与 `schCheck 0/0` 不能替代眼睛！每次建图完成后必须导出高清截图并亲自目视核查零吞字、零贴框、零文字压线。
