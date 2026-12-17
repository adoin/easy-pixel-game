# 技能选择

## ChatGPT 与 imagegen 生图

本项目使用 ChatGPT、ImageGen 或 image_gen 生成、参考重绘或编辑图片时，把 [画质正负提示词](.agents/skills/pixel-sprite-generation/references/image-quality.md) 原文附到最终提交的提示词，每次仅一份。有独立负面栏时分栏填写，单栏时保留正负标题。使用动作卡命令时传对应的 `--provider chatgpt` 或 `--provider imagegen`。像素画另强调原生网格、连续纯色块、有限色阶与清晰硬边，平滑只指干净的色块，禁止磨平像素轮廓。按原生尺寸检查暗部杂点、色斑与边缘。用户明确要求的画风和效果优先。

## 动作与帧处理

- 用户明确把“使用本地模板构建”作为当前操作指令时，读取 `.agents/skills/pixel-action-templates/SKILL.md`。引用、否定、仅讨论该指令、普通生图或拆帧均不触发。
- 用户沿用旧名称 `pixel-art-normalization` 或 `pixel-character-tuning` 时，分别读 `pixel-frame-processing/references/art-normalization.md` 或 `pixel-frame-processing/references/character-tuning.md`，路径相对于 `.agents/skills/`。
