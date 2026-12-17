"""Backend-independent, isotropic extractor for stylized ChatGPT sprite sheets."""

from __future__ import annotations
import json

import numpy as np
from PIL import Image, ImageColor, ImageFilter
from frame_source import pair, sheet, animate
from model_store import shape, stored_plan
from nb3.stabilize_strip import measure_strip_qc
from nb3.assemble_sheet import stabilize_row_image
from timing import normalized_ms, spread_ms


def chroma(im, key="#ff00ff", tolerance=68):
    """Retain intentionally detached effects. A keyed background is distinct from native alpha."""
    a = np.asarray(im.convert("RGBA")).copy()
    if not key or key.lower() in ("alpha", "none"):
        if a[:, :, 3].min() == 255:
            raise ValueError("没有透明通道，请指定 --key。")
        return Image.fromarray(a)
    rgb = ImageColor.getrgb(key)[:3]
    k = np.array(rgb, dtype=np.int16)
    rgb16 = a[:, :, :3].astype(np.int16)
    bg = np.max(abs(rgb16 - k), axis=2) <= tolerance
    if rgb == (255, 0, 255):
        r, g, b = rgb16.transpose(2, 0, 1)
        # Extend the matte only beside real key pixels. Interior violet cloth,
        # enamel and spell highlights can share the hue of a tinted boundary.
        adjacent = np.asarray(Image.fromarray(bg.astype(np.uint8)).filter(ImageFilter.MaxFilter(3))) != 0
        bg |= adjacent & (r > 145) & (b > 135) & (np.minimum(r, b) - g > 59) & (abs(r - b) < 74)
        rim = np.asarray(Image.fromarray(bg.astype(np.uint8)).filter(ImageFilter.MaxFilter(3))) != 0
        pink = rim & ~bg & (r - g > 44) & (b - g > 44) & (abs(r - b) < 68)
        a[pink, :3] = [31, 22, 32]
    a[bg] = 0
    if (a[..., 3] < 64).mean() < 0.035:
        raise ValueError("没有识别到足够净空，请检查输入是否带底色、色值是否正确。")
    return Image.fromarray(a)


def _gaps(mask, n):
    if n <= 1:
        return [0, mask.shape[1]]
    density = np.count_nonzero(mask, axis=0)
    width = len(density)
    cuts = [0]
    for i in range(1, n):
        aim = round(i * width / n)
        win = int(width / n * 0.155)
        options = np.arange(aim - win, aim + win + 1)
        options = options[(options > cuts[-1]) & (options < width)]
        if not len(options):
            raise ValueError("图片尺寸太小，无法分格。")
        empty = options[density[options] <= 0]
        if len(empty):
            options = empty
        loc = int(options[np.argmin(abs(options - aim) + density[options] * width)])
        if density[loc] > max(1, mask.shape[0] * 0.01):
            raise ValueError(f"第 {i} 条分界穿过了角色，请检查行列数和图中净空。")
        cuts.append(loc)
    return cuts + [width]


def components(src, cols, rows, valid=None):
    alpha = np.asarray(src.getchannel("A")) >= 128
    ybreaks = _gaps(alpha.T, rows)
    result = []
    for r, (top, bottom) in enumerate(zip(ybreaks, ybreaks[1:])):
        if valid and len(result) >= valid:
            break
        xbreaks = _gaps(alpha[top:bottom], cols)
        for c, (left, right) in enumerate(zip(xbreaks, xbreaks[1:])):
            if valid and len(result) >= valid:
                break
            local = src.crop((left, top, right, bottom))
            mask = local.getchannel("A").point(lambda a: 255 if a >= 128 else 0)
            bounds = mask.getbbox()
            if not bounds or int(np.count_nonzero(np.asarray(mask))) < 5:
                raise ValueError(f"第 {r+1} 行第 {c+1} 格为空。")
            x0, y0, x1, y1 = bounds
            if x0 == 0 or y0 == 0 or x1 == local.width or y1 == local.height:
                # At ambiguous boundaries prefer a clean cut in the gutter.
                if x0 + left == 0 or y0 + top == 0 or x1 + left == src.width or y1 + top == src.height:
                    raise ValueError(f"第 {r+1} 行第 {c+1} 格碰到图像外缘。")
            crop = local.crop(bounds)
            m = np.asarray(crop.getchannel("A")) >= 128
            band = m[round(0.1 * crop.height) : max(1, round(0.36 * crop.height))]
            head_x = float(np.median(np.nonzero(band)[1])) + 0.5 if band.any() else crop.width * 0.5
            result.append(
                dict(
                    image=crop,
                    head=head_x,
                    centre=(x0 + left + x1 + left) / 2 - (c + 0.5) * src.width / cols,
                    floor=y1 + top - r * src.height / rows,
                    rawBox=[left + x0, top + y0, left + x1, top + y1],
                )
            )
    return result


