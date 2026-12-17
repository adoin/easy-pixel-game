# 像素游戏制作技能

要先在本地生成动作模板，再用模板制作角色动画素材，请说「使用本地模板构建」。[本地动作模板流程](#本地动作模板)

按素材现状和交付目标选择一个主入口。技能位于 [.agents/skills](.agents/skills/)，外部工具按需使用。

| 想完成的事 | 技能 | 从哪里开始 |
|---|---|---|
| 用本地姿势卡画角色、按指定帧数解算 IK，或把已有动作反推成模板 | [pixel-action-templates](.agents/skills/pixel-action-templates/SKILL.md) | 提供角色定稿、动作名和帧数，或提供原始序列 |
| 从立绘生成新动作、方向或视频循环 | [pixel-sprite-generation](.agents/skills/pixel-sprite-generation/SKILL.md) | 先试一段，再按选定生成工具扩展 |
| 验收人形素体比例、关节位置、步态与滑步 | [基础动作检查](.agents/skills/pixel-sprite-generation/references/body-motion.md) | 先校准体型和动作，再扩展其他动作与方向 |
| 拆帧、去底、减色、对齐、重排、逐帧绑定事件或碰撞框 | [pixel-frame-processing](.agents/skills/pixel-frame-processing/SKILL.md) | 已有 PNG、GIF、精灵表或视频 |
| 制作独立的火光、法术、天气等特效 | [pixel-vfx](.agents/skills/pixel-vfx/SKILL.md) | 特效原点、时机、色板和叠画顺序 |
| 让二维精灵响应场景光源 | [pixel-normal-lighting](.agents/skills/pixel-normal-lighting/SKILL.md) | 定稿色图和法线贴图配对 |
| 将 3D 动作烘焙成像素帧，或制作 HD-2D 场景 | [pixel-hd2d](.agents/skills/pixel-hd2d/SKILL.md) | 已有 3D 资产，或需要混合镜头与遮挡 |
| 将资产接进 Godot 并验证实际场景 | [pixel-godot-art-workflow](.agents/skills/pixel-godot-art-workflow/SKILL.md) | 已有项目、导入目标、资源格式和运行时入口 |

## 本地动作模板

[`pixel-action-templates`](.agents/skills/pixel-action-templates/SKILL.md) 只在明确要求「使用本地模板构建」时启用。

1. **准备姿势卡。** 从模板库选现有动作，或按所需帧数和时长在本地解算 IK。手头已有动作序列时，也可以从原始帧反推姿势卡并保存到模板库。
2. **绘制角色动作。** 把角色定稿、姿势卡和配套提示词一起交给 ChatGPT，按模板逐帧绘制角色。
3. **导出动画素材。** 在本地按模板切帧、对齐，导出透明 PNG 序列和播放预览。

模板按 **动作名 / 自定义变体名** 收录。内置 23 个动作、200 个变体，每个变体都只有一张完整的 `template.png` 和一份 `prompt.md`。

```text
action-models/
  行走/
    4帧-向右-横版64/
      template.png
      prompt.md
    12帧-向右-横版64/
      template.png
      prompt.md
```

两级名称都可扩展。第二级也可以叫“背书包慢走”。帧参数记录在提示词文件末尾，改名不会影响切帧。查看[模板图示例](.agents/skills/pixel-action-templates/assets/templates/行走/12帧-向右-横版64/template.png)、[配套提示词](.agents/skills/pixel-action-templates/assets/templates/行走/12帧-向右-横版64/prompt.md)和[入库与迁移说明](.agents/skills/pixel-action-templates/references/library.md)。

> 使用本地模板构建，把学徒的行走设为 12 帧，整轮 720 毫秒。用 ChatGPT 按模板绘制，并给我透明序列和慢放预览。

> 使用本地模板构建，从已有施法帧反推姿势卡，校正手部后保存进本项目模板库。

首次使用在调用项目的工作空间创建 `action-models/`。共用模板库时可指定 `--library`、项目根目录的 `action-models.json` 或环境变量 `PIXEL_ACTION_MODELS`。在本仓库运行以下命令可以为指定的项目初始化模板库。把示例中的路径换成实际项目目录。

```sh
python -m pip install -r .agents/skills/pixel-action-templates/requirements.txt
python .agents/skills/pixel-action-templates/scripts/frames.py init --workspace ../my-game
python .agents/skills/pixel-action-templates/scripts/frames.py list 行走 --workspace ../my-game
```

详见[路径与命令](.agents/skills/pixel-action-templates/references/commands.md)。

用播放预览检查镜像、服装遮挡、手指位置和帧间一致性。技能自带 [NB3 上游工具与许可](.agents/skills/pixel-action-templates/scripts/nb3/LICENSE)。

## 旧入口迁移

原 `pixel-art-normalization` 与 `pixel-character-tuning` 已并入 `pixel-frame-processing`。仍可分别查看 [TruePixel 像素规范化](.agents/skills/pixel-frame-processing/references/art-normalization.md) 和 [Frame Tuner 逐帧校准](.agents/skills/pixel-frame-processing/references/character-tuning.md)。

## 本地验证

安装[运行依赖](.agents/skills/pixel-action-templates/requirements.txt)后，在本仓库运行 `python -B tests/test_pixel_action_templates.py -v`。测试在隔离目录中创建临时项目，覆盖路径优先级、IK、分页、反推、角色脸部对齐、图层时序与文档链接。可用环境变量 `PIXEL_TEST_ROOT` 指向已有的测试工作目录。
