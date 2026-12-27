"""Engine discovery, commands, process control, logs and license records. No Blender needed."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

FOLDER = Path(__file__).resolve().parents[1] / "addon/image_to_model_fbx"
sys.path.insert(0, str(FOLDER))
import engines
import provenance
import workflow


def fake_lab(root, ready=True):
    """An image-to-3dlab install whose Pixal3D script only answers readiness."""
    python = workflow.venv_python(root / ".venv")
    python.parent.mkdir(parents=True)
    python.symlink_to(sys.executable)
    cli = engines.executable(root / "vendor/pixal3d-cpp/build", "trellis-cli")
    cli.parent.mkdir(parents=True)
    cli.touch()
    (root / "scripts").mkdir()
    (root / "scripts/pixal3d_generate.py").write_text(
        f"CLI=MV_MODELS=None\ndef readiness(): return {{'ready': {ready}}}\n"
        "def multiview_readiness(a,b): return {'ready': False}\n")
    return python


@unittest.skipIf(os.name == "nt", "uses symlinks")
class Engines(unittest.TestCase):
    def test_finds_pixal3d_and_asks_it_whether_it_is_ready(self):
        with tempfile.TemporaryDirectory() as d, patch.dict("os.environ", {}, clear=False):
            os.environ.pop("ASSETFURNACE_ROOT", None)
            home = Path(d)
            self.assertIsNone(engines.find_assetfurnace(home=home))
            python = fake_lab(home / "lab")
            self.assertIsNone(engines.find_assetfurnace(home=home))
            (home / workflow.CONFIG_NAME).write_text(json.dumps({"assetfurnace_root": str(home / "lab")}))
            self.assertEqual(engines.find_assetfurnace(home=home), (home / "lab", python))
            self.assertIsNone(engines.pixal3d_problem(home / "lab", python))
            self.assertIn("multiview", engines.pixal3d_problem(home / "lab", python, back=True))
            (home / "lab/scripts/pixal3d_generate.py").write_text("import a_missing_package\n")
            self.assertIn("a_missing_package", engines.pixal3d_problem(home / "lab", python))

    def test_weights_missing(self):
        with tempfile.TemporaryDirectory() as d:
            python = fake_lab(Path(d) / "lab", ready=False)
            self.assertIn("weights are missing", engines.pixal3d_problem(Path(d) / "lab", python))

    def test_commands(self):
        plain = engines.triposr_command("py", "eng", "a.png", "out", 128)
        self.assertNotIn("--bake-texture", plain)
        baked = engines.triposr_command("py", "eng", "a.png", "out", 128, 1024, "cpu")
        self.assertEqual(baked[baked.index("--texture-resolution") + 1], "1024")
        self.assertEqual(baked[baked.index("--device") + 1], "cpu")
        self.assertEqual(engines.pixal3d_command("py", "lab", "a.png", "o.glb", 7, "b.png")[-4:],
                         ["--seed", "7", "--back", "b.png"])

    def test_stop_also_stops_what_the_engine_started(self):
        with tempfile.TemporaryDirectory() as d:
            note = Path(d) / "child"
            code = ("import subprocess,sys,time;p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);"
                    f"open({str(note)!r},'w').write(str(p.pid));time.sleep(60)")
            with open(Path(d) / "log", "w") as log:
                process = engines.spawn([sys.executable, "-c", code], d, log)
                while not (note.is_file() and note.read_text()):
                    time.sleep(.02)
                engines.stop(process)
            child = int(note.read_text())
            for _ in range(100):
                state = Path(f"/proc/{child}/stat")
                try:
                    os.kill(child, 0)
                    if state.is_file() and state.read_text().split()[2] == "Z":
                        break
                except OSError:
                    break
                time.sleep(.02)
            else:
                self.fail("the engine's child process is still running")

    def test_blender_python_settings_do_not_leak(self):
        with tempfile.TemporaryDirectory() as d, patch.dict("os.environ", {"PYTHONPATH": "/blender"}):
            with open(Path(d) / "log", "w+") as log:
                engines.spawn([sys.executable, "-c", "import os;print(os.environ.get('PYTHONPATH'))"], d, log).wait()
                self.assertEqual((Path(d) / "log").read_text().strip(), "None")

    def test_saved_log(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(workflow.save_log("everything", d).read_text(), "everything")


class Records(unittest.TestCase):
    def test_record_names_parts_and_keeps_local_paths_out(self):
        with tempfile.TemporaryDirectory() as d:
            source, output = Path(d) / "me.png", Path(d) / "me.fbx"
            source.write_bytes(b"1")
            output.write_bytes(b"2")
            data = provenance.record(source, [output], "PIXAL3D", rights=True, moves=["walk"], pose=True,
                                     engine_record={"input": {"path": d}, "license": {"name": "MIT"}})
            names = " ".join(c["name"] for c in data["components"])
            for word in ("Pixal3D", "DINOv3", "Kimodo", "MediaPipe"):
                self.assertIn(word, names)
            self.assertNotIn(d, json.dumps(data))
            self.assertTrue(data["model_licenses_allow_commercial_use"] is True)
            self.assertEqual(provenance.record(None, [], "external mesh")["model_licenses_allow_commercial_use"], "unknown")
            self.assertEqual(provenance.record(None, [], "TRIPOSR")["input"]["rights"], "not confirmed")

    def test_versions_agree(self):
        manifest = (FOLDER / "blender_manifest.toml").read_text()
        self.assertIn(f'version = "{provenance.VERSION}"', manifest)
        self.assertIn('"version": (' + provenance.VERSION.replace(".", ", ") + ")", (FOLDER / "__init__.py").read_text())


if __name__ == "__main__":
    unittest.main()
