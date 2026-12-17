"""Read local frame sequences without evaluating project scripts."""

from __future__ import annotations
import io, re, json, base64
import numpy as np
from PIL import Image, ImageSequence, ImageColor

FORMATS = {".png", ".gif", ".webp", ".apng", ".bmp", ".jpg", ".jpeg"}


def png64(im):
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def sort_key(p):
    return [int(s) if s.isdigit() else s.casefold() for s in re.split(r"(\d+)", p.name)]


def pair(s):
    try:
        x, y = map(int, s.lower().replace("×", "x").split("x"))
        if x < 1 or y < 1:
            raise ValueError
        return x, y
    except ValueError:
        raise ValueError("尺寸请写成 宽x高 或 列数x行数。") from None


def checked_crop(im, rect):
    x, y, w, h = map(int, rect)
    if min(x, y) < 0 or min(w, h) < 1 or x + w > im.width or y + h > im.height:
        raise ValueError(f"帧坐标越界 {rect} / {im.size}")
    return im.crop((x, y, x + w, y + h))


def grid_frames(src, cell=None, grid=None, row=None):
    if grid and cell:
        raise ValueError("--cell 与 --grid 二选一。")
    if cell:
        w, h = pair(cell)
        if src.width % w or src.height % h:
            raise ValueError("单元格不能整除图片尺寸。")
        cols, rows = src.width // w, src.height // h
    elif grid:
        cols, rows = pair(grid)
        if src.width % cols or src.height % rows:
            raise ValueError("网格不能整除图片尺寸。")
        w, h = src.width // cols, src.height // rows
    else:
        if row is not None:
            raise ValueError("选行还需要 --cell 或 --grid。")
        return [src.copy()]
    if row is not None and not 0 <= row < rows:
        raise ValueError("行号从 0 开始，不能超过图集行数。")
    if cols * rows > 4096:
        raise ValueError("网格过大，请检查 --grid 和 --cell。")
    return [
        checked_crop(src, [c * w, r * h, w, h])
        for r in (range(rows) if row is None else [row])
        for c in range(cols)
    ]


def load_project(file, unit, action, parts):
    # Accept exactly the static exported JSON payload. Never run catalog.js.
    prefix = "const motionCatalog = "
    txt = file.read_text("utf-8-sig").strip()
    if not txt.startswith(prefix):
        raise ValueError("只支持静态 motionCatalog 目录。")
    data = json.loads(txt[len(prefix) :].rstrip(";"))
    actor = next((a for a in data["actors"] if a["key"] == unit), None)
    if actor is None or not action:
        raise ValueError("需要有效的 --unit 和 --action。")
    # A route may mix multiple atlas layouts. Older exports only have a route.
    profile = actor.get("profile") or actor["route"]
    clip = data["animations"].get(profile, {}).get(action)
    if clip is None:
        raise ValueError(f"动作目录缺少 {unit} 的 {profile}/{action} 帧序。")
    sheet = (file.parent / actor["sheet"]).resolve()
    if not sheet.is_relative_to(file.resolve().parent):
        raise ValueError("图集必须位于目录所在文件夹。")
    with Image.open(sheet) as f:
        im = f.convert("RGBA")
    d = data["layout"]
    w, h = d["width"], d["height"]
    outputs = []
    for k in clip["frames"]:
        x = k % d["columns"] * w
        y = k // d["columns"] * 4 * h
        frame = Image.new("RGBA", (w, h))
        for layer in parts:
            frame.alpha_composite(checked_crop(im, [x, y + h * layer, w, h]))
        outputs.append(frame)
    return outputs, clip["durations"], [str(i) for i in clip["frames"]]


