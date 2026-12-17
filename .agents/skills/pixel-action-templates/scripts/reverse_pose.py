"""Pose estimation and articulated four-tone rendering; no external model or network."""

from __future__ import annotations
from pathlib import Path
import json, math
import numpy as np
from PIL import Image, ImageDraw
from nb3 import build_mannequin_library as ik
from nb3.planar_ik import solve
from model_store import shape, KEY, card_check, token
from frame_source import review_grid, sheet, animate, png64

FAR = ik.COL_LEFT
MID = ik.COL_MID
NEAR = ik.COL_RIGHT
EDGE = ik.COL_OUTLINE
LINKS = [("head", "chest"), ("chest", "hips")]
for side in ("far", "near"):
    for names in (["chest", "shoulder", "elbow", "hand"], ["hips", "knee", "ankle", "toe"]):
        parts = [names[0]] + [side + "_" + k for k in names[1:]]
        LINKS.extend(zip(parts, parts[1:]))
NAMES = sorted(set(name for pair in LINKS for name in pair))
RATIO = {
    "chibi_32": 0.238,
    "cozy_48": 0.202,
    "studio_64": 0.174,
    "heroic_128": 0.135,
    "side_chibi_64": 0.232,
}


def _main_mass(image):
    """Select the largest alpha component for fitting; isolated sparks should not set limb positions."""
    factor = min(1.0, 208.0 / max(image.size))
    alpha = image.getchannel("A")
    if factor != 1:
        alpha = alpha.resize(tuple(max(1, round(a * factor)) for a in image.size), Image.Resampling.BOX)
    mask = np.asarray(alpha) > 80
    h, w = mask.shape
    work = np.pad(mask, 1)
    groups = []
    for y, x in zip(*np.nonzero(work)):
        if not work[y, x]:
            continue
        todo = [(int(y), int(x))]
        work[y, x] = False
        part = []
        while todo:
            yy, xx = todo.pop()
            part.append((yy - 1, xx - 1))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if work[yy + dy, xx + dx]:
                        work[yy + dy, xx + dx] = False
                        todo.append((yy + dy, xx + dx))
        groups.append(part)
    if not groups:
        raise ValueError("无法从空白帧估计姿势。")
    part = max(groups, key=len)
    if len(part) < 12:
        raise ValueError("人物占用像素过少，无法推算姿势。")
    ys, xs = map(np.array, zip(*part))
    core = np.zeros_like(mask)
    core[ys, xs] = True
    # Depth from the boundary separates broad regions from thin carried objects.
    dist = np.zeros_like(mask, dtype=np.float32)
    smaller = core.copy()
    while smaller.any():
        dist += smaller
        layer = np.pad(smaller, 1)
        smaller = (
            layer[1:-1, 1:-1] & layer[:-2, 1:-1] & layer[2:, 1:-1] & layer[1:-1, :-2] & layer[1:-1, 2:]
        )
    return (
        (xs + 0.5) / factor,
        (ys + 0.5) / factor,
        dist[ys, xs] / factor,
        round(1 - len(part) / max(mask.sum(), 1), 3),
    )


def _centre(x, y, weights):
    return np.array([np.average(x, weights=weights), np.average(y, weights=weights)], float)


def _knee(hip, ankle, sign, leg):
    # Upstream two-bone solver uses upward +Y, forward +Z.
    dist = float(np.linalg.norm(ankle - hip))
    length = max(dist * 1.007, min(leg, dist * 1.22))
    p = (0.0, -float(hip[1]), float(hip[0]) * sign)
    q = (0.0, -float(ankle[1]), float(ankle[0]) * sign)
    k, _ = ik.solve_2bone_ik_yz(p, q, length * 0.515, length * 0.485)
    return np.array([k[2] * sign, -k[1]])


