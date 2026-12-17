# 技能选择

## ChatGPT 与 imagegen 生图

确认当前用 ChatGPT 的生图功能或 ImageGen（含 `imagegen`、`image_gen`）生成、参考重绘或编辑图片时，提交前查看[画质正负提示词](.agents/skills/pixel-sprite-generation/references/image-quality.md)，按主体、画风和预期效果酌情选用。其他生图工具、单纯讨论提示词和本地拆帧均不触发本规则。

用户明确要求的画风和效果优先。按需保留颗粒、抖色或粗糙质感，只有涉及皮肤时才考虑肤质词。像素画优先保持原生网格、连续纯色块、有限色阶和清晰硬边；出现 `smooth rendering` 与这些要求冲突时省略该词。按原生尺寸检查暗部杂点、色斑与边缘。

实际提交时，每个选中的词只加入一次。有独立负面栏时分栏填写，单栏时用 `Positive prompt` 和 `Negative prompt` 区分所选内容。使用动作卡命令时可传对应的 `--provider chatgpt` 或 `--provider imagegen` 取得候选词，提交前按同样规则筛选。

## 动作与帧处理

- 用户明确把“使用本地模板构建”作为当前操作指令时，读取 `.agents/skills/pixel-action-templates/SKILL.md`。引用、否定、仅讨论该指令、普通生图或拆帧均不触发。
- 用户沿用旧名称 `pixel-art-normalization` 或 `pixel-character-tuning` 时，分别读 `pixel-frame-processing/references/art-normalization.md` 或 `pixel-frame-processing/references/character-tuning.md`，路径相对于 `.agents/skills/`。
