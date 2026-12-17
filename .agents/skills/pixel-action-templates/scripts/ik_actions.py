"""Analytic 2-bone IK for original side-view template cards; FK remains available per arm."""

from __future__ import annotations
import json, math, inspect, copy
import numpy as np
from timing import resample, spread_ms
from PIL import Image
from nb3 import build_side2_mannequins as side
from nb3 import build_mannequin_library as ik
from frame_source import review_grid, animate, sheet
from model_store import token, shape, card_check, square_page
import supine_ik

NATIVE = ("walk", "run", "idle", "jump")
DEFAULT = {
    "bob": 0,
    "r_leg_fwd": -3.3,
    "l_leg_fwd": 3.4,
    "r_foot_lift": 0,
    "l_foot_lift": 0,
    "r_toe_pitch": 0,
    "l_toe_pitch": 0,
    "r_arm_swing": -24,
    "l_arm_swing": 26,
    "lean_deg": 1,
}
MODES = {
    "read": (
        "静立捧书，一臂托住书的下缘，另一只手的指尖依次落向书封、移至页角，然后收回。",
        [
            (0, 1, [5, -6], [7, -4]),
            (0.25, 2, [6, -4], [7, -3]),
            (0.5, 3, [8, -2], [7, -3]),
            (0, 1, [6, -5], [7, -4]),
        ],
    ),
    "palm": (
        "一臂始终托物，空手收至胸前，微微前倾伸掌，最后回到胸前。",
        [
            (0, 1, [4, -7], [6, -3]),
            (-0.8, -7, [3, -2], [6, -3]),
            (-1.1, 13, [9.5, 0], [5, -4]),
            (0, 3, [6, -4], [6, -3]),
        ],
    ),
    "channel": (
        "一臂低位托物，另一手向上举起，停顿蓄力后向前释放再收回。双脚扎稳，不跳起。",
        [
            (0, 1, [4, -6], [6, -4]),
            (-1, -5, [7, 3], [7, -3]),
            (0.45, 2, [8, 5], [7, -3]),
            (-0.9, 12, [9.4, 1], [6, -4]),
        ],
    ),
    "sweep": (
        "稍微屈膝收手，向后张开一臂，随转体把手带向前，另一臂稳定承托物品。",
        [
            (-0.2, 0, [4, -6], [7, -4]),
            (-1, -9, [-8, 1], [6, -5]),
            (-1.2, 10, [9, 2], [6, -4]),
            (-0.6, 5, [7, -5], [6, -3]),
        ],
    ),
}


def recipe(preset, hit_from=None):
    if preset == supine_ik.PRESET:
        return supine_ik.recipe(hit_from or "front")
    if hit_from is not None:
        raise ValueError("--hit-from 只适用于仰面倒地预设 death-supine。")
    if preset in NATIVE:
        return {
            "native": preset,
            "name": preset,
            "ms": [{"walk": 180, "run": 120, "idle": 225, "jump": 155}[preset]] * 4,
        }
    prompt, keys = MODES[preset]
    return {
        "name": preset,
        "prompt": prompt,
        "ms": [110, 135, 105, 130],
        "keys": [dict(bob=b, lean_deg=lean, r_hand_target=r, l_hand_target=l) for b, lean, r, l in keys],
    }