def _hand_regions(frame, h, swatch="auto"):
    """Optional colour prior for small sprite hands. It never colours the output."""
    if swatch == "none":
        return []
    from PIL import ImageColor

    factor = min(1.0, 240.0 / max(frame.size))
    img = (
        frame
        if factor == 1
        else frame.resize(
            (round(frame.width * factor), round(frame.height * factor)), Image.Resampling.BOX
        )
    )
    a = np.asarray(img).astype(np.int16)
    r, g, b, alpha = a.transpose(2, 0, 1)
    if swatch == "auto":
        mask = (
            (r >= 222)
            & (g >= 137)
            & (b >= 88)
            & (r - g >= 12)
            & (g - b >= 18)
            & (r - b >= 40)
            & (r - b <= 145)
        )
    else:
        target = np.array(ImageColor.getrgb(swatch)[:3])
        mask = np.linalg.norm(a[:, :, :3] - target, axis=2) < 55
    work = np.pad(mask & (alpha > 144), 1)
    clusters = []
    for y, x in zip(*np.nonzero(work)):
        if not work[y, x]:
            continue
        todo = [(int(y), int(x))]
        work[y, x] = False
        group = []
        while todo:
            yy, xx = todo.pop()
            group.append((xx - 0.5, yy - 0.5))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if work[yy + dy, xx + dx]:
                        work[yy + dy, xx + dx] = False
                        todo.append((yy + dy, xx + dx))
        area = len(group) / (h * factor) ** 2
        if 0.0012 <= area < 0.049:
            clusters.append((area, np.mean(group, axis=0) / factor))
    return sorted(clusters, key=lambda t: -t[0])