def _to_cell(img, size, cutoff, sampling, transform=None):
    # Map destination pixel centres back to the same source grid for every pose.
    # Rounding each cropped width first would change the scale when a hand appears.
    box = None
    if transform is not None:
        import math

        k, x0, y0 = transform
        pad = math.ceil(4 / k) + 2
        padded = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad))
        padded.paste(img, (pad, pad))
        img = padded
        box = (pad + x0 / k, pad + y0 / k, pad + (x0 + size[0]) / k, pad + (y0 + size[1]) / k)
    if sampling == "nearest":
        out = img.resize(size, Image.Resampling.NEAREST, box)
    else:
        out = img.resize(size, Image.Resampling.LANCZOS, box)
        if sampling == "mixed":
            sharp = img.resize(size, Image.Resampling.NEAREST, box)
            out = Image.blend(out, sharp, 0.43)
    a = np.asarray(out).copy()
    a[a[:, :, 3] < cutoff] = 0
    a[a[:, :, 3] >= cutoff, 3] = 255
    # Remove isolated red/blue matte specks after resampling, not warm sparks.
    r, g, b = a[:, :, :3].astype(int).transpose(2, 0, 1)
    fringe = np.asarray(Image.fromarray(a[:, :, 3]).filter(ImageFilter.MinFilter(3))) == 0
    spill = fringe & (r - g > 53) & (b - g > 53) & (abs(r - b) < 67) & (a[:, :, 3] > 0)
    a[spill, :3] = [30, 21, 30]
    return Image.fromarray(a)


