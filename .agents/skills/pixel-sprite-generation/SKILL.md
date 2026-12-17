---
name: pixel-sprite-generation
description: 生成像素角色基础动作、朝向或动画循环，校验人形素体比例、关节、步态和滑步。适用于图集生图与视频转动画路线，包括 sprite-gen。已有帧的清理和用户明确指定的本地模板构建各有独立入口。
---

# 生成角色动作

用 ChatGPT 生图或 ImageGen（含 `imagegen`、`image_gen`）生成、重绘或编辑时，提交前从[画质正负提示词](references/image-quality.md)中按主体和画风选用，正负分组并去重。保留用户指定的颗粒、抖色或粗糙质感。像素画保留原生网格、纯色块和硬边，省略会磨平边缘的词。按原生尺寸检查平涂和暗部的随机颗粒。

生成、修改或复用人形基础动作时，先执行[素体与动作验收](references/body-motion.md)。在服装、装备、特效之前校验身体。数值失败或目视发现异常时修正源骨架或分件，重跑受影响的方向和动作。缺少关键点时先标定，禁止把未测项记为通过。

先确定角色定稿、视角、朝向、原生尺寸、脚底锚点、单侧标记、动作表和播放时长。循环动作记支撑脚与过渡，单次动作记起势、生效和收势。先做一个有代表性的动作，按游戏尺寸检查比例、画面闪动和动作辨识度。

优先用用户指定的工具。没有指定时，按现有参考和输出需求选择，实际生成前核对可用模型、参考图可传范围与计费。用户明确说“使用本地模板构建”时再走独立的 [本地动作模板](../pixel-action-templates/SKILL.md)。已有合适的图集或视频只需整理时，走 [已有帧处理](../pixel-frame-processing/SKILL.md)。

## 使用 sprite-gen 时

在上游项目的独立虚拟环境中先核对 `sprite-gen --help` 和可用 provider。

- **图集**依次使用 `prepare`、`gen` 或 `gen-set`、`extract`、`compose-atlas`。检查 `sprite-sheet-alpha.png` 与 `manifest.json` 的 `frame_layout`。按需用 `curation` 调整。
- **视频**用 `video-set`，或按 `video-canvas`、`video`、`video-frames`、`video-loop` 分步处理。核对依赖、实际循环周期和首尾接缝。方向识别结果需要和画面一起检查。

单侧物件随镜像会换边，必要时用 `--facing` 与 `--handed` 单独生成另一侧。交付透明帧、帧矩形、时长、循环标志和预览。

[sprite-gen 快速开始](https://github.com/aldegad/sprite-gen#quickstart) · [视频流程](https://github.com/aldegad/sprite-gen/blob/main/docs/video-pipeline.md)