def _pose(mass, height, radius, spec, cycle, index, count, patches, lead):
    xs, ys, d, missed = mass
    h = float(height)
    r = radius
    top = ys.min()
    bottom = ys.max()
    extent = bottom - top + 1
    lying = extent < 0.68 * h and np.ptp(xs) > 1.2 * extent
    face = -1 if spec["direction"] in {"L", "W", "NW", "SW"} else 1
    issues = []
    if missed > 0.04:
        issues.append("忽略了分离的小块，请核对手脚与特效。")
    # An upright torso may have props higher than the head: use a soft upper-body prior.
    if lying:
        # The rounded mass of the head usually survives a fall better than the guessed facing.
        weight = np.ones_like(xs)
        if patches and patches[0][0] > 0.006:
            face_point = patches[0][1]
            weight += 3.2 * np.exp(
                -((xs - face_point[0]) ** 2 + (ys - face_point[1]) ** 2) / (0.27 * h) ** 2
            )
        issues.append("横卧帧，检查头脚方向和关节。")
    else:
        weight = np.exp(-(((ys - (top + r)) / (h * 0.24)) ** 2))
    scores = d**2.3 * weight
    best = np.argmax(scores)
    near = ((xs - xs[best]) ** 2 + (ys - ys[best]) ** 2) < (r * 0.98) ** 2
    head = _centre(xs[near], ys[near], scores[near])
    if not lying:
        # Centre broad heads in their local band, not in a raised hand or staff.
        match = (abs(ys - head[1]) < r * 0.65) & (abs(xs - head[0]) < r * 1.45) & (d > h * 0.045)
        if match.any():
            head[0] = 0.5 * head[0] + 0.5 * np.median(xs[match])
        head[1] = max(top + r * 0.87, head[1])
    depth = d >= max(1, h * 0.021)
    if not depth.any():
        depth = d > 0
    # Estimate the projected spine from the dense region below the head.
    if lying:
        sign = 1 if head[0] < np.median(xs) else -1
        vec = np.array([sign, 0.12])
    else:
        torso = (ys > head[1] + r * 0.9) & (ys < head[1] + h * 0.49) & depth
        center = np.median(xs[torso]) if torso.any() else head[0]
        lean = np.clip((center - head[0]) / (h * 0.36), -0.60, 0.60)
        vec = np.array([lean, 1.0])
    ey = vec / np.linalg.norm(vec)
    ex = np.array([ey[1], -ey[0]])
    u = (xs - head[0]) * ex[0] + (ys - head[1]) * ex[1]
    v = (xs - head[0]) * ey[0] + (ys - head[1]) * ey[1]

    def place(p):
        return np.round(head + ex * p[0] + ey * p[1], 2).tolist()

    span = np.clip(np.percentile(v, 99.6), h * 0.47, h * 0.91)
    chest_v = min(r * 0.98 + 0.071 * h, span * 0.61)
    pelvis_v = min(chest_v + h * (0.167 if r / h > 0.20 else 0.205), span * 0.75)
    torso = (v > chest_v - 0.035 * h) & (v < pelvis_v + 0.02 * h) & depth
    center = np.clip(float(np.median(u[torso])) if torso.any() else 0, -0.075 * h, 0.075 * h)
    chest = np.array([center * 0.6, chest_v])
    hips = np.array([center, pelvis_v])
    # When the torso leans, the feet still share a world-space floor.
    ankle_band = (ys >= bottom - h * 0.158) & (d >= max(1, h * 0.015))
    use_foot = not lying and ankle_band.any()
    if use_foot:
        a1, a2 = np.percentile(xs[ankle_band], [9, 91])
        for _ in range(5):
            split = (a1 + a2) * 0.5
            left = ankle_band & (xs < split)
            right = ankle_band & (xs >= split)
            if left.any() and right.any():
                a1, a2 = xs[left].mean(), xs[right].mean()
        centre_delta = split - (head + hips[0] * ex + hips[1] * ey)[0]
        correction = ex * np.clip(centre_delta * 0.58, -h * 0.13, h * 0.13)
        hips += correction
        chest += correction * 0.35
    p = {"head": np.round(head, 2).tolist(), "chest": place(chest), "hips": place(hips)}
    low = (v >= pelvis_v + 0.36 * (span - pelvis_v)) & depth
    if not low.any():
        low = v > pelvis_v
    div = hips[0]
    if np.any(low):
        a, b = np.percentile(u[low], [10, 90])
        for _ in range(6):
            div = (a + b) * 0.5
            left = low & (u < div)
            right = low & ~left
            if left.any() and right.any():
                a, b = u[left].mean(), u[right].mean()
        if b - a < h * 0.09:
            issues.append("双足靠近或互相遮挡，请检查支撑脚。")
    switch = cycle in ("walk", "run") and ((index >= count / 2) != (lead == "near"))
    hand_targets = []
    for area, pos in patches:
        rel = pos - head
        local = np.array([rel @ ex, rel @ ey])
        if np.linalg.norm(rel) < r * 1.06:
            continue
        if local[1] > pelvis_v + 0.12 * h or np.linalg.norm(local - chest) > h * 0.55:
            continue
        if area > 0.016:
            continue
        if local[1] > pelvis_v + 0.04 * h and abs(local[0] - hips[0]) < 0.148 * h and not lying:
            continue
        hand_targets.append((area, local))
    hands = {}
    if len(hand_targets) >= 2:
        chosen = sorted(hand_targets[:2], key=lambda t: t[1][0] * face)
        hands["near"] = chosen[0][1]
        hands["far"] = chosen[1][1]
    elif hand_targets:
        target = hand_targets[0][1]
        hands["far" if target[0] * face > center * face else "near"] = target
    if len(hands) < 2:
        issues.append("手部由轮廓估计，请排除道具、披风或遮挡影响。")
    for s, base_sign in [("far", 1), ("near", -1)]:
        leg_sign = base_sign * face * (-1 if switch else 1)
        foot = low & ((u - div) * leg_sign >= 0)
        if foot.any():
            floor = np.percentile(v[foot], 99) + 0.7
            end = foot & (v > floor - h * 0.084)
            ax = np.median(u[end]) - face * h * 0.022 if end.any() else center + h * 0.08 * leg_sign
            ax = float(np.clip(ax, center - 0.206 * h, center + 0.206 * h))
        else:
            floor = span
            ax = center + leg_sign * h * 0.082
            issues.append("一只脚不可见，使用估计位置。")
        ankle = np.array([ax, floor - 0.035 * h])
        if use_foot:
            foot_mask = ankle_band & ((xs - split) * leg_sign >= 0)
            if foot_mask.any():
                end_y = np.percentile(ys[foot_mask], 99.6)
                tips = foot_mask & (ys >= end_y - h * 0.082)
                end_x = float(np.median(xs[tips])) - face * h * 0.023
                delta = np.array([end_x, end_y - h * 0.028]) - head
                ankle = np.array([delta @ ex, delta @ ey])
        hip = hips + np.array([leg_sign * h * 0.043, 0.0])
        knee = _knee(hip, ankle, face, max(0.19 * h, span - pelvis_v - 0.03 * h))
        toe = ankle + np.array([face * 0.066 * h, 0.004 * h])
        p[s + "_ankle"] = place(ankle)
        p[s + "_knee"] = place(knee)
        p[s + "_toe"] = place(toe)
        arm_sign = -leg_sign if cycle in ("walk", "run") else base_sign * face
        sh = chest + np.array([arm_sign * h * 0.058, -h * 0.017])
        au = (u - sh[0]) * arm_sign
        av = v - sh[1]
        length = np.hypot(au, av)
        visible = (
            (au > 0)
            & (length > h * 0.088)
            & (length < h * 0.34)
            & (av > -0.226 * h)
            & (av < h * 0.27)
            & (d >= max(0.8, h * 0.017))
        )
        visible &= (np.hypot(u, v) > r * 1.03) & ((abs(u - center) > h * 0.09) | (av > 0))
        if s in hands:
            hand = hands[s]
        elif visible.any():
            # Outward reach plus weak preference for connected, rounded hand regions.
            score = (
                au
                - 0.20 * abs(av - 0.07 * h)
                - 0.39 * abs(length - 0.205 * h)
                + np.minimum(d, 0.045 * h) * 0.9
            )
            idx = int(np.argmax(np.where(visible, score, -np.inf)))
            circ = visible & (np.hypot(u - u[idx], v - v[idx]) < 0.063 * h)
            hand = np.array([np.average(u[circ], weights=d[circ]), np.average(v[circ], weights=d[circ])])
        else:
            hand = sh + np.array([arm_sign * 0.074 * h, h * 0.151])
            issues.append("手臂受遮挡，使用估计位置。")
        delta = hand - sh
        reach = np.linalg.norm(delta)
        if reach > h * 0.275:
            hand = sh + delta * (h * 0.275 / reach)
        elbow = sh * 0.5 + hand * 0.5 + np.array([arm_sign * h * 0.018, h * 0.033])
        p[s + "_shoulder"] = place(sh)
        p[s + "_elbow"] = place(elbow)
        p[s + "_hand"] = place(hand)
    return p, list(dict.fromkeys(issues))


