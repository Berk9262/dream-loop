import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw


SOURCE = Path(__file__).resolve().parents[1]


class ImageBridgeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bridge = self.root / "ai_bridge"
        self.bridge.mkdir()
        for filename in ("bridge.py", "style_guide.json"):
            shutil.copyfile(SOURCE / filename, self.bridge / filename)

    def cli(self, *args, fail=None):
        p = subprocess.run([sys.executable, str(self.bridge / "bridge.py"), *map(str, args)],
                           cwd=self.root, capture_output=True, encoding="utf-8", check=False)
        if fail is None:
            self.assertEqual(p.returncode, 0, p.stderr)
        else:
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn(fail, p.stderr)
        return p.stdout.strip()

    def status(self, name="owl-dive"):
        return json.loads(self.cli("show", name))

    def sheet(self, *extra, frames=3):
        self.cli("new", "owl-dive", "--kind", "sheet", "--size", "32x32",
                 "--grid", "2x2", "--frames", frames, "--brief", "Papier-Eule, Seitenansicht", *extra)

    def png(self, name="sheet.png", frames=(0, 1, 2), *, size=(32, 32),
            mode="RGBA", touch_edge=False):
        file = self.root / name
        im = Image.new(mode, size)
        draw = ImageDraw.Draw(im)
        for i in frames:
            x, y = (i % 2) * 16, (i // 2) * 16
            pad = 0 if touch_edge else 3
            draw.rectangle((x + pad, y + pad, x + 7, y + 7), fill="red")
        im.save(file)
        return file

    def test_round_trip_revision_and_publish(self):
        self.sheet()
        self.assertIn("owl-dive  r001  queued", self.cli("list", "--status", "queued"))
        prompt = Path(self.cli("prompt", "owl-dive"))
        self.assertIn("Papier-Eule", prompt.read_text(encoding="utf-8"))
        self.assertEqual(str(prompt), self.cli("prompt", "owl-dive"))
        self.assertEqual(len(self.status()["history"]), 2)
        source = self.png()
        first = Path(self.cli("import", "owl-dive", source, "--revision", 1))
        self.assertEqual(self.status()["status"], "review")
        self.cli("revise", "owl-dive", "--note", "Größere Flügel in Frame 2.")
        self.assertEqual(self.status()["status"], "revision_requested")
        second_prompt = Path(self.cli("prompt", "owl-dive")).read_text(encoding="utf-8")
        self.assertIn("Größere Flügel", second_prompt)
        self.assertIn(first.name, second_prompt)
        self.cli("import", "owl-dive", source, "--revision", 1, fail="aktuelle")
        second = Path(self.cli("import", "owl-dive", source, "--revision", 2))
        dest = Path(self.cli("approve", "owl-dive", "--note", "Konturen und Bewegung geprüft."))
        self.assertEqual(dest, self.root / "assets/generated/owl-dive.png")
        self.assertEqual(dest.read_bytes(), second.read_bytes())
        self.assertTrue(first.is_file())
        job = self.status()
        self.assertEqual(job["status"], "approved")
        self.assertEqual([item["status"] for item in job["history"]],
                         ["queued", "awaiting_image", "review", "revision_requested",
                          "awaiting_image", "review", "approved"])

    def test_technical_failures_leave_job_awaiting(self):
        self.sheet()
        self.cli("prompt", "owl-dive")
        cases = [
            (dict(size=(24, 24)), "Falsche Maße"),
            (dict(mode="RGB"), "transparenten Pixel"),
            (dict(frames=()), "vollständig transparent"),
            (dict(frames=(0, 2)), "Frame 2 ist leer"),
            (dict(frames=(0, 1, 2, 3)), "Zelle 4 muss leer sein"),
            (dict(touch_edge=True), "transparenten Rand"),
        ]
        for options, message in cases:
            with self.subTest(message=message):
                self.cli("import", "owl-dive", self.png(**options), "--revision", 1, fail=message)
                self.assertEqual(self.status()["status"], "awaiting_image")
        valid = self.png()
        broken = self.root / "broken.png"
        broken.write_bytes(valid.read_bytes()[:50])
        self.cli("check", "owl-dive", broken, fail="intaktes PNG")
        self.cli("check", "owl-dive", valid)
        self.assertEqual(self.status()["status"], "awaiting_image")

    def test_no_overwrite_and_hash_verification(self):
        self.sheet()
        source = self.png()
        self.cli("approve", "owl-dive", "--note", "Test", fail="erfolgreichem Import")
        self.cli("prompt", "owl-dive")
        candidate = Path(self.cli("import", "owl-dive", source, "--revision", 1))
        with Image.open(candidate) as image:
            image.load()
            image.putpixel((8, 8), (0, 100, 0, 255))
            image.save(candidate)
        self.cli("approve", "owl-dive", "--note", "Test", fail="seit dem Import verändert")
        shutil.copyfile(source, candidate)
        dest = self.root / "assets/generated/owl-dive.png"
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b"existing")
        self.cli("approve", "owl-dive", "--note", "Test", fail="nicht überschrieben")
        self.assertEqual(dest.read_bytes(), b"existing")
        self.assertEqual(self.status()["status"], "review")

    def test_unsafe_path_and_invalid_grid(self):
        self.cli("new", "../bad", "--kind", "sprite", "--size", "1x1", "--brief", "test", fail="Slug")
        self.cli("new", "bad", "--kind", "sprite", "--size", "1x1", "--brief", "test",
                 "--destination", "assets/generated/../../bad.png", fail="Ziel")
        self.cli("new", "bad", "--kind", "sheet", "--size", "32x32", "--brief", "test",
                 "--grid", "3x2", "--frames", 6, fail="passen nicht")
        self.assertEqual(self.cli("list"), "")

    def test_target_integration_does_not_run_dream_loop(self):
        self.cli("new", "target", "--kind", "target", "--size", "32x32",
                 "--brief", "Spielaufnahme", "--destination", ".dream-loop/target.png")
        self.cli("prompt", "target")
        self.cli("import", "target", self.png(mode="RGB"), "--revision", 1)
        dest = self.cli("approve", "target", "--note", "Komposition geprüft")
        self.assertEqual(Path(dest), self.root / ".dream-loop/target.png")
        self.assertEqual([entry.name for entry in Path(dest).parent.iterdir()], ["target.png"])

    def test_style_snapshot_is_stable(self):
        self.sheet()
        file = self.bridge / "style_guide.json"
        style = json.loads(file.read_text())
        style["global"].append("New global style test.")
        file.write_text(json.dumps(style))
        prompt = Path(self.cli("prompt", "owl-dive")).read_text(encoding="utf-8")
        self.assertNotIn("New global style test.", prompt)


if __name__ == "__main__":
    unittest.main()