def solve_motion(cfg, count=None, cycle_ms=None):
    log = []
    if "native" in cfg and "keys" not in cfg:
        keys = side.build_cycles(lambda **params: params)[cfg["native"]]
        loop = cfg.get("loop", cfg["native"] != "jump")
    else:
        if not cfg.get("keys"):
            raise ValueError("至少需要一组姿势 keys。")
        keys = cfg["keys"]
        loop = cfg.get("loop", False)
    merged = [{**DEFAULT, **cfg.get("defaults", {}), **pose} for pose in keys]
    keys, ms, _ = resample(merged, count, loop, cfg.get("ms", 140), cycle_ms)
    accepted = set(inspect.signature(side.build_side2_frame).parameters) - {"joint_log"}
    frames = []
    for i, pose in enumerate(keys):
        values = {**DEFAULT, **cfg.get("defaults", {}), **pose}
        if values.keys() - accepted:
            raise ValueError("无效骨架参数 " + str(values.keys() - accepted))
        for k, value in values.items():
            if k.endswith("_target"):
                if np.shape(value) != (2,):
                    raise ValueError(k + " 应为 [前移, 上移]。")
            elif k.endswith("_side") and value not in (-1, 1):
                raise ValueError(k + " 应为 +1 或 -1。")
            elif not isinstance(value, (float, int)):
                raise ValueError("骨架参数应为数值。")
            if not np.isfinite(np.array(value, dtype=float)).all():
                raise ValueError("关节坐标无效。")
        if cfg.get("plant", cfg.get("native") == "walk"):
            floor = min(values["r_foot_lift"], values["l_foot_lift"])
            values["r_foot_lift"] -= floor
            values["l_foot_lift"] -= floor
        joints = {}
        im = side.build_side2_frame(**values, joint_log=joints)
        # Check the sagittal-plane lengths from actual joint positions, not from the requested pose.
        measured = {}
        alerts = []
        for label, letter in (("near", "r"), ("far", "l")):
            for group, parts in (
                ("leg", ["hip", "knee", "ankle"]),
                ("arm", ["shoulder", "elbow", "hand"]),
            ):
                coords = [joints[label + "_" + p][1:] for p in parts]
                lengths = [math.dist(coords[j], coords[j + 1]) for j in range(2)]
                measured[label + "_" + group] = lengths
                rest = side.CFG["hip_y"] + 1 - side.CFG["ankle_y0"]
                expected = (
                    [rest * 0.54, rest * 0.51]
                    if group == "leg"
                    else [side.CFG["upper_arm"], side.CFG["fore_arm"]]
                )
                if max(abs(x - y) for x, y in zip(lengths, expected)) > 1e-4:
                    raise ValueError(f"第 {i} 帧 {label} {group} 骨长异常，请检查目标点。")
            if joints.get(label + "_hand_error", 0) > 0.01:
                alerts.append(f"{label} 手部超出可达范围，已限幅")
            fwd = values[letter + "_leg_fwd"]
            target = [
                side.CFG["ankle_y0"] + values[letter + "_foot_lift"] + values.get("air_lift", 0),
                fwd,
            ]
            diff = math.dist(joints[label + "_ankle"][1:], target)
            joints[label + "_ankle_error"] = diff
            if diff > 0.01:
                alerts.append(f"{label} 脚部超出可达范围，已限幅")
        bbox = im.getbbox()
        if not bbox or min(bbox[:2]) <= 0 or max(bbox[2:]) >= 64:
            raise ValueError(f"第 {i} 帧触边，请调低 air_lift 或缩短位移。")
        log.append(
            dict(frame=i, targets=values, joints=joints, lengths=measured, bounds=bbox, alerts=alerts)
        )
        frames.append(im)
    return frames, log, ms


def project_cycle(spec, kind, count, cycle_ms):
    if kind not in ("walk", "run", "idle") or spec["view"] not in ik.PERSPECTIVES:
        raise ValueError("斜视与俯视支持待机、行走和跑步。")
    rig = ik.ARCHETYPES[spec["body"]]
    camera = ik.PERSPECTIVES[spec["view"]]
    direction, _, yaw = next(t for t in camera["dirs"] if t[1] == spec["direction"])
    n = 8 if count is None else count
    if not 1 <= n <= 4096:
        raise ValueError("帧数须在 1 至 4096 之间。")
    cells = [ik.build_frame(rig, camera["pitch_sin"], kind, 8 * i / n, direction, yaw) for i in range(n)]
    period = {"walk": 800, "idle": 1600, "run": 520}[kind] if cycle_ms is None else cycle_ms
    return cells, [], spread_ms(period, n)


