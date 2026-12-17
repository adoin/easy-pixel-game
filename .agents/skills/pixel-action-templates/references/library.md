# 模板库结构

模板库的第一级是动作，第二级是具体变体。每个变体都能单独复制、分享或改名。下面的目录只是例子。

```text
action-models/
  行走/
    4帧-向右-横版64/
      template.png
      prompt.md
    12帧-向右-横版64/
      template.png
      prompt.md
    背书包慢走/
      template.png
      prompt.md
  施法/
    4帧-向右-横版64/
      template.png
      prompt.md
```

- **动作名**由用户或技能决定。行走、跳跃、挥手、施法都可以继续扩展，无需注册新类别。
- **变体名**可以描述帧数、朝向、节奏、角色体型、道具或动作风格。允许中文、空格、括号等合法的文件夹名。名字不能包含路径分隔符。未传 `--variant` 时，工具优先用工作报告里的名称，再按帧数、朝向、视角和体型自动命名。
- **template.png** 是这个变体的完整灰模图，按行从左到右排列。分页、多方向和多个版本分别在制作目录处理。收录时同一动作的连续页合成一张图，不同朝向各存成一个变体。
- **prompt.md** 前面是可直接交给绘图模型的辅助提示词，后面是可编辑的帧参数。参数中的 `columns`、`rows` 是列数和行数，`frameMs` 中每个数对应一格有效帧的毫秒数。末尾补位不计时。目录改名不会改变这些参数。

## 添加与查找

从项目根目录调用本技能的 `scripts/frames.py`。下方用 `frames.py` 代指脚本路径。

```sh
python frames.py init
python frames.py list 行走
python frames.py ik --preset walk --frames 12 --cycle-ms 720 --output work/slow
python frames.py add --work work/slow --action 行走 --variant "背书包慢走" --prompt "书放在胸前，另一只手自然摆动。"
python frames.py prompt "行走/背书包慢走" --reference hero.png
python frames.py extract --template "行走/背书包慢走" --input drawn.png --output work/hero
python frames.py verify
```

已有自绘的灰模卡时，使用 `add --input` 和 `--prompt`。例如 4 列 3 行的 12 帧图用 `--grid 4x3 --ms 60 --normalize`。也可以手动创建两级目录，放入一张 `template.png` 和一份普通文本的 `prompt.md`。手写的纯提示词可供查找和绘图；要自动切帧，保留完整的帧参数段，或直接向 `extract` 指定 `--grid`、`--valid` 和时长。

查看[行走模板图](../assets/templates/行走/12帧-向右-横版64/template.png)和[配套提示词](../assets/templates/行走/12帧-向右-横版64/prompt.md)。普通版保留原卡布局，方格版把原来的前后两张半段卡放进同一张图，适合一次绘制完整动作。

## 迁移旧库

如果库中还有 `视角/体型/动作名/` 目录，先指定一个独立的空目录。迁移读取原来的灰模和时间信息，合并分段卡，保留原目录。内置动作采用中文名，自定义动作保留原名。

```sh
python frames.py migrate --source old-models --library new-models
python frames.py verify --library new-models
```

确认通过后，将项目的 `action-models.json` 中的 `library` 改成新目录。若原库没有自定义内容，也可以在新目录直接运行 `init`。[路径优先级与命令说明](commands.md)