def estimate(
    frames,
    ms,
    names,
    selected,
    spec,
    cycle,
    description,
    mode="mannequin",
    height=None,
    swatch="auto",
    motion="other",
    lead="far",
):
    masses = [_main_mass(im) for im in frames]
    heights = [float(np.ptp(m[1])) + 1 for m in masses]
    h = float(height or np.percentile(heights, 95))
    if h <= 2:
        raise ValueError("人物高度过小。")
    radius = RATIO[spec["body"]] * h
    doc = {
        "version": 1,
        "spec": spec,
        "canvas": list(frames[0].size),
        "height": round(h, 3),
        "radius": round(radius, 3),
        "mode": mode,
        "motion": motion,
        "lead": lead,
        "name": token(cycle),
        "prompt": description,
        "frames": [],
    }
    for i, (mass, n, name, ms_i) in enumerate(zip(masses, selected, names, ms)):
        points, flags = _pose(
            mass, h, radius, spec, motion, i, len(frames), _hand_regions(frames[i], h, swatch), lead
        )
        doc["frames"].append(
            {"source": name, "index": int(n), "ms": int(ms_i), "points": points, "sourceNotes": flags}
        )
    if mode == "mannequin":
        doc["bones"] = calibrate(doc)
    return doc


def calibrate(doc):
    """Fit a single set of projected limb lengths to the entire sequence."""
    h = doc["height"]
    arms = []
    legs = []
    for row in doc["frames"]:
        p = row["points"]
        for side in ["near", "far"]:
            arms.append(math.dist(p[side + "_shoulder"], p[side + "_hand"]))
            legs.append(math.dist(p["hips"], p[side + "_ankle"]))
    arm = float(np.clip(max(arms) * 1.025, h * 0.175, h * 0.286))
    leg = float(np.clip(np.percentile(legs, 94) * 1.024, h * 0.209, h * 0.412))
    return dict(arm=[arm * 0.521, arm * 0.479], leg=[leg * 0.515, leg * 0.485])


def solve_points(doc, row):
    p = {k: np.array(v, dtype=float) for k, v in row["points"].items()}
    con = doc.get("bones")
    errors = {}
    vec = p["hips"] - p["chest"]
    side_axis = np.array([vec[1], -vec[0]]) / max(1e-6, np.linalg.norm(vec))
    for side, sign in [("near", -1), ("far", 1)]:
        prefix = side + "_"
        p[prefix + "hip"] = p["hips"] + sign * 0.033 * doc["height"] * side_axis
        if not con or doc.get("freeJoints", False):
            continue
        for kind, a, b, c in [("arm", "shoulder", "elbow", "hand"), ("leg", "hip", "knee", "ankle")]:
            start, mid, end = prefix + a, prefix + b, prefix + c
            hinge, tip, error = solve(p[start], p[end], *con[kind], p[mid])
            if c == "ankle":
                p[prefix + "toe"] += np.array(tip) - p[end]
            p[mid] = np.array(hinge)
            p[end] = np.array(tip)
            errors[end] = round(error, 4)
    return {k: np.asarray(x).tolist() for k, x in p.items()}, errors


