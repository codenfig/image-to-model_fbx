# Image to Model FBX

Experimental Blender 4.2+ extension for local single-image reconstruction with TripoSR and FBX export. Version 0.1.0. Not yet tested end-to-end on macOS.

## macOS setup

Install Blender 4.2 or newer, Git, Python 3.10, Xcode command line tools and CMake (for native dependencies). Use a native Python build for your Mac architecture.

```sh
git clone https://github.com/VAST-AI-Research/TripoSR.git
cd TripoSR
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install torch torchvision
python -m pip install -r requirements.txt
python -m pip install 'rembg[cpu]'
python run.py examples/chair.png --device cpu --mc-resolution 128 --bake-texture --texture-resolution 1024 --output-dir output
```

Follow upstream installation guidance if torchmcubes or other native dependencies fail: https://github.com/VAST-AI-Research/TripoSR . CPU compilation may require additional tools; dependency compatibility is not verified. First inference downloads model weights and background removal weights. No paid API is used.

## Install the extension

Clone this repository, then from its root:

```sh
cd addon/image_to_model_fbx
/Applications/Blender.app/Contents/MacOS/Blender --command extension build
```

Install the generated ZIP using Blender Preferences > Get Extensions > Install from Disk. In the 3D viewport press N and open Image2FBX. Select the photo, the absolute path to TripoSR/.venv/bin/python and the TripoSR directory. Click Generate 3D Mesh. Esc cancels. Select the generated mesh and any manually created armature, then click Export Selected FBX.

Use a clear full-body photo with separated limbs and a simple background. CPU inference may be slow. Start at resolution 128.

## Scope and limitations

- General-purpose AI reconstruction, not a human-specific anatomical model.
- Mesh import, baked texture material, vertex-color fallback and selected FBX export.
- No automatic humanoid rigging, retopology or animation-ready guarantee in this version.
- Hidden surfaces are inferred, not recovered exactly.
- Blender runtime, macOS installation and exported textures still require validation.
- Upstream TripoSR is separately installed and licensed under MIT.

Add-on source is GPL-3.0-or-later.