def pack_page(cells, spec, path):
    cols = 4
    rows = spec["count"] // cols
    cells = cells + [cells[-1]] * (spec["count"] - len(cells))
    if spec["view"] == "side2" and spec["direction"] == "R" and spec["layout"] == "1x4":
        side.export_card_1x4(cells, str(path))
        return
    gw, gh = spec["grid"]
    board = Image.new("RGB", (gw, gh), "#ff00ff")
    for i, frame in enumerate(cells):
        col = i % 4
        row = i // 4
        left, top, right, bottom = frame.getbbox()
        w = right - left
        h = bottom - top
        x = spec["centers"][col] - frame.width // 2 + left
        y = spec["bases"][row] - spec["foot"] + top
        x = max(gw * col // 4 + 1, min(x, gw * (col + 1) // 4 - w - 1))
        y = max(gh * row // rows + 1, min(y, gh * (row + 1) // rows - h - 1))
        tile = frame.crop((left, top, right, bottom))
        board.paste(tile, (x, y), tile)
    board.resize(tuple(spec["output"]), Image.Resampling.NEAREST).save(path)


def generate(cfg, output, count=None, cycle_ms=None, spec=None):
    name = token(cfg["name"])
    cfg = copy.deepcopy(cfg)
    if count is None:
        count = cfg.get("targetFrames")
    if cycle_ms is None:
        cycle_ms = cfg.get("cycleMs")
    spec = spec or shape("side2")
    supine = cfg.get("rig") == supine_ik.PRESET
    if supine:
        if spec["view"] != "side2":
            raise ValueError("仰面倒地只支持横版左右朝向。")
        spec = square_page(spec)
        cfg["direction"] = spec["direction"]
        cells, log, ms = supine_ik.solve_motion(cfg, count, cycle_ms, spec["direction"])
        start_x = log[0]["joints"]["hips"][0]
        source = cfg.get("hitFrom", "front")
        spec["playback"] = dict(anchor="motion", loop=False, pivot=[start_x, spec["foot"]], hitFrom=source)
    elif spec["view"] == "side2":
        cells, log, ms = solve_motion(cfg, count, cycle_ms)
        if spec["direction"] == "L":
            cells = [im.transpose(Image.Transpose.FLIP_LEFT_RIGHT) for im in cells]
        if cfg.get("native") and not cfg.get("keys"):
            cfg["keys"] = side.build_cycles(lambda **kwargs: kwargs)[cfg["native"]]
            cfg["loop"] = cfg.get("loop", cfg["native"] != "jump")
    else:
        if "keys" in cfg:
            raise ValueError("自定义手部关键帧仅支持 side2。")
        cells, log, ms = project_cycle(spec, cfg.get("native"), count, cycle_ms)
    cfg["targetFrames"] = len(cells)
    cfg["cycleMs"] = sum(ms)
    n = spec["count"]
    dest = output / "cards"
    dest.mkdir(exist_ok=True, parents=True)
    instructions = [
        f"# {name} · {spec['view']} · {spec['body']}",
        "",
        cfg.get("prompt", "逐格保留伸手、弯膝、身体朝向与节奏。"),
        "按顺序播放，各帧毫秒数为 " + "、".join(map(str, ms)) + "。",
    ]
    pages = []
    for i in range(0, len(cells), n):
        batch = cells[i : i + n]
        suffix = "" if len(cells) <= n else f"_p{i//n+1:02d}"
        path = dest / f"ref2_{name}_{spec['direction']}_{spec['layout']}{suffix}.png"
        pack_page(batch, spec, path)
        card_check(path, spec)
        padding = f"，末尾 {n-len(batch)} 格占位" if len(batch) < n else ""
        instructions.append(f"- {path.name} 前 {len(batch)} 格有效{padding}。")
        pages.append(dict(card=path.name, valid=len(batch), padding=n - len(batch)))
    sheet(cells).save(output / "rig.png")
    review_grid(cells, output)
    if len(cells) <= 96:
        animate(cells, ms, output / "rig.gif", min(4, 320 // spec["cell"]), loop=not supine)
    (dest / "prompt.md").write_text("\n".join(instructions) + "\n", encoding="utf8")
    (output / "keyframes.json").write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf8"
    )
    report = {
        "spec": spec,
        "frames": len(cells),
        "frameMs": ms,
        "pages": pages,
        "skeleton": log,
        "cycleMs": sum(ms),
        "uniquePoses": len(set(f.tobytes() for f in cells)),
        "poseBounds": [list(f.getbbox()) for f in cells],
        "alerts": {str(r["frame"]): r["alerts"] for r in log if r["alerts"]},
    }
    if supine:
        label = "背后受击-回望仰倒" if source == "rear" else "正面受击-后仰"
        report["variant"] = f"{label}-{len(cells)}帧-横版{spec['cell']}"
        report["jointSpace"] = "cell-xy"
        if source == "rear" and len(log) >= 3:
            report["lookFrame"] = min(range(len(log)), key=lambda i: log[i]["targets"]["gaze"])
    (output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return report