def _palette(frames, count):
    if not count:
        return frames
    if not 4 <= count <= 256:
        raise ValueError("--colors 范围为 4 至 256。")
    rgb = sheet(frames).convert("RGB")
    pal = rgb.quantize(count, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    result = []
    for im in frames:
        out = im.convert("RGB").quantize(palette=pal, dither=Image.Dither.NONE).convert("RGBA")
        out.putalpha(im.getchannel("A"))
        result.append(out)
    return result


def _largest_patch(alpha):
    """Drop isolated effects from a head mask without touching the rendered frame."""
    todo = np.pad(alpha.astype(bool), 1)
    best = []
    for y, x in zip(*np.nonzero(todo)):
        if not todo[y, x]:
            continue
        stack = [(int(y), int(x))]
        todo[y, x] = False
        region = []
        while stack:
            yy, xx = stack.pop()
            region.append((yy - 1, xx - 1))
            for offset in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                v = yy + offset[0]
                u = xx + offset[1]
                if todo[v, u]:
                    todo[v, u] = False
                    stack.append((v, u))
        if len(region) > len(best):
            best = region
    if not best:
        raise ValueError("头部区域中没有有效像素。")
    mask = np.zeros_like(alpha, dtype=bool)
    mask[tuple(zip(*best))] = True
    return mask


def _refine_head(frames, neck, blink, reference=None, *, info=None):
    """Copy only the constant hood; an explicit eye rectangle can keep a blink."""
    if reference:
        with Image.open(reference) as raw:
            ref = raw.convert("RGBA")
        if ref.size != frames[0].size or not ref.getbbox():
            raise ValueError("头部参照须为同规格的单帧透明 PNG。")
    else:
        ref = frames[0]
    y0 = ref.getbbox()[1]
    rows = []
    if not y0 < neck < ref.getbbox()[3]:
        raise ValueError("--neck-y 必须在首帧人物上下边缘之间。")
    # In an oversized hood, a guessed seam can cross an eye. Find the chin/
    # collar pinch below that seam before locking any rows.
    requested = neck
    height = ref.getbbox()[3] - y0
    alpha = _largest_patch(np.asarray(ref.getchannel("A")) > 0)
    y0 = int(np.nonzero(alpha)[0].min())
    height = int(np.nonzero(alpha)[0].max()) - y0 + 1
    widths = alpha.sum(axis=1)
    start = max(y0 + 2, neck - 3, y0 + round(0.33 * height))
    end = min(ref.height - 2, neck + round(0.20 * height), y0 + round(0.57 * height))
    if start < end:
        valleys = [
            y for y in range(start, end + 1) if widths[y] <= widths[y - 1] and widths[y + 1] > widths[y]
        ]
        if valleys:
            valley = min(valleys, key=lambda y: widths[y] + 0.12 * abs(y + 1 - requested))
            if widths[valley] + 1 < widths[requested - 1] or abs(valley + 1 - requested) <= 2:
                neck = valley + 1
    if info is not None:
        info.update(requestedNeck=requested, neck=neck, shifts=[])
    # Restrict the copy to the actual head, preserving nearby hands, books and sparks.
    patch = ref.crop((0, 0, ref.width, neck))
    region = _largest_patch(alpha[:neck])
    mask = Image.fromarray(region.astype(np.uint8) * 255)
    ys, xs = np.nonzero(region)
    colors = np.asarray(patch)[ys, xs].astype(np.int16)
    for i, im in enumerate(frames):
        # Align the opaque hood itself; an elevated spark is not the top of the head.
        pixels = np.asarray(im).astype(np.int16)
        guessed = im.getbbox()[1] - y0
        shifts = range(max(-y0, -8), min(im.height - neck, 8) + 1)
        dy = min(
            shifts,
            key=lambda offset: float(np.mean(np.abs(pixels[ys + offset, xs] - colors)))
            + 0.1 * abs(offset - guessed),
        )
        if info is not None:
            info["shifts"].append(dy)
        frame = im.copy()
        if i or reference:
            frame.paste(patch, (0, dy), mask)
            if blink:
                x, y, w, h = blink
                frame.paste(im.crop((x, y + dy, x + w, y + dy + h)), (x, y + dy))
        rows.append(frame)
    return rows


def _extract(a):
    plan = json.loads(a.plan.read_text("utf-8-sig")) if a.plan else None
    if a.template:
        plan = stored_plan(a.library, a.template)
    if plan and a.valid is not None and a.valid != plan["frames"]:
        raise ValueError("指定有效帧数与动作计划不符。")
    if not 1 <= a.threshold <= 255 or not 0 <= a.tolerance <= 255:
        raise ValueError("请检查去底阈值和容差。")
    spec = plan["spec"] if plan else shape(a.view, a.body, a.direction, a.layout)
    a.anchor = a.anchor or spec.get("playback", {}).get("anchor", "head")
    cell = spec["cell"]
    foot = spec["foot"]
    num = plan["frames"] if plan else a.valid
    pages = a.inputs
    if plan and not (len(pages) == len(plan["pages"]) or len(pages) == 1 and a.grid):
        raise ValueError("请按报告页数提供原图，合并图请指定 --grid 列x行。")
    splits = []
    per_page = []
    size0 = None
    for n, src in enumerate(pages):
        with Image.open(src) as in_im:
            im = chroma(in_im, a.key, a.tolerance)
        dims = (
            pair(a.grid)
            if a.grid
            else (plan.get("cardGrid") if plan else None) or (4, spec["count"] // 4)
        )
        valid = (
            plan["pages"][n]["valid"]
            if plan and len(pages) > 1
            else (num - len(splits) if num else None)
        )
        if valid is not None:
            valid = min(dims[0] * dims[1], valid)
        if valid is not None and valid < 1:
            raise ValueError("提供的图片超出了有效帧数。")
        batch = components(im, *dims, valid=valid)
        if not size0:
            size0 = im.size
        if im.size != size0 and a.anchor == "motion":
            raise ValueError("保留原位移时，分页原图应同尺寸。")
        splits.extend(batch)
        per_page.append(len(batch))
    if num and len(splits) != num:
        raise ValueError(f"取到 {len(splits)} 格，计划为 {num} 格。")
    if not splits:
        raise ValueError("没有可提取的帧。")
    ms = plan.get("frameMs") if plan else [a.ms or 120] * len(splits)
    if a.ms is not None:
        ms = [a.ms] * len(splits)
    if a.durations:
        ms = [int(x) for x in a.durations.split(",")]
    ms = normalized_ms(ms, len(splits))
    if a.cycle_ms:
        ms = spread_ms(a.cycle_ms, len(splits))
    heights = [i["image"].height for i in splits]
    target = a.height or spec["target"]
    if target < 4 or target >= cell:
        raise ValueError("目标人物高度必须小于单格高度。")
    peak = max(heights)
    factors = []
    start = 0
    for length in per_page:
        # A page containing a fall shares its scale with the standing frames.
        base = max(heights[start : start + length]) if a.page_scale else peak
        factors.extend([target / base] * length)
        start += length
    lifts = [0.0] * len(splits)
    if a.anchor == "motion":
        lifts = [max(s["floor"] for s in splits) - s["floor"] for s in splits]
    if a.match_pose:
        if not plan or not plan.get("poseBounds") or len(plan["poseBounds"]) != len(splits):
            raise ValueError("需要带姿势边界的 --plan。")
        boxes = plan["poseBounds"]
        h0 = max(b[3] - b[1] for b in boxes)
        ground = max(b[3] for b in boxes)
        factors = [max(4, target - (h0 - b[3] + b[1])) / i for b, i in zip(boxes, heights)]
        lifts = [ground - b[3] for b in boxes]
    if a.lift:
        lifts = list(map(float, a.lift.split(",")))
        if len(lifts) != len(splits):
            raise ValueError("--lift 每格一个数。")
    offsets = [
        x["head"]
        if a.anchor == "head"
        else x["image"].width * 0.5 - (x["centre"] if a.anchor == "motion" else 0)
        for x in splits
    ]
    if a.anchor == "head":
        # On neatly spaced cards, subpixel changes of the detected head centre are
        # sampling noise. Respect actual larger animation offsets.
        slot_offsets = [x["image"].width * 0.5 - x["centre"] for x in splits]
        centres = np.subtract(offsets, slot_offsets)
        middle = float(np.median(centres))
        offsets = [
            slot + middle if abs(delta - middle) * k < 0.8 else old
            for slot, delta, k, old in zip(slot_offsets, centres, factors, offsets)
        ]

    def positions(mult):
        coords = []
        for j, s in enumerate(splits):
            k = mult * factors[j]
            w, h = s["image"].size
            rise = lifts[j] if a.lift or a.match_pose else k * lifts[j]
            ox = -offsets[j] * k
            oy = foot + 1 - h * k - rise
            coords.append(
                [
                    int(np.floor(ox)),
                    int(np.floor(oy)),
                    max(1, int(np.ceil(ox + w * k) - np.floor(ox))),
                    max(1, int(np.ceil(oy + h * k) - np.floor(oy))),
                ]
            )
        return coords

    for step in range(101):
        fit = 1 - step * 0.0075
        loc = positions(fit)
        left = min(x for x, y, w, h in loc)
        right = max(x + w for x, y, w, h in loc)
        if right - left > cell - 3 or any(y < 1 or y + h >= cell for x, y, w, h in loc):
            continue
        shift = max(1 - left, min(cell // 2, cell - 1 - right))
        break
    else:
        raise ValueError("角色与特效过大，无法等比放入当前单元格。")
    frames = []
    head_info = {}
    for j, (s, (x, y, w, h)) in enumerate(zip(splits, loc)):
        im = Image.new("RGBA", (cell, cell))
        k = factors[j] * fit
        rise = lifts[j] if a.lift or a.match_pose else k * lifts[j]
        tx = x + offsets[j] * k
        ty = y - (foot + 1 - s["image"].height * k - rise)
        im.alpha_composite(
            _to_cell(s["image"], (w, h), a.threshold, a.sampling, (k, tx, ty)), (x + shift, y)
        )
        if not im.getbbox():
            raise ValueError("提取出空帧，请检查背景色和尺寸。")
        frames.append(im)
    if a.stabilize:
        wide = stabilize_row_image(
            sheet(frames), cell, False, 0.50 if spec["body"] == "side_chibi_64" else 0.40
        )
        frames = [wide.crop((i * cell, 0, (i + 1) * cell, cell)) for i in range(len(frames))]
    if a.neck_y:
        frames = _refine_head(
            frames, a.neck_y, pair4(a.eye_box) if a.eye_box else None, a.head_source, info=head_info
        )
    frames = _palette(frames, a.colors)
    return (
        frames,
        ms,
        spec,
        {
            "sourceBoxes": [q["rawBox"] for q in splits],
            "pageLengths": per_page,
            "scale": [round(f * fit, 6) for f in factors],
            "placement": loc,
            "xOrigin": shift,
            "headLock": head_info,
        },
    )


def pair4(s):
    p = list(map(int, s.split(",")))
    if len(p) != 4 or min(p[:2]) < 0 or min(p[2:]) <= 0:
        raise ValueError("需要 x,y,width,height。")
    return p


def export_final(frames, ms, spec, output, mirror, extras=None):
    output.mkdir(parents=True, exist_ok=True)
    frame_dir = output / "frames"
    frame_dir.mkdir(exist_ok=True)
    n = len(frames)
    c = spec["cell"]
    if not 1 <= n <= 4096:
        raise ValueError("有效帧数应在 1 至 4096。")
    ms = normalized_ms(ms, n)
    strip = sheet(frames)
    strip.save(output / "strip.png")
    for i, im in enumerate(frames):
        im.save(frame_dir / f"{i:04d}.png")
    boxes = [list(f.getbbox()) if f.getbbox() else None for f in frames]
    labels = [spec["direction"]]
    if mirror:
        opposite = {
            "L": "R",
            "R": "L",
            "SE": "SW",
            "SW": "SE",
            "NE": "NW",
            "NW": "NE",
            "E": "W",
            "W": "E",
        }
        if labels[0] not in opposite:
            raise ValueError("正面和背面不能通过水平镜像互换。")
        labels.append(opposite[labels[0]])
        sheet(frames + [im.transpose(Image.Transpose.FLIP_LEFT_RIGHT) for im in frames], n).save(
            output / "sheet.png"
        )
    if n <= 96:
        loop = spec.get("playback", {}).get("loop", True)
        animate(frames, ms, output / "preview.gif", min(5, 320 // c), loop=loop)
    qc = measure_strip_qc(
        np.asarray(strip), c, neck_rel=0.50 if spec["body"] == "side_chibi_64" else 0.4
    )
    rgb = np.asarray(strip).astype(int)
    r, g, b, alpha = rgb.transpose(2, 0, 1)
    leak = int(((r > 160) & (b > 160) & (g < 82) & (alpha > 0)).sum())
    report = dict(
        spec=spec,
        frames=n,
        frameMs=ms,
        cycleMs=sum(ms),
        directions=labels,
        distinctFrames=len(set(f.tobytes() for f in frames)),
        bounds=boxes,
        magentaPixels=leak,
        qc=qc,
        extra=extras or {},
    )
    report["geometryOK"] = not (qc["emptyFrames"] or qc["clipFrames"] or leak)
    (output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return report


def extract(a):
    frames, ms, spec, detail = _extract(a)
    return export_final(frames, ms, spec, a.output, a.mirror, detail)
