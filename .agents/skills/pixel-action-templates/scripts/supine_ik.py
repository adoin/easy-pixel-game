"""Side-view supine collapse. Screen coordinates in a fixed 64 px cell, Y down."""

from __future__ import annotations

import math
import numpy as np
from PIL import Image, ImageDraw
from nb3 import build_mannequin_library as art
from nb3.build_side2_mannequins import CFG
from nb3.planar_ik import solve
from timing import resample, normalized_ms

PRESET = "death-supine"
HEAD_RADIUS = (14.1, CFG["head_ry"])
GROUND = 59
PROMPT = (
    "正面受击，重心向身后移，双膝失力，后仰倒下。臀部先触地，随后肩背、后脑依次落地，"
    "双脚因惯性短暂抬起，再先后落下。手臂向身侧松落，双腿自然伸开，脚尖朝上略向外偏。"
    "最后闭眼仰卧，脸和胸口朝天，后脑、背部与脚跟贴地，头在起始朝向的反侧。"
    "全程同一人物，两臂两手两腿，浅色为近侧，深色为远侧。遮挡的肢体自然藏在身体后方。"
    "保持固定机位和共同地面，保留格内水平位移，不翻身、不蜷缩、不用手撑起身体。"
    "一次播放，停在末帧。"
)
# ms, hips, back tilt, neck tilt, face pitch, eyelid openness,
# near/far heel (x, lift, toe pitch), near/far hand relative to its own shoulder.
KEYS = (
    (70, (45, 46.6), 0, 0, 0, 1, (41.3, 0, 0), (49.3, 0, 0), (-4.1, 8.3), (5.6, 7.2)),
    (70, (45, 46.85), 8, 5, 9, 1, (41.3, 0, 0), (49.3, 0, 0), (-5.4, 7.6), (7.5, 5.5)),
    (60, (44.5, 47.24), 15, 12, 17, 0.86, (41.3, 0, 0), (49.3, 0, 5), (-6.5, 6.6), (8.8, 3.1)),
    (60, (43.5, 48.0), 24, 21, 25, 0.65, (41.3, 0, 3), (49.3, 0, 12), (-6.8, 6.25), (9.4, 0.6)),
    (50, (42.2, 49.4), 36, 32, 35, 0.32, (41.5, 0, 9), (50.4, 0, 20), (-5.1, 7.6), (9, -2.7)),
    (50, (41.4, 51.8), 51, 45, 47, 0, (43.5, 0, 20), (52.3, 1.2, 36), (-1.2, 8.2), (8.2, -4.7)),
    (40, (41.7, 55.2), 68, 51, 60, 0, (46.6, 0, 36), (53.3, 4.5, 52), (5.7, 2.9), (7.35, -5.95)),
    (40, (42.2, 55.25), 80, 59.6, 83, 0, (49.3, 1.1, 54), (53.7, 7.9, 73), (8.45, 0.05), (7.25, -6.0)),
    (60, (42.6, 55.25), 78, 54, 78, 0, (50.95, 1.8, 68), (54.95, 6.3, 77), (8.6, -0.65), (7.95, -4.5)),
    (70, (42.8, 55.25), 80, 61, 83, 0, (52.0, 0.4, 78), (56, 4.8, 79), (8.9, 0.7), (8.7, -3.5)),
    (80, (42.9, 55.25), 80, 61, 88, 0, (52.72, 0, 82), (56.64, 3.65, 75), (9.2, 1.15), (9.0, -2.2)),
    (350, (43, 55.25), 80, 61, 90, 0, (53, 0, 76), (56.85, 3.3, 67), (9.3, 1.5), (9.1, -1.6)),
)


FIELDS = ("hips", "back", "neck", "face", "eyes", "near_foot", "far_foot", "near_hand", "far_hand")


