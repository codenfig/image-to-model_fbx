# Credits and third-party licenses

Image to Model FBX is © 2026 codenfig, licensed under [GPL-3.0-or-later](LICENSE).

## Included in the add-on

| Part | From | License |
|---|---|---|
| `motion_core.py`, `arm_clearance.py` | [image-to-3dlab](https://github.com/Bingeljell/image-to-3dlab), © 2026 Bingeljell and contributors. `motion_core.py` is modified; its header says how | Apache-2.0 |
| `motions/` | Clips from image-to-3dlab, made with [NVIDIA Kimodo](https://github.com/nv-tlabs/kimodo) | NVIDIA Open Model License; NVIDIA claims no ownership of outputs |

The full texts are in `addon/image_to_model_fbx/licenses/`, and travel inside the ZIP. Please keep them, and the credit to image-to-3dlab, in anything you redistribute.

## Installed separately, never included

| Part | License |
|---|---|
| [TripoSR](https://github.com/VAST-AI-Research/TripoSR), code and weights | MIT |
| [rembg](https://github.com/danielgatis/rembg) and U-2-Net, background removal | MIT and Apache-2.0 |
| [MediaPipe](https://github.com/google-ai-edge/mediapipe), pose detection | Apache-2.0 |
| [Pixal3D (pixal3d.cpp)](https://github.com/raven38/pixal3d.cpp), code and flow weights | MIT |
| DINOv3 image encoder, inside Pixal3D's weights | [DINOv3 License](https://ai.meta.com/resources/models-and-libraries/dinov3-license/) |
