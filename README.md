# Image to Model FBX — Human Character Edition 0.8.5 (experimental feature branch)

A Blender 4.2+ extension for **one realistic or stylized full-body human**. Runs TripoSR locally on CPU and adds MediaPipe pose gating, configurable orientation, UV-preserving refinement, experimental humanoid rigging and FBX export. TripoSR remains a general-purpose geometry engine; this release adds human-specific processing, not a newly trained human geometry model.

## Upgrade on Intel macOS (including the tested user's MacBookPro16,1)

Keep your working TripoSR environment and downloaded weights. From your existing project root:

```sh
git fetch origin
git switch feature/layered-character-reconstruction
git pull --ff-only origin feature/layered-character-reconstruction
# Only for NEW or incomplete TripoSR environments:
# bash scripts/setup_macos_intel.sh
bash scripts/setup_pose_macos_intel.sh
bash scripts/build_addon.sh
```

If you have not cloned the repository: `git clone https://github.com/codenfig/image-to-model_fbx.git`. The pose setup is isolated in `.pose-venv`, so it cannot change the TripoSR PyTorch environment. It pins MediaPipe 0.10.20 (official CPython 3.10 Intel macOS wheel), NumPy 1.26.4, OpenCV 4.10, JAX 0.4.30 and protobuf 4.x; installation on Intel macOS itself remains to be verified. Legacy MediaPipe Pose is used for compatibility, not the newest API.

