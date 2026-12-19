# Production integration audit (2026-12-18)

Status: experimental adapters and separation, not a commercial release. The baseline
TripoSR/MediaPipe engine remains; v0.8.3 enables guarded separation by default in new scenes. No upstream addon, model, model
weights, or artwork is bundled or automatically downloaded by this feature.
Third-party addon operators are explicitly invoked by the user, not chained
automatically: they have independent context, rig, topology, and asset requirements.

## Evidence and compatibility

| Project / upstream source | Code license evidence | Integration | Intel macOS findings |
|---|---|---|---|
| [MPFB2](https://github.com/makehumancommunity/mpfb2) ([license](https://github.com/makehumancommunity/mpfb2/blob/master/LICENSE.md), [manifest](https://github.com/makehumancommunity/mpfb2/blob/master/src/mpfb/blender_manifest.toml)) | GPL-3.0-or-later; bundled assets CC0 per upstream | Launches `mpfb.create_human` for manual template creation; v0.8.2 accepts an evaluated unrigged template mesh for reversible replacement (no automatic morph/pose fitting) | 2.0.18 declares Blender 4.2+, no manifest platform restriction. Intel run not tested. |
| [SCHP packaging](https://github.com/pirocheto/schp-human-parsing) / [ATR model](https://huggingface.co/pirocheto/schp-atr-18) | README/model card say MIT; original checkpoint and dataset provenance require review | Local ATR 18-class ONNX segmentation in CPU worker; own NumPy/Pillow preprocessing, no Transformers or remote Python execution | Upstream project currently requires Python 3.14 and newer PyTorch; do not install that environment on the Intel Mac. Only local exported ONNX is needed. Actual pretrained inference not tested. |
| [GBH Tool](https://github.com/GixoXYZ/BlenderGBHTool/blob/main/blender_manifest.toml) | GPL-2.0-or-later | `gbh.hair_to_armature` for GBH-generated hair; not for arbitrary TripoSR mesh | 2.2.3 Blender 4.2+, no platform restriction declared. Not runtime-tested. |
| [QRemeshify](https://github.com/ksami/QRemeshify/blob/main/QRemeshify/blender_manifest.toml) | GPL-3.0-or-later | `qremeshify.remesh` on user-selected copy | 1.1.0 manifest lists Windows x64, macOS ARM64, Linux x64; **excludes macOS x64**. Disabled on Intel Mac. |
| [Mesh Data Transfer](https://github.com/maumemoli/blender/blob/master/packages/MeshDataTransfer/blender_manifest.toml) | GPL-3.0-or-later | `object.transfer_mesh_data` using upstream selection/settings | 2.1.0 manifest likewise excludes macOS x64. Disabled on Intel Mac. |
| [Rigger](https://github.com/asu37/Rigger/blob/main/rigger/blender_manifest.toml) | GPL-3.0-or-later | `rigger.fit_markers` / `rigger.quick_rig` using upstream marker/skeleton setup | 1.2.0 declares Blender 4.2+. Optional pose model dependencies separately assessed. Not runtime-tested. |
| [Rig Bridge](https://github.com/MondRubberduck/Rig-Bridge/blob/main/blender_manifest.toml) | GPL-3.0-or-later | `rig_bridge.detect` / `rig_bridge.auto_rig` using upstream skeleton setup | 1.2.1 declares Blender 4.2+. No manifest platform restriction; actual Intel run not tested. |
| [VRM Add-on](https://github.com/saturday06/VRM-Addon-for-Blender/blob/main/LICENSE_MAIN.txt) | MIT OR GPL-3.0-or-later | `export_scene.vrm` opens upstream export; requires humanoid bone mapping and avatar metadata | 4.10.5 declares Blender 4.2–5.4. Actual Intel export not tested. |
| [Rembg 2.0.59](https://pypi.org/project/rembg/2.0.59/) | MIT source; U2net model rights separate (see upstream [provenance issue](https://github.com/danielgatis/rembg/issues/837)) | Explicit background-removal operator, local `u2net.onnx`; local session subclass never downloads weights | CPython 3.10 supported by pinned release metadata; local synthetic CPU session fixtures passed on Linux and Intel macOS; real model not tested. |
| [ONNX Runtime 1.19.2](https://pypi.org/project/onnxruntime/1.19.2/#files) | MIT | Explicit CPUExecutionProvider and four threads, no GPU requirement | CPython 3.10 macOS 11+ universal2 wheel (Intel and ARM). Synthetic CPU fixtures passed on Linux x86-64 and Intel macOS. |
| [Trimesh 4.5.3](https://pypi.org/project/trimesh/4.5.3/) | MIT | Non-mutating topology QA: face count, component count, watertightness, winding, degenerate triangles | Pure Python wheel; NumPy required. Synthetic fixture passed on Linux x86-64 and Intel macOS. |
| [xatlas](https://github.com/jpcy/xatlas) / [Python bindings 0.0.9](https://pypi.org/project/xatlas/0.0.9/#files) | MIT | Secondary UV atlas on triangle meshes, original active UV retained | CPython 3.10 macOS x86_64 wheel. Synthetic fixture passed on Linux x86-64 and Intel macOS. |

SCHP preprocessing references:
[ATR published processor configuration](https://huggingface.co/pirocheto/schp-atr-18/blob/1ddc548f48cc1435a505e565ff5f56dcfe6017e3/preprocessor_config.json)
and [processor implementation](https://huggingface.co/pirocheto/schp-lip-20/blob/main/image_processing_schp.py).
Uses 512x512 bilinear resizing, RGB channel order and published BGR-indexed mean/std;
only ATR class mapping is supported. Do not substitute LIP or Pascal weights.

This is a technical licensing audit, not legal clearance. GPL code can be distributed
commercially subject to license/corresponding-source requirements; keep notices
and review compatibility of any later vendoring. Asset packs may have different
terms from MPFB2's bundled CC0 data. Model-card license flags do not settle
third-party rights in pretrained weights or datasets. Review provenance and
document the chosen model version, hash, license, and permitted use before
shipping a commercial product. No third-party code/assets are redistributed here.

## Installation (optional, separate environment)

Keep your existing TripoSR and pose environments untouched. Use CPython 3.10
on Intel macOS, then:

```sh
git fetch origin
git switch feature/layered-character-reconstruction
bash scripts/setup_production_macos_intel.sh
# Optional Rembg install (may need platform-specific dependency pinning):
# INSTALL_REMBG=1 bash scripts/setup_production_macos_intel.sh
bash scripts/build_addon.sh
```

Install the generated ZIP from Blender Preferences → Get Extensions → Install from Disk.
In Image2FBX, set **Production Python** to the printed
`.production-venv/bin/python`. Obtain the ATR ONNX file (and any referenced
external-data files) from the model repository after confirming its license/provenance;
set **Local SCHP ATR ONNX** to that exact ONNX file. Prefer the smaller static
INT8 export if it works with the pinned ONNX runtime; verify on your own hardware.
Enable **Separate hair & clothing** and choose a method. Auto tries a local semantic model, then guarded T-pose geometry when appropriate. If neither works, the original character is retained with an explicit NOT SEPARATED warning. No existing FBX is overwritten.

**Experimental layer limitations:** the segmentation is projected onto the reconstructed
surface using normalized foreground bounds; the back is inferred from the same
projection. Region selection is polygon-level, not accurate garment patterns.
The original body remains a retracted collision proxy, **not a reconstructed
unclothed anatomical body**. Hair is a separate extracted shell with an extra
head-parented bone and blended weights; this is not strand generation. Clothing
is separated by ATR category (upper garment, skirt, trousers, dress, belt, left shoe,
right shoe and scarf). Each detected category produces its own editable mesh, with
the original baked UVs, weights and rest-pose clearance/thickness; multiple disconnected
items of the same category may still share one mesh. Belt and shoes do not get a
cloth modifier. **Clean covered body texture** (default on in layered mode) replaces
only the covered proxy faces with a plain material sampled approximately from visible
face pixels when a baked texture is available, or neutral gray otherwise. Visible
body faces and extracted shells retain original materials. Disable the option to keep
the complete original texture. This is not skin inpainting or a body fit. Occluded
details, folds, body shape underneath and real animation collision remain uncertain.
Use MPFB2 or another user-supplied body template with the replacement tool below, and GBH for independent generated hair, or manually model/fit assets. Cloth simulation is optional, has top-region
pinning and self-collision enabled, needs tuning and is native to BLEND, not transferred
as simulation to FBX. FBX exports the separate shells and skin weights, not the cloth
cache. The thickness modifier is evaluated on export.

Under **Production tools**, choose any installed upstream addon. Install and enable
it yourself through Blender's extension manager or its official repository; missing
operators do not crash the panel. Run topology-altering tools on a copy, rebuild
weights/UVs and rebake textures as needed. Native Trimesh QA creates a text report.
xatlas creates a secondary UV map only for triangular meshes; it does not overwrite
the active baked UV nor rebake textures. For Rembg, provide a local licensed
`u2net.onnx` in the chosen model directory; it writes a new PNG and selects that
image without immediately reconstructing it.

## Verification

Run `bash scripts/test_regressions.sh` with Blender available. For real CPU
dependency fixtures, install `onnx==1.17.0` into the separate production environment
and set `PYTHON=/path/to/.production-venv/bin/python TEST_PRODUCTION_DEPS=1`.
These tests use deterministic synthetic geometry and a trivial generated ONNX
network; they are not evidence of real pretrained human parsing quality, commercial
asset suitability, or Blender 4.5 Intel/macOS runtime validation. The separately
installed Blender extensions need their own integration smoke tests on matching
versions and example assets.

### Recorded verification (Linux x86-64, Blender 4.3.2, Python 3.12)

- All ten original test scripts passed (eight Blender scripts and two ordinary
  Python scripts). The creation test now also checks the missing-model fallback;
  the panel test exercises the optional tools panel with unavailable extensions.
- The new layered geometry regression passed, including UV/material preservation,
  positive synthetic garment clearance, independent hair-bone deformation without
  body movement, normalized hair weights, cloth configuration, selection expansion,
  and FBX round trip with separate hair and garment-category objects and a shared skeleton.
- The mocked parser contract tests and real ONNX Runtime 1.19.2 CPU,
  Trimesh 4.5.3, xatlas 0.0.9, and Rembg 2.0.59 dependency fixtures passed.
  The ONNX networks are generated constants, not pretrained SCHP/U2net weights.
- Blender extension build and ZIP integrity check passed.
- On 2026-12-18 pip successfully resolved all core pinned dependencies for
  CPython 3.10 on macOS 11+ x86_64/universal2 using
  `--dry-run --ignore-installed --only-binary=:all: --platform macosx_11_0_x86_64
  --platform macosx_11_0_universal2 --python-version 3.10 --implementation cp --abi cp310`.
  The selected core wheels were NumPy 1.26.4 (macOS x86_64), Pillow 10.4.0
  (macOS x86_64), ONNX Runtime 1.19.2 (macOS universal2), Trimesh 4.5.3
  (pure Python) and xatlas 0.0.9 (macOS x86_64). This verifies wheel resolution,
  not Intel macOS execution of native code.
- The same cross-platform binary-only resolution with optional Rembg 2.0.59
  also succeeded (37 package wheels including macOS Intel NumPy/SciPy,
  OpenCV, Numba/llvmlite and scikit-image, or universal/pure Python wheels).
  Installation and execution on an Intel Mac still need validation.


### v0.8.1 regression update (2026-12-18)

All 12 standard test scripts and both production dependency scripts passed under
Linux x86-64 / Blender 4.3.2 / Python 3.12. The new end-to-end layered generation
test drives the real modal Generate operator, runs the actual ONNX Runtime CPU
parser in a subprocess with synthetic logits, and passes through Blender OBJ
import, rigging, material cleanup, FBX export and FBX re-import. It verifies four
distinct mesh objects (body, hair, upper garment, trousers) sharing one rig.
The geometry test now also verifies independent shoes, cloth-only physics,
covered-face material indices, untextured source support, and cleanup opt-out.
Version 0.8.1 extension build and ZIP integrity passed. Neither real pretrained
model accuracy nor execution on an Intel Mac is verified by these tests.


### Verified Intel macOS v0.8.1 (2026-12-18)

[GitHub Actions run 50274714530](https://github.com/codenfig/image-to-model_fbx/actions/runs/50274714530)
completed successfully for commit `4d47ad7144d3baba2979d6ce97579967d46ccf3a`.
All 15 standard/optional scripts passed on the macos-15-intel runner with
Python 3.10 and checksum-verified x86-64 Blender 4.3.2. ONNX, Trimesh, xatlas,
and local Rembg synthetic CPU fixtures passed; extension build and ZIP
integrity passed. The artifact is retained for 30 days by Actions. This
supersedes the earlier wheel-resolution-only caveat for the tested version,
not for newer Blender versions, real pretrained inference or upstream addons.

## Template-body adoption and bounded garment clearance (v0.8.2)

1. Generate a rigged layered character; save your .blend and inspect the rest pose.
2. Use the installed MPFB2 tool to create a template, or import a licensed
   standalone human mesh. Adjust the template's facing, proportions, shape,
   and pose to match the generated character. Use an unrigged, closed,
   consistently outward-wound body surface; remove unrelated helper meshes.
   The operator evaluates current shape keys and non-armature modifiers.
3. In Production tools choose **Body template**, then select only the
   generated layered character. **Match height and center** applies a uniform
   scale by rest-mesh height and centers X/Y and bottom Z; disable it for a
   manually aligned template. **Fit selected template body** replaces the body
   mesh only, preserves the body object's transform/group/rig/collision modifier,
   retains the template's UV/materials (including object-level material
   overrides), and assigns normalized weights to the existing skeleton.
   The original template object and its data are untouched. Hide/move it
   yourself after fitting if necessary. No asset is bundled.
4. The original proxy mesh is saved as an ID reference on the body object.
   **Restore original body proxy** swaps it back, including its original
   material and weight data. Blender .blend save/reload and mesh rename are
   supported. It does not undo garment changes; save a copy or use Undo. Recalculate weights if you edit or rename bones after adoption.
5. **Inspect garment clearance** reports approximate signed rest-surface
   vertex distance per garment, including estimated inward Solidify thickness.
   **Correct garment clearance (bounded)** moves vertices only when below the
   configured clearance and within the maximum displacement, and rechecks the
   proposed positions against the body surface. The Blender Text Editor
   report includes pre/post minimum signed gaps, corrected/residual vertex
   counts and maximum displacement. A zero cap performs no movement.
6. Review texture match, skeleton deformation, garment seams and motion before
   exporting selected FBX. The generated layer group remains intact; the
   separate source template and backup data are not part of the export.

The new workflow is opt-in and does not affect automatic generation. It is not
an MPFB2 morph or anatomical recovery algorithm: user-aligned pose/proportions
are necessary, the template's own appearance replaces the original body
texture, and hiding intersecting layers or transferring textures is manual.
Adoption requires a rigged character; create the rig first if disabled during generation.
Perform fitting in Object Mode with the rig in its rest pose or cleared pose
transforms. Open/degenerate/inconsistently wound surfaces and unsupported
parent/rig states are rejected; each body component must have positive volume.
Correction targets basic rest-mesh vertices, not continuous triangle
intersection, evaluated cloth or posed collision, and does not guarantee
watertight garments. Correcting shared/linked/shape-key garment meshes is
intentionally rejected; make a local single-user copy first. Real MPFB2
assets and other third-party addon runtime workflows remain untested.

### v0.8.2 local verification (2026-12-18)

All 16 scripts in the full regression suite passed on Linux x86-64, Blender
4.3.2 and Python 3.12, including the template-fit regression and optional real
CPU dependency fixtures. A final targeted run also verifies rejection of
unrigged groups before adoption. The new regression checks evaluated morph
geometry, UVs, material override preservation, normalized rig weights, matching
height and manual alignment, original template immutability, failure rollback,
bounded correction (including a deliberately unresolved deep penetration),
single-user checks, FBX re-import with the same part count and hair bone,
and restoration of the original mesh and weights after save/reopen and rename.
The v0.8.2 extension ZIP built and passed ZIP integrity checks. Its Intel
macOS workflow runs the same suite; see GitHub Actions for the current result.


## v0.8.3: recover a fused single mesh

The earlier versions defaulted to no layered generation and would retain the
original mesh when the external parser was missing. v0.8.3 defaults to **Separate
hair & clothing** on and **Auto (AI / T-pose fallback)** for new scenes.
Existing saved scenes may retain the old disabled setting. Auto tries a
configured local ATR model and falls back to the approximate geometry region
split only when the mesh has suitable frontal T-pose proportions and both
extended arms. **T-pose regions** forces the local geometry split without model
files; **AI segmentation (SCHP)** requires a valid local model, and **Manual
label mask** requires a mask. Unsupported or invalid separation reports
**NOT SEPARATED** rather than claiming separate meshes. The original mesh may
still export successfully with that warning. Disable separation for the original
single-mesh generation behavior.

The **Separate selected character** operator can process an existing original
mesh (including a compatible imported FBX) without reconstruction. Select one
mesh in Object Mode, clear poses or choose Rest Position, and ensure the mesh
has local single-user data without shape keys or non-armature modifiers.
Apply non-uniform or mirrored scale before separating. A compatible generated
rig receives the hair-secondary bone; other rigs without a head bone retain
existing skin weights. When using SCHP with an existing mesh, choose the same
single-character source image first. The previous FBX is never rewritten
automatically; use **Export Selected FBX** with a new filename.

The **Separate character items** panel shows distinct objects, selection and
temporary isolation. Show and select all items to restore the whole group.
Group FBX export temporarily reveals isolated parts, exports them together,
and restores isolation. This is object-level separation of extracted visible
surface regions, not hidden anatomy or physically layered garment patterns.
Height-based boundaries for T-pose splitting default to hairline 87%, shirt
top 76%, waist 47%, shoe top 12%, torso half-width 15% of body height. Adjust
if necessary on a copy and inspect front/back; these are heuristic defaults.
The five expected groups are hair, upper garment, trousers, left shoe, right
shoe. The semantic mask also supports skirt, dress, belt, hat, glasses, bag
and scarf, and manual labels can add outer garment and generic accessory.
A category may contain disconnected pieces, and overlapping invisible layers
cannot be reconstructed accurately from one image. The body proxy still
requires template replacement for independent anatomy.

### Manual label mask

Create a PNG with the same framing as the single front reference: paint large
flat regions using the precise RGB colors below, no antialiasing or JPEG
compression. Black or transparent pixels mean background. Paint the whole
visible human, including non-extracted skin/face; otherwise foreground bounds
will not match. You can instead provide a 2D integer NPY with label values
0–19; 18 and 19 are manual-only (not SCHP classes). Limit to 4,194,304 pixels.
Use **Manual label mask**, select the PNG or NPY, then generate a single image
or run separation on one existing mesh. The mask maps to the frontal mesh
projection, including inferred back; it cannot infer shirt geometry hidden
under a vest.

| Label | Region | RGB (hex) |
|---|---|---|
| 0 | Background | #000000 |
| 1 | Hat | #800000 |
| 2 | Hair | #0000FF |
| 3 | Glasses | #8000FF |
| 4 | Upper garment | #FF0000 |
| 5 | Skirt | #FF0080 |
| 6 | Trousers | #00FF00 |
| 7 | Dress | #FF8000 |
| 8 | Belt | #008080 |
| 9 | Left shoe | #FFFF00 |
| 10 | Right shoe | #FF00FF |
| 11 | Face (skin retained) | #FFC8A0 |
| 12 | Left leg (skin retained) | #80FF00 |
| 13 | Right leg (skin retained) | #008000 |
| 14 | Left arm (skin retained) | #FF8080 |
| 15 | Right arm (skin retained) | #80FFFF |
| 16 | Bag | #804000 |
| 17 | Scarf | #00FFFF |
| 18 | Outer garment (manual) | #0080FF |
| 19 | Accessory (manual) | #FFFFFF |

T-pose splitting is an intentionally bounded heuristic and does not replace
real image parsing for unusual poses or complex clothing. The user can
isolate the body and adopt an independently modeled template with v0.8.2
tools. Do not claim true anatomical reconstruction based on cut surfaces.


The preceding v0.8.2 Intel macOS [workflow run 50307946939](https://github.com/codenfig/image-to-model_fbx/actions/runs/50307946939)
passed all 16 scripts and the extension ZIP build. The v0.8.3 suite adds a
connected T-pose mesh fixture, separate piece selection/isolation and complete
group export, manual palette accessories including inner/outer garment labels,
explicit failure status, and default no-model generation through a fake engine.
No synthetic test verifies real stylized photographic segmentation accuracy.

Local v0.8.3: all 17 standard/optional regression scripts passed under Linux
x86-64, Blender 4.3.2, Python 3.12, including existing generation/rigging,
synthetic CPU SCHP, Rembg, Trimesh/xatlas, template restore and the new
separation fixture. Build and ZIP integrity passed. Intel Mac regression
for v0.8.3 is run by the feature branch's GitHub Actions workflow.


## 0.8.4: editable item boundaries

The v0.8.3 Intel macOS workflow
[50310171995](https://github.com/codenfig/image-to-model_fbx/actions/runs/50310171995)
passed all 17 scripts and the extension ZIP build. v0.8.4 adds an optional
`item_refine` module for Edit Mode face labeling and seeded connected color
selection using the existing UV atlas. It can partition an already separated
clothing/hair object into named independent items, keeping the complementary
faces instead of duplicating or deleting them. Rig weights, UVs, materials,
and supported modifiers are retained; explicit export is needed to update FBX.
One-face manually marked accessories are allowed without changing automatic
segmentation's minimum-area safeguard. There are no new third-party
dependencies or license changes.

The tool does not infer occluded garments or a complete underlying body.
See the README for the selection workflow, supported texture limitations and
template-body alternative. The new synthetic `test_item_refine.py` validates
persistent face labels, selection, face partition, rig/UV preservation and
multi-mesh FBX reimport. The Studio panel contract covers the new controls.


## 0.8.5 — automatic contrast candidates

The preceding v0.8.4
[Intel macOS CI run 50315287871](https://github.com/codenfig/image-to-model_fbx/actions/runs/50315287871)
passed all 18 scripts and the ZIP build. This release introduces a standalone
`auto_items` module using Blender's BMesh and bundled NumPy only. It uses
area-weighted deterministic two-color clustering, chromatic (not merely
brightness) separation, minimum face/area support, residual and margin tests,
and connected-component area checks. Failing any gate preserves the original
garment. The optional post-process operates after initial AI or T-pose
separation; it does not override explicit label masks or split cloth-enabled
upper garments. New pieces have neutral names and candidate metadata rather
than asserted semantic labels. Edit Mode can select a candidate without
splitting it.

The texture sampler now supports lazily loaded packed PNG textures by reading
dimensions before checking the pixel buffer. No new dependencies, licensing
obligations or download requirements are introduced by this change. The
synthetic tests exercise color contrast, low support, continuous gradients,
grayscale shading, checkerboards, hidden-face handling, exact mesh partition
and a fixture-engine generation/FBX round-trip. They do not establish
real-world garment-instance precision or reconstruction of occluded geometry.
