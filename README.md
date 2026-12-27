# Image to Model FBX — Human Character Edition

A Blender extension that turns one picture of a person or character into a textured, rigged and animated 3D model, ready for Unity, Unreal, Godot or 3D printing. Everything runs on your own computer.

**Version 0.9.0.** See [what changed](CHANGELOG.md) and [selling what you make](docs/COMMERCIAL.md).

## What you get

- **FBX and GLB** with textures inside, at real-world height, with a triangle budget and optional LODs
- **A fitted skeleton**: 21 body bones, up to four weights a vertex, IK hand and foot controls for posing
- **30 ready-made moves**: idle, walk, jog, sprint, jump, wave, punch, kick, dance, sit and more
- **Bone names** for Unity Humanoid, Unreal, Mixamo or Blender
- **STL** sized in millimeters for 3D printing
- **A license record** beside every export: the tools used, their licenses, and file checksums

## Which engine runs on my computer?

| | TripoSR | Pixal3D |
|---|---|---|
| Intel Mac | Yes, on the CPU | No |
| Apple Silicon Mac | Yes, on the CPU | Yes, 32 GB memory recommended |
| NVIDIA, Linux | Yes | Yes |
| NVIDIA, Windows | Yes, on the CPU | Yes |
| AMD, Linux | Yes, on the CPU | Yes |
| No graphics card | Yes | No |
| Quality | Good for stylized characters; soft detail | Much finer shape and texture |

**Engine: Automatic** uses Pixal3D when it is installed and ready, and TripoSR otherwise. Pixal3D runs through [image-to-3dlab](https://github.com/Bingeljell/image-to-3dlab) (AssetFurnace).

## Install

You need Blender 4.2 or newer, Git, and Python 3.10 or 3.11 (or [uv](https://docs.astral.sh/uv/), which fetches Python for you).

```sh
git clone https://github.com/codenfig/image-to-model_fbx.git
cd image-to-model_fbx
python3 scripts/setup_engine.py       # TripoSR and pose detection; asks before downloading
python3 scripts/build_addon.py        # makes dist/image_to_model_fbx-0.9.0.zip
```

For Pixal3D, also run `python3 scripts/setup_engine.py --pixal3d`. It needs uv, and says what it will download first.

In Blender: **Edit → Preferences → Get Extensions → ⌄ → Install from Disk**, and pick the ZIP. Press **N** in the 3D view and open **Image2FBX**.

**Upgrading from 0.7?** Run `git pull`, then `python3 scripts/build_addon.py`, and install the new ZIP. A working TripoSR install is kept.

`python3 scripts/setup_engine.py --check` says what is ready.

## Use

1. **Add Image.** Best: one full-body character from the front, arms held a little away from the body (an A-pose), plain background, original resolution.
2. Pick your settings. Turn on **Add idle, walk and jog** for an animated result.
3. **GENERATE Model.** Files are saved in `Documents/Image2Human FBX`; change the folder in the add-on's preferences. Nothing is ever overwritten.

Then, with the character selected:

- **Moves → Add Move** adds any of the 30 moves. Each becomes its own clip in the FBX or GLB. **Arm spread** keeps hands out of bulky bodies.
- **Pose Character** goes back to the IK controls. The moves stay on the character.
- **Edit Bone Alignment**, then **Recalculate Skin Weights**, corrects a joint. Do this before adding moves: they are made for the joints as they were, and are removed.
- **Flip Facing 180°** if the character faces backward.
- **Export FBX / GLB / STL** saves it again with the current export settings.

**Four characters at once:** choose **4-character sheet** and use a picture with one character in each quarter. The margin and gap settings trim borders and captions.

**A back view** (Pixal3D only) replaces guesswork about the character's back. It needs one more download: in the image-to-3dlab folder, run `python scripts/bootstrap_pixal3d.py --multiview`.

## When something goes wrong

| You see | Do this |
|---|---|
| TripoSR not found | Run `python3 scripts/setup_engine.py`, or set the paths under Advanced |
| "full log: …" | Open that file; it holds everything the engine printed |
| Texture baking failed | TripoSR needs OpenGL to bake. Run Blender on the computer itself, not over remote desktop |
| Graphics card out of memory | Advanced → **Run TripoSR on CPU only** |
| "Pose not verified" | The picture had no clear full body, so the rig was fitted from the mesh. Check the joints |
| Bent or misplaced arm | Use an A-pose picture with visible gaps between arms and body, or edit the bones |
| Eyes doubled or shifted | Lower **Facial detail** |

## Limits

- One picture does not show the back or anything hidden; the engine invents it.
- No finger, face or cloth rig. Hands move as one piece.
- Loose hair, long skirts, wide sleeves and arms fused to the body can mislead the rig. Check each character before you ship it.
- Topology is a reduced triangle mesh, not hand-made quads.
- STL export does not repair holes. Check the model in your slicer.

## What has been tested

Automated tests run the real add-on in Blender 4.2, 4.5 and 5.3 on Linux: generation, rigging, moves, FBX and GLB export and re-import, cancelling and failure. The setup script was run in full on Linux; for macOS and Windows, only the availability of every pinned package was checked.

Not yet tested: Pixal3D's and TripoSR's real model weights with this version, macOS and Windows end to end, and import into Unity and Unreal themselves.

```sh
pip install bpy pillow        # Blender as a Python module
python tests/run_all.py
```

## License

GPL-3.0-or-later, with parts under Apache-2.0 from image-to-3dlab. See [NOTICE](NOTICE.md).
