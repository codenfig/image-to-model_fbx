# Changelog

## 0.9.0

Brings in animation, a second engine and licensing records from [image-to-3dlab](https://github.com/Bingeljell/image-to-3dlab).

**New**
- 30 ready-made moves, exported as separate clips. Feet stay on the floor and arms stay out of the body.
- Pixal3D engine through an image-to-3dlab install, with an optional back view.
- GLB and STL export, LODs, and bone names for Unity, Unreal and Mixamo.
- Real-world height (1.8 m by default) and a triangle budget (60,000 by default).
- A license record beside every export.
- Preferences for the output folder, a Cancel button and live engine progress.
- One setup script for macOS, Linux and Windows that needs no compiler. Versions are pinned.
- The ZIP builds without Blender.

**Fixed**
- Without pose detection, A-pose characters got wrists inside their thighs, so moving an arm dragged the leg along. Arms are now traced along the mesh surface.
- Skin weights use Blender's bone heat when it works, with the old distance method as the fallback.
- Floating specks left by reconstruction are removed. They also threw off height and centering.
- A failed texture bake no longer loses the whole run; it repeats without the texture and says so.
- A failed engine keeps its full log, instead of the last 350 characters.
- Cancelling, closing the file or quitting Blender stops the engine and everything it started.
- A failed rig no longer leaves half a skeleton in the scene.

**Changed**
- Height was "keep the engine's size" and is now 1.8 m. Set it to 0 for the old behavior.
- Heavy meshes are reduced to 60,000 triangles. Set the budget to 0 to keep all of them.
- TripoSR uses an NVIDIA card when there is one. Turn on "Run TripoSR on CPU only" for the old behavior.
- The ZIP is now built in `dist/`.

## 0.7.0 and earlier

See the commit history.
