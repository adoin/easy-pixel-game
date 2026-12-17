"""Check native-pixel landmarks against an independent character profile."""
import argparse
import json
import math
from pathlib import Path


def check(profile, clip):
    width, height = profile["canvas"]
    frames = clip["frames"]
    errors = []
    if not frames or not math.isfinite(clip["frame_ms"]) or clip["frame_ms"] <= 0:
        raise ValueError("缺少动作帧或帧时长")
    if len(frames) != profile["count"]:
        errors.append(f"帧数 {len(frames)}，预期 {profile['count']}")
    if not profile["lengths"]:
        raise ValueError("缺少定稿比例")
    walk = profile["mode"] == "side_walk"
    if profile["mode"] not in ("side_walk", "pose"):
        raise ValueError("未知动作类型")
    supports = set()
    lifted = set()
    if walk and (not profile["loop"] or profile["advance"] == 0):
        raise ValueError("侧走需要完整循环和非零步进")
    previous = frames[-1] if profile["loop"] else None
    for i, frame in enumerate(frames):
        points = frame["points"]
        if points.keys() != frames[0]["points"].keys():
            raise ValueError(f"帧 {i} 关节点集合不一致")

        def limit(label, value, low, high):
            if not low <= value <= high:
                errors.append(f"帧 {i} {label} {value:.2f}，要求 {low}..{high}")

        for name, (x, y) in points.items():
            if not (0 <= x < width and 0 <= y < height):
                errors.append(f"帧 {i} {name} 越界")
            if previous is not None:
                distance = math.dist(previous["points"][name], (x, y))
                limit(name + " 帧间位移", distance, 0, profile["max_step"])
        for first, second, low, high in profile["lengths"]:
            limit(first + "/" + second, math.dist(points[first], points[second]), low, high)
        if walk:
            for side in ("left", "right"):
                wrist = points[side + "_wrist"][1]
                tip = points[side + "_tip"][1]
                knee = points[side + "_knee"][1]
                limit(side + " 腕相对胯", wrist - points["hip"][1], *profile["wrist_y"])
                limit(side + " 指尖距膝", knee - tip, profile["knee_gap"], height)
                limit(side + " 鞋底", points[side + "_sole"][1], 0, profile["ground"])
            if frame["support"] not in ("left", "right"):
                errors.append(f"帧 {i} 缺支撑脚")
            else:
                side = frame["support"]
                supports.add(side)
                foot = side + "_sole"
                x, y = points[foot]
                limit(foot + " 触地", y, profile["ground"], profile["ground"])
                if previous and previous["support"] == side:
                    slip = x - previous["points"][foot][0] + profile["advance"]
                    limit(foot + " 滑步", abs(slip), 0, profile["slip"])
            for side in ("left", "right"):
                if points[side + "_sole"][1] < profile["ground"] - profile["min_lift"]:
                    lifted.add(side)
        previous = frame
    if walk and (len(supports) != 2 or len(lifted) != 2):
        errors.append("步行周期缺少左右交替支撑或抬脚")
    return errors


def require_valid(profile, clip):
    errors = check(profile, clip)
    if errors:
        raise ValueError("\n".join(errors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("clip", type=Path)
    args = parser.parse_args()
    try:
        require_valid(json.loads(args.profile.read_text(encoding="utf-8-sig")),
                      json.loads(args.clip.read_text(encoding="utf-8-sig")))
    except (KeyError, TypeError, ValueError, OSError) as error:
        parser.exit(1, f"基础动作未通过：{error}\n")
    print("基础动作数值检查通过，仍需复核实际播放。")
