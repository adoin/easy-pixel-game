# IK 姿势与反向转换

命令中的 `frames.py` 指技能内的 `scripts/frames.py`。运行位置、模板路径和成品提取见 [路径与命令](commands.md)。

## 按帧数计算

```sh
python frames.py ik --preset walk --frames 12 --cycle-ms 720 --output work/walk12
python frames.py ik --preset run --view iso8 --dir SE --body studio_64 --frames 16 --output work/run-se
python frames.py ik --preset palm --frames 7 --cycle-ms 490 --output work/reach
```

- `side2` 用 `side_chibi_64`，支持 `idle`、`walk`、`run`、`jump`、`read`、`palm`、`channel`、`sweep`、`death-supine`。默认朝右。横版原始步行周期为 720 毫秒，4 帧和 12 帧分别是 180 毫秒和 60 毫秒每帧。
- `iso8` 和 `topdown4` 的原生解析预设为 `idle`、`walk`、`run`，按所选相机和方向求解。体型可选 `chibi_32`、`cozy_48`、`studio_64`、`heroic_128`。高个体型分四格页，其余默认八格页。
- 先对时间轴上的肢体目标和重心插值，再求每帧膝关节和手臂弯曲。循环在下一轮首帧前结束，单次动作保留尾姿。步幅、身体倾角和脚尖角可改变，骨长按每条链的设定保持。平静待机可能出现多个姿势落在相同像素上的情形，核对 `uniquePoses`，不要把补位或相同画面当成新增细节。
- 有效帧与分卡容量相互独立。7 帧横版会生成两页，第二页只有前三格有效。`rig.png` 保存全部有效姿势，`cards/` 只给绘图模型。`report.json` 记录有效格数、时长、姿势边界、可达性提示和横版的实际关节。超过 96 帧不写预览 GIF，可用对照页看动作。

## 仰面倒地身亡

按开场时伤害相对于角色的位置选模板。两个动作都从向右站立开始，单次播放，末帧保留 350 毫秒。相反朝向用逐格镜像，不另存一份模板。

| 受击来源 | 动作与时序 | 模板 |
| --- | --- | --- |
| 正面 `front`，默认 | 直接后仰。400 毫秒时后脑着地，650 毫秒时进入末姿，整段 1 秒。 | [正面受击 · 后仰，12 帧](../assets/templates/倒地身亡/正面受击-后仰-12帧-横版64/template.png) |
| 背后 `rear` | 先向前踉跄，目光先转，肩膀与腰胯依次跟上。340–520 毫秒回望来处，转身后向右仰倒。800 毫秒时后脑着地，1,050 毫秒进入末姿，整段 1.4 秒。 | [背后受击 · 回望仰倒，16 帧](../assets/templates/倒地身亡/背后受击-回望仰倒-16帧-横版64/template.png) |

```sh
python frames.py ik --preset death-supine --hit-from front --output work/front
python frames.py ik --preset death-supine --hit-from rear --output work/rear
python frames.py preview --title "倒地身亡" --pair "受击方向" work/front work/rear --output work/review
python frames.py ik --keys work/rear/keyframes.json --frames 24 --output work/rear-24
python frames.py extract --template "倒地身亡/背后受击-回望仰倒-16帧-横版64" --input actor.png --mirror --output work/drawn
```

- 预览按实际时间同步。点“定位回望”跳到目光停留处。“水平镜像”同时翻转人物、骨架和来向。橙色与青色始终跟踪起始近侧和远侧手脚，转身后不会交换身份。
- 关节坐标以格子左上角为原点，向右、向下为正。`keyframes.json` 以向右的局部坐标为基础，`direction` 决定最终镜像。双脚目标依次为脚跟横坐标、投影抬高量和脚尖仰角。双手目标相对各自肩关节。转身时膝与肘的出平面分量记录在 `hingeDepths` 中。
- 关键帧的 `back`、`neck` 和 `face` 分别控制后仰、头颈连线和脸部朝向，单位为度。`eyes` 从 1 到 0 表示闭眼。`impactKey` 从 0 开始计数，指定改帧数时保留的接地姿势。调整帧数时使用至少 3 帧来保留该姿势。仰面死亡不用循环。
- 背后受击用 `gaze` 控制眼睛横向偏移。`shoulder_yaw` 和 `pelvis_yaw` 从 1 经 0 变到 -1，分别控制肩、胯从朝右转到朝左。`keyPriority` 按保留优先级排列首尾以外的帧索引。缩短时优先保留回望、触地与受击反应，建议至少 8 帧。
- 每格 64×64。拆帧时保留模板位移，不锁头或逐帧居中。`spec.playback.hitFrom` 记录相对来向，`spec.playback.pivot` 为站立原点。开场向右时正面受击用 (45, 59)，背后受击用 (19, 59)。镜像后原点横坐标取 64 减去原值，帧序与受击来源保持不变。

