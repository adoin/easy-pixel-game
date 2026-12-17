"""Template library. The on-disk interface is just PNG + prompt.md."""

from __future__ import annotations

import io
import json
import math
import os
import re
import shutil
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image
from nb3.extract_nb3_strip import ARCH_GRID, ARCH_GRID_2X4

INSTALL_ROOT = Path(__file__).resolve().parents[1]
SEED = INSTALL_ROOT / "assets" / "templates"


def choose_library(workspace=None, explicit=None):
    """Per-call override, project declaration, environment, workspace default."""
    work = (Path(workspace).expanduser() if workspace else Path.cwd()).resolve()
    if not work.is_dir():
        raise ValueError(f"工作空间不存在 {work}")
    config = work / "action-models.json"
    if explicit is not None:
        base = explicit
        source = "--library"
    elif config.is_file():
        info = json.loads(config.read_text("utf-8-sig"))
        if (
            not isinstance(info, dict)
            or not isinstance(info.get("library"), str)
            or not info["library"].strip()
        ):
            raise ValueError(f"{config} 需要非空字符串字段 library。")
        base = info["library"]
        source = "action-models.json"
    elif os.getenv("PIXEL_ACTION_MODELS", "").strip():
        base = os.environ["PIXEL_ACTION_MODELS"]
        source = "PIXEL_ACTION_MODELS"
    else:
        base = "action-models"
        source = "workspace"
    if not str(base).strip():
        raise ValueError("模板目录不能为空。")
    directory = Path(str(base).strip()).expanduser()
    if not directory.is_absolute():
        directory = work / directory
    directory = directory.resolve()
    if directory == work or work.is_relative_to(directory) or directory == Path(directory.anchor):
        raise ValueError("请选择独立的模板子目录，不可使用整个工作空间、其父目录或盘符根目录。")
    if directory.is_relative_to(INSTALL_ROOT):
        raise ValueError("不能把技能安装目录当作可写模板库。")
    return directory, source


def populate(root, fill=False):
    """Seed new/empty folders only. Exclusive creation never overwrites a user edit."""
    root.mkdir(parents=True, exist_ok=True)
    if any(root.glob("*/*/*/prompt.md")):
        raise ValueError(
            "检测到旧版三层模板库。请用 migrate --source 旧库 --library 新目录迁移，原目录不会改动。"
        )
    if not fill and any(root.iterdir()):
        return 0
    if not SEED.is_dir():
        raise FileNotFoundError("模板种子缺失，请保留完整技能目录。")
    written = 0
    for item in sorted(SEED.rglob("*")):
        if not item.is_file() or item.suffix.lower() not in (".png", ".md"):
            continue
        target = inside(root, item.relative_to(SEED))
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with item.open("rb") as fp, target.open("xb") as dest:
                shutil.copyfileobj(fp, dest)
        except FileExistsError:
            continue
        written += 1
    return written


VIEWS = ("side2", "iso8", "topdown4", "everyday")
DEFAULT_DIR = {"side2": "R", "iso8": "SE", "topdown4": "S", "everyday": "SE"}
DIRS = {
    "side2": ("R", "L"),
    "iso8": ("SE", "E", "S", "NE", "N", "SW", "W", "NW"),
    "topdown4": ("S", "E", "N", "W"),
    "everyday": ("SE", "NE", "SW", "NW"),
}
HEIGHTS = {"chibi_32": 25, "cozy_48": 38, "studio_64": 56, "heroic_128": 90, "side_chibi_64": 54}
SIZES = {"chibi_32": (2184, 1638), "cozy_48": (2100, 1575), "studio_64": (2160, 1620)}
KEY = (255, 0, 255)
BY_DIR = {
    "R": "右",
    "L": "左",
    "N": "上方背面",
    "E": "右",
    "W": "左",
    "S": "下方正面",
    "SE": "右下",
    "SW": "左下",
    "NE": "右上背面",
    "NW": "左上背面",
}


