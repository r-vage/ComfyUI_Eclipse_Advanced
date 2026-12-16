# Image Snapback

Find **Image Snapback** under **🌒 Eclipse Advanced → Character**. Use it after
decoding an edit to restore the parts of the original scene that changed only
slightly. Any image editor can supply the result. Snapback needs no model weights.

## Connections

| Socket | Connect |
| --- | --- |
| `image` | Decoded edit or a batch of variations of the same scene |
| `reference` | Original scene immediately before the edit |
| `mask` (optional) | Areas of the scene where you want to keep even subtle edits |
| `image` output | The restored result for preview, further processing or saving |

For a portrait replacement, send the original scene to both the editor and
**reference**. Send the identity portrait only to the editor. Connect the
editor's decoded result to **image**. To keep a subtle facial expression,
connect a mask covering the face in the original scene.

**White keeps the edit. Black leaves detection active.** The mask adds to the
detected changes. If you need the original everywhere outside a mask, use a
masked composite for that final step.

## Controls

| Advanced control | Default | Effect |
| --- | --- | --- |
| `change_threshold` | 15 | Minimum difference in mean absolute RGB levels on a 0–255 scale. Lower it to keep more changes. Zero keeps the entire edit. |
| `blur` | 8 | Gaussian smoothing in pixels before thresholding. Increase it to ignore more isolated detail changes. |
| `feather` | 60 | Blend distance in pixels outside the kept region. Zero gives a hard edge. |
| `shade_match` | On | Adjust the edit's brightness and color using the surrounding scene in Lab color space. |

If too much of the original face returns, try a threshold of **8–10** or add
a face mask. If a global color grade disappears, apply it after Snapback.

## Dimensions and batches

Matching dimensions pass directly into the comparison. If the editor rounded
both dimensions down to multiples of 32, Snapback first restores the original
size with bicubic interpolation. For example, a 1000 × 1500 scene edited at
992 × 1472 returns to 1000 × 1500. Other size mismatches pass the edit through.

Every variation uses the **first reference image**. For several different
scenes, feed one scene and its edits per execution. Masks are resized with
nearest-neighbor sampling. A single mask applies to all variations, and shorter
mask batches repeat their last mask. The comparison uses RGB. An RGBA edit
retains its own alpha channel.

The controls follow [ComfyUI 0.48.0 Snapback](https://github.com/Comfy-Org/ComfyUI/blob/v0.48.0/comfy_extras/nodes_ideogram4.py#L144-L209).
The Advanced implementation uses the pack's existing PyTorch, Kornia and
SciPy dependencies and also runs on ComfyUI 0.47.0.