## 自定义手脚目标

横版可从 `keyframes.json` 改目标，用 `ik --keys my.json --frames 12 --output work/custom` 重算。以下为两帧示意，单位是 64 像素画布的虚拟像素与角度。

```json
{
  "name": "raise-hand",
  "prompt": "身前一臂托住物件，另一手向前抬起。",
  "loop": false,
  "ms": [260, 100],
  "defaults": {"r_leg_fwd": -4, "l_leg_fwd": 4, "l_hand_target": [6, -4]},
  "keys": [
    {"bob": 0, "lean_deg": 1, "r_hand_target": [3, -7]},
    {"bob": -1, "lean_deg": 7, "r_hand_target": [9, 1]}
  ]
}
```

朝右时 `r` 是近侧，`l` 是远侧。手部目标为相对肩部的 `[向前, 向上]`，`r_elbow_side` 或 `l_elbow_side` 取 1 或 -1 选择弯曲方向。无手部目标时保留原始摆臂角度。腿部用 `r_leg_fwd`、`r_foot_lift`、`r_toe_pitch` 及对应的 `l_` 字段，分别控制前后、离地与脚尖角。`air_lift` 是整体离地高度。`plant` 可在行走时保持支撑脚。所有关键帧要提供相同字段，常量可放进 `defaults`。

## 从现有序列得到同规格模板

```sh
python frames.py reverse --input frames --pattern "cast_*.png" --name cast --frames 12 --cycle-ms 650 --output work/cast
python frames.py reverse --input sheet.png --cell 64x64 --row 0 --name walk --loop --output work/walk
python frames.py reverse --input effect.gif --name wave --mode silhouette --output work/wave
python frames.py render --poses work/cast/poses.json --frames 8 --output work/revised
```

可读取按文件名自然排序的图片、GIF、APNG、动态 WebP、规则图集、带 `animations[].frames[].rect` 的动作 JSON 和常见 Aseprite 或 TexturePacker 图集。多动作 JSON 传 `--action`。规则网格用 `--cell 宽x高` 或 `--grid 列x行`，`--row` 从 0 开始。对已有分层 `motionCatalog` 的项目，可指定 `--input catalog.js --unit d0-base --action move --layers 1,3`；只解析静态 JSON，不执行脚本。默认只合成人物前后层。纯色背景用 `--key "#ff00ff"`。复杂背景先提供透明素材。

1. 默认保留原始帧序与可读时长。反推本工具导出的 `frames/` 时自动匹配上级 `report.json` 的帧时长。`--pick 0,1,3,5` 选择原帧，`--samples 4` 均匀抽关键帧，`--frames 12` 重新计算 12 个姿势。普通静态图片默认每帧 120 毫秒，可用 `--ms` 或 `--durations` 调整。动作类别取自输入动作、文件名或路径。输入名没有说明步态时，传 `--motion walk` 或 `--motion run`，可用 `--lead near` 指定近腿先行。`--motion other` 关闭步态推断。`--name` 只负责命名。
2. 默认灰模根据透明轮廓、躯干和关节端点估计投影姿势，再使用同一套骨长做两段式 IK。手掌颜色可用 `--hand-color "#fad8a6"` 辅助定位，或传 `none` 关闭颜色提示。横卧、遮挡、厚衣或离体特效可能使头脚和手臂推断错误，必须对照原图检查。单视角无法唯一还原三维骨骼。
3. 打开输出的 `edit.html` 检查叠图。拖手、踝调整落点，拖肘、膝改变弯曲方向。校正后导出 JSON 再用 `render`；也可直接编辑 `poses.json` 的 `points`，坐标原点在原始画布左上。保持骨长时，中间关节作为弯曲方向提示，超限目标会被截到可达距离并报告。`--free-joints` 用于明确需要任意二维关节位置的情形。
4. `sourceNotes` 是原图遮挡等历史提示，`alerts` 是本次求解仍然超限的位置。两者索引从 0 开始，编辑器从 1 开始。非人形可用 `--mode silhouette` 保留运动轮廓，可能保留原道具外形，不进行关节插帧。通过检查后用 `add --work` 入库。工作目录中的编辑器包含源图，只在本地使用。
