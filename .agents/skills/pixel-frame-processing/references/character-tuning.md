# XSXB Frame Tuner 逐帧校准

先调角色原点与动作级变换，再调单帧。用一次完整的循环和一个单次动作核对禁用帧、时长、挂点、框体、音效和拖尾。检查事件只触发一次，跳过禁用帧后仍与画面一致。

- **独立导出**用 Frame Tuner Lite。导入 PNG 序列或 PNG 加 JSON 图集。附加层和拖尾会烘焙进主帧，保留可编辑的分层源。序列导出的描述文件是 `export.json`，图集导出读取 `spritesheet.png` 和 `spritesheet.json`，保留随附的 `audio/`。
- **Godot 同步**用完整版。确认目标项目、角色 ID 和已有绑定。导入序列或 `SpriteFrames` 后核对 `res://xsxb_frame_tuner/` 的差异，再在实际场景验证碰撞框、音频和附件读取。

切换两个启动入口前留意正在编辑的项目，上游启动脚本可能关闭另一种模式。按[当前导入与同步说明](https://github.com/sparklecatta-lang/XSXB-Frame-Tuner)选择入口。