REAR_PROMPT = (
    "背后受击，冲击来自开场朝向的正后方。先向前踉跄，肩膀一缩，视线抢先转向身后。随后头从正面转到另一侧，"
    "眼睛睁开，越过肩膀盯住来处，停一拍。胸口和腰胯依次转过去，支撑脚在原地转动，另一脚调整站位。"
    "此时才双膝失力，向转身后的背侧仰倒。臀部、肩背、后脑相继落地，双手和双腿自然松开。"
    "末帧闭眼，脸与胸口朝天，头落在开场面朝的那一端，脚朝来处。"
    "浅灰和深灰分别跟踪开场的近侧和远侧手脚，转身时同一条手臂的颜色始终不变，持物跟着原手。"
    "保持一个人、一张脸、两臂两手两腿。镜头与地面固定，不出现攻击者，不突然翻面，不坐起或蜷缩。"
    "单次播放，停在末帧。"
)
# Gaze is a lateral eye offset on the moving head. The last two values track
# chest and pelvis yaw independently from +1 (right) through 0 (front) to -1 (left).
# fmt: off
TURN = (
    (70, (19, 46.6), 0, 0, 0, 1, (15.3, 0, 0), (23.3, 0, 0), (-4.1, 8.3), (5.6, 7.2), 2.3, 1, 1),
    (60, (19.95, 47.7), -12, -14, -16, 0.5, (15.3, 0, 0), (23.3, 0, 0), (-6.6, 6.6), (7.6, 4.7), 3.5, 1, 1),
    (60, (21.45, 49), -18, -17, -18, 0.83, (16.3, 1.45, 0), (23.3, 0, 0), (-7.6, 5.35), (8.65, 3.1), 1.8, 0.98, 1),
    (60, (21.6, 48.65), -12, -3, -6, 1, (16.7, 1.7, 3), (23.3, 0, 0), (-5.9, 6.7), (8.25, 4.3), -2.0, 0.68, 0.97),
    (90, (20.8, 47.9), -4, 8, 2, 1, (16.1, 0.55, 3), (23.3, 0, 0), (-4.5, 6.9), (6.15, 6.4), -6.3, -0.08, 0.47),
    (180, (20.65, 47.1), 3, 6, 5, 1.15, (15.6, 0, 0), (23.3, 0, 0), (-6.65, 4.3), (5.55, 6.4), -7.15, -0.82, -0.36),
    (80, (20.15, 47.4), -4, 0, 1, 1, (15.6, 0, 0), (23.6, 0.6, 0), (-8.1, 3.3), (5.35, 7.4), -5.9, -1, -0.91),
    (60, (20.35, 48), -20, -14, -16, 0.72, (15.6, 0, 7), (22.7, 0, 0), (-9.1, 0.05), (6.65, 6.4), -3.9, -1, -1),
    (50, (21.3, 49.5), -33, -28, -32, 0.28, (13.2, 0, 25), (22.7, 0, 10), (-8.75, -2.3), (5.7, 7.25), -2.75, -1, -1),
)
# fmt: on
TURN_FIELDS = ("gaze", "shoulder_yaw", "pelvis_yaw")


# After the end poses, retain the look, impact, stagger, descent and pivot first.
SPARSE_TURN = (5, 11, 2, 9, 7, 4, 13, 6, 8, 3, 1, 10, 12, 14)


def _turn_keys():
    """Track the same two anatomical sides through the turn, even at occlusion."""
    rows = list(TURN)
    for ms, hip, back, neck, face, eyes, rear, front, trailing, leading in KEYS[5:]:
        # Reuse the ground contacts of the fall in the new local basis.
        rows.append(
            (
                ms,
                (CFG["cell"] - hip[0], hip[1]),
                -back,
                -neck,
                -face,
                eyes,
                (CFG["cell"] - front[0], *front[1:]),
                (CFG["cell"] - rear[0], *rear[1:]),
                (-leading[0], leading[1]),
                (-trailing[0], trailing[1]),
                -2.3,
                -1,
                -1,
            )
        )
    return rows


def recipe(hit_from="front"):
    if hit_from not in ("front", "rear"):
        raise ValueError("请指定相对角色起始朝向的伤害来源 front 或 rear。")
    rear = hit_from == "rear"
    rows = _turn_keys() if rear else KEYS
    names = FIELDS + TURN_FIELDS if rear else FIELDS
    cfg = dict(
        name="倒地身亡",
        rig=PRESET,
        hitFrom=hit_from,
        prompt=REAR_PROMPT if rear else PROMPT,
        loop=False,
        impactKey=11 if rear else 7,
        ms=[row[0] for row in rows],
        keys=[dict(zip(names, row[1:])) for row in rows],
    )
    if rear:
        cfg.update(staggerKey=2, lookKey=5, releaseKey=6, keyPriority=list(SPARSE_TURN))
    return cfg


