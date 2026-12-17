# TruePixel 像素规范化

先按目标格子试一张，用最近邻在原生尺寸与放大状态检查轮廓、孤立像素和色阶。先检查调色板映射，再处理整组。共用的颜色和描边设置随输出保存。

| 输入 | 工具示例 | 复核 |
|---|---|---|
| 单个角色或图标 | `python -m truepixel single hero.png out.png --size 32` | 比较描边前后，小物件和眼睛不能被吃掉 |
| 地图图块 | `python -m truepixel single tile.png out.png --size 16 --keep-bg --no-outline` | 至少 2×2 平铺看接缝 |
| 光效 | `python -m truepixel single glow.png out.png --size 96 --vfx` | 在实际背景看透明度与暗边 |
| 规则精灵表 | `python -m truepixel sheet in.png out.png --rows 3 --cols 3 --frames 8 --size 64` | 网格、有效帧数与原点按输入替换，末格留空时不要参与播放 |

需要界面时用 `python -m truepixel serve`。复杂背景先检查 rembg 环境，纯底可用色差去底。多帧保持同一比例和锚点。参数通过后再用 `python -m truepixel batch asset_list.json` 处理同类素材并检查预览与报告。

[TruePixel Studio 上游说明](https://github.com/orikami048/ai-pixel-art-pipeline)