def shape(view, body=None, direction=None, layout=None):
    body = body or ("side_chibi_64" if view == "side2" else "studio_64")
    direction = direction or DEFAULT_DIR[view]
    if body not in ARCH_GRID or direction not in DIRS[view]:
        raise ValueError(f"不支持 {view} / {body} / {direction}")
    if (view == "side2") != (body == "side_chibi_64") or (view == "everyday" and body != "studio_64"):
        raise ValueError("横版使用 side_chibi_64，日常使用 studio_64。")
    if not layout:
        layout = "2x4" if view in ("iso8", "topdown4") and body in SIZES else "1x4"
    if layout not in ("1x4", "2x4"):
        raise ValueError("布局必须为 1x4 或 2x4。")
    if layout == "2x4" and (body not in SIZES or view == "everyday"):
        raise ValueError("该体型使用横向四格卡。")
    spec = ARCH_GRID[body] if layout == "1x4" else ARCH_GRID_2X4[body]
    return dict(
        view=view,
        body=body,
        direction=direction,
        layout=layout,
        grid=spec["grid"],
        centers=spec["centers"],
        bases=spec.get("row_base_y") or [spec["base_y"]],
        output=(2560, 1440) if layout == "1x4" else SIZES[body],
        cell=spec["cell"],
        target=HEIGHTS[body],
        foot=spec["foot_y"],
        count=4 if layout == "1x4" else 8,
    )


def token(value):
    """A single user-defined folder name, independent of motion and projection."""
    if not isinstance(value, str) or not value.strip() or value.strip() != value:
        raise ValueError("名字不能为空或带首尾空格。")
    if (
        value.endswith(".")
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', value)
        or re.fullmatch(r"(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(\..*)?", value, re.I)
        or len(value.encode("utf-16-le")) > 2 * 255
    ):
        raise ValueError("名称须为单个有效文件夹名，不能包含路径、保留名或非法字符。")
    return value


def inside(root, rel):
    root = root.resolve()
    p = (root / rel).resolve()
    if not p.is_relative_to(root):
        raise ValueError("模板路径必须位于指定模板库内。")
    return p


def variant_dir(root, action, variant):
    root = root.resolve()
    dest = root / token(action) / token(variant)
    if inside(root, dest) != dest:
        raise ValueError("动作或变体目录不可重定向至其他位置。")
    return dest


def locate(root, rel):
    parts = Path(rel).parts
    if len(parts) == 3 and parts[-1] == "template.png":
        parts = parts[:2]
    if len(parts) != 2:
        raise ValueError("请指定 动作名/变体名，例如 行走/12帧-向右-横版64。")
    folder = variant_dir(root, *parts)
    for name in ("template.png", "prompt.md"):
        p = folder / name
        if not p.is_file() or p.is_symlink() or inside(root, p) != p:
            raise ValueError(f"模板缺少有效的 {name}，请检查 {folder}。")
    return folder


def list_models(root, query=""):
    for folder in sorted(root.glob("*/*")):
        if not folder.is_dir() or folder.is_symlink():
            continue
        folder = inside(root, folder)
        md = inside(folder, "prompt.md")
        text = md.read_text("utf-8-sig") if md.is_file() else ""
        action, variant = folder.parent.name, folder.name
        rel = folder.relative_to(root.resolve()).as_posix()
        if query.casefold() in (rel + " " + text).casefold():
            yield dict(
                id=rel,
                action=action,
                variant=variant,
                label=f"{action} · {variant}",
                files=[p.name for p in sorted(folder.glob("*.png"))],
            )


def default_variant(spec, count):
    camera = {"iso8": "斜视", "topdown4": "俯视", "side2": "横版", "everyday": "日常"}[spec["view"]]
    direction = {
        "S": "向下",
        "N": "向上",
        "E": "向右",
        "W": "向左",
        "L": "向左",
        "R": "向右",
        "NE": "右上",
        "NW": "左上",
        "SE": "右下",
        "SW": "左下",
    }[spec["direction"]]
    return f"{count}帧-{direction}-{camera}{spec['cell']}"


IMAGE = "template.png"
NOTES = "prompt.md"
DIVIDER = "\n## 帧参数\n"
FENCE = "`" * 3


def _description(folder):
    text = (folder / NOTES).read_text("utf-8-sig").strip()
    prose, sep, block = text.partition(DIVIDER)
    if prose.startswith("# "):
        prose = prose.partition("\n")[2].strip()
    if not prose:
        raise ValueError(f"{folder} 的辅助提示词为空。")
    if not sep:
        # A hand-made pair with plain text is still usable as a drawing reference.
        return prose, None
    block = block.strip()
    if not block.startswith(FENCE + "json\n") or not block.endswith(FENCE):
        raise ValueError("帧参数应为 JSON 代码块。")
    meta = json.loads(block[len(FENCE) + 4 : -len(FENCE)])
    if not isinstance(meta, dict):
        raise ValueError("请检查帧参数。")
    return prose, meta