def tilt(degrees):
    a = math.radians(degrees)
    return np.array([math.sin(a), math.cos(a)])


def pose(key, ground=GROUND, *, depths=None):
    """Solve IK against the ground, with an independent neck hinge for the large head."""
    hip = np.array(key["hips"], float)
    axis = tilt(key["back"])
    shoulder = hip - axis * (CFG["sh_y"] - CFG["hip_y"])
    spine = shoulder - hip
    head_axis = tilt(key["face"])
    rx, ry = HEAD_RADIUS
    head_radius = math.hypot(rx * head_axis[0], ry * head_axis[1])
    neck_length = CFG["head_y"] - CFG["sh_y"]
    drop = np.clip((shoulder[1] - ground + head_radius) / neck_length, -1, 1)
    neck = math.copysign(min(abs(key["neck"]), math.degrees(math.acos(drop))), key["neck"])
    head = shoulder - tilt(neck) * neck_length
    points = dict(
        head=head, chest=hip + 0.83 * spine, waist=hip + 0.28 * spine, hips=hip, shoulders=shoulder
    )
    leg = CFG["hip_y"] + 1 - CFG["ankle_y0"]
    lengths = {}
    errors = {}
    arms = key.get("shoulder_yaw", 1.0)
    legs = key.get("pelvis_yaw", 1.0)
    for part, side in (("near", -1), ("far", 1)):
        # The apparent shoulder/hip span expands during the turn. The original
        # near arm becomes the far one. Do not swap the two IK targets.
        leg_rise = axis[0] * legs
        arm_rise = axis[0] * arms
        root = hip + np.array(
            [
                side * (1.2 + 0.72 * leg_rise + 1.35 * (1 - legs**2)),
                (-0.615 - side * 1.335 * legs) * leg_rise,
            ]
        )
        sh = shoulder + np.array(
            [
                side * (1.8 + 3.8 * (1 - arms**2)),
                (-1.325 - side * 2.425 * arms) * arm_rise,
            ]
        )
        x, lift, pitch = key[part + "_foot"]
        heel = np.array([x, ground - CFG["foot_r"] - lift])
        wrist = sh + key[part + "_hand"]
        wrist[1] = min(wrist[1], ground - CFG["hand_r"])
        for a, b, c, start, goal, bones, bend in (
            ("hip", "knee", "ankle", root, heel, (leg * 0.54, leg * 0.51), -1),
            ("shoulder", "elbow", "hand", sh, wrist, (CFG["upper_arm"], CFG["fore_arm"]), 1),
        ):
            delta = goal - start
            hint = start + bend * np.array([-delta[1], delta[0]])
            middle, end, error = solve(start, goal, *bones, hint)
            # Rotate the hinge around the start-to-end axis in 3D. Passing
            # through a frontal view cannot flip the elbow or shorten a bone.
            yaw = legs if b == "knee" else arms
            end, middle = np.array(end), np.array(middle)
            line = end - start
            base = start + line * (np.dot(middle - start, line) / np.dot(line, line))
            offset = middle - base
            depth = -bend * math.sqrt(max(0, 1 - yaw * yaw)) * np.linalg.norm(offset)
            if yaw != 1:
                middle = base + offset * yaw
            chain = [start, middle, end]
            for joint, p in zip((a, b, c), chain):
                points[part + "_" + joint] = p
            if depths is not None:
                depths[part + "_" + b] = float(depth)
            measured = [math.hypot(math.dist(u, v), depth) for u, v in zip(chain, chain[1:])]
            if max(abs(x - y) for x, y in zip(bones, measured)) > 1e-5:
                raise ValueError("倒地时骨长异常。")
            lengths[part + ("_leg" if b == "knee" else "_arm")] = measured
            errors[part + "_" + c] = error
        toe = CFG["toe_len"] * tilt(pitch + 90)
        if depths is not None:
            depths[part + "_toe"] = float(toe[0] * math.sqrt(max(0, 1 - legs * legs)))
        toe[0] *= legs
        points[part + "_toe"] = points[part + "_ankle"] + toe
    return points, lengths, errors