def _padded_mask(mask):
    a = np.asarray(mask) > 0
    ring = a.copy()
    ring[1:] |= a[:-1]
    ring[:-1] |= a[1:]
    ring[:, 1:] |= a[:, :-1]
    ring[:, :-1] |= a[:, 1:]
    return Image.fromarray(ring.astype(np.uint8) * 255)


def draw_rig(size, points, height, radius, direction):
    """Assemble depth-separated limbs in native cell coordinates, never warp the input art."""
    image = Image.new("RGBA", (size, size))
    h = height

    def group(draw_function, ink):
        m = Image.new("L", image.size)
        draw = ImageDraw.Draw(m)

        def disc(p, rx, ry=None):
            x, y = p
            ry = rx if ry is None else ry
            draw.ellipse((round(x - rx), round(y - ry), round(x + rx), round(y + ry)), fill=255)

        def bone(a, b, r):
            draw.line(
                [tuple(np.rint(a).astype(int)), tuple(np.rint(b).astype(int))],
                fill=255,
                width=max(1, round(2 * r)),
            )
            disc(a, r)
            disc(b, r)

        draw_function(disc, bone)
        image.paste(EDGE, (0, 0, size, size), _padded_mask(m))
        image.paste(ink, (0, 0, size, size), m)

    def leg(s, side):
        def draw(disc, bone):
            hip = points[s + "_hip"]
            k = points[s + "_knee"]
            ankle = points[s + "_ankle"]
            bone(hip, k, h * 0.039)
            bone(k, ankle, h * 0.034)
            bone(ankle, points[s + "_toe"], h * 0.033)

        return draw

    def arm(s):
        def draw(disc, bone):
            e = points[s + "_elbow"]
            hand = points[s + "_hand"]
            bone(points[s + "_shoulder"], e, h * 0.029)
            bone(e, hand, h * 0.028)
            disc(hand, h * 0.048)

        return draw

    group(leg("far", 1), FAR)
    group(arm("far"), FAR)
    group(leg("near", -1), NEAR)
    group(lambda d, b: b(points["chest"], points["hips"], 0.074 * h), MID)
    group(lambda d, b: d(points["chest"], 0.096 * h, 0.078 * h), NEAR)
    hd = points["head"]
    group(lambda d, b: d(hd, radius * 1.08, radius * 0.965), MID)
    if direction not in ("N", "NW", "NE"):
        v = points["chest"] - hd
        v = v / max(np.linalg.norm(v), 1e-3)
        u = np.array([v[1], -v[0]])
        toward = (
            1
            if direction in ("E", "NE", "R", "SE")
            else (-1 if direction in ("L", "W", "NW", "SW") else 0)
        )
        eye = ImageDraw.Draw(image)
        for dx in [-0.33, 0.33]:
            c = hd + u * (radius * (dx + toward * 0.20)) + v * (radius * 0.24)
            w = max(1, round(radius * 0.21))
            h_eye = max(1, round(radius * 0.26))
            x = round(c[0] - w * 0.5)
            y = round(c[1] - h_eye * 0.5)
            eye.rectangle([x, y, x + w - 1, y + h_eye - 1], fill=EDGE)
    group(arm("near"), NEAR)
    return image


def _verify(doc):
    if doc.get("version") != 1 or not doc["frames"]:
        raise ValueError("姿势文件版本或帧数不符合要求。")
    if not 1 <= len(doc["frames"]) <= 4096:
        raise ValueError("帧数范围 1 到 4096。")
    for f in doc["frames"]:
        if int(f["ms"]) <= 0:
            raise ValueError("帧时长应为正。")
        coords = np.array([f["points"][key] for key in NAMES], float)
        if coords.shape != (len(NAMES), 2) or not np.isfinite(coords).all():
            raise ValueError("关节坐标无效。")
    if not 0 < float(doc["radius"]) <= float(doc["height"]):
        raise ValueError("头部半径或身体高度无效。")
    s = doc["spec"]
    return shape(s["view"], s["body"], s["direction"], s["layout"])


