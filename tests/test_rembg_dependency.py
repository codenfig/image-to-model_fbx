"""Rembg local-session regression with a generated U2net-compatible ONNX fixture.
No model downloads or external image data.
"""
import importlib.util
from pathlib import Path
import tempfile
import numpy as np
from PIL import Image
import onnx
from onnx import helper,TensorProto

spec=importlib.util.spec_from_file_location("production_worker",Path(__file__).resolve().parents[1]/"addon/image_to_model_fbx/production_worker.py")
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)

with tempfile.TemporaryDirectory() as d:
    root=Path(d)
    # A synthetic non-constant matte: opaque right half, transparent left.
    matte=np.zeros((1,1,320,320),np.float32);matte[:,:,:,160:]=1
    value=helper.make_tensor("matte",TensorProto.FLOAT,matte.shape,matte.ravel())
    graph=helper.make_graph([helper.make_node("Constant",[],["mask"],value=value)],"fixture",
          [helper.make_tensor_value_info("image",TensorProto.FLOAT,[1,3,320,320])],
          [helper.make_tensor_value_info("mask",TensorProto.FLOAT,[1,1,320,320])])
    onnx.save(helper.make_model(graph,opset_imports=[helper.make_opsetid("",13)],ir_version=9),root/"u2net.onnx")
    p=root/"source.png";out=root/"cutout.png"
    Image.new("RGB",(64,32),(200,150,100)).save(p)
    w.remove_background(p,root,out)
    result=np.array(Image.open(out))
    assert result.shape==(32,64,4)
    assert result[:,0,3].max()==0 and result[:,-1,3].min()==255
print("Real Rembg local CPU session fixture passed (no model download)")
