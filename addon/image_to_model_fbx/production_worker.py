"""CPU-only subprocess adapters; dependencies are installed outside Blender.

No implicit downloads. The caller supplies model files. All CLI outputs are new paths selected by the caller.
"""
import argparse
import json
from pathlib import Path
import numpy as np

def preprocess_atr(img):
    # Reproduce the published ATR preprocessor: RGB pixels using SCHP's
    # BGR-indexed normalization constants, 512x512 bilinear resize.
    from PIL import Image
    pixels=np.asarray(img.convert("RGB").resize((512,512),Image.Resampling.BILINEAR),dtype=np.float32)/255.
    mean=np.array([.406,.456,.485],dtype=np.float32)
    std=np.array([.225,.224,.229],dtype=np.float32)
    return np.ascontiguousarray(((pixels-mean)/std).transpose(2,0,1)[None])

def parse_schp(image, model):
    from PIL import Image
    import onnxruntime as ort
    img = Image.open(image).convert("RGB")
    pixels = preprocess_atr(img)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    session = ort.InferenceSession(str(model), sess_options=opts, providers=["CPUExecutionProvider"])
    if session.get_providers() != ["CPUExecutionProvider"]:
        raise RuntimeError("SCHP must use CPUExecutionProvider")
    logits = session.run(["logits"], {"pixel_values": pixels})[0]
    if logits.ndim != 4 or logits.shape[:2] != (1, 18) or not np.isfinite(logits).all():
        raise ValueError("Expected finite ATR SCHP logits (1,18,H,W)")
    labels = logits[0].argmax(axis=0).astype(np.uint8)
    # Upstream example resizes labels to the input image via nearest sampling.
    return np.asarray(Image.fromarray(labels).resize(img.size, Image.Resampling.NEAREST))

def remove_background(image, model_dir, output):
    from PIL import Image
    import onnxruntime as ort
    from rembg import remove
    from rembg.sessions.u2net import U2netSession
    model = Path(model_dir).resolve() / "u2net.onnx"
    if not model.is_file():
        raise FileNotFoundError("Supply a licensed u2net.onnx in the model directory")
    # rembg 2.0.59's base session calls this hook before creating inference.
    # Override it to make network access impossible through the download path.
    class LocalU2net(U2netSession):
        @classmethod
        def download_models(cls, *args, **kwargs):
            return str(model)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    session = LocalU2net("u2net", opts, providers=["CPUExecutionProvider"])
    remove(Image.open(image), session=session).save(output)

def inspect_mesh(vertices, faces):
    import trimesh
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    # Count connected face components without Trimesh's optional graph/repair
    # dependencies (SciPy/networkx); never repair or change source geometry.
    parent=list(range(len(mesh.faces)))
    def root(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]]
            i=parent[i]
        return i
    for a,b in mesh.face_adjacency:
        parent[root(int(a))]=root(int(b))
    return dict(vertices=len(mesh.vertices), triangles=len(mesh.faces),
                watertight=bool(mesh.is_watertight), winding_consistent=bool(mesh.is_winding_consistent),
                degenerate=int(np.count_nonzero(mesh.area_faces <= 1e-12)),
                components=len({root(i) for i in range(len(parent))}))

def unwrap(vertices, faces):
    import xatlas
    mapping, indices, uv = xatlas.parametrize(vertices.astype(np.float32), faces.astype(np.uint32))
    mapping, indices, uv = np.asarray(mapping), np.asarray(indices), np.asarray(uv)
    # xatlas may reorder triangles. Return original vertex IDs as well.
    if indices.shape != faces.shape or uv.ndim != 2 or uv.shape[1] != 2:
        raise ValueError("Unexpected xatlas result")
    if not np.isfinite(uv).all() or len(mapping) != len(uv):
        raise ValueError("Invalid xatlas coordinates")
    return mapping, indices, uv

def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("parse", "background", "inspect", "unwrap"):
        a = sub.add_parser(action)
        a.add_argument("source", type=Path)
        a.add_argument("output", type=Path)
        if action in ("parse", "background"):
            a.add_argument("model", type=Path)
    a = p.parse_args()
    if a.output.exists():
        raise FileExistsError(a.output)
    if a.action == "parse":
        np.save(a.output, parse_schp(a.source, a.model), allow_pickle=False)
    elif a.action == "background":
        remove_background(a.source, a.model, a.output)
    else:
        with np.load(a.source, allow_pickle=False) as d:
            vertices, faces = d["vertices"], d["faces"]
        if a.action == "inspect":
            a.output.write_text(json.dumps(inspect_mesh(vertices, faces)))
        else:
            mapping, indices, uv = unwrap(vertices, faces)
            np.savez(a.output, mapping=mapping, indices=indices, uv=uv)
if __name__ == "__main__":
    main()
