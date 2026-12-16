"""Test filesystem behavior without Blender."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "workflow", Path(__file__).resolve().parents[1]/"addon/image_to_model_fbx/workflow.py")
workflow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(workflow)


class WorkflowTests(unittest.TestCase):
    def test_detect_config_and_known_folder(self):
        with tempfile.TemporaryDirectory() as d, patch.dict("os.environ",{},clear=True):
            home = Path(d)
            root = home / "Documents/Blenders/image_to_3d"
            engine = root / "TripoSR"
            python = engine / ".venv/bin/python"
            python.parent.mkdir(parents=True)
            python.touch(); python.chmod(0o755)
            (engine/"run.py").touch()
            self.assertEqual(workflow.find_engine(home=home),(engine,python,None))
            pose = root / ".pose-venv/bin/python"
            pose.parent.mkdir(parents=True)
            pose.touch(); pose.chmod(0o755)
            self.assertEqual(workflow.find_engine(home=home),(engine,python,pose))
            (home/workflow.CONFIG_NAME).write_text('{"project_root": "'+str(root)+'"}')
            self.assertEqual(workflow.find_engine(home=home),(engine,python,pose))

    def test_missing_engine(self):
        with tempfile.TemporaryDirectory() as d, patch.dict("os.environ",{},clear=True):
            with self.assertRaises(FileNotFoundError):
                workflow.find_engine(home=d)

    def test_output_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            first = workflow.output_path("sample.webp",home=d)
            first.write_bytes(b"existing")
            second = workflow.output_path("sample.webp",home=d)
            self.assertNotEqual(first,second)
            self.assertEqual(first.read_bytes(),b"existing")
            self.assertEqual(second.name,"sample_character_2.fbx")


if __name__ == "__main__":
    unittest.main()
