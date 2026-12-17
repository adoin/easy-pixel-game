---
name: pixel-normal-lighting
description: 使用 Sprite Fusion Sprite Normals 为像素精灵、精灵表或动画生成法线贴图，配合 2D 动态灯光，并验证色图、法线和动画帧一致。
---

# 为像素精灵增加动态光影

先定稿原生尺寸的色图、轮廓和帧布局。Sprite Normals 从轮廓和色彩估算表面起伏，成品上的绘制高光、阴影或纹样也可能被读成几何细节。先拿一个角色或道具试强度，再批量处理。

- 单图可用在线工具或 CLI。规则精灵表用 `spritefusion-sprite-normals sheet.png --frame-size 32x32 -o sheet_n.png`，把 `32x32` 换成实际格子尺寸。GIF、APNG 和按格处理的 PNG 精灵表会输出法线图集、同布局色彩图集和帧 JSON。PNG 精灵表的默认时长只是占位，游戏节奏以现有动画数据为准。
- 对齐色图和法线的像素尺寸、帧矩形、顺序和透明度。在 Godot 4 中可配对 `CanvasTexture` 的颜色和法线，并用 `PointLight2D` 预览。法线按数据纹理处理，颜色与法线统一最近邻采样。先用工具默认 OpenGL 方向，按目标引擎约定检查是否需要翻转绿色通道。
- 将光从四个方向扫过一个包含凸凹测试形状的样例，再检查动画、翻面、相邻格串色和暗边。需要场景投影时另配置如 `LightOccluder2D` 的遮挡体。交付配对贴图、引擎导入说明和必要的帧数据。

[Sprite Normals 源码及 CLI 文档](https://github.com/Hugo-Dz/spritefusion-sprite-normals) · [在线工具](https://www.spritefusion.com/sprite-normals) · [Godot 2D 灯光与阴影](https://docs.godotengine.org/en/stable/tutorials/2d/2d_lights_and_shadows.html)
