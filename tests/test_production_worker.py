"""Offline CPU-worker contracts, using a mocked ONNX runtime (no model weights)."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
from PIL import Image

spec=importlib.util.spec_from_file_location("production_worker",Path(__file__).resolve().parents[1]/"addon/image_to_model_fbx/production_worker.py")
worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)

class WorkerTests(unittest.TestCase):
    def test_preprocessing(self):
        x=worker.preprocess_atr(Image.new("RGB",(20,10),(255,0,128)))
        self.assertEqual(x.shape,(1,3,512,512))
        self.assertEqual(x.dtype,np.float32)
        np.testing.assert_allclose(x[0,:,0,0],[(1-.406)/.225,-.456/.224,(128/255-.485)/.229],rtol=1e-6)
    def test_parse_cpu_and_labels(self):
        class FakeSession:
            def __init__(self,model,sess_options,providers):
                assert providers==["CPUExecutionProvider"]
                assert sess_options.intra_op_num_threads==4
            def get_providers(self): return ["CPUExecutionProvider"]
            def run(self,names,data):
                assert names==["logits"]
                assert data["pixel_values"].shape==(1,3,512,512)
                x=np.zeros((1,18,8,8),np.float32)
                x[:,2,:4,:]=1
                x[:,4,4:,:]=1
                return [x]
        ort=SimpleNamespace(InferenceSession=FakeSession,SessionOptions=SimpleNamespace)
        with tempfile.TemporaryDirectory() as t,patch.dict(sys.modules,{"onnxruntime":ort}):
            p=Path(t)/"image.png";Image.new("RGB",(32,24)).save(p)
            mask=worker.parse_schp(p,Path(t)/"fake.onnx")
            self.assertEqual(mask.shape,(24,32))
            self.assertTrue((mask[:12]==2).all())
            self.assertTrue((mask[12:]==4).all())
    def test_reject_bad_logits(self):
        class Bad:
            def __init__(self,*a,**k): pass
            def get_providers(self): return ["CPUExecutionProvider"]
            def run(self,*a): return [np.zeros((1,20,8,8))]
        with tempfile.TemporaryDirectory() as t,patch.dict(sys.modules,{"onnxruntime":SimpleNamespace(InferenceSession=Bad,SessionOptions=SimpleNamespace)}):
            p=Path(t)/"image.png";Image.new("RGB",(16,16)).save(p)
            with self.assertRaises(ValueError): worker.parse_schp(p,"fake")
if __name__=="__main__": unittest.main()