def _geometry(meta):
    layout = meta["layout"]
    if layout not in ("reference", "cells", "1x4", "2x4"):
        raise ValueError("未知的模板布局。")
    spec = shape(
        meta["view"], meta["body"], meta["direction"], layout if layout in ("1x4", "2x4") else "1x4"
    )
    cols, rows = meta["columns"], meta["rows"]
    if type(cols) != int or type(rows) != int or min(cols, rows) < 1 or cols * rows > 4352:
        raise ValueError("无效的模板行列数。")
    n = len(meta["frameMs"])
    if not 1 <= n <= min(cols * rows, 4096) or any(type(v) != int or v < 1 for v in meta["frameMs"]):
        raise ValueError("帧时长须为正整数，且有效帧数不能超过模板格数。")
    if layout == "reference":
        if (cols, rows, n) != (1, 1, 1):
            raise ValueError("比例参考必须为单格。")
        return None
    if layout == "cells":
        size = spec["cell"]
        grid = (size * cols, size * rows)
        factor = max(1, min(12, 2560 // max(grid)))
        spec.update(
            grid=grid,
            output=tuple(v * factor for v in grid),
            layout="cells",
            centers=[size * j + size // 2 for j in range(cols)],
            bases=[size * j + spec["foot"] for j in range(rows)],
            count=cols * rows,
        )
    elif (cols, rows) != (4, spec["count"] // 4):
        raise ValueError("行列数与卡片规格不符。")
    if "playback" in meta:
        play = meta["playback"]
        if (
            not isinstance(play, dict)
            or type(play.get("loop")) is not bool
            or ("hitFrom" in play and play["hitFrom"] not in ("front", "rear"))
            or play.get("anchor") not in ("head", "motion", "center")
            or not isinstance(play.get("pivot"), list)
            or len(play["pivot"]) != 2
            or any(type(v) not in (int, float) or not 0 <= v <= spec["cell"] for v in play["pivot"])
        ):
            raise ValueError("动作的循环、对齐或原点参数无效。")
        spec["playback"] = play
    return spec


def _pose_tiles(image, spec, grid, valid):
    """Read a card on its authored pixel grid, keeping the original pose offsets."""
    cols, rows = grid
    w, h = spec["grid"]
    raw = image.convert("RGB").resize((w, h), Image.Resampling.NEAREST)
    for i in range(valid):
        r, c = divmod(i, cols)
        top, left = h * r // rows, w * c // cols
        tile = raw.crop((left, top, w * (c + 1) // cols, h * (r + 1) // rows))
        a = np.asarray(tile)
        y, x = np.where(np.any(a != KEY, axis=2))
        if not len(y):
            raise ValueError(f"第 {i+1} 格没有有效姿势。")
        bounds = (int(x.min()), int(y.min()), int(x.max()) + 1, int(y.max()) + 1)
        dx = left - spec["centers"][c] + spec["cell"] // 2
        dy = top - spec["bases"][r] + spec["foot"]
        yield tile.crop(bounds), [bounds[0] + dx, bounds[1] + dy, bounds[2] + dx, bounds[3] + dy]


def stored_plan(root, rel):
    folder = locate(root, rel)
    _, meta = _description(folder)
    if meta is None:
        raise ValueError("手工模板没有帧参数。请用 extract --grid 指定列数和行数，或用 add 登记规格。")
    spec = _geometry(meta)
    if not spec:
        raise ValueError("单人比例参考不能作为动作计划。")
    dims = (meta["columns"], meta["rows"])
    n = len(meta["frameMs"])
    with Image.open(folder / IMAGE) as im:
        bounds = [box for _, box in _pose_tiles(im, spec, dims, n)]
    return dict(
        spec=spec,
        frames=n,
        frameMs=meta["frameMs"],
        cardGrid=dims,
        pages=[dict(card=IMAGE, valid=n, padding=spec["count"] - n)],
        poseBounds=bounds,
    )


def make_prompt(root, rel, reference=None, note=""):
    folder = locate(root, rel)
    body, meta = _description(folder)
    spec = _geometry(meta) if meta else None
    ref = Path(reference).resolve(strict=True) if reference else None
    return {
        "inputs": [str(ref) if ref else "角色定稿", str(folder / IMAGE)],
        "spec": spec,
        "prompt": "\n".join(s for s in (body, note) if s),
    }


def _guide(meta, detail):
    spec = _geometry(meta)
    if spec:
        cols, rows = meta["columns"], meta["rows"]
        n = len(meta["frameMs"])
        width, height = spec["output"]
        facing = BY_DIR[spec["direction"]]
        subject = "起始站姿朝" if "playback" in spec else "角色朝"
        layout = f"保持 {cols} 列 × {rows} 行，从左至右、从上到下共 {n} 帧。{subject}{facing}。画布比例按 {width}×{height}。"
        source = spec.get("playback", {}).get("hitFrom")
        if source and spec["view"] == "side2":
            opposite = "左" if facing == "右" else "右"
            incoming, head = (opposite, facing) if source == "rear" else (facing, opposite)
            layout += f"冲击来自画面{incoming}侧。仰卧时头在{head}、脚在{incoming}。"
        if cols * rows > n:
            layout += f"末尾 {cols*rows-n} 格为补位，保持纯底色。"
        if spec["direction"] in ("N", "NE", "NW"):
            layout += " 背面不露眼睛或正脸。"
    else:
        layout = "画一个面向右边的站立角色，保持 1:1 正方形画布。"
    return (
        "\n\n".join(
            [
                "# 动作提示词",
                "请按图一的角色定稿，为图二的灰模逐格换装。姿势、支撑脚和离地高度跟随灰模，脸型、比例、服装、颜色和持物侧别以角色定稿为准。"
                + layout,
                detail.strip(),
                "保持像素硬边，画面完整，角色之间留净空。背景为均匀纯品红 #FF00FF，无文字、格线、场景、投影或残留灰模。",
            ]
        )
        + "\n"
        + DIVIDER
        + "\n"
        + FENCE
        + "json\n"
        + json.dumps(meta, ensure_ascii=False, separators=(", ", ": "))
        + "\n"
        + FENCE
        + "\n"
    )


def verify_folder(root, rel):
    folder = locate(root, rel)
    if {p.name for p in folder.iterdir()} != {IMAGE, NOTES}:
        raise ValueError("每个变体目录只能包含 template.png 和 prompt.md。")
    _, meta = _description(folder)
    if not meta:
        with Image.open(folder / IMAGE) as im:
            if im.format != "PNG":
                raise ValueError("模板图片必须为 PNG。")
            im.verify()
        return
    spec = _geometry(meta)
    if spec:
        card_check(folder / IMAGE, spec, meta["columns"], len(meta["frameMs"]))
    else:
        with Image.open(folder / IMAGE) as im:
            if im.format != "PNG" or im.size != (1024, 1024):
                raise ValueError("单张比例参考应为 1024×1024 PNG。")
            im.verify()


def card_check(path, spec, columns=4, valid=None):
    """Require real visible pose pixels in every cell on a plain chroma-key background."""
    with Image.open(path) as src:
        if src.format != "PNG" or src.size != tuple(spec["output"]):
            raise ValueError(f"{path.name} 需要 PNG，尺寸 {spec['output']}，当前 {src.size}")
        if "A" in src.getbands() and src.getchannel("A").getextrema()[0] < 255:
            raise ValueError("参考卡应使用实色品红背景。")
        rgb = np.asarray(src.convert("RGB"))
    r, g, b = rgb.transpose(2, 0, 1)
    fg = (r != 255) | (g != 0) | (b != 255)
    sample = rgb[::6, ::6][fg[::6, ::6]]
    if len(sample) and np.mean(np.ptp(sample, axis=1) > 48) > 0.10:
        raise ValueError("模板必须是灰模，彩色角色请用 reverse。")
    rows = spec["count"] // columns
    valid = spec["count"] if valid is None else valid
    h, w = fg.shape
    if fg[:2].any() or fg[-2:].any() or fg[:, :2].any() or fg[:, -2:].any():
        raise ValueError("卡片边界有前景或底色不纯。")
    for i in range(spec["count"]):
        r, c = divmod(i, columns)
        region = fg[r * h // rows : (r + 1) * h // rows, c * w // columns : (c + 1) * w // columns]
        if i >= valid:
            if region.any():
                raise ValueError(f"第 {i+1} 格应留空。")
            continue
        if region.mean() < 0.004 or region.mean() > 0.78:
            raise ValueError(f"第 {i+1} 格为空或背景色不匹配。")
        if region[:, 0].any() or region[:, -1].any() or region[0].any() or region[-1].any():
            raise ValueError(f"第 {i+1} 格可能串格。")
    return True


def _compact_grid(count):
    if count < 4:
        return count, 1
    if count <= 16:
        return (3, 3) if count == 9 else (4, math.ceil(count / 4))
    cols = math.ceil(math.sqrt(count * 4 / 3))
    return cols, math.ceil(count / cols)


def metadata(spec, times, layout, grid):
    data = dict(
        view=spec["view"],
        body=spec["body"],
        direction=spec["direction"],
        layout=layout,
        columns=grid[0],
        rows=grid[1],
        frameMs=times,
    )
    if "playback" in spec:
        data["playback"] = spec["playback"]
    return data


def square_page(spec):
    """Four full-size cells; a horizontal body may span more than a legacy 48 px slot."""
    return _geometry(metadata(spec, [1] * 4, "cells", (4, 1)))


def _bytes(image):
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def _combine(cards, spec, times):
    """Collapse work pages into one contact sheet, without downscaling the pose pixels."""
    n = len(times)
    if not (len(cards) - 1) * spec["count"] < n <= len(cards) * spec["count"]:
        raise ValueError("页数与有效帧不一致。")
    meta = metadata(spec, times, "cells", _compact_grid(n))
    target = _geometry(meta)
    cell = spec["cell"]
    board = Image.new("RGB", target["grid"], KEY)
    k = 0
    for card in cards:
        if hasattr(card, "seek"):
            card.seek(0)
        with Image.open(card) as im:
            for tile, box in _pose_tiles(im, spec, (4, spec["count"] // 4), min(n - k, spec["count"])):
                if max(tile.size) > cell - 2:
                    raise ValueError("单帧无法保留间距，请校正原始姿势。")
                row, col = divmod(k, meta["columns"])
                x = max(1, min(box[0], cell - tile.width - 1))
                y = max(1, min(box[1], cell - tile.height - 1))
                board.paste(tile, (col * cell + x, row * cell + y))
                k += 1
    return _bytes(board.resize(target["output"], Image.Resampling.NEAREST)), meta


def write_pair(root, action, variant, content, meta, detail, replace=False):
    dest = variant_dir(root, action, variant)
    if dest.exists():
        if not dest.is_dir() or any(
            f.name not in (IMAGE, NOTES) or f.is_symlink() or not f.is_file() for f in dest.iterdir()
        ):
            raise ValueError(f"目录已有其他文件或子目录，请换一个变体名 {dest}")
        if any(dest.iterdir()) and not replace:
            raise FileExistsError(f"同名变体已存在 {dest}。更新时用 --replace。")
    if not detail.strip():
        raise ValueError("辅助提示词不能为空。")
    notes = _guide(meta, detail)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Prepare both files before publishing; keep a failed replacement recoverable.
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".template-") as tmp:
        stage = Path(tmp) / "complete"
        stage.mkdir()
        (stage / IMAGE).write_bytes(content)
        (stage / NOTES).write_text(notes, encoding="utf-8")
        saved = Path(tmp) / "previous"
        if dest.exists():
            if not replace and any(dest.iterdir()):
                raise FileExistsError(dest)
            dest.rename(saved)
        try:
            stage.rename(dest)
        except BaseException:
            if saved.exists():
                saved.rename(dest)
            raise
    return dest


def publish(cards, root, spec, action, detail, replace=False, *, variant=None, times=None):
    if not cards:
        raise ValueError("未指定模板图。")
    if times is None:
        times = [120] * (len(cards) * spec["count"])
    n = len(times)
    for card in cards:
        card_check(card, spec)
    if len(cards) == 1 and n == spec["count"]:
        card = cards[0]
        content = card.getvalue() if hasattr(card, "getvalue") else card.read_bytes()
        meta = metadata(spec, times, spec["layout"], (4, n // 4))
    else:
        content, meta = _combine(cards, spec, times)
    label = variant if variant is not None else default_variant(spec, n)
    return write_pair(root, action, label, content, meta, detail, replace)