The TripoSR setup retains an existing environment if `run.py --help` succeeds. For a fresh installation it pins PyTorch 2.2.2, TorchVision 0.17.2, NumPy 1.26.4, Numba 0.60.0, llvmlite 0.43.0 and ONNX Runtime 1.19.2; installs scikit-build-core/pybind11 before torchmcubes compilation; limits native build concurrency to four; and disables the Homebrew cleanup that previously failed. First reconstruction may download model weights. Refer to the upstream [TripoSR README](https://github.com/VAST-AI-Research/TripoSR) for native dependency failures. Do not reinstall a working environment solely for this release.

## One-image workflow (default)

Install `image_to_model_fbx-0.8.5.zip` in Blender Preferences → Get Extensions → Install from Disk. Press N in the 3D viewport and open Image2FBX. Click **Add Image** and select one full-body human reference. Its preview appears and the **GENERATE Model** button becomes available. Choose your settings, click GENERATE Model in Object Mode, and wait. Adding or changing the image never starts reconstruction on its own. No engine paths or export dialog are required for the normal setup.

The build script records your project root in `~/.image2human_fbx.json` when TripoSR is installed. The extension also recognizes `~/Documents/Blenders/image_to_3d` and its image-to-model_fbx subfolder, or the `IMAGE2HUMAN_ROOT` environment variable. Existing manually configured engine paths are retained if valid. If an engine cannot be found, open Advanced and enter the paths or rerun the build script from the working repository. The build uses factory startup to avoid unrelated add-on warnings. It stages each new ZIP before replacing the previous package. After a successful build only the latest versioned add-on ZIP is retained in the add-on directory; failed builds leave previous packages intact, and source files, character exports and unrelated ZIPs are never removed.

The Creation Studio panel offers an image preview, Fast (64/512), Balanced (128/1024, default) and Detail (256/2048) quality presets, texture/rig/ground/smoothing controls, processing stages, regeneration and result tools. Detail takes longer on Intel CPU. The generation workflow detects a pose when MediaPipe is installed, reconstructs at your selected quality, applies orientation (default OBJ forward X, up Z), applies enabled ground/smoothing options, attempts experimental rigging if enabled, and automatically saves a uniquely named FBX under `~/Documents/Image2Human FBX`. Existing FBX files are not overwritten. Click Open FBX folder to locate the result. If the rig fails, a mesh-only FBX may still be saved with a warning; inspect the status. Choosing a human image explicitly confirms it is human; a failed or unavailable pose detector falls back to an approximate mesh-fitted rig with a warning, not a verified pose. Do not use this mode for nonhuman objects. Esc cancels reconstruction.

## Four-character reference sheets

Choose **4-character sheet** before clicking **Add Image**, then select a 2×2 contact sheet with one full-body human per quadrant. **GENERATE 4 Models** crops the sheet in row-major order (A: upper left, B: upper right, C: lower left, D: lower right). Each crop gets its own pose detection, CPU reconstruction, mesh, texture and optional armature. It exports four individually named FBX files (e.g. `sheet_A_character.fbx`) and arranges the imported characters in a 2×2 ground-plane lineup. Output FBXs are exported before scene-only lineup positioning, so each character is independently centered if ground alignment is enabled. Existing scene objects and exports are not replaced.

Crop controls are percentages of the original image. Outer margins are left, top, right and bottom; center gaps are horizontal and vertical full separator widths. For the example 1460×1498 reference screenshot with white outer margins and caption row, approximate starting values are L/T/R/B = 10/1.2/16.6/0.7 and X/Y gaps = 1.1/4.3. Use a clean sheet with complete characters, and adjust these values to avoid clipping or including text. This is a grid crop, not automatic multi-person segmentation. The TripoSR environment already includes Pillow, used by the crop worker. Each character is processed sequentially to reduce peak resource use; four images will take longer than one. If a task fails or is cancelled, completed FBXs remain available. Single-human mode is unchanged.

## Advanced mode

Advanced exposes engine paths, pose Python, explicit human confirmation, source axes, XYZ rotation, height and custom resolution/texture/rig settings. Source axes, rotation and height also apply to the automatic workflow. Custom Generate produces a mesh without automatic FBX export; the GENERATE Model button always exports. For manual generation, inspect the character before applying orientation and rigging, then click Export human FBX. Use a single front-facing human with separate limbs and a simple background. Source coordinates describe x back, y right, z up; tested Blender OBJ import maps selected forward to +Y. Correct any remaining orientation before rigging. Height 0 preserves scale. Nonzero height normalizes height in Blender units. Smoothing does not retopologize the model. The exporter includes the associated armature and packed textures, and does not bake animation. If an external mesh is imported, explicitly confirm it is human before rigging/export.

## Anatomical rig fitting and alignment

v0.6.0 estimates 21 deform bones, including pelvis, lower spine, chest, neck, head, bilateral clavicles, upper arms, forearms, hands, thighs, shins, feet and toes. Pose landmarks guide placement when available. When pose detection fails, a mesh silhouette estimates neck/crotch levels and limb centers for front-facing upright characters. Front/back ray intersections refine joint depth instead of placing every joint on a single plane. Bone chains connect where joints coincide, left/right bone colors distinguish sides, and normalized proximity skin weights penalize cross-body assignment.

Generate with Humanoid rig enabled for the new fitter. Previously generated rigs are not silently changed. Select one character mesh or armature, click **Edit Bone Alignment**, inspect from front and side views, and move the joints in armature Edit Mode. Return to Object Mode and click **Recalculate Skin Weights** to explicitly replace the existing deform weights from the edited joints (unrelated groups are retained). Inspect deformation in Pose Mode before exporting the selected FBX again. For an older rig, regenerate from its source image to obtain the new IK-enabled skeleton.

Mesh fitting remains heuristic: loose hair, clothing, touching limbs, side/back views, fused geometry and truncated references can mislead it. This is not a validated anatomical model, finger/face rig, or production skinning system. The synthetic stylized humanoid regression checks neck/limb position, forward toes, hierarchy and weight normalization; real character accuracy needs manual inspection.

## Smooth surface and automatic body IK (0.6.0)

Surface polish defaults to three iterations on new settings. Smooth shading plus seam-aware, displacement-limited two-pass Taubin smoothing reduces small surface bumps without decimation, shrinking unboundedly, or replacing UVs and textures. True open boundaries are pinned. Set polish to 0 to keep the original vertex positions or use Detail for more reconstruction samples (slower on CPU). Existing saved smoothing settings are retained.

The automatic rig contains **21 deform bones plus nine non-deforming controls**: root, two hands, two feet, two elbow poles and two knee poles. In Blender select one character and click **Pose Character**. In Pose Mode, move the hand or foot controls to drive the arms/legs, and move the elbow or knee poles to steer bending. Rotate the hand/foot controls for orientation; the root moves the whole character. Spine, neck, head, clavicles, and toes are posed directly. Volume-preserving skinning reduces joint collapse. IK is calibrated against the generated rest pose; a limb with an unsafe fit remains in FK and the workflow reports a warning. Review the fitted pose before animation.

Select a single rig, Edit Bone Alignment, and Recalculate Skin Weights to refit controllers and regenerate weights from edited rest joints. This resets the control transforms; do this before creating animations. Save Rigged Blender File saves a copy of the whole scene with native controls and textures. Automatic FBX export retains the deform hierarchy and weights (including any necessary parent bone) but does not bake animation or transfer Blender IK constraints. Use the .blend file for the native IK workflow.

No single-image method can guarantee missing anatomy, separated fingers, clean topology, facial expression controls, or correct hidden surfaces. These controls cover the body, not a full facial/finger animation rig.

## T-pose and textured preview (0.6.1)

The automatic workflow now switches the viewport to Material Preview when **Show textured result** is enabled (default). Gray Solid shading does not mean that the exported FBX is missing textures. Click **Textured Preview** to inspect the colored model without skeleton clutter; **Pose Character** and **Edit Bone Alignment** show the bones again. You can disable auto-preview if your GPU is slow.

For near-frontal T-poses, a narrow bilateral arm band in the mesh silhouette triggers a specialized fit for shoulder, elbow, wrist, hand, spine and bilateral leg joint placement. The root is placed near the feet. This is a heuristic for horizontally extended arms, not an automatic reposing system. Arms-down characters retain the previous fitter. The texture is still reconstructed by TripoSR, and more geometry resolution cannot recreate missing facial details. Use the original high-resolution full-body image, rather than a screenshot or thumbnail, with a neutral background and uncropped hands and feet. Inspect the material preview before deciding whether an output needs geometry repair.

Regression: `blender -b --factory-startup --python-exit-code 1 --python tests/test_t_pose.py`.

## Forward-facing correction (0.6.2)

Creation settings include **Facing direction**: Auto (default), Keep or Reverse. Auto compares the depth of both shoe silhouettes with the ankles after axis conversion, rotates a confidently backward-facing mesh 180° around Z before rigging and export, and otherwise retains the nominal orientation. Ambiguous cases are reported as unverified. Auto is skipped when a custom XYZ correction is nonzero. Reverse explicitly turns the result 180° before bone fitting. Generation finishes in front orthographic view (-Y, Z up) so the view itself doesn't accidentally show the back.

For an existing result select one mesh or its associated armature in Object Mode and click **Flip Facing 180°**. This turns the character and its rig together, preserves their relative transforms, and does not overwrite the old FBX. Export Selected FBX to a new file to keep the correction. If the original rig was fitted backward, regenerate with Reverse for better anatomical fitting. The shoe-depth heuristic may be unreliable for unusual shoes, occluded feet or non-frontal poses, so it is not a guarantee of facing direction.

Regression: `blender -b --factory-startup --python-exit-code 1 --python tests/test_facing.py`.

## Reference-guided facial texture detail (0.7.0)

With Bake texture enabled, **Facial detail** (default 0.8, range 0–1) blends visible facial colors from TripoSR's prepared reference image into the exported UV atlas. The CPU-only pass aligns the upper foreground/head bounds with the fitted head, projects onto front-visible surface texels, excludes occluded geometry and background, and fades around the head boundaries. It retains the original body and rear texture, geometry, UVs and rig, packs the enhanced PNG and embeds it in the FBX. It is skipped with a warning when the image or atlas is unavailable or the alignment is unsuitable. Set strength to zero if it creates doubled or misplaced features. A clear frontal image and corrected orientation are important.

This is a reference texture projection, not facial geometry reconstruction, independent eyes, eyelids, facial animation, or guaranteed likeness. Eyes or wrinkles may be misaligned when the 3D geometry does not match the image. Use an original, sharp full-body input rather than a thumbnail; choose Detail and inspect via Textured Preview with the bones hidden. Existing FBX files are untouched: regenerate to apply the new texture. No new AI dependencies are required.

Regression: `blender -b --factory-startup --python-exit-code 1 --python tests/test_face_detail.py` (synthetic eyes, rear/body texture preservation, UV/geometry preservation, packed texture and FBX round trip).

## Model choices and limitations

- [TripoSR](https://github.com/VAST-AI-Research/TripoSR): verified by the user on Intel CPU for OBJ generation; good baseline for preserving stylized clothing/hair, but may merge limbs or invent the back. Texture quality and new pipeline need real-image evaluation.
- [MediaPipe Pose](https://pypi.org/project/mediapipe/0.10.20/): 33 landmarks, CPU-compatible wheel. Detects one dominant pose, not proof of exactly one human; poor results on occlusion and exaggerated cartoons. 2D joint estimates are not calibrated to reconstructed 3D mesh.
- [ECON](https://github.com/YuliangXiu/ECON), [PIFuHD](https://github.com/facebookresearch/pifuhd), [SMPL-X](https://github.com/vchoutas/smplx): consider as future research backends for realistic human anatomy and clothing. Their dependencies, fitting, licenses/model access and acceleration need separate evaluation; none is bundled or integrated. Parametric realistic body priors may distort cartoon proportions.
- No automatic retopology, face rig, fingers, pose-tested cloth simulation, perfect likeness or production animation guarantee. Pose-derived bones assume a frontal character; side/back poses and unusual body proportions require manual adjustments. A human image does not reveal its back.
- Add-on code is GPL-3.0-or-later; external engines and weights have independent licenses. Read their terms before distributing assets or commercializing the system.

## Production integrations and separation (0.8.3)

Layered surfaces, CPU SCHP parsing, independent hair and garment
objects by ATR semantic category, optional covered-body texture cleanup, rest-pose clearance, clothing thickness, optional native cloth, multi-mesh
FBX, Trimesh QA and secondary xatlas UV generation. The original reconstruction engine remains intact; separation is now enabled by default in new scenes. Disable **Separate hair & clothing** for the legacy single mesh. Installed production Blender add-ons can be invoked explicitly in the
Production tools panel. On Intel macOS QRemeshify and Mesh Data Transfer are gated
because their manifests exclude this platform.

See [the production integration audit, setup, licenses and limitations](docs/production-integrations.md).
This is a surface projection feature, not anatomical reconstruction; the underlying
mesh is a collision proxy and real reference results must be inspected.

### Fix an already-generated fused character (0.8.3)

1. Install this feature-branch version (verify **v0.8.5** or later in Image2FBX).
   Open your original Blender file or import its FBX. Switch to **Object Mode**
   and select one unseparated character mesh, not just the armature.
2. In **Creation settings**, enable **Separate hair & clothing**, and choose
   **T-pose regions (no AI model)** for an upright front-facing T-pose, or
   **Auto (AI / T-pose fallback)**. Auto uses the matching original image
   and configured SCHP ATR ONNX model when available; otherwise it tries
   a guarded geometric T-pose split. **AI segmentation (SCHP)** requires
   the model and never guesses. **Manual label mask** accepts an aligned
   exact-palette RGB PNG or integer NPY for custom items.
3. Open **Separate character items** and click **Separate selected character**.
   This does not call TripoSR again. Adjust region boundaries before splitting
   (hairline, shirt top, waist, shoe top and torso half-width as percentages
   of body height). Use Blender Undo or a saved copy to retry.
4. The panel lists the actual mesh objects; choose an item to select it
   independently, or click the eye next to it to isolate it in the viewport.
   Click **Show and select all items** to reveal the rest. Export Selected FBX
   includes all pieces in the group (even temporarily isolated ones). Export
   to a **new filename**; the old FBX is not updated by separation.

The T-pose fallback estimates five broad items, not pixel-level garment or hair
recognition; it cannot reliably identify open jackets, separate a shirt from
a vest, long hair, accessories, or an arms-down pose. For individual layers
such as shirt vs. vest, use the [manual mask palette and instructions](docs/production-integrations.md#manual-label-mask).
The same covered-surface collision proxy exists beneath extracted shells;
use the template-body workflow below for an independently modeled body.
A failed or unsupported split explicitly reports **NOT SEPARATED**; inspect
the output status rather than assuming the legacy FBX is layered.

### Automatic contrast-based garment refinement (0.8.5)

For a front-facing character with contrasting visible clothes (for example,
a teal vest over a cream shirt), enable **Auto split contrasting upper
garment** under separation settings before **GENERATE Model** or **Separate
selected character**. The optional CPU pass runs after SCHP or T-pose region
separation, and only attempts to partition the detected upper garment.
If two substantial, chromatically distinct and spatially coherent color
regions are found, the second object is named **Upper garment B**. Inspect
and rename both parts; color alone does not identify individual garment
instances, layers or clothing types.

The feature is deliberately off by default. It uses direct baked UV colors,
area-weighted two-region clustering, and connected-panel checks. It leaves
uncertain, uniformly colored, low-contrast, gradient-like or scattered
patterns intact rather than forcing a cut. Some strongly contrasting
patterns can still pass the heuristic. See generation status for whether
a split was made or skipped. Manual semantic masks take precedence, and the
automatic pass skips upper garments with cloth modifiers, so manually configure cloth
modifiers only after reviewing the independent items and pin weights.

To preview a candidate on an existing clothing layer without changing its
geometry, enable **Manual item refinement**, select the garment, enter Edit
Mode and Face Select (3), reveal all faces, and click **Detect contrasting
garment panel**. No manually selected seed is required. Inspect the selected
faces and adjust them before entering a name and clicking **Split selected
faces as new item**. If detection abstains, your existing selection is
unchanged. A supported directly connected baked UV color image is required.
Detection is limited to 120,000 faces per item and 16 million texture pixels.

No model weights or new dependencies are required. This partitions visible
surface geometry only; unseen shirt panels, garment patterns/folds and body
anatomy are not reconstructed. Save the Blender scene and inspect each item
and the re-exported FBX before using it in production.

[0.8.4 Intel Mac regression and build](https://github.com/codenfig/image-to-model_fbx/actions/runs/50315287871)
passed all 18 scripts. The 0.8.5 suite adds candidate/rejection tests and
an automatic generation fixture with a packed two-color UV texture and
seven independently exported FBX meshes.

### Refine individual garments and accessories (0.8.4)

For items that still appear attached (for example, a colored vest and shirt
combined as one upper garment), enable **Manual item refinement** in Image2FBX.

1. Select the upper garment object using the individual item selector. Hide
   other layers if needed. Enter Edit Mode with Tab and Face Select with 3
   (not the numeric keypad).
2. Deselect all, then select one or a few faces on the vest. Click **Grow by
   baked texture color**. Adjust **Color tolerance** (default 0.12) and
   repeat from seed faces if needed. Inspect the back and manually add/remove
   faces; similar colors can belong to different items.
3. Enter a unique name such as Vest and click **Split selected faces as new
   item**. The complementary faces remain in the original item. In Object
   Mode select the remainder, enter Shirt, and click **Rename selected item**.
4. Inspect each layer independently, restore visibility and use **Export
   Selected FBX** to write a new multi-mesh file. Prior FBX files are unchanged.

For an unseparated mesh, select faces in Edit Mode; choose Hair, Outer garment,
Upper garment, Trousers, Left shoe, Right shoe or another category in
**Mark as** and click **Mark selected faces**. Use **Select marked faces** to
review; mark as **Unassigned / skin** to clear mistakes. Return to Object Mode
and click **Separate marked items**. Manual labels can include even a single
accessory face. No parsing model or reference image is required.

Use a local, single-user mesh without shape keys. Color growth uses a directly
connected baked Principled Base Color UV image (no complex mapping or UDIMs)
and requires at most 500,000 faces and 16 million image pixels. Manual selection
works without a supported texture. Splitting retains the existing rig weights,
UVs and supported Armature, Solidify and unbaked Cloth modifiers. Free a baked
cloth cache before splitting; save a .blend backup and inspect the results.
This partitions visible shell faces, not hidden anatomy or complete garments
underneath overlapping clothes. Use a fitted template body and separately
modeled garments if those missing surfaces are required.

The [0.8.3 Intel macOS regression and ZIP build](https://github.com/codenfig/image-to-model_fbx/actions/runs/50310171995)
passed all 17 scripts. The 0.8.4 local Blender regression exercises label
editing, texture-guided face selection, precise split, UV/weight preservation,
and FBX round-trip; the branch workflow tests Intel compatibility.

### Template-body and garment-fit tools (0.8.2)

Generate a rigged layered character, then open **Production tools**. Prepare a
closed, unrigged, upright MPFB2 body mesh (or another licensed
template) in the same rest pose and proportions. Pick it in **Body template**,
select only the layered character and click **Fit selected template body**.
Height/center matching is optional; turn it off if you manually aligned the mesh.
The selected template's evaluated geometry, UVs and materials are copied onto
the existing body object and skinned to its existing rig; the template itself is
unchanged. Use **Restore original body proxy** to recover the original mesh,
including its texture and weights, even after saving/reopening the .blend.
The original FBX remains unchanged until explicitly exporting a new file.

**Inspect garment clearance** creates a per-garment rest-mesh vertex-distance
report in Blender's Text Editor. **Correct garment clearance (bounded)** moves
only vertices below the requested gap (accounting for inward Solidify thickness),
up to **Max correction (% height)**. Large unresolved intersections are reported,
not forced. Review the result and use Undo for garment changes; restoring the
body proxy does not undo garment edits. This is not automatic anatomical
inference, template morph fitting, skin texture transfer, or a guarantee against
triangle intersections and collisions during animation.

The v0.8.2 [Intel macOS regression and ZIP build](https://github.com/codenfig/image-to-model_fbx/actions/runs/50307946939) passed in Blender 4.3.2 and Python 3.10; the feature-branch workflow also tests subsequent commits.

## Development tests

```sh
python3 -m compileall -q addon scripts tests
bash -n scripts/setup_macos_intel.sh scripts/setup_pose_macos_intel.sh
blender -b --factory-startup --python-exit-code 1 --python tests/blender_smoke.py
```

The smoke test uses synthetic mesh geometry to check registration, import axes, height/ground alignment, UV texture packing, pose/template joint mapping, 21 deform bones plus nine controls, normalized weights, FBX export and re-import. Actual MediaPipe detection, TripoSR subprocess integration, character quality and Blender 4.5 Intel macOS still require local end-to-end testing.

The Studio panel contract test checks registration, icon names, quality defaults, and draw branches using Blender without a display: `blender -b --factory-startup --python-exit-code 1 --python tests/test_studio_panel.py`. The visual layout and actual reconstruction still require testing in the Blender UI.

Sheet crop regression: `python tests/test_sheet_worker.py` (Pillow required). The fixture-engine integration test in `tests/test_creation_pipeline.py` verifies four separate rigged FBX exports and a nonoverlapping 2×2 scene arrangement. It does not measure real AI reconstruction quality.

Rig fitting regression: `blender -b --factory-startup --python-exit-code 1 --python tests/test_rig_fit.py`.

Surface polish regression: `blender -b --factory-startup --python-exit-code 1 --python tests/test_surface.py`. The rig regression also exercises hand IK motion, rest-pose alignment and editing/rebinding.
