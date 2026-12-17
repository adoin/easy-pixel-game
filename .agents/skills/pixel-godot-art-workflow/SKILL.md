---
name: pixel-godot-art-workflow
description: 将像素美术接入 Godot 项目，配置导入、SpriteFrames、图块、材质或场景绑定并实测。仅制作图片、调整单帧或独立导出时使用对应美术技能。
---

# Godot 美术接入

先确认项目根目录和 Godot 版本，查出资源被哪些场景、预览页或数据表读取。复用已有资源路径和播放逻辑。先接一个代表样例，确认真实运行画面后再扩展。

| 素材 | 实际接入检查 |
|---|---|
| 角色动画 | 按有效帧矩形和毫秒时长建立或更新 `SpriteFrames`。核对朝向、原点、循环、单次末帧和事件时机。不要把补位帧导入时间轴 |
| 动画挂点 | 按帧核对锚点和绘制顺序，检查转向和动作切换后挂点是否贴合 |
| 地图和背景 | 核对格子尺寸、间距、平铺接缝、过滤、相机缩放和视差层 |
| 灯光和特效 | [配对法线](../pixel-normal-lighting/SKILL.md)要跟随动画与翻面。核对[特效](../pixel-vfx/SKILL.md)的触发、原点和遮挡 |
| 3D 或混合镜头 | 用目标版本试导模型，复核坐标、材质、动画轨道和[像素化效果](../pixel-hd2d/SKILL.md) |

需要单帧音效、挂件和碰撞框的详细操作时读 [Frame Tuner 校准](../pixel-frame-processing/references/character-tuning.md)。仅在用户选用 Scenario 时查看[上游目录](https://github.com/scenario-labs/skills)，按当前提供的工具处理新素材。

导入后运行目标场景，检查资源错误、原生分辨率和整数倍缩放，记录实际改动和未验证部分。预览与战斗分开验收的项目，遵守其发布边界。

[Godot 专家技能](https://github.com/scenario-labs/skills/tree/main/skills/game-engines/godot) · [SpriteFrames](https://docs.godotengine.org/en/stable/classes/class_spriteframes.html)
