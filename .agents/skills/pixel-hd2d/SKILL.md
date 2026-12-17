---
name: pixel-hd2d
description: 将已有 3D 角色或场景烘焙成像素帧，或制作 2D 精灵与 3D 环境共存的 HD-2D 场景。适用于正交渲染、Ink Studio 和低分辨率镜头验证。
---

# 3D 转像素与 HD-2D

先固定原生视口、相机角度、像素密度和灯光，用一个角色与一段地面验证转向、遮挡和边缘闪动。

- **离线烘焙**。有蒙皮资产时，可用 Blender 或 Godot 正交相机锁定画布、脚底投影原点和采样时刻。使用 Ink Studio 时，`render` 试静帧，`turn` 检查多视角，`sheet` 检查动作与时序。输出前核对标注、透明度和有效帧。
- **实时混合场景**。让精灵与环境共用镜头，检查前景遮挡、地面接触、相机平移和缩放。对烘焙背景、动态灯光、材质和动画分别验证性能与视觉效果。

在原生尺寸和整数倍复核画面，保留可复现的场景、相机和导出参数。需要切片与重排时再用[已有帧处理](../pixel-frame-processing/SKILL.md)。

[Ink Studio](https://github.com/siliconjungle/shapeshift-labs-ink-studio) · [资产交换](https://github.com/siliconjungle/shapeshift-labs-ink-studio/blob/main/docs/asset-interchange.md)
