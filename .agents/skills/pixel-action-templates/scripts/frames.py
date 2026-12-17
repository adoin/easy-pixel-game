"""Local, model-neutral action cards, pose inversion, extraction and timing."""

from __future__ import annotations

import argparse, json, sys
from pathlib import Path

sys.dont_write_bytecode = True
import numpy as np
from PIL import Image
from model_store import (
    choose_library,
    populate,
    INSTALL_ROOT,
    VIEWS,
    HEIGHTS,
    KEY,
    shape,
    token,
    list_models,
    make_prompt,
    verify_folder,
    publish,
    default_variant,
    metadata,
    write_pair,
    _geometry,
    square_page,
    card_check,
    inside,
)
from frame_source import read_frames, png64, motion_kind, pair
from timing import normalized_ms
from migrate_library import detail_from_notes, migrate, NAMES
from reverse_pose import estimate, editor, export_cards
from ik_actions import NATIVE, MODES, recipe, generate
import supine_ik
from timing import retime_pose
from chat_sheet import extract, chroma, components
from nb3.build_mannequin_library import COL_OUTLINE, COL_LEFT, COL_MID, COL_RIGHT


def fmt(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def header(p):
    p.add_argument("--view", choices=VIEWS, default="side2")
    p.add_argument("--body", choices=list(HEIGHTS))
    p.add_argument("--dir", dest="direction")
    p.add_argument("--layout", choices=["1x4", "2x4"])


def output_args(p):
    p.add_argument("--output", type=Path, required=True, help="独立工作目录")
    p.add_argument("--replace", action="store_true", help="允许在当前同名工作目录重新生成，不清空旧目录")


def time_args(p):
    p.add_argument("--frames", type=int, help="重新计算的姿势数，保留骨长")
    p.add_argument("--cycle-ms", type=int, help="整段时长，单位为毫秒")
    p.add_argument("--loop", action=argparse.BooleanOptionalAction, default=None)


def library_arg(p):
    p.add_argument(
        "--workspace", type=Path, default=argparse.SUPPRESS, help="调用项目的根目录，默认进程工作目录"
    )
    p.add_argument("--library", default=argparse.SUPPRESS, help="指定模板库，优先于项目配置和环境变量")


def parsing():
    ap = argparse.ArgumentParser(description=__doc__)
    library_arg(ap)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", help="在当前工作空间或指定目录建立模板库")
    library_arg(p)
    p.add_argument("--fill-missing", action="store_true", help="只补齐缺失的内置卡片和说明")
    p = sub.add_parser("migrate", help="从旧库复制并合并模板到新的空目录，保留旧库")
    library_arg(p)
    p.add_argument("--source", required=True, type=Path)
    p = sub.add_parser("list", help="按目录或动作名检索模板")
    library_arg(p)
    p.add_argument("query", nargs="?", default="")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("prompt", help="组合参考图路径和绘图提示词")
    library_arg(p)
    p.add_argument("template")
    p.add_argument("--reference")
    p.add_argument("--note", default="")
    p.add_argument("--provider", type=str.lower, choices=("chatgpt", "imagegen"))
    p = sub.add_parser("verify", help="检查模板库的卡片、规格和提示词")
    library_arg(p)
    p = sub.add_parser("ik", help="内置骨架或自定义关键帧，按实际时间插值解算")
    library_arg(p)
    output_args(p)
    time_args(p)
    header(p)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--preset", choices=[*NATIVE, *MODES, supine_ik.PRESET])
    group.add_argument("--keys", type=Path, help="自定义关键帧 JSON")
    p.add_argument("--hit-from", choices=("front", "rear"), help="倒地身亡的受击来源，相对起始朝向")
    p.add_argument("--name")
    p.add_argument("--variant", type=token, help="可选，记录入库时的默认变体名")
    p.add_argument("--prompt")
    p = sub.add_parser("reverse", help="从现有帧序列估计动作，反向生成模板")
    library_arg(p)
    output_args(p)
    time_args(p)
    header(p)
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--variant", type=token, help="可选，记录入库时的默认变体名")
    p.add_argument("--prompt", default="")
    p.add_argument("--pattern", default="*")
    p.add_argument("--grid", help="输入图集列数x行数")
    p.add_argument("--cell", help="输入单格宽x高")
    p.add_argument("--row", type=int)
    p.add_argument("--action")
    p.add_argument("--unit")
    p.add_argument("--layers", default="1,3")
    p.add_argument("--key", help="实底色，如 #FF00FF")
    p.add_argument("--tolerance", type=int, default=48)
    p.add_argument("--alpha", type=int, default=90)
    p.add_argument("--pick", help="逗号分隔的原始帧索引，从 0 开始")
    p.add_argument("--samples", type=int, help="先均匀选取原始关键帧")
    p.add_argument("--ms", type=int)
    p.add_argument("--durations")
    p.add_argument("--mode", choices=["mannequin", "silhouette"], default="mannequin")
    p.add_argument("--height", type=float, help="站立高度，使用原图坐标")
    p.add_argument("--hand-color", default="auto", help="auto、none 或手掌色 #RRGGBB")
    p.add_argument(
        "--motion",
        choices=["auto", "walk", "run", "idle", "other"],
        default="auto",
        help="原始动作类别，根据输入识别，独立于输出名称",
    )
    p.add_argument("--lead", choices=["near", "far"], default="far", help="行走、跑步第一步迈出的腿")
    p.add_argument("--no-editor", action="store_true")
    p = sub.add_parser("render", help="从校正后的姿势重新解算模板")
    library_arg(p)
    output_args(p)
    time_args(p)
    p.add_argument("--poses", type=Path, required=True)
    p.add_argument("--name")
    p.add_argument("--variant", type=token, help="可选，记录入库时的默认变体名")
    p.add_argument("--prompt")
    p.add_argument("--free-joints", action="store_true")
    p = sub.add_parser("extract", help="从 ChatGPT 输出等比切帧、去底、配时和逐格镜像")
    library_arg(p)
    output_args(p)
    header(p)
    p.add_argument("--input", dest="inputs", type=Path, nargs="+", required=True)
    p.add_argument("--grid", help="合并卡的列数x行数，如 4x3")
    plan = p.add_mutually_exclusive_group()
    plan.add_argument("--plan", type=Path)
    plan.add_argument("--template", help="从动作名/变体名恢复有效格数和帧时长")
    p.add_argument("--valid", type=int)
    p.add_argument("--height", type=int)
    p.add_argument("--threshold", type=int, default=128)
    p.add_argument("--key", default="#ff00ff")
    p.add_argument("--tolerance", type=int, default=68)
    p.add_argument("--colors", type=int, default=0)
    p.add_argument("--anchor", choices=["head", "center", "motion"])
    p.add_argument("--page-scale", action="store_true")
    p.add_argument("--lift")
    p.add_argument("--match-pose", action="store_true")
    p.add_argument("--head-source", type=Path)
    p.add_argument("--sampling", choices=["smooth", "nearest", "mixed"], default="mixed")
    p.add_argument("--stabilize", action="store_true")
    p.add_argument("--neck-y", type=int)
    p.add_argument("--eye-box")
    p.add_argument("--ms", type=int)
    p.add_argument("--cycle-ms", type=int)
    p.add_argument("--durations")
    p.add_argument("--mirror", action="store_true")
    p = sub.add_parser("preview", help="用两个输出目录制作同步离线对照页，可多次提供 --pair")
    library_arg(p)
    output_args(p)
    p.add_argument("--pair", action="append", nargs=3, metavar=("LABEL", "LEFT", "RIGHT"), required=True)
    p.add_argument("--title", default="动作预览")
    p.add_argument("--one-shot", action="append", default=[])
    p = sub.add_parser("add", help="检查并收录模板，只写入参考图和提示词")
    library_arg(p)
    header(p)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--work", type=Path)
    g.add_argument("--input", type=Path, nargs="+")
    p.add_argument("--action", "--name", dest="name", help="一级动作名")
    p.add_argument("--variant", help="二级变体名，可自由命名")
    p.add_argument("--grid", help="直接提供一张多格卡时指定 列x行，例如 4x3")
    p.add_argument("--valid", type=int, help="有效格数，按行优先")
    timing = p.add_mutually_exclusive_group()
    timing.add_argument("--ms", type=int, help="每帧毫秒数")
    timing.add_argument("--durations", help="逗号分隔的逐帧毫秒数")
    p.add_argument("--prompt")
    p.add_argument("--normalize", action="store_true")
    p.add_argument("--replace", action="store_true")
    return ap


def normalize_card(src, spec, columns=4, valid=None):
    # Requantize a new greyscale card made by ChatGPT, never an identity image.
    with Image.open(src) as f:
        im = chroma(f)
    a = np.asarray(im).astype(np.int16)
    fg = a[a[..., 3] > 110, :3]
    if not len(fg) or np.mean(np.ptp(fg, axis=1) > 45) > 0.10:
        raise ValueError("请提供灰色模板。需要从彩色角色提取姿势时使用 reverse。")
    w, h = spec["grid"]
    rows = spec["count"] // columns
    poses = components(im, columns, rows, valid=valid)
    # A user-supplied grid can have non-square cells. Apply the same isotropic
    # transform to every pose so changing a label cannot stretch a character.
    canvas = Image.new("RGB", (w, h), KEY)
    scale = min(w / im.width, h / im.height)
    sw, sh = im.width / columns, im.height / rows
    for i, pose in enumerate(poses):
        row, col = divmod(i, columns)
        x, y, x1, y1 = pose["rawBox"]
        tile = pose["image"].resize(
            (max(1, round((x1 - x) * scale)), max(1, round((y1 - y) * scale))), Image.Resampling.NEAREST
        )
        ox = round((col + 0.5) * w / columns + (x - (col + 0.5) * sw) * scale)
        oy = round((row + 0.5) * h / rows + (y - (row + 0.5) * sh) * scale)
        canvas.paste(tile, (ox, oy), tile)
    a = np.asarray(canvas).astype(np.int32)
    pal = np.array([KEY, COL_OUTLINE[:3], COL_LEFT[:3], COL_MID[:3], COL_RIGHT[:3]], dtype=np.int32)
    select = np.argmin(((a[:, :, None, :] - pal[None, None, :, :]) ** 2).sum(3), axis=2)
    return Image.fromarray(pal[select].astype(np.uint8)).resize(
        tuple(spec["output"]), Image.Resampling.NEAREST
    )


def add_model(a):
    import io

    if a.work:
        if a.grid or a.normalize or a.valid is not None:
            raise ValueError("工作目录已记录图格，只为 --input 指定 --grid、--normalize 或 --valid。")
        plan = json.loads((a.work / "report.json").read_text("utf-8-sig"))
        source = plan["spec"]
        if source["layout"] == "cells":
            spec = square_page(source)
        else:
            spec = shape(source["view"], source["body"], source["direction"], source["layout"])
        src = a.work / "cards"
        cards = [inside(src, row["card"]) for row in plan["pages"]]
        text = (src / "prompt.md").read_text("utf-8-sig")
        action = a.name or plan.get("actionName") or text.splitlines()[0].lstrip("# ").split(" · ")[0]
        if a.variant is None:
            a.variant = plan.get("variant")
        detail = a.prompt or plan.get("prompt") or detail_from_notes(text)
        n = plan["frames"]
        times = plan["frameMs"]
    else:
        if not a.name or not a.prompt:
            raise ValueError("直接导入需要 --action 和 --prompt。")
        spec = shape(a.view, a.body, a.direction, a.layout)
        action, detail = a.name, a.prompt
        if a.grid and len(a.input) != 1:
            raise ValueError("--grid 适用于单张模板，多张原卡按 --layout 合并。")
        grid = pair(a.grid) if a.grid else None
        n = (
            a.valid
            if a.valid is not None
            else (grid[0] * grid[1] if grid else len(a.input) * spec["count"])
        )
        times = 120
        cards = a.input
    if not 1 <= n <= 4096:
        raise ValueError("有效帧数应在 1 到 4096 之间。")
    if a.ms is not None:
        times = a.ms
    if a.durations:
        times = [int(x) for x in a.durations.split(",")]
    times = normalized_ms(times, n)
    if a.grid:
        with Image.open(cards[0]) as raw:
            native = grid == (4, spec["count"] // 4) and raw.size == tuple(spec["output"])
        meta = metadata(spec, times, spec["layout"] if native else "cells", grid)
        spec = _geometry(meta)
    if a.normalize:
        converted = []
        for path in cards:
            stream = io.BytesIO()
            normalize_card(path, spec, grid[0] if grid else 4, n if grid else None).save(stream, "PNG")
            stream.name = path.name
            stream.seek(0)
            converted.append(stream)
        cards = converted
    if a.grid:
        card_check(cards[0], spec, grid[0], n)
        content = cards[0].getvalue() if a.normalize else cards[0].read_bytes()
        label = a.variant if a.variant is not None else default_variant(spec, n)
        return write_pair(a.library, action, label, content, meta, detail, a.replace)
    return publish(cards, a.library, spec, action, detail, a.replace, variant=a.variant, times=times)


def preview(a):
    def track(path):
        base = Path(path)
        report = json.loads((base / "report.json").read_text("utf-8-sig"))
        skeleton = "pages" in report
        joints = None
        if report.get("jointSpace") == "cell-xy":
            joints = [f["joints"] for f in report["skeleton"]]
            if len(joints) != report["frames"]:
                raise ValueError("关节记录与动作帧数不符。")
        png = base / ("rig.png" if skeleton else "strip.png")
        n = report["frames"]
        cell = report["spec"]["cell"]
        play = report["spec"].get("playback", {})
        with Image.open(png) as pic:
            if pic.size != (cell * n, cell) or len(report["frameMs"]) != n:
                raise ValueError(f"请核对帧数和图片 {png}")
            return dict(
                src=png64(pic),
                name="姿势模板" if skeleton else "角色",
                cell=cell,
                foot=report["spec"]["foot"],
                ms=report["frameMs"],
                loop=play.get("loop", True),
                hitFrom=play.get("hitFrom"),
                pivot=play.get("pivot"),
                lookFrame=report.get("lookFrame"),
                direction=report["spec"]["direction"],
                joints=joints,
            )

    clips = []
    for label, p, q in a.pair:
        left, right = track(p), track(q)
        by_source = {left["hitFrom"], right["hitFrom"]} == {"front", "rear"}
        if by_source:
            for item in (left, right):
                item["name"] = "正面受击 · 后仰" if item["hitFrom"] == "front" else "背后受击 · 回望仰倒"
        elif left["name"] == right["name"]:
            if {left["direction"], right["direction"]} == {"R", "L"}:
                for item in (left, right):
                    item["name"] = "起始向右" if item["direction"] == "R" else "起始向左"
            else:
                left["name"] += " A"
                right["name"] += " B"
        elif len(left["ms"]) == len(right["ms"]):
            # Match each template cell to its rendered pose, even after retiming.
            rig, actor = (left, right) if left["name"] == "姿势模板" else (right, left)
            rig["ms"] = actor["ms"].copy()
        loops = label not in a.one_shot and left["loop"] and right["loop"]
        clips.append(dict(label=label, tracks=[left, right], loop=loops, realTime=by_source))
    payload = json.dumps(
        dict(title=a.title, actions=clips), ensure_ascii=False, separators=(",", ":")
    ).replace("<", r"\u003c")
    template = Path(__file__).with_name("compare.html").read_text("utf8")
    a.output.mkdir(parents=True, exist_ok=True)
    path = a.output / "index.html"
    path.write_text(template.replace("/*REVIEW_DATA*/", payload), encoding="utf8")
    print(path)


def check_store(root):
    errors = []
    count = 0
    actions = set()
    for top in root.iterdir():
        if top.is_file() and top.name == "README.md":
            continue
        if not top.is_dir() or top.is_symlink() or not any(top.iterdir()):
            errors.append([top.name, "首层应为动作文件夹。"])
            continue
        actions.add(top.name)
        for child in top.iterdir():
            try:
                verify_folder(root, child.relative_to(root))
                count += 1
            except (ValueError, KeyError, TypeError, OSError) as err:
                errors.append([str(child), str(err)])
    fmt(dict(actions=len(actions), variants=count, valid=count, errors=errors))
    return 2 if errors or count == 0 else 0


def main():
    a = parsing().parse_args()
    a.library, origin = choose_library(getattr(a, "workspace", None), getattr(a, "library", None))
    if a.cmd == "migrate":
        fmt(migrate(a.source, a.library))
        return 0
    if hasattr(a, "output"):
        target = a.output.resolve()
        if (
            target.is_relative_to(a.library)
            or a.library.is_relative_to(target)
            or target.is_relative_to(INSTALL_ROOT)
        ):
            raise ValueError("工作目录与模板库、技能安装目录须互相独立。")
    copied = populate(a.library, getattr(a, "fill_missing", False))
    if a.cmd == "init":
        fmt({"library": str(a.library), "source": origin, "filesAdded": copied})
        return 0
    if a.cmd == "list":
        items = list(list_models(a.library, a.query))
        if a.json:
            fmt(items)
        else:
            for item in items:
                print(item["id"])
        return 0
    if a.cmd == "prompt":
        result = make_prompt(a.library, a.template, a.reference, a.note)
        if a.provider:
            quality = Path(__file__).resolve().parents[2] / "pixel-sprite-generation/references/image-quality.md"
            positive, terms, negative, avoid = quality.read_text(encoding="utf-8").strip().split("\n\n")
            for title, content in ((positive, terms), (negative, avoid)):
                if content not in result["prompt"]:
                    result["prompt"] += f"\n\n{title}\n\n{content}"
        fmt(result)
        return 0
    if a.cmd == "verify":
        return check_store(a.library)
    if a.cmd == "add":
        print(add_model(a))
        return 0
    target = a.output.resolve()
    if target.exists() and any(target.iterdir()) and not a.replace:
        raise FileExistsError("输出目录非空，请选新目录。明确更新时可用 --replace。")
    if a.cmd == "preview":
        preview(a)
        return 0
    if a.cmd == "ik":
        cfg = recipe(a.preset, a.hit_from) if a.preset else json.loads(a.keys.read_text("utf-8-sig"))
        if a.keys and a.hit_from and a.hit_from != cfg.get("hitFrom"):
            raise ValueError("指定的来源与关键帧不符。切换伤害来源请用 --preset death-supine --hit-from。")
        if a.name:
            cfg["name"] = a.name
        if a.prompt:
            cfg["prompt"] = a.prompt
        if a.loop is not None:
            cfg["loop"] = a.loop
        report = generate(
            cfg, a.output, a.frames, a.cycle_ms, shape(a.view, a.body, a.direction or cfg.get("direction"), a.layout)
        )
        report["actionName"] = a.name or (NAMES.get(a.preset, cfg["name"]) if a.preset else cfg["name"])
        report["prompt"] = cfg.get("prompt", "")
    elif a.cmd == "extract":
        report = extract(a)
    else:
        frames = None
        if a.cmd == "reverse":
            frames, ms, names, selected = read_frames(a)
            doc = estimate(
                frames,
                ms,
                names,
                selected,
                shape(a.view, a.body, a.direction, a.layout),
                a.name,
                a.prompt,
                a.mode,
                a.height,
                a.hand_color,
                motion_kind(a),
                a.lead,
            )
        else:
            doc = json.loads(a.poses.read_text("utf-8-sig"))
            if a.free_joints:
                doc["freeJoints"] = True
            if a.prompt:
                doc["prompt"] = a.prompt
            if a.name:
                doc["name"] = token(a.name)
        loop = (
            a.loop
            if a.loop is not None
            else doc.get("loop", doc.get("motion") in ("idle", "walk", "run"))
        )
        doc["loop"] = loop
        doc, source = retime_pose(doc, a.frames, loop, a.cycle_ms)
        aligned = [frames[i] for i in source] if frames is not None else None
        report = export_cards(doc, a.output, aligned)
        report["actionName"] = doc["name"]
        report["prompt"] = doc.get("prompt", "")
        if a.cmd == "reverse" and not a.no_editor and a.mode == "mannequin":
            editor(doc, aligned, a.output)
    if a.cmd in ("ik", "reverse", "render"):
        report["variant"] = a.variant or report.get("variant")
        (a.output / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    fmt(
        {
            k: v
            for k, v in report.items()
            if k
            in (
                "frames",
                "frameMs",
                "cycleMs",
                "motion",
                "sourceNotes",
                "alerts",
                "pages",
                "geometryOK",
                "magentaPixels",
                "uniquePoses",
                "distinctFrames",
            )
        }
    )
    print(a.output)
    return 2 if report.get("geometryOK") is False else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, OSError, IndexError, TypeError) as err:
        print("错误", err, file=sys.stderr)
        raise SystemExit(1)
