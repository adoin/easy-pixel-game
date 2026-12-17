"""Local, offline regressions for the template library and rendered sprites."""

from __future__ import annotations

import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
ROOT = REPO / ".agents" / "skills" / "pixel-action-templates"
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
import frames as app
import supine_ik
from model_store import SEED, choose_library, list_models, stored_plan, make_prompt
from nb3.planar_ik import solve
from timing import resample


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


class TemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="action-frames-", dir=os.getenv("PIXEL_TEST_ROOT"))
        cls.work = Path(cls.temp.name).resolve()
        cls.environ = patch.dict(os.environ, {"PIXEL_ACTION_MODELS": ""})
        cls.environ.start()
        cls.library = cls.work / "action-models"

    @classmethod
    def tearDownClass(cls):
        cls.environ.stop()
        cls.temp.cleanup()

    def run_tool(self, *args):
        options = ["frames.py", "--workspace", str(self.work), *map(str, args)]
        buf = io.StringIO()
        with patch.object(sys, "argv", options), redirect_stdout(buf):
            code = app.main()
        self.assertEqual(code, 0, buf.getvalue())
        return buf.getvalue()

    def test_workspace_precedence_and_no_overwrite(self):
        workspace = self.work / "跨项目 A"
        workspace.mkdir()
        before = Path.cwd()
        try:
            os.chdir(workspace)
            with patch.object(sys, "argv", ["frames.py", "init"]), redirect_stdout(io.StringIO()):
                self.assertEqual(app.main(), 0)
        finally:
            os.chdir(before)
        p = workspace / "action-models" / "行走" / "4帧-向右-横版64" / "prompt.md"
        self.assertTrue(p.exists())
        p.write_text("custom", encoding="utf8")
        self.run_tool("init", "--workspace", workspace, "--fill-missing")
        self.assertEqual(p.read_text(encoding="utf8"), "custom")
        with patch.dict(os.environ, {"PIXEL_ACTION_MODELS": "env-root"}):
            self.assertEqual(choose_library(workspace)[0], workspace / "env-root")
            (workspace / "action-models.json").write_text(
                '{"library":"../project setting"}', encoding="utf8"
            )
            self.assertEqual(choose_library(workspace)[0], self.work / "project setting")
            info = json.loads(self.run_tool("init", "--workspace", workspace, "--library", "override"))
            self.assertEqual(Path(info["library"]), workspace / "override")
        with self.assertRaises(ValueError):
            choose_library(workspace, ".")
        with self.assertRaises(ValueError):
            self.run_tool("prompt", "../invalid.png")

    def test_inventory(self):
        groups = list(list_models(SEED))
        self.assertTrue(all(g["label"] and g["files"] for g in groups))
        self.assertGreaterEqual(len(groups), 198)
        self.assertGreaterEqual(len({g["action"] for g in groups}), 22)
        for g in groups:
            self.assertEqual(g["id"], g["action"] + "/" + g["variant"])
            self.assertEqual({p.name for p in (SEED / g["id"]).iterdir()}, {"template.png", "prompt.md"})
        self.assertTrue(all(p.is_dir() for p in SEED.iterdir()))
        self.assertEqual({p.suffix for p in SEED.rglob("*") if p.is_file()}, {".png", ".md"})
        self.assertIn("行走/4帧-向右-横版64", [g["id"] for g in groups])

    def test_ik_timing_and_trim_padding(self):
        out = self.work / "nine"
        self.run_tool("ik", "--preset", "walk", "--frames", 9, "--cycle-ms", 720, "--output", out)
        report = read(out / "report.json")
        self.assertEqual(report["uniquePoses"], 9)
        self.assertEqual(report["frameMs"], [80] * 9)
        self.assertEqual([p["valid"] for p in report["pages"]], [4, 4, 1])
        for part in ("near_leg", "far_leg", "near_arm", "far_arm"):
            lengths = [f["lengths"][part] for f in report["skeleton"]]
            np.testing.assert_allclose(lengths, [lengths[0]] * 9, atol=1e-6)
        self.assertEqual(len({b[3] for b in report["poseBounds"]}), 1)
        dest = self.work / "nine-result"
        files = [out / "cards" / row["card"] for row in report["pages"]]
        self.run_tool(
            "extract", "--input", *files, "--plan", out / "report.json", "--mirror", "--output", dest
        )
        self.assertEqual(read(dest / "report.json")["frames"], 9)
        with Image.open(dest / "sheet.png") as im:
            arr = np.array(im)
            self.assertEqual(im.size, (576, 128))
        for i in range(9):
            np.testing.assert_array_equal(
                arr[:64, i * 64 : (i + 1) * 64][:, ::-1], arr[64:, i * 64 : (i + 1) * 64]
            )
        self.assertEqual(len(list((dest / "frames").glob("*.png"))), 9)

    def test_supine_contact_order_and_retiming(self):
        cfg = supine_ik.recipe()
        keys, _, _ = resample(cfg["keys"], 326, False, cfg["ms"])
        # Resolve the whole trajectory at 2 ms intervals, including between stored poses.
        first_contact = {}
        for i, key in enumerate(keys):
            p, _, errors = supine_ik.pose(key)
            self.assertLess(max(errors.values()), 1e-6)
            self.assertAlmostEqual(math.dist(p["head"], p["shoulders"]), 16.7)
            self.assertAlmostEqual(math.dist(p["hips"], p["shoulders"]), 10.4)
            radius = math.hypot(*(supine_ik.tilt(key["face"]) * supine_ik.HEAD_RADIUS))
            for joint, r in (("hips", 3.7), ("chest", 5.22), ("head", radius),
                             ("near_elbow", 1.65), ("near_hand", 2.85), ("near_ankle", 2)):
                height = supine_ik.GROUND - p[joint][1] - r
                self.assertGreaterEqual(height, -1e-6, (i, joint))
                if height < 0.5:
                    first_contact.setdefault(joint, i)
        self.assertLess(first_contact["hips"], first_contact["chest"])
        self.assertLess(first_contact["chest"], first_contact["head"])
        self.assertLess(first_contact["head"], first_contact["near_hand"])
        for n in (4, 9, 12, 16):
            cells, log, ms = supine_ik.solve_motion(cfg, n, 800)
            self.assertEqual((len(cells), sum(ms), ms[-1]), (n, 800, 280))
            impact = next(i for i, frame in enumerate(log) if frame["targets"] == cfg["keys"][7])
            self.assertEqual(sum(ms[:impact]), 320)
            self.assertEqual({f["bounds"][3] for f in log}, {60})
            self.assertFalse(any(f["alerts"] for f in log))
            for chain in ("near_leg", "far_leg", "near_arm", "far_arm"):
                lengths = [f["lengths"][chain] for f in log]
                np.testing.assert_allclose(lengths, [lengths[0]] * n, atol=1e-6)
        with self.assertRaises(ValueError):
            supine_ik.solve_motion(dict(cfg, loop=True))

    def test_supine_ik_library_and_one_shot(self):
        rigs = []
        for direction, pivot in (("R", 45), ("L", 19)):
            stage = self.work / ("fall-" + direction)
            clip = self.work / ("fall-strip-" + direction)
            self.run_tool("ik", "--preset", "death-supine", "--dir", direction, "--output", stage)
            report = read(stage / "report.json")
            self.assertEqual(report["actionName"], "倒地身亡")
            self.assertEqual(report["uniquePoses"], 12)
            self.assertEqual(report["cycleMs"], 1000)
            last = report["skeleton"][-1]
            self.assertEqual((last["targets"]["eyes"], last["targets"]["face"]), (0, 90))
            self.assertGreater(last["bounds"][2] - last["bounds"][0], 48)
            self.assertEqual(last["bounds"][3], 60)
            if direction == "L":
                with self.assertRaises(FileExistsError):
                    self.run_tool("add", "--work", stage, "--action", "倒地回读")
            group = "倒地回读" if direction == "R" else "镜像验证"
            self.run_tool("add", "--work", stage, "--action", group)
            rel = group + "/" + report["variant"]
            plan = stored_plan(self.library, rel)
            self.assertEqual(plan["cardGrid"], (4, 3))
            self.assertEqual(plan["poseBounds"], report["poseBounds"])
            self.assertEqual(plan["frameMs"], report["frameMs"])
            self.assertEqual(plan["spec"]["playback"],
                             dict(anchor="motion", loop=False, pivot=[pivot, 59], hitFrom="front"))
            self.run_tool(
                "extract", "--template", rel, "--input", self.library / rel / "template.png",
                "--sampling", "nearest", "--output", clip,
            )
            self.assertTrue(read(clip / "report.json")["geometryOK"])
            with Image.open(stage / "rig.png") as rig, Image.open(clip / "strip.png") as strip:
                np.testing.assert_array_equal(np.asarray(rig), np.asarray(strip))
                rigs.append(np.array(rig).reshape(64, 12, 64, 4))
            for gif in (stage / "rig.gif", clip / "preview.gif"):
                with Image.open(gif) as im:
                    self.assertEqual(im.n_frames, 12)
                    self.assertNotIn("loop", im.info)
        np.testing.assert_array_equal(rigs[0][:, :, ::-1], rigs[1])
        review = self.work / "fall-review"
        self.run_tool("preview", "--pair", "仰面", self.work / "fall-R", self.work / "fall-L",
                      "--output", review)
        page = (review / "index.html").read_text("utf8")
        clip = json.loads(re.search(r"const data=(.*);", page).group(1))["actions"][0]
        self.assertFalse(clip["loop"])
        left, right = clip["tracks"]
        self.assertEqual((left["name"], right["name"]), ("起始向右", "起始向左"))
        self.assertEqual(len(left["joints"]), 12)
        for a,b in zip(left["joints"], right["joints"]):
            for name in a:
                self.assertAlmostEqual(a[name][0] + b[name][0], 64)
                self.assertAlmostEqual(a[name][1], b[name][1])

    def test_rear_stagger_glance_pivot_and_fall(self):
        cfg = supine_ik.recipe("rear")
        self.assertEqual(sum(cfg["ms"]), 1400)
        cells, log, ms = supine_ik.solve_motion(cfg)
        self.assertEqual(len({f.tobytes() for f in cells}), 16)
        self.assertGreater(log[2]["joints"]["head"][0], log[0]["joints"]["head"][0] + 9)
        self.assertLess(log[3]["targets"]["gaze"], 0)
        self.assertGreater(log[3]["targets"]["shoulder_yaw"], 0)
        self.assertLess(log[4]["targets"]["shoulder_yaw"], 0)
        self.assertGreater(log[4]["targets"]["pelvis_yaw"], 0)
        self.assertEqual((sum(ms[:5]), ms[5], sum(ms[:11]), ms[-1]), (340, 180, 800, 350))
        self.assertLess(log[5]["targets"]["gaze"], -7)
        self.assertGreater(log[5]["targets"]["eyes"], 1)
        self.assertLess(log[6]["targets"]["pelvis_yaw"], 0)
        self.assertEqual(log[-1]["targets"]["face"], -90)
        self.assertEqual(log[-1]["targets"]["eyes"], 0)
        self.assertGreater(log[-1]["joints"]["head"][0], log[-1]["joints"]["hips"][0])
        for n in (8, 12, 16, 24):
            _, history, times = supine_ik.solve_motion(cfg, n)
            self.assertFalse(any(f["alerts"] for f in history))
            self.assertEqual({f["bounds"][3] for f in history}, {60})
            for k, expected in (("staggerKey", 130), ("lookKey", 340), ("impactKey", 800)):
                i = next(i for i, f in enumerate(history) if f["targets"] == cfg["keys"][cfg[k]])
                self.assertEqual(sum(times[:i]), expected)
            for part in ("near_leg", "far_leg", "near_arm", "far_arm"):
                lengths = [f["lengths"][part] for f in history]
                np.testing.assert_allclose(lengths, [lengths[0]] * n, atol=1e-6)
        # Neither hand may jump to the other side as the shoulders turn.
        keys, _, _ = resample(cfg["keys"], 211, False, cfg["ms"])
        hands = []
        for key in keys:
            p, _, errors = supine_ik.pose(key)
            self.assertLess(max(errors.values()), 1e-6)
            hands.append([p["near_hand"], p["far_hand"]])
        self.assertLess(np.linalg.norm(np.diff(hands, axis=0), axis=2).max(), 2)

    def test_single_source_per_reaction(self):
        variants = sorted((SEED / "倒地身亡").iterdir())
        self.assertEqual(len(variants), 2)
        out = []
        for source, count in (("front", 12), ("rear", 16)):
            stage = self.work / ("source-" + source)
            self.run_tool("ik", "--preset", "death-supine", "--hit-from", source, "--output", stage)
            out.append(stage)
            report = read(stage / "report.json")
            rel = "倒地身亡/" + report["variant"]
            plan = stored_plan(SEED, rel)
            self.assertEqual(plan["spec"]["direction"], "R")
            self.assertEqual(plan["spec"]["playback"]["hitFrom"], source)
            self.assertEqual(plan["frames"], count)
            self.assertEqual(plan["frameMs"], report["frameMs"])
            self.assertEqual(plan["poseBounds"], report["poseBounds"])
            with Image.open(SEED / rel / "template.png") as card, Image.open(stage / "contact.png") as ref:
                np.testing.assert_array_equal(np.asarray(card), np.asarray(ref))
            dest = self.work / ("read-" + source)
            self.run_tool("extract", "--template", rel, "--input", SEED / rel / "template.png",
                          "--sampling", "nearest", "--mirror", "--output", dest)
            with Image.open(stage / "rig.png") as rig, Image.open(dest / "sheet.png") as both:
                xy = np.array(rig).reshape(64, count, 64, 4)
                pixels = np.array(both).reshape(128, count, 64, 4)
                np.testing.assert_array_equal(xy, pixels[:64])
                np.testing.assert_array_equal(xy[:, :, ::-1], pixels[64:])
        page = self.work / "source-review"
        self.run_tool("preview", "--pair", "受击", *out, "--output", page)
        body = (page / "index.html").read_text("utf8")
        clip = json.loads(re.search(r"const data=(.*);", body).group(1))["actions"][0]
        self.assertTrue(clip["realTime"])
        self.assertFalse(clip["loop"])
        self.assertEqual([t["hitFrom"] for t in clip["tracks"]], ["front", "rear"])
        self.assertEqual(clip["tracks"][1]["lookFrame"], 5)
        with self.assertRaises(ValueError):
            self.run_tool("ik", "--preset", "idle", "--hit-from", "rear", "--output", self.work / "bad")

    def test_fixed_length_and_unreachable_goal(self):
        for goal in ((6.0, 1.0), (90.0, 0.0), (0.0, 0.0)):
            mid, end, delta = solve((0.0, 0.0), goal, 5.0, 4.6, (-2, 5))
            self.assertAlmostEqual(math.hypot(*mid), 5.0, places=6)
            self.assertAlmostEqual(math.dist(mid, end), 4.6, places=6)
            self.assertEqual(delta > 0.01, goal != (6.0, 1.0))
        keys = [{"x": 0}, {"x": 2}, {"x": 1}]
        poses, counts, _ = resample(keys, 7, False, [50, 100, 200], 350)
        self.assertEqual((poses[0]["x"], poses[-1]["x"]), (0, 1))
        self.assertEqual(sum(counts), 350)
        self.assertEqual(counts[-1], 200)
        with self.assertRaises(ValueError):
            resample(keys, 0, True, [50, 100, 200])

    def test_reverse_name_and_correction_round_trip(self):
        walk = self.work / "walk"
        self.run_tool("ik", "--preset", "walk", "--output", walk)
        source = walk / "frames"
        source.mkdir()
        with Image.open(walk / "rig.png") as im:
            for i in range(4):
                im.crop((64 * i, 0, 64 * (i + 1), 64)).save(source / f"{i:04d}.png")
        saved = []
        for name in ("walk", "walkA", "动作一"):
            out = self.work / ("gesture-" + name)
            self.run_tool("reverse", "--input", source, "--name", name, "--frames", 9, "--output", out)
            saved.append((out / "rig.png").read_bytes())
            pose = read(out / "poses.json")
            self.assertEqual(pose["motion"], "walk")
            self.assertEqual(sum(p["ms"] for p in pose["frames"]), 720)
            signs = [f["solved"]["near_ankle"][0] - f["solved"]["far_ankle"][0] for f in pose["frames"]]
            self.assertLess(min(signs), 0)
            self.assertGreater(max(signs), 0)
        self.assertEqual(len(set(saved)), 1)
        self.assertIn("导出姿势 JSON", (out / "edit.html").read_text("utf-8"))
        pose["frames"][1]["points"]["near_hand"][0] += 5
        corrected = self.work / "poses-corrected.json"
        corrected.write_text(json.dumps(pose), encoding="utf8")
        changed = self.work / "revision"
        self.run_tool("render", "--poses", corrected, "--output", changed)
        self.assertNotEqual(saved[0], (changed / "rig.png").read_bytes())
        self.run_tool("add", "--work", changed, "--name", "校正姿势")
        folder = self.library / "校正姿势" / "9帧-向右-横版64"
        self.assertEqual({p.name for p in folder.iterdir()}, {"template.png", "prompt.md"})
        self.assertEqual({p.suffix for p in folder.iterdir()}, {".png", ".md"})
        with self.assertRaises(FileExistsError):
            self.run_tool("add", "--work", changed, "--name", "校正姿势")

    def test_violet_inside_silhouette_survives_both_keying_passes(self):
        from chat_sheet import _to_cell, chroma

        src = Image.new("RGB", (32, 32), "#ff00ff")
        draw = ImageDraw.Draw(src)
        draw.rectangle((3, 3, 28, 28), fill="#211931")
        draw.rectangle((7, 7, 15, 24), fill=(173, 64, 200))
        draw.rectangle((16, 7, 24, 24), fill=(133, 52, 165))
        draw.line((2, 8, 2, 24), fill=(173, 64, 200))
        cut = _to_cell(chroma(src), src.size, 128, "nearest")
        self.assertEqual(cut.getpixel((10, 11)), (173, 64, 200, 255))
        self.assertEqual(cut.getpixel((20, 11)), (133, 52, 165, 255))
        self.assertEqual(cut.getpixel((2, 11))[3], 0)
        self.assertEqual(cut.getpixel((0, 0))[3], 0)

    def test_motion_catalog_supports_per_character_and_legacy_tracks(self):
        from frame_source import load_project

        path = self.work / "motion-catalog.js"
        actor = {"key": "flight", "route": "mage", "sheet": "motion-grid.png"}
        data = {
            "layout": {"width": 3, "height": 3, "columns": 2},
            "actors": [actor],
            "animations": {
                "mage": {"cast": {"frames": [0], "durations": [100]}},
                "constellation": {"cast": {"frames": [1, 0], "durations": [60, 50]}},
            },
        }
        atlas = Image.new("RGBA", (6, 12))
        atlas.putpixel((3, 3), (255, 110, 15, 255))
        atlas.save(self.work / actor["sheet"])
        for profile, times in ((None, [100]), ("constellation", [60, 50])):
            if profile:
                actor["profile"] = profile
            path.write_text("const motionCatalog = " + json.dumps(data) + ";", encoding="utf8")
            frames, frame_ms, indices = load_project(path, actor["key"], "cast", [1])
            self.assertEqual(frame_ms, times)
            self.assertEqual(len(indices), len(times))
            self.assertEqual(frames[0].getpixel((0, 0))[3], 255 if profile else 0)

    def test_light_next_to_face_never_shears_eye(self):
        # An arm extends on frame 3 and a flame rises on frame 2. The face must stay on one grid.
        poses = []
        for i in range(4):
            pic = Image.new("RGB", (418, 941), "#ff00ff")
            d = ImageDraw.Draw(pic)
            d.ellipse((50, 332, 307, 540), fill="#4d5488")
            d.rectangle((120, 420, 270, 530), fill="#f3c586")
            d.rectangle((211, 450, 221, 520), fill="#260f0b")
            d.rectangle((124, 538, 251, 810), fill="#655992")
            d.rectangle((220, 548, [339, 317, 360, 339][i], 640), fill="#d3a56a")
            if i == 1:
                d.ellipse((315, 431, 337, 501), fill="#ffab00")
            poses.append(pic)
        src = self.work / "spark.png"
        canvas = Image.new("RGB", (1672, 941))
        for i, pic in enumerate(poses):
            canvas.paste(pic, (418 * i, 0))
        canvas.save(src)
        output = self.work / "spark-result"
        self.run_tool("extract", "--input", src, "--neck-y", 22, "--output", output)
        report = read(output / "report.json")
        self.assertGreater(report["extra"]["headLock"]["neck"], 26)
        with Image.open(output / "strip.png") as cut:
            arr = np.array(cut)
        cells = np.split(arr, 4, axis=1)
        for f in cells[1:]:
            np.testing.assert_array_equal(f[15:27, 28:40], cells[0][15:27, 28:40])
        yellow = lambda f: np.count_nonzero(
            (f[:28, :, 0] > 210) & (f[:28, :, 1] > 100) & (f[:28, :, 2] < 40)
        )
        self.assertGreater(yellow(cells[1]), yellow(cells[0]))
        self.assertEqual(report["magentaPixels"], 0)

    def test_offline_preview_synchronizes_cast(self):
        pre = self.work / "palm"
        self.run_tool("ik", "--preset", "palm", "--output", pre)
        final = self.work / "palm-drawn"
        card = next((pre / "cards").glob("*.png"))
        self.run_tool("extract", "--input", card, "--durations", "140,205,125,180", "--output", final)
        html = self.work / "review"
        self.run_tool("preview", "--pair", "施法", pre, final, "--output", html)
        body = (html / "index.html").read_text("utf8")
        data = json.loads(re.search(r"const data=(.*);", body).group(1))
        first, second = data["actions"][0]["tracks"]
        self.assertEqual(first["ms"], second["ms"])
        self.assertEqual(sum(first["ms"][:2]), 345)
        self.assertTrue(first["src"].startswith("data:image/png;base64,"))

    def test_library_can_be_reused_without_build_report(self):
        out = self.work / "seven"
        self.run_tool("ik", "--preset", "palm", "--frames", 7, "--cycle-ms", 490, "--output", out)
        self.run_tool("add", "--work", out, "--name", "七步")
        rel = "七步/7帧-向右-横版64"
        cards = sorted((self.library / rel).glob("*.png"))
        self.assertEqual(len(cards), 1)
        destination = self.work / "read-back"
        self.run_tool("extract", "--template", rel, "--input", *cards, "--output", destination)
        report = read(destination / "report.json")
        self.assertEqual(report["extra"]["pageLengths"], [7])
        self.assertEqual(sum(report["frameMs"]), 490)
        self.assertEqual(len(report["frameMs"]), 7)
        original = (self.library / rel / "prompt.md").read_bytes()
        with self.assertRaises(FileExistsError):
            self.run_tool("add", "--work", out, "--name", "七步", "--prompt", "test")
        self.assertEqual(original, (self.library / rel / "prompt.md").read_bytes())

    def test_side_effects_above_hat_are_not_copied_to_other_poses(self):
        from chat_sheet import _refine_head

        base = Image.new("RGBA", (64, 64))
        draw = ImageDraw.Draw(base)
        draw.ellipse((14, 6, 44, 30), fill="#636BAA")
        draw.rectangle((25, 20, 39, 28), fill="#ffcc88")
        draw.line((33, 20, 33, 26), fill="#221420")
        draw.rectangle((20, 30, 41, 58), fill="#5a5272")
        first = base.copy()
        second = base.copy()
        ImageDraw.Draw(first).ellipse((49, 14, 52, 17), fill="#edc454")
        ImageDraw.Draw(second).ellipse((47, 2, 51, 6), fill="#fd851a")
        log = {}
        fixed = _refine_head([first, second], 22, None, info=log)
        self.assertEqual(log["shifts"], [0, 0])
        self.assertEqual(fixed[1].getpixel((50, 16))[3], 0)
        self.assertEqual(fixed[1].getpixel((49, 4))[3], 255)
        self.assertEqual(fixed[1].getpixel((33, 25)), base.getpixel((33, 25)))

    def test_mixed_direction_and_non_multiple_page_sizes(self):
        for view, dir_code, n, expected in (
            ("iso8", "NE", 12, [8, 4]),
            ("topdown4", "E", 9, [8, 1]),
            ("side2", "L", 5, [4, 1]),
        ):
            out = self.work / view
            self.run_tool(
                "ik",
                "--preset",
                "walk",
                "--view",
                view,
                "--dir",
                dir_code,
                "--frames",
                n,
                "--cycle-ms",
                720,
                "--output",
                out,
            )
            r = read(out / "report.json")
            self.assertEqual(r["frames"], n)
            self.assertEqual(r["cycleMs"], 720)
            self.assertEqual([x["valid"] for x in r["pages"]], expected)
            self.assertEqual(r["spec"]["direction"], dir_code)

    def test_user_variant_names_do_not_encode_timing(self):
        out = self.work / "new custom"
        self.run_tool(
            "ik", "--preset", "walk", "--frames", 12, "--variant", "背着书包 ①", "--output", out
        )
        self.run_tool("add", "--work", out, "--action", "缓步巡逻")
        action = self.library / "缓步巡逻"
        self.assertEqual({p.name for p in action.iterdir()}, {"背着书包 ①"})
        (action / "背着书包 ①").rename(action / "轻装（第 2 版）")
        rel = "缓步巡逻/轻装（第 2 版）"
        pair = action / "轻装（第 2 版）"
        self.assertEqual({p.name for p in pair.iterdir()}, {"template.png", "prompt.md"})
        self.assertEqual(stored_plan(self.library, rel)["frameMs"], [60] * 12)
        result = json.loads(self.run_tool("prompt", rel))
        self.assertEqual(Path(result["inputs"][1]), pair / "template.png")
        self.assertIn("4 列 × 3 行", result["prompt"])
        self.assertNotIn("frameMs", result["prompt"])
        self.assertEqual(json.loads(self.run_tool("list", "第 2 版", "--json"))[0]["id"], rel)
        # Reuse just the pair; the original work area can be offline.
        out.rename(out.with_name("source unavailable"))
        self.run_tool(
            "extract",
            "--template",
            rel,
            "--input",
            pair / "template.png",
            "--match-pose",
            "--output",
            self.work / "from-renamed",
        )
        report = read(self.work / "from-renamed" / "report.json")
        self.assertEqual((report["frames"], report["cycleMs"]), (12, 720))

    def test_import_variants_and_replace_only_one(self):
        original = SEED / "行走" / "4帧-向右-横版64" / "template.png"
        args = ["add", "--action", "自定动作", "--input", original, "--ms", 111]
        self.run_tool(*args, "--variant", "走快些", "--prompt", "快")
        self.run_tool(*args, "--variant", "低头 - 慢", "--prompt", "慢")
        base = self.library / "自定动作"
        self.assertEqual(len(list(base.iterdir())), 2)
        saved = (base / "低头 - 慢" / "prompt.md").read_bytes()
        self.run_tool(*args, "--variant", "走快些", "--prompt", "加速", "--replace")
        self.assertIn("加速", make_prompt(self.library, "自定动作/走快些")["prompt"])
        self.assertEqual(saved, (base / "低头 - 慢" / "prompt.md").read_bytes())
        self.assertEqual(stored_plan(self.library, "自定动作/走快些")["frameMs"], [111] * 4)
        for bad in ("..", "../越界", "bad\\path", "aux", "文件夹.", "X:", " "):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.run_tool(*args, "--variant", bad, "--prompt", "不应写入")
        manual = base / "自己的条目"
        manual.mkdir()
        shutil.copyfile(original, manual / "template.png")
        (manual / "prompt.md").write_text("请画一个完整的迈步动作。", encoding="utf-8")
        self.assertEqual(
            make_prompt(self.library, "自定动作/自己的条目")["prompt"], "请画一个完整的迈步动作。"
        )

    def test_old_directory_migration_is_separate_and_lossless(self):
        work = self.work / "legacy-fixture"
        self.run_tool("ik", "--preset", "palm", "--frames", 9, "--cycle-ms", 720, "--output", work)
        old = self.work / "former"
        source = old / "side2" / "side_chibi_64" / "蓄力"
        shutil.copytree(work / "cards", source)
        before = {f.name: f.read_bytes() for f in source.iterdir()}
        new = self.work / "converted"
        stats = json.loads(self.run_tool("migrate", "--source", old, "--library", new))
        self.assertEqual((stats["sourceImages"], stats["variants"], stats["frames"]), (3, 1, 9))
        pair = new / "蓄力" / "9帧-向右-横版64"
        self.assertEqual({p.name for p in pair.iterdir()}, {"template.png", "prompt.md"})
        durations = read(work / "report.json")["frameMs"]
        self.assertEqual(sum(durations), 720)
        self.assertGreater(durations[-1], durations[0])  # Preserve the original one-shot hold.
        self.assertEqual(stored_plan(new, "蓄力/9帧-向右-横版64")["frameMs"], durations)
        with self.assertRaises(ValueError):
            self.run_tool("migrate", "--source", old, "--library", new)
        with self.assertRaises(ValueError):
            self.run_tool("migrate", "--source", old, "--library", old)
        self.assertEqual(before, {f.name: f.read_bytes() for f in source.iterdir()})

    def test_single_card_reimport_and_manual_variant(self):
        src = SEED / "行走" / "12帧-向右-横版64" / "template.png"
        self.run_tool(
            "add",
            "--input",
            src,
            "--action",
            "穿过树林",
            "--variant",
            "侧身 · 提灯",
            "--grid",
            "4x3",
            "--ms",
            60,
            "--prompt",
            "低头避让树枝。",
            "--normalize",
        )
        rel = "穿过树林/侧身 · 提灯"
        plan = stored_plan(self.library, rel)
        self.assertEqual(plan["cardGrid"], (4, 3))
        self.assertEqual(plan["frameMs"], [60] * 12)
        self.assertEqual(len(list((self.library / rel).iterdir())), 2)
        self.assertIn("低头避让", make_prompt(self.library, rel + "/template.png")["prompt"])
        self.assertEqual(plan["poseBounds"], stored_plan(SEED, "行走/12帧-向右-横版64")["poseBounds"])
        (self.library / rel / "unrelated.txt").write_text("keep", encoding="utf8")
        with self.assertRaises(ValueError):
            self.run_tool(
                "add",
                "--input",
                src,
                "--name",
                "穿过树林",
                "--variant",
                "侧身 · 提灯",
                "--grid",
                "4x3",
                "--ms",
                60,
                "--prompt",
                "其他",
                "--replace",
            )
        self.assertEqual((self.library / rel / "unrelated.txt").read_text("utf8"), "keep")

    def test_builtin_card_mappings(self):
        for view, name, direction, n in [
            ("side2", "行走/12帧-向右-横版64", "R", 12),
            ("iso8", "行走/8帧-右上-斜视64", "NE", 8),
            ("iso8", "待机/8帧-向上-斜视128-方格版", "N", 8),
            ("topdown4", "跑步/8帧-向右-俯视48", "E", 8),
            ("everyday", "争执/4帧-右上-日常64", "NE", 4),
        ]:
            plan = stored_plan(SEED, name)
            self.assertEqual(
                (plan["spec"]["view"], plan["spec"]["direction"], plan["frames"]), (view, direction, n)
            )
            self.assertEqual(len(plan["poseBounds"]), n)
        self.assertIn("1:1", make_prompt(SEED, "待机/1帧-向右-横版64-比例参考")["prompt"])

    def test_local_links_and_names(self):
        skill_dir = ROOT.parent
        self.assertIn(
            "allow_implicit_invocation: false", (ROOT / "agents/openai.yaml").read_text("utf8")
        )
        for manifest in skill_dir.glob("*/SKILL.md"):
            text = manifest.read_text(encoding="utf-8-sig")
            self.assertEqual(re.search(r"^name:\s*(\S+)", text, re.M)[1], manifest.parent.name)
        for path in [REPO / "README.md", *skill_dir.rglob("*.md")]:
            for ref in re.findall(r"\]\(([^)#]+)", path.read_text("utf-8-sig")):
                if "://" not in ref:
                    self.assertTrue((path.parent / ref).resolve().exists(), f"{path}: {ref}")


if __name__ == "__main__":
    unittest.main()
