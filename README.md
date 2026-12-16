# Image to Model FBX — Human Character Edition 0.2.0

A Blender 4.2+ extension for **one realistic or stylized full-body human**. Runs TripoSR locally on CPU and adds MediaPipe pose gating, configurable orientation, UV-preserving refinement, experimental humanoid rigging and FBX export. TripoSR remains a general-purpose geometry engine; this release adds human-specific processing, not a newly trained human geometry model.

## Upgrade on Intel macOS (including the tested user's MacBookPro16,1)

Keep your working TripoSR environment and downloaded weights. From your existing project root:

```sh
git pull --ff-only origin main
# Only for NEW or incomplete TripoSR environments:
# bash scripts/setup_macos_intel.sh
bash scripts/setup_pose_macos_intel.sh
bash scripts/build_addon.sh
```

If you have not cloned the repository: `git clone https://github.com/codenfig/image-to-model_fbx.git`. The pose setup is isolated in `.pose-venv`, so it cannot change the TripoSR PyTorch environment. It pins MediaPipe 0.10.20 (official CPython 3.10 Intel macOS wheel), NumPy 1.26.4, OpenCV 4.10, JAX 0.4.30 and protobuf 4.x; installation on Intel macOS itself remains to be verified. Legacy MediaPipe Pose is used for compatibility, not the newest API.

The TripoSR setup retains an existing environment if `run.py --help` succeeds. For a fresh installation it pins PyTorch 2.2.2, TorchVision 0.17.2, NumPy 1.26.4, Numba 0.60.0, llvmlite 0.43.0 and ONNX Runtime 1.19.2; installs scikit-build-core/pybind11 before torchmcubes compilation; limits native build concurrency to four; and disables the Homebrew cleanup that previously failed. First reconstruction may download model weights. Refer to the upstream [TripoSR README](https://github.com/VAST-AI-Research/TripoSR) for native dependency failures. Do not reinstall a working environment solely for this release.

## Install and use

Install the generated `image_to_model_fbx-0.2.0.zip` using Blender Preferences → Get Extensions → Install from Disk. In the 3D viewport press N and open Image2FBX.

1. Select a single full-body, preferably front-facing, human photograph or cartoon with separate arms/legs and a simple background.
2. Set TripoSR Python to `<project>/TripoSR/.venv/bin/python` and TripoSR directory to `<project>/TripoSR`. Set Pose Python to `<project>/.pose-venv/bin/python`.
3. Leave **I confirm this is one human** unchecked for automatic detection. If a cartoon is rejected, manually confirm that the image contains one human and retry. This is an explicit bypass, not a successful AI detection. No object-generator mode is offered.
4. Choose mesh resolution 128 initially, bake texture with 1024 pixels. Generate human character. Esc cancels the local subprocess.
5. Inspect from Front view, Material Preview. Import defaults: OBJ forward X, up Z. Upstream camera coordinates describe x back, y right, z up; the tested Blender 4.3 importer maps its selected forward axis to +Y, so this maps source -X toward Blender front (-Y). Actual inferred poses can differ. Use Correction XYZ in degrees and Apply orientation / ground on the unrigged mesh; rotation is incremental for this button. For an existing sideways model, try Z ±90. Ground centers XY and moves the lowest bounding point to Z=0. Height 0 preserves scale; enter a positive value to normalize height in Blender units.
6. Optional smoothing is non-destructive (no topology or UV changes). Check whether it softens fine details or seams.
7. Correct the orientation BEFORE enabling automatic rigging or clicking Create experimental humanoid rig. The skeleton uses estimated frontal pose landmark coordinates or a clearly approximate generic template for manual confirmations, and normalized proximity weights. Hands/feet are simple bones, not finger or facial rigs. Adjust bones in Edit Mode and inspect weights/deformation in Pose Mode. It will not turn a posed character into a T-pose.
8. Select the human mesh and Export human FBX. Its associated armature is included automatically. The exporter embeds packed textures where supported and uses -Z forward/Y up. It does not bake animation. Inspect in the receiving application.

For an existing human mesh imported manually, enable explicit human confirmation to use the rig and export tools.

## Model choices and limitations

- [TripoSR](https://github.com/VAST-AI-Research/TripoSR): verified by the user on Intel CPU for OBJ generation; good baseline for preserving stylized clothing/hair, but may merge limbs or invent the back. Texture quality and new pipeline need real-image evaluation.
- [MediaPipe Pose](https://pypi.org/project/mediapipe/0.10.20/): 33 landmarks, CPU-compatible wheel. Detects one dominant pose, not proof of exactly one human; poor results on occlusion and exaggerated cartoons. 2D joint estimates are not calibrated to reconstructed 3D mesh.
- [ECON](https://github.com/YuliangXiu/ECON), [PIFuHD](https://github.com/facebookresearch/pifuhd), [SMPL-X](https://github.com/vchoutas/smplx): consider as future research backends for realistic human anatomy and clothing. Their dependencies, fitting, licenses/model access and acceleration need separate evaluation; none is bundled or integrated. Parametric realistic body priors may distort cartoon proportions.
- No automatic retopology, face rig, fingers, cloth physics, perfect likeness or production animation guarantee. Pose-derived bones assume a frontal character; side/back poses and unusual body proportions require manual adjustments. A human image does not reveal its back.
- Add-on code is GPL-3.0-or-later; external engines and weights have independent licenses. Read their terms before distributing assets or commercializing the system.

## Development tests

```sh
python3 -m compileall -q addon scripts tests
bash -n scripts/setup_macos_intel.sh scripts/setup_pose_macos_intel.sh
blender -b --factory-startup --python-exit-code 1 --python tests/blender_smoke.py
```

The smoke test uses synthetic mesh geometry to check registration, import axes, height/ground alignment, UV texture packing, pose/template joint mapping, 17-bone armature, normalized weights, FBX export and re-import. Actual MediaPipe detection, TripoSR subprocess integration, character quality and Blender 4.5 Intel macOS still require local end-to-end testing.