def draw(key, p, ground=GROUND, *, depths=None):
    """Rasterize the articulated mannequin, preserving the native side-view palette."""
    size = CFG["cell"]
    cv = art.PixelZCanvas(size, ground, 0)
    near, mid, far = art.COL_RIGHT, art.COL_MID, art.COL_LEFT

    def pt(name, depth):
        x, y = p[name]
        return (x - size / 2, ground - y, depth + (depths or {}).get(name, 0))

    def bone(start, end, r, s, depth, pid, color):
        cv.draw_capsule(pt(start, depth), pt(end, depth), r, s, 0, pid, color, steps=8)

    bone("hips", "waist", 3.7, 4.2, 0, art.PID_WAIST, mid)
    bone("chest", "shoulders", 5.22, 4, 0, art.PID_CHEST, near)
    bone("shoulders", "head", 3.25, 2.9, -0.1, art.PID_NECK, mid)
    for side, depth, color, arm, leg in (
        ("far_", -1, far, art.PID_L_ARM, art.PID_L_LEG),
        ("near_", 1, near, art.PID_R_ARM, art.PID_R_LEG),
    ):
        hip_z = depth * 1.7 * key.get("pelvis_yaw", 1)
        arm_z = depth * 9.25 * key.get("shoulder_yaw", 1)
        bone(side + "hip", side + "knee", 2.35, 2.05, hip_z, leg, color)
        bone(side + "knee", side + "ankle", 2.05, 1.9, hip_z, leg, color)
        bone(side + "ankle", side + "toe", 2.0, 1.88, hip_z, leg, color)
        bone(side + "shoulder", side + "elbow", 1.75, 1.65, arm_z, arm, color)
        bone(side + "elbow", side + "hand", 1.65, 1.75, arm_z, arm, color)
        cv.draw_ellipsoid(pt(side + "hand", arm_z), 3, 2.85, 3, 0, arm, color)

    # Local face axes turn with the head, so the eyes cannot slip onto a passing arm.
    yy, xx = np.mgrid[:size, :size] + 0.5
    x, y = xx - p["head"][0], yy - p["head"][1]
    s, c = tilt(key["face"])
    u, v = x * c - y * s, x * s + y * c
    ellipse = (u / HEAD_RADIUS[0]) ** 2 + (v / HEAD_RADIUS[1]) ** 2
    z = CFG["head_rz"] * np.sqrt(np.maximum(0, 1 - ellipse)) + 0.55
    mask = (ellipse <= 1) & (z > cv.zbuf)
    cv.cbuf[mask], cv.pbuf[mask], cv.zbuf[mask] = mid, art.PID_HEAD, z[mask]
    pixels = np.array(cv.finalize_pixel_art(1, None, 0, dict(CFG, eye_rel={})))
    image = Image.fromarray(pixels)
    pencil = ImageDraw.Draw(image)
    gaze = key.get("gaze", 2.3)
    for off in (-4, 4):
        centre = gaze + 3.6 * s + off * (1 - 0.068 * max(0, abs(gaze) - 2.3))
        if key["eyes"] <= 0.4:
            arc = [(-2, 0), (-1, 1), (1, 1), (2, 0)]
            ix, iy = p["head"] + [centre * c + 3.1 * s, -centre * s + 3.1 * c]
            eyelid = [
                (math.floor(ix) + round(a * c + b * s), math.floor(iy) + round(-a * s + b * c))
                for a, b in arc
            ]
            pencil.line(eyelid, fill=art.COL_OUTLINE)
        elif "gaze" in key:
            # Subpixel-rotating a three-pixel eye makes a flickering cross.
            # Turn its centre with the skull and quantize the eyelid aperture.
            ix, iy = p["head"] + [centre * c + 3.4 * s, -centre * s + 3.4 * c]
            width = 2 if abs(gaze) > 5 and off * gaze > 0 else 3
            height = max(2, round(4 * key["eyes"]))
            left, top = round(ix - width / 2), round(iy - height / 2)
            for py in range(top, top + height):
                for px in range(left, left + width):
                    if 0 <= px < size and 0 <= py < size and mask[py, px]:
                        image.putpixel((px, py), art.COL_OUTLINE)
        else:
            eye = (abs(u - centre) <= 1.5) & (abs(v - 3.4) < max(0.75, 2 * key["eyes"]))
            for y, x in zip(*np.nonzero(mask & eye)):
                image.putpixel((int(x), int(y)), art.COL_OUTLINE)
    return image