def atlas_frames(file, action, default):
    # FrameRonin actions.json and unrotated TexturePacker / Aseprite JSON.
    data = json.loads(file.read_text("utf-8-sig"))
    if "animations" in data:
        if not action and len(data["animations"]) != 1:
            raise ValueError("请用 --action 选择 " + ", ".join(a["name"] for a in data["animations"]))
        group = next((a for a in data["animations"] if not action or a.get("name") == action), None)
        if not group:
            raise ValueError(f"没有 {action} 动作。")
        image = group.get("sheet") or data.get("sheet")
        items = group["frames"]
    else:
        image = data.get("meta", {}).get("image") or file.with_suffix(".png").name
        items = data["frames"]
        if isinstance(items, dict):
            items = [dict(v, filename=k) for k, v in items.items()]
        if action:
            match = next(
                (t for t in data.get("meta", {}).get("frameTags", []) if t["name"] == action), None
            )
            items = (
                items[match["from"] : match["to"] + 1]
                if match
                else [v for v in items if action in v.get("filename", "")]
            )
    path = (file.parent / image).resolve()
    if not path.is_relative_to(file.resolve().parent):
        raise ValueError("图集位置超出 JSON 目录。")
    output = []
    durations = []
    ids = []
    with Image.open(path) as f:
        atlas = f.convert("RGBA")
    for index, entry in enumerate(items):
        r = entry.get("rect", entry.get("frame"))
        if isinstance(r, dict):
            r = [r[key] for key in ("x", "y", "w", "h")]
        frame = checked_crop(atlas, r)
        if entry.get("rotated"):
            frame = frame.transpose(Image.Transpose.ROTATE_90)
        if entry.get("trimmed") and entry.get("sourceSize") and entry.get("spriteSourceSize"):
            size = entry["sourceSize"]
            offset = entry["spriteSourceSize"]
            if max(size["w"], size["h"]) > 8192:
                raise ValueError("单帧画布过大。")
            out = Image.new("RGBA", (size["w"], size["h"]))
            out.alpha_composite(frame, (offset["x"], offset["y"]))
            frame = out
        output.append(frame)
        durations.append(
            round(entry.get("duration", entry.get("durationSeconds", default / 1000) * 1000))
        )
        ids.append(entry.get("filename", str(index)))
    return output, durations, ids


def keyed(src, key=None, tolerance=48, alpha=90):
    im = src.convert("RGBA")
    pixels = np.asarray(im).copy()
    if key:
        rgb = ImageColor.getrgb(key)[:3]
        diff = np.abs(pixels[..., :3].astype(np.int16) - np.array(rgb, dtype=np.int16)).max(axis=2)
        pixels[..., 3][diff <= tolerance] = 0
    elif pixels[..., 3].min() == 255:
        if np.all(pixels[0, 0, :3] == [255, 0, 255]):
            return keyed(im, "#ff00ff", tolerance, alpha)
        raise ValueError("不透明输入需要 --key '#RRGGBB' 指定纯底色；复杂背景请先提供透明版本。")
    pixels[pixels[..., 3] < alpha] = 0
    return Image.fromarray(pixels)


def select_frames(n, pick=None, samples=None):
    if pick and samples:
        raise ValueError("不能同时指定 --pick 和 --samples。")
    if samples and not 1 <= samples <= n:
        raise ValueError("--samples 必须在有效帧数范围内。")
    if samples:
        order = np.linspace(0, n - 1, samples).round().astype(int).tolist()
    elif pick:
        order = [int(x) for x in pick.split(",")]
    else:
        order = list(range(n))
    if not order or any(i < 0 or i >= n for i in order):
        raise ValueError("选择的帧为空或越界，索引从 0 开始。")
    return order


def motion_kind(a):
    """Route by the source action, never by its new output label."""
    if a.motion != "auto":
        return a.motion
    for raw in (a.action or "", a.pattern, a.input.stem, a.input.parent.name):
        name = raw.lower()
        if re.search(r"(?:^|[^a-z])(walk|move|stroll)(?:[^a-z]|$)|行走|移动|步行", name):
            return "walk"
        if re.search(r"(?:^|[^a-z])(run|dash|sprint)(?:[^a-z]|$)|快跑|奔跑", name):
            return "run"
        if re.search(r"(?:^|[^a-z])idle(?:[^a-z]|$)|待机", name):
            return "idle"
        if re.search(
            r"(?:^|[^a-z])(cast|special|attack|death|fallen|jump)(?:[^a-z]|$)|施法|普攻|死亡|跳跃", name
        ):
            return "other"
    return "other"


