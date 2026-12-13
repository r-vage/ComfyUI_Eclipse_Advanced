# ComfyUI Eclipse Advanced

Eclipse Advanced provides video, audio and character nodes for ComfyUI. Open
**🌒 Eclipse Advanced** in the node menu, or search for `[Eclipse Advanced]`.
**Captions**, **Guidance**, **Timeline**, **MiniMax**, **WAN**, **Scene** and
**Runs & Loops** appear alongside **Video**, **Audio**, **Pipe** and **Character**.
Find the timeline, caption, MiniMax H3, WAN LipSync, character pack and shot planner I/O nodes under **Pipe**.
Keep local settings in the matching **(Pipe)** panel. Both timeline audio selectors are under **Audio**.

| Area | Guides |
| --- | --- |
| Video | [Load, preview and split footage](Readme/Load_Video.md), [plan a timeline](Readme/Video_Timeline.md), [analyze scenes](Readme/Scene_Analysis.md), [resume a render](Readme/Frame_Timeline.md), [upscale](Readme/Upscale_Video.md), [save with metadata](Readme/Save_Video_Data.md) |
| Audio | [Load and trim audio](Readme/Load_Audio.md), [record system audio](Readme/System_Audio_Recorder.md), [transcribe and render lyric captions](Readme/Lyric_Captions.md) |
| Character | [Prepare references and assemble or split sheets](Readme/Character_Reference_Nodes.md), [plan and slice shots](Readme/Character_Shot_Planner.md) |

## Appearance

Open **Settings → Eclipse Advanced → Appearance → Node design** to choose a palette
for media and character panels, node titles and backgrounds. Neutral is the default.
Selecting a theme replaces both colors on **every Advanced node** in the open
workflow, including manually colored nodes and nodes inside subgraphs. Click
**Apply current theme** to reset colors without switching palettes.

**Timeline**, **Scene**, **Audio** and **Pipe** each have their own title color.
With Nova themes linked, open **Eclipse Nova → Appearance → Edit themes → Shared
template colors** to change them. Disabled categories use **Node title**.

| Advanced menu | Shared title color |
| --- | --- |
| Video, MiniMax, WAN | Video |
| Captions | Text |
| Character, Guidance | Image |
| Runs & Loops | Router |

Opening a workflow normally preserves manual colors. Enable **Recolor manually
colored nodes** to temporarily apply the palette on load. Turning it off restores
those colors unless you explicitly selected or reapplied a theme.

Turn on **Use sliders** to add sliders to numeric fields with a minimum and
maximum in Advanced panels. You can still type precise values. Seeds keep their
text fields. The setting is off by default.

To add a palette, copy a bundled JSON file from `themes/` into `themes/custom/`,
give it a lowercase filename, edit it and click **Reload theme files**. To share
Nova's selection, automatic title colors and manual recoloring preference across installed packs, enable
**Settings → Eclipse Nova → Appearance → Link Nova themes**. Custom palettes need
the same filename in each linked pack.

## Installation

Place this checkout in `ComfyUI/custom_nodes/ComfyUI_Eclipse_Advanced`. In the
Python environment that runs ComfyUI, install the dependencies and restart ComfyUI.

```sh
python -m pip install -r custom_nodes/ComfyUI_Eclipse_Advanced/requirements.txt
```

FFmpeg is used for media operations. The optional Qwen forced aligner has its
own `requirements-qwen.txt`. Model-specific nodes describe their model requirements
in the [node guides](Readme/README.md).

Add your own TTF or OTF files to `models/fonts`. Advanced seeds an empty font
directory with [four bundled fonts](fonts/README.md). Files whose headers specify
MIT retain their [MIT notice](licenses/Eclipse-JavaScript-MIT.txt).

## Opening a Nova workflow

Existing workflows record their original Nova node IDs. For moved nodes, replace
`[Eclipse Nova]` with `[Eclipse Advanced]` in the workflow node type or API
`class_type`. Keep `[Eclipse Nova]` for Image Filter Adjustments Advanced, Get First
Image, Get Last Image, Batch Interleave, Batch Slice, Image Batch Strip, both
Image Batch Extend nodes, RIFE Multiplier, Audio Passer, WAN Model Passer and
both IO Context Video nodes. Their serialized types are `Context Video [Eclipse Nova]`
and `Context Video (WVW) [Eclipse Nova]`. If a workflow saved these 13 with the temporary
`[Eclipse Advanced]` suffix, change that suffix back to `[Eclipse Nova]`.

The following names also changed.

| Previous Nova name | Advanced name |
| --- | --- |
| `Append Video Clip_v2` | `Append Video Clip` |
| `H3 Image Inputs_v2` | `H3 Image Inputs` |
| `Scene Source Boundaries_v2` or `Scene Source Boundaries` | Enable **Preserve source clip boundaries** in **Scene Analysis Plan** |
| `Scene Cuts per Second` | Set **Max cuts per second** in **Scene Analysis Plan** |
| `Save Scene Analysis` | Enable **Save run** in **Scene Analysis Plan**. Connect jobs and completed descriptions directly to **Scene Analysis to H3**. |
| `Render Lyric Captions_v2` | `Render Lyric Captions (Pipe)` |
| `Render Lyric Captions` | [IO Lyric Captions → Render Lyric Captions (Pipe) → IO Lyric Captions](Readme/Lyric_Captions.md) |

Connect **Scene Detector** directly to **Scene Analysis Plan**. The detector
supplies playlist joins along with measured cuts. [Scene wiring](Readme/Scene_Analysis.md)

Character, shot-planner and H3 prompt defaults are extracted under this checkout's
`prompts/` directory. Copy personal edits there when moving from a different
installation.
