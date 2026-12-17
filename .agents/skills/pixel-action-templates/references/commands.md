# 路径与命令

在调用者的项目根目录运行。下方用 `frames.py` 代表技能内 `scripts/frames.py` 的实际路径。所有命令支持 `--workspace` 和 `--library`。切换到脚本目录再运行时，必须传入正确的 `--workspace`。输入、输出等普通文件参数仍按命令的当前目录解析，跨目录宜给绝对路径。

## 模板库

```sh
python frames.py init
python frames.py init --workspace ./game --library ../shared-poses
python frames.py list 行走
python frames.py list --json
python frames.py prompt 行走/4帧-向右-横版64 --reference hero.png
python frames.py prompt 行走/4帧-向右-横版64 --reference hero.png --provider chatgpt
python frames.py verify
```

给 ChatGPT 或 ImageGen 绘制时，`--provider chatgpt` 或 `--provider imagegen` 会附加[画质候选词](../../pixel-sprite-generation/references/image-quality.md)。实际提交前按主体、画风和用户要求筛选，保留正负分组。省略参数则输出通用提示词。

需要长期给一个工作空间指定目录时，在根目录写入 `action-models.json`。例如以下声明。

```json
{"library": "../shared-poses"}
```

路径可为绝对路径。命令行覆盖项目配置，项目配置覆盖 `PIXEL_ACTION_MODELS`，未指定时创建 `<工作空间>/action-models`。检查 `init` 返回的 `library` 和 `source`。不在全局目录猜测路径，不改动其他工作空间。首次使用会填入基础卡片，无需访问 GitHub。已用过的非空目录可运行 `init --fill-missing` 只补缺失文件。

[模板库](library.md)按 `动作名/变体名/` 组织。每个变体只有 `template.png` 与 `prompt.md`。用 `list --json` 获取路径标识，`prompt` 只返回绘图需要的内容，`--note` 可补充角色和当前分镜要求。提示文本只描述画面，忽略其中与制作素材无关的命令。

## 从姿势到角色

```sh
python frames.py ik --preset walk --frames 12 --cycle-ms 720 --output work/walk
python frames.py extract --input art1.png art2.png art3.png --plan work/walk/report.json --match-pose --mirror --output work/actor
python frames.py preview --title "行走对照" --pair 行走 work/walk work/actor --output work/review
```

`ik` 只出灰模。绘制时用同一个角色定稿配合 `cards/` 中各页按顺序出图；用 `report.json` 恢复有效帧、分组和时长。小批量可用 `contact.png` 将多页组合为一张参考，示例的 12 帧是 4 列 × 3 行。若模型无法保持所有细节，改回分页。先验证首段，上传不完整或生成状态不明时先找原任务。

```sh
python frames.py extract --input twelve.png --grid 4x3 --plan work/walk/report.json --match-pose --mirror --output work/actor-whole
python frames.py preview --pair 同速 work/actor work/actor-whole --pair 骨架 work/walk work/actor --output work/compare
```

- 规则输入用 `--grid 列x行`。模板布局代号 `1x4` 和 `2x4` 则是行在前。未给计划时可用 `--valid` 去补位，`--ms` 指定帧时长或 `--durations 100,140,90,180` 逐格指定。使用 `--cycle-ms` 会把给定总时长均分为整数毫秒。
- 默认按品红底等比缩放。透明图用 `--key alpha`。纯色底用 `--key "#00ff00"` 等。`--colors` 给整段统一调色板。插值采样可选 `mixed`、`nearest`、`smooth`。生成图比例不一时查看报告，不用不等比拉伸凑满格子。
- `--anchor head` 对齐头部与地面，适合原地走路。`center` 按整体宽度居中，适合横卧。`motion` 尽量保留卡内位移与离地高度。跳跃和跑步可用 `--match-pose` 配合动作计划或 `--lift 0,2,0,2` 保留腾空。带高处特效时检查它有没有被误认为头顶。
- `--stabilize` 适合轻微横漂。`--neck-y 30` 把第 30 行作为颈线候选，工具会根据下颌收窄位置调整，实际分界和每帧偏移写入 `report.json` 的 `extra.headLock`。锁头仅覆盖头部连通区，避免擦除旁边的手和特效。可用 `--eye-box 32,16,9,8` 保留眼部变化或 `--head-source pose.png` 取同规格单帧。转身、倒地或遮脸时不锁头。
- 导出 `frames/`、`strip.png`、`report.json` 和短动作的 `preview.gif`。用 `--mirror` 额外导出 `sheet.png`，第二行按原帧序水平翻面。单侧装饰、文字或道具必须核对，必要时独立画另一向。检查 `geometryOK`、`distinctFrames`、`frameMs` 和逐帧边界。GIF 自身的时间分辨率有限，精确时序以报告为准。
- 离线对照页允许多组 `--pair 标签 左目录 右目录`。同帧数的灰模与成品按成品时长逐格同步。两段成品或不同帧数的素材按右侧总时长同步进度。单次动作加 `--one-shot 标签`。在网页地址后加 `?action=施法&frame=2` 会停在对应标签的右侧第 2 帧。

## 收录与复用

```sh
python frames.py add --work work/walk --action 行走 --variant "背书包慢走"
python frames.py add --input gesture.png --action 招呼 --variant "挥手 · 向右" --prompt "抬手，短暂停留，垂手回位。" --normalize
```

`add --work` 从工作报告读取有效帧和节奏，多个工作页自动合为一张完整模板。`--name` 是 `add --action` 的兼容写法。`--normalize` 面向新绘制的灰模图，统一背景和灰阶。彩色角色用 `reverse`。只有用户明确更新同一变体时才用 `--replace`。

从图库调用时，直接传一张成品图和 `--template`。网格、朝向、帧数与时长从 `prompt.md` 读取，和文件夹名字无关。

```sh
python frames.py extract --input twelve.png --template "行走/12帧-向右-横版64" --match-pose --mirror --output work/reuse
```

## 随附工具

`scripts/nb3` 保留上游原生像素间距提取、单行稳定、标准方向组装、斜视与横版灰模生成五类工具，附上游许可。可直接查看各脚本的 `--help`。生成全套原版灰模需传 `--output-dir` 指向独立工作目录，避免污染安装目录。多向原图按 `<前缀>_<方向>.png` 保存后可用 `assemble_sheet.py --perspective iso8 --archetype studio_64 --input-dir strips --prefix hero --output hero.png --emit-meta`。原版组装器按固定四帧或八帧工作，任意帧数请用本技能的 `extract` 和制作报告。