def solve_motion(cfg, count=None, cycle_ms=None, direction="R"):
    if cfg.get("hitFrom", "front") not in ("front", "rear"):
        raise ValueError("伤害来源应为 front 或 rear。")
    if cfg.get("loop"):
        raise ValueError("仰面倒地是单次动作，末帧停住，请关闭循环。")
    if count is not None and count < 2:
        raise ValueError("仰面倒地至少需要站立和落地两帧。")
    original = cfg["keys"]
    if len(original) < 2:
        raise ValueError("仰面倒地缺少起始或终止姿势。")
    for row in original:
        if cfg.get("hitFrom") == "rear" or any(k in row for k in TURN_FIELDS):
            for name, limit in zip(TURN_FIELDS, (8, 1, 1)):
                value = row.get(name)
                if type(value) not in (int, float) or not -limit <= value <= limit:
                    raise ValueError(f"回望动作的 {name} 必须在 {-limit} 到 {limit} 之间。")
        for field, example in zip(FIELDS, KEYS[0][1:]):
            if (
                field not in row
                or np.shape(row[field]) != np.shape(example)
                or not np.isfinite(np.asarray(row[field], dtype=float)).all()
            ):
                raise ValueError(f"仰面倒地的 {field} 参数无效。")
    times = normalized_ms(cfg["ms"], len(original))
    # Short versions must still tell the story. Keep the reaction and the look
    # instead of letting a uniform sample skip the turn or the landing.
    landmarks = [cfg[k] for k in ("staggerKey", "lookKey", "releaseKey", "impactKey") if k in cfg]
    if any(type(i) is not int or not 0 < i < len(original) - 1 for i in landmarks):
        raise ValueError("关键姿势索引应在首尾之间。")
    priority = cfg.get("keyPriority")
    if priority is not None and count is not None and count < len(original):
        if (
            not isinstance(priority, list)
            or any(type(i) is not int for i in priority)
            or sorted(priority) != list(range(1, len(original) - 1))
        ):
            raise ValueError("keyPriority 需要按保留优先级列出首尾之间的全部关键帧。")
        chosen = [0, *sorted(priority[: count - 2]), len(original) - 1]
        times = [sum(times[i:j]) for i, j in zip(chosen, chosen[1:] + [len(original)])]
        original = [original[i] for i in chosen]
    keys, ms, _ = resample(original, count, False, times, cycle_ms)
    if len(keys) == len(original) and cycle_ms is not None and cycle_ms != sum(times):
        # Preserve the short impact and the final hold even when the whole clip is retimed.
        cuts = [0]
        for t in np.cumsum(times)[:-1]:
            latest = cycle_ms - (len(times) - len(cuts))
            cuts.append(min(latest, max(cuts[-1] + 1, round(cycle_ms * int(t) / sum(times)))))
        ms = [b - a for a, b in zip(cuts, cuts[1:] + [cycle_ms])]
    # For higher frame counts, preserve the timing of authored beats exactly.
    if len(keys) > 2 and len(keys) != len(original):
        for at in landmarks:
            fraction = sum(times[:at]) / sum(times[:-1])
            index = min(len(keys) - 2, max(1, round(fraction * (len(keys) - 1))))
            delta = round(sum(ms[:-1]) * fraction) - sum(ms[:index])
            delta = min(ms[index] - 1, max(1 - ms[index - 1], delta))
            ms[index - 1] += delta
            ms[index] -= delta
            keys[index] = original[at]
    cells, log = [], []
    for i, key in enumerate(keys):
        depths = {}
        p, lengths, errors = pose(key, depths=depths)
        im = draw(key, p, depths=depths)
        if direction == "L":
            im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            p = {k: np.array([CFG["cell"] - xy[0], xy[1]]) for k, xy in p.items()}
        bbox = im.getbbox()
        if not bbox or min(bbox[:2]) <= 0 or max(bbox[2:]) >= CFG["cell"]:
            raise ValueError(f"第 {i+1} 帧倒地姿势触边。")
        if bbox[3] != GROUND + 1:
            raise ValueError(f"第 {i+1} 帧的接地高度异常。")
        alerts = [name + " 超出可达范围" for name, value in errors.items() if value > 0.01]
        joints = {k: v.tolist() for k, v in p.items()}
        log.append(
            dict(
                frame=i,
                targets=key,
                joints=joints,
                hingeDepths=depths,
                lengths=lengths,
                bounds=bbox,
                alerts=alerts,
            )
        )
        cells.append(im)
    return cells, log, ms