def read_frames(a):
    source = a.input.resolve(strict=True)
    frames = []
    durations = []
    names = []
    if a.ms is not None and a.ms <= 0:
        raise ValueError("--ms 必须为正值。")
    default = a.ms or 120
    if source.is_file() and source.suffix.lower() == ".js":
        parts = [int(k) for k in a.layers.split(",")]
        if any(n not in (0, 1, 2, 3) for n in parts):
            raise ValueError("有效图层为 0,1,2,3。")
        frames, durations, names = load_project(source, a.unit, a.action, parts)
    elif source.is_file() and source.suffix.lower() == ".json":
        frames, durations, names = atlas_frames(source, a.action, default)
    else:
        if source.is_dir():
            if "/" in a.pattern or "\\" in a.pattern:
                raise ValueError("--pattern 只匹配当前目录中的文件名。")
            paths = sorted(
                (p for p in source.glob(a.pattern) if p.suffix.lower() in FORMATS and p.is_file()),
                key=sort_key,
            )
        else:
            paths = [source]
        for p in paths:
            with Image.open(p) as f:
                animated = getattr(f, "is_animated", False)
                for idx, item in enumerate(ImageSequence.Iterator(f)):
                    if animated and idx == 0 and f.info.get("default_image"):
                        continue
                    ms = round(item.info.get("duration", default) or default)
                    cells = grid_frames(item.convert("RGBA"), a.cell, a.grid, a.row)
                    for j, fr in enumerate(cells):
                        frames.append(fr)
                        durations.append(ms)
                        names.append(f"{p.name}:{idx}:{j}")
    if not frames:
        raise ValueError("未找到符合条件的帧。")
    # Reuse verified frame times for numbered frames previously exported here.
    # Keep the caller's explicit timing above embedded or neighbouring metadata.
    if source.is_dir() and source.name == "frames" and not a.ms and not a.durations:
        sibling = source.parent / "report.json"
        if sibling.is_file() and not a.cell and not a.grid:
            metadata = json.loads(sibling.read_text("utf-8-sig"))
            times = metadata.get("frameMs", []) if isinstance(metadata, dict) else []
            if len(times) == len(frames) and names == [f"{i:04d}.png:0:0" for i in range(len(frames))]:
                durations = list(map(int, times))
    chosen = select_frames(len(frames), a.pick, a.samples)
    selected = []
    hold = []
    for i, k in enumerate(chosen):
        fr = keyed(frames[k], a.key, a.tolerance, a.alpha)
        if not fr.getbbox():
            raise ValueError(f"空白帧 {k}，请选择有效帧或检查去底阈值。")
        selected.append(fr)
        if a.samples:
            end = chosen[i + 1] if i + 1 < len(chosen) else len(frames)
            hold.append(max(1, sum(durations[k:end])))
        else:
            hold.append(max(1, durations[k]))
    if a.ms:
        hold = [a.ms] * len(chosen)
    if a.durations:
        hold = list(map(int, a.durations.split(",")))
        if len(hold) != len(chosen) or min(hold) < 1:
            raise ValueError("每个选中帧都要有一个正的时长。")
    # Preserve shared offsets; files of unequal size share the bottom centre.
    w = max(i.width for i in selected)
    h = max(i.height for i in selected)
    aligned = []
    for fr in selected:
        canvas = Image.new("RGBA", (w, h))
        canvas.alpha_composite(fr, ((w - fr.width) // 2, h - fr.height))
        aligned.append(canvas)
    return aligned, hold, [names[k] for k in chosen], chosen


def sheet(frames, columns=None):
    w, h = frames[0].size
    cols = columns or len(frames)
    out = Image.new("RGBA", (w * cols, h * ((len(frames) + cols - 1) // cols)))
    for i, frame in enumerate(frames):
        if frame.size != (w, h):
            raise ValueError("单帧尺寸不一致。")
        out.alpha_composite(frame, ((i % cols) * w, (i // cols) * h))
    return out


def animate(frames, ms, path, scale=4, *, loop=True):
    copies = []
    for p in frames:
        flat = Image.new("RGBA", p.size, "#312d3a")
        flat.alpha_composite(p)
        copies.append(
            flat.convert("RGB").resize((p.width * scale, p.height * scale), Image.Resampling.NEAREST)
        )
    playback = {"loop": 0, "disposal": 2} if loop else {"disposal": 1}
    copies[0].save(path, save_all=True, append_images=copies[1:], duration=ms, **playback)


def review_grid(frames, output):
    """Extra high density proof for multi-page, single-prompt trials, e.g. 12 poses in one 4×3 card."""
    count = len(frames)
    if count <= 4 or count > 32:
        return
    cols = 4
    rows = (count + cols - 1) // cols
    scale = max(1, min(12, 2560 // max(cols * frames[0].width, rows * frames[0].height)))
    grid = sheet(frames + [frames[-1]] * (rows * cols - count), cols)
    out = Image.new("RGB", grid.size, "#ff00ff")
    out.paste(grid, (0, 0), grid)
    out.resize((out.width * scale, out.height * scale), Image.Resampling.NEAREST).save(
        output / "contact.png"
    )
