"""Time-domain, monotone Hermite resampling. Interpolate targets, never rendered images."""

import copy
import numpy as np


def spread_ms(total, count):
    if total < count:
        raise ValueError("总时长至少为每帧 1 毫秒。")
    cuts = [round(i * total / count) for i in range(count + 1)]
    return [b - a for a, b in zip(cuts, cuts[1:])]


def normalized_ms(ms, count):
    ms = ms if isinstance(ms, list) else [ms] * count
    if len(ms) != count or any(type(t) is not int or t < 1 for t in ms):
        raise ValueError("关键帧和正整数毫秒数必须一一对应。")
    return ms


def resample(keys, count, loop, durations, cycle_ms=None):
    n = len(keys)
    count = n if count is None else int(count)
    if not n or not 1 <= count <= 4096:
        raise ValueError("请指定 1 至 4096 个有效帧。")
    ms = normalized_ms(durations, n)
    total = sum(ms) if cycle_ms is None else int(cycle_ms)
    if count == n and total == sum(ms):
        return copy.deepcopy(keys), list(ms), list(range(n))
    length = spread_ms(total, count)
    if count == n:
        return copy.deepcopy(keys), length, list(range(n))
    if n == 1:
        raise ValueError("需要至少两个关键帧才能计算新姿势。")
    if any(k.keys() != keys[0].keys() for k in keys):
        raise ValueError("插值前应统一每帧的目标字段。")
    x = np.array([0.0, *np.cumsum(ms)], float)
    if loop:
        samples = np.arange(count) * x[-1] / count
    else:
        # The final pose holds for its own duration. Do not duplicate the first key.
        samples = np.linspace(0, x[-2], count)
        if count > 1 and total >= count:
            last = max(1, min(total - (count - 1), round(total * ms[-1] / sum(ms))))
            length = spread_ms(total - last, count - 1) + [last]

    def tangent(a, b, ha, hb):
        # Weighted harmonic derivatives keep liftoff at or above the floor.
        sa = 2 * hb + ha
        sb = hb + 2 * ha
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(a * b > 0, (sa + sb) / (sa / a + sb / b), 0.0)

    out = []
    source = []
    for t in samples:
        i = min(n - 1 if loop else n - 2, int(np.searchsorted(x, t, side="right")) - 1)
        j = (i + 1) % n
        q = (t - x[i]) / ms[i]
        before = (i - 1) % n
        after = (j + 1) % n
        pose = {}
        for name in keys[0]:
            if name.endswith("_side"):
                pose[name] = keys[i if q < 0.5 else j][name]
                continue
            prev, start, stop, nxt = (np.asarray(keys[k][name], float) for k in (before, i, j, after))
            d = (stop - start) / ms[i]
            m1 = (
                tangent((start - prev) / ms[before], d, ms[before], ms[i])
                if loop or i
                else np.zeros_like(d)
            )
            m2 = (
                tangent(d, (nxt - stop) / ms[j], ms[i], ms[j]) if loop or j < n - 1 else np.zeros_like(d)
            )
            val = (
                (1 - 3 * q * q + 2 * q**3) * start
                + (3 * q * q - 2 * q**3) * stop
                + ms[i] * (q * (1 - q) ** 2 * m1 - q * q * (1 - q) * m2)
            )
            pose[name] = np.round(val, 7).tolist()
        source.append(i if q < 0.5 else j)
        out.append(pose)
    return out, length, source


def retime_pose(doc, count=None, loop=False, cycle_ms=None):
    if count is None and cycle_ms is None:
        return doc, list(range(len(doc["frames"])))
    if doc.get("mode") == "silhouette" and count is not None and count != len(doc["frames"]):
        raise ValueError("轮廓模式只保留原始帧。计算新帧请用骨架模式。")
    out = copy.deepcopy(doc)
    rows = doc["frames"]
    goals, times, source = resample(
        [f["points"] for f in rows], count, loop, [f["ms"] for f in rows], cycle_ms
    )
    out["frames"] = []
    for goal, ms, idx in zip(goals, times, source):
        original = rows[idx]
        out["frames"].append(
            dict(
                points=goal,
                ms=ms,
                index=original["index"],
                source=original["source"],
                sourceNotes=original.get("sourceNotes", original.get("review", [])).copy(),
            )
        )
    out["loop"] = loop
    return out, source