def render_frames(doc, frames=None, shrink=1.0):
    spec = _verify(doc)
    cell = spec["cell"]
    h = float(doc["height"])
    radius = float(doc["radius"])
    scale = spec["target"] / h
    solved = [solve_points(doc, row) for row in doc["frames"]]
    if doc["mode"] == "silhouette" and not frames:
        raise ValueError("轮廓模式需要原序列，请使用 reverse。")
    # Use one transform per cycle so that lunges, jumps and falls survive packing.
    canvas = np.array(doc["canvas"])
    center = float(canvas[0]) / 2
    base = float(canvas[1]) - 1
    gw, gh = spec["grid"]
    usable_w = min(
        cell - 5,
        2 * min(min(x - i * gw // 4, (i + 1) * gw // 4 - x) for i, x in enumerate(spec["centers"])) - 6,
    )
    usable_h = min(cell - 4, int(spec["grid"][1] / (spec["count"] / 4)) - 4)
    if doc["mode"] == "silhouette":
        bounds = [im.getbbox() for im in frames]
        center = (min(b[0] for b in bounds) + max(b[2] for b in bounds)) * 0.5
        base = max(b[3] for b in bounds) - 1
        scale = min(
            scale,
            usable_w / max(2, 2 * (center - min(b[0] for b in bounds))),
            usable_h / max(2, base - min(b[1] for b in bounds) + 2),
        )
    else:
        extent = []
        for p, err in solved:
            for key, (x, y) in p.items():
                if key not in NAMES:
                    continue
                rr = radius * 1.1 if key == "head" else h * (0.1 if key in ("chest", "hips") else 0.05)
                extent.append((x - rr, y - rr, x + rr, y + rr))
        center = (min(b[0] for b in extent) + max(b[2] for b in extent)) * 0.5
        base = max(b[3] for b in extent)
        scale = min(
            scale,
            usable_w / max(1, 2 * (center - min(b[0] for b in extent))),
            usable_h / max(1, base - min(b[1] for b in extent)),
        )
    scale *= shrink
    rendered = []
    for row_index, row in enumerate(doc["frames"]):
        if doc["mode"] == "silhouette":
            alpha = frames[row_index].getchannel("A").point(lambda a: 255 if a > 0 else 0)
            mask = alpha.transform(
                (cell, cell),
                Image.Transform.AFFINE,
                (1 / scale, 0, center - cell * 0.5 / scale, 0, 1 / scale, base - spec["foot"] / scale),
                Image.Resampling.NEAREST,
            )
            im = Image.new("RGBA", (cell, cell))
            im.paste(EDGE, (0, 0, cell, cell), _padded_mask(mask))
            im.paste(MID, (0, 0, cell, cell), mask)
        else:
            transformed = {
                k: (np.array(v) - [center, base]) * scale + [cell * 0.5, spec["foot"]]
                for k, v in solved[row_index][0].items()
            }
            im = draw_rig(cell, transformed, h * scale, radius * scale, spec["direction"])
        if not im.getbbox():
            raise ValueError(f"空白帧 {row_index}。")
        rendered.append(im)
    ground = max(im.getbbox()[3] for im in rendered) - 1
    dy = spec["foot"] - ground
    moved = []
    for i, im in enumerate(rendered):
        x0, y0, x1, y1 = im.getbbox()
        col = i % 4
        row = (i % spec["count"]) // 4
        dx = spec["centers"][col] - cell // 2
        ty = spec["bases"][row] - spec["foot"] + dy
        bad = (
            min(x0, y0) <= 0
            or max(x1, y1) >= cell
            or y0 + dy < 1
            or x0 + dx <= col * gw // 4
            or x1 + dx >= (col + 1) * gw // 4
            or y0 + ty <= row * gh // (spec["count"] // 4)
            or y1 + ty >= (row + 1) * gh // (spec["count"] // 4)
        )
        if bad:
            if shrink < 0.46:
                raise ValueError("模板触边，请检查关节或人物尺寸。")
            return render_frames(doc, frames, shrink * 0.94)
        out = Image.new("RGBA", (cell, cell))
        out.paste(im, (0, dy))
        moved.append(out)
    return moved, scale


def export_cards(doc, output, frames=None):
    spec = _verify(doc)
    name = token(doc["name"])
    cells, scale = render_frames(doc, frames)
    output.mkdir(parents=True, exist_ok=True)
    dst = output / "cards"
    dst.mkdir(exist_ok=True)
    n = spec["count"]
    cell = spec["cell"]
    gw, gh = spec["grid"]
    face = spec["direction"]
    count = math.ceil(len(cells) / n)
    plans = []
    for page in range(count):
        raw = Image.new("RGB", (gw, gh), KEY)
        valid = min(n, len(cells) - page * n)
        for i in range(n):
            idx = min(page * n + i, len(cells) - 1)
            pose = cells[idx]
            col = i % 4
            row = i // 4
            dx = spec["centers"][col] - cell // 2
            dy = spec["bases"][row] - spec["foot"]
            x0, y0, x1, y1 = pose.getbbox()
            if x0 + dx <= col * gw // 4 or x1 + dx >= (col + 1) * gw // 4:
                raise ValueError(f"第 {idx+1} 格超出水平范围，请检查动作宽度。")
            if y0 + dy <= row * gh // (n // 4) or y1 + dy >= (row + 1) * gh // (n // 4):
                raise ValueError(f"第 {idx+1} 格超出竖直范围，请检查头部和落地位置。")
            raw.paste(pose, (dx, dy), pose)
        suffix = f"_p{page+1:02d}" if count > 1 else ""
        path = dst / f"ref2_{name}_{face}_{spec['layout']}{suffix}.png"
        raw.resize(spec["output"], Image.Resampling.NEAREST).save(path)
        card_check(path, spec)
        plans.append(
            dict(
                card=path.name,
                valid=valid,
                padding=n - valid,
                indices=[q["index"] for q in doc["frames"][page * n : page * n + valid]],
            )
        )
    durations = [f["ms"] for f in doc["frames"]]
    sheet(cells).save(output / "rig.png")
    review_grid(cells, output)
    if len(cells) <= 96:
        animate(cells, durations, output / "rig.gif", min(5, 320 // cell))
    label = (
        doc.get("prompt", "").strip()
        or "逐格遵循灰模姿势与重心变化。只转移姿势，不带入旧服饰、发型和道具。"
    )
    lines = [
        f"# {name} · {spec['view']} · {spec['body']}",
        "",
        label,
        "",
        "帧序从左到右，再从上到下。近侧肢体为浅灰，远侧为深灰。画面保持朝向、人物大小和落点。",
        "每帧毫秒数按顺序为 " + "、".join(map(str, durations)) + "。",
    ]
    if doc["mode"] == "silhouette":
        lines[4] = "轮廓只作运动包络参考。不要继承旧人物边缘上的衣饰或道具形状。"
    for plan in plans:
        padding = f"，末尾 {plan['padding']} 格是占位，拼图时丢弃" if plan["padding"] else ""
        lines.append(f"- {plan['card']} 前 {plan['valid']} 格有效{padding}。")
    (dst / "prompt.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if doc.get("bones"):
        for row in doc["frames"]:
            row.setdefault(
                "sourceNotes", [s for s in row.get("review", []) if not s.startswith("关节超出")]
            )
            row["review"] = []
            resolved, error = solve_points(doc, row)
            row["solved"] = resolved
            row["targetError"] = error
            if max(error.values(), default=0) * scale > 1.0:
                warning = "关节超出可达范围，已限幅。请检查手脚落点。"
                if warning not in row["review"]:
                    row["review"].append(warning)
    (output / "poses.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf8")
    info = dict(
        spec=spec,
        frames=len(cells),
        frameMs=durations,
        scale=round(scale, 5),
        pages=plans,
        cycleMs=sum(durations),
        uniquePoses=len(set(f.tobytes() for f in cells)),
        motion=doc.get("motion", "other"),
        sourceNotes={
            str(i): row["sourceNotes"] for i, row in enumerate(doc["frames"]) if row.get("sourceNotes")
        },
        poseBounds=[list(f.getbbox()) for f in cells],
        alerts={str(i): row["review"] for i, row in enumerate(doc["frames"]) if row.get("review")},
    )
    (output / "report.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf8")
    return info


def editor(doc, frames, output):
    template = (Path(__file__).with_name("pose_editor.html")).read_text("utf8")
    thumbs = []
    for f in frames:
        f = f.copy()
        f.thumbnail((640, 640), Image.Resampling.NEAREST)
        thumbs.append(png64(f))
    data = json.dumps(
        dict(doc=doc, links=LINKS, thumbs=thumbs), ensure_ascii=False, separators=(",", ":")
    )
    (output / "edit.html").write_text(
        template.replace("/*POSE_DATA*/", data.replace("<", r"\u003c")), encoding="utf8"
    )
