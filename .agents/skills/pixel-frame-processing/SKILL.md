---
name: pixel-frame-processing
description: 处理已有像素图、视频、GIF、PNG 序列或精灵表。覆盖拆帧、去底、像素网格和调色板、锚点对齐、重排，以及已有帧的时长、碰撞框、音效与挂件校准。按任务选 FrameRonin、TruePixel 或 XSXB Frame Tuner。
---

# 整理已有像素素材

先核对输入类型、单元格宽高、间距、有效帧、透明度和时间单位。保留原文件，只处理需要变化的部分。

| 问题 | 路径 |
|---|---|
| 现有视频、动图或图集要拆分、去底、对齐、重排 | 使用下方切帧步骤，按需用 [FrameRonin](https://frameronin.com/) |
| 原图有混合像素、抗锯齿或颜色过多，需统一原生尺寸和色板 | 读 [TruePixel 规范化](references/art-normalization.md) |
| 单帧节奏、框体、音效、挂件或拖尾需要调试 | 读 [Frame Tuner 校准](references/character-tuning.md) |

生成新动作另见 [角色动作生成](../pixel-sprite-generation/SKILL.md)。需要导入引擎并验证场景时再看 [Godot 接入](../pixel-godot-art-workflow/SKILL.md)。

## 切帧与导出

1. 视频选一段完整动作。动图保留逐帧时长，检查循环点和刻意停顿。纯色底先试色度键，对照深浅底检查边缘、近色前景与半透明特效。
2. 规则精灵表按输入网格切分。有间隙或空格时，核实独立粒子、配饰和有效帧索引。FrameRonin 单图调整 Pro 中，切块网格改变输入分割，预览列数只改变排列。
3. 整段共享画布和原点。对齐支撑脚，保留跳跃高度、向前位移与倒地宽度。检查首尾衔接、裁切和缺件。
4. 交付透明序列或精灵表，记录帧矩形、时长、循环、原点和末行有效格数。在原生尺寸及整数倍试播。

[FrameRonin 功能与部署](https://github.com/systemchester/FrameRonin)说明了哪些模块需要登录。网页、本地部署和本机已安装技能的能力可能不同，先核对实际入口。
