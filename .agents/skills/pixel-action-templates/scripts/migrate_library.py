"""Convert former view/body/motion libraries to standalone action/variant pairs."""

from collections import defaultdict
from pathlib import Path
import re

from PIL import Image
from model_store import (
    DEFAULT_DIR,
    HEIGHTS,
    VIEWS,
    default_variant,
    inside,
    metadata,
    publish,
    shape,
    token,
    write_pair,
)

# Only the original bundled folder names get friendly defaults; custom names survive untouched.
NAMES = {
    "idle": "待机",
    "run": "跑步",
    "walk": "行走",
    "jump": "跳跃",
    "walk-12": "行走",
    "palm-pulse": "普攻",
    "arc-release": "特殊攻击",
    "project-spark": "施法",
    "fall-forward": "倒地",
    "reference": "待机",
    "uni_sleep_bed": "卧床睡觉",
    "uni_nap_desk": "趴桌打盹",
    "uni_chat": "聊天",
    "uni_argue": "争执",
    "uni_happy": "欢呼",
    "uni_toast_tea": "举杯",
    "uni_eat_bowl": "吃饭",
    "uni_snack": "吃零食",
    "uni_surprised": "吃惊",
    "uni_sad_sigh": "叹气",
    "uni_bow_greet": "抱拳行礼",
    "uni_wave_beckon": "挥手",
    "uni_stretch_yawn": "伸懒腰",
    "uni_clap_cheer": "鼓掌",
}


def detail_from_notes(text):
    lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(
            (
                "# ",
                "- ref2_",
                "按顺序播放，各帧毫秒数",
                "每帧毫秒数按顺序",
                "优先用 2x4 卡",
                "先画 h0",
                "八格按先上排",
                "仅供定稿",
                "建议每帧 ",
            )
        ):
            continue
        line = line.split("默认卡朝东南，文件名带 NE")[0].strip()
        if line:
            lines.append(line)
    return "\n".join(lines) or "保持模板中的相对位置和朝向，按顺序完成动作。"


def _group(folder, view, body, text):
    groups = defaultdict(list)
    valid = {k: int(n) for k, n in re.findall(r"^- (.+?\.png) 前 (\d+) 格有效", text, re.M)}
    for path in sorted(folder.glob("*.png")):
        path = inside(folder, path)
        if path.name == "ref_pose_idle_R.png":
            yield "reference", shape(view, body, "R"), [path], [120]
            continue
        with Image.open(path) as im:
            layout = "2x4" if im.width / im.height < 1.52 else "1x4"
        matches = re.findall(r"_(SE|SW|NE|NW|N|S|E|W|R|L)(?=_|$)", path.stem)
        direction = matches[-1] if matches else DEFAULT_DIR[view]
        suffix = re.search(r"_(p|h)(\d+)$", path.stem)
        index = int(suffix[2]) if suffix else 0
        key = (
            direction,
            layout,
            suffix[1] if suffix else "",
            path.stem[: suffix.start()] if suffix else path.stem,
        )
        groups[key].append((index, path))
    for (direction, layout, kind, _), items in groups.items():
        pages = sorted(items)
        if kind:
            first = int(kind == "p")
            if [i for i, _ in pages] != list(range(first, first + len(pages))) or (
                kind == "h" and len(pages) != 2
            ):
                raise ValueError(f"分段不完整，请检查 {folder}。")
        spec = shape(view, body, direction, layout)
        t = re.search(r"[每各]帧毫秒数(?:按顺序)?为\s*([\d、,， ]+)", text)
        step = re.search(r"每帧\s*(\d+)\s*毫秒", text)
        n = sum(valid.get(p.name, spec["count"]) for _, p in pages)
        times = list(map(int, re.findall(r"\d+", t[1]))) if t else [int(step[1]) if step else 120] * n
        if n != len(times) or min(times) <= 0:
            raise ValueError(f"帧时长不一致 {folder}")
        yield kind, spec, [p for _, p in pages], times


def migrate(src, root):
    """Read an old library; never remove or overwrite the source or another variant."""
    src = Path(src).resolve(strict=True)
    root = root.resolve()
    if not src.is_dir() or src.is_relative_to(root) or root.is_relative_to(src):
        raise ValueError("请将旧库和新库放在独立目录。")
    if root.exists() and any(root.iterdir()):
        raise ValueError("迁移目标须为新目录或空目录，避免覆盖已有模板。")
    tasks = []
    used = set()
    for folder in sorted(src.glob("*/*/*")):
        if not folder.is_dir():
            continue
        view, body, old = folder.relative_to(src).parts
        if view not in VIEWS or body not in HEIGHTS:
            continue
        folder = inside(src, folder)
        notes = inside(folder, "prompt.md")
        text = notes.read_text("utf-8-sig")
        detail = detail_from_notes(text)
        if old == "walk-12" and "按三个文件" in detail:
            detail = "十二格连成一次完整的步态周期。近腿与远腿交替向前，支撑脚触地。换行时延续上一格，不从头迈步。"
        action = token(NAMES.get(old, old))
        for kind, spec, paths, times in _group(folder, view, body, text):
            variant = default_variant(spec, len(times))
            if kind == "h":
                variant += "-方格版"
            if kind == "reference":
                variant += "-比例参考"
            key = (action.casefold(), variant.casefold())
            if key in used:
                raise ValueError(f"迁移命名冲突 {action}/{variant}")
            used.add(key)
            tasks.append((action, variant, kind, spec, paths, times, detail))
    if not tasks:
        raise ValueError("未找到旧版的视角/体型/动作名目录。")
    if sum(len(t[4]) for t in tasks) != len(list(src.rglob("*.png"))):
        raise ValueError("存在未识别的 PNG，未开始迁移。请检查旧库结构。")
    for action, variant, kind, spec, paths, times, detail in tasks:
        if kind == "reference":
            with Image.open(paths[0]) as ref:
                if ref.format != "PNG" or ref.size != (1024, 1024):
                    raise ValueError(f"参考规格不符 {paths[0]}")
            write_pair(
                root,
                action,
                variant,
                paths[0].read_bytes(),
                metadata(spec, times, "reference", (1, 1)),
                detail,
            )
        else:
            publish(paths, root, spec, action, detail, variant=variant, times=times)
    return dict(
        sourceImages=sum(len(t[4]) for t in tasks),
        actions=len({t[0] for t in tasks}),
        variants=len(tasks),
        frames=sum(len(t[5]) for t in tasks),
        library=str(root),
    )
