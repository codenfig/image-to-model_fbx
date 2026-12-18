"""Run with optional production dependencies + onnx installed.
Uses generated ONNX fixture, not downloaded models or personal images.
"""
import importlib.util
from pathlib import Path
import tempfile
import numpy as np
from PIL import Image
import onnx
from onnx import helper, TensorProto
import onnxruntime as ort

spec=importlib.util.spec_from_file_location("production_worker",Path(__file__).resolve().parents[1]/"addon/image_to_model_fbx/production_worker.py")
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)

assert "CPUExecutionProvider" in ort.get_available_providers()
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    p=root/"fixture.png";Image.new("RGB",(64,32)).save(p)
    model=root/"fixture.onnx"
    data=np.zeros((1,18,8,8),np.float32);data[:,2,:4,:]=1;data[:,4,4:,:]=1
    logits=helper.make_tensor("constant",TensorProto.FLOAT,data.shape,data.ravel())
    graph=helper.make_graph([helper.make_node("Constant",[],["logits"],value=logits)],"fixture",
                [helper.make_tensor_value_info("pixel_values",TensorProto.FLOAT,[1,3,512,512])],
                [helper.make_tensor_value_info("logits",TensorProto.FLOAT,[1,18,8,8])])
    onnx.save(helper.make_model(graph,opset_imports=[helper.make_opsetid("",13)],ir_version=9),model)
    labels=w.parse_schp(p,model)
    assert labels.shape==(32,64) and (labels[:16]==2).all() and (labels[16:]==4).all()
    v=np.array([[0,0,0],[1,0,0],[0,1,0],[0,0,1]],np.float32)
    f=np.array([[0,2,1],[0,1,3],[0,3,2],[1,2,3]],np.int32)
    report=w.inspect_mesh(v,f)
    assert report["watertight"] and report["winding_consistent"] and report["components"]==1
    vm,indices,uv=w.unwrap(v,f)
    assert len(uv)==len(vm) and set(map(tuple,np.sort(vm[indices],axis=1)))==set(map(tuple,np.sort(f,axis=1)))
    assert (uv>=0).all() and (uv<=1).all()
print("Real ONNX CPU, Trimesh and xatlas dependency fixtures passed")
