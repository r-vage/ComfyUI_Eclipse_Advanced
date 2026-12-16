# Eclipse Advanced node guides

## Audio and video

| Guide | What it covers |
| --- | --- |
| [Load Audio](Load_Audio.md) | File or connected audio, auditioning, trim inputs and optional review |
| [System Audio Recorder](System_Audio_Recorder.md) | Manual system-output capture, silence trim, WAV/MP3 and retained-source updates |
| [Load / Preview / Split Video](Load_Video.md) | Editable clip slots beside the preview, per-clip trims, input overrides and timing-preserving extraction |
| [BiRefNet Background Removal](../README.md#birefnet-background-removal) | Limit inference size and choose original or reduced dimensions for the foreground and mask |
| [Scene and motion analysis](Scene_Analysis.md) | CPU scene detection, cut limits, bounded disk sampling, SmartLLM motion/T2V descriptions and separate H3 part prompts |
| [Image Timeline Video](Image_Timeline_Video.md) | PIPE renderer and IO, manual image slots or Image Selector, per-image crop/blending and selected metadata, even/quiet-gap/manual timing for captions or saving |
| [Upscale Video](Upscale_Video.md) | Integrated model selection, bounded frame batches, source timing and audio |
| [Save Video with Generation Data](Save_Video_Data.md) | IMAGE/VIDEO/timeline saving, output and encoding controls, trim/loop behavior and metadata |
| [Lyric Captions](Lyric_Captions.md) | Black preview, lyric and timing corrections, saved reviews and final overlay |
| [Frame timelines](Frame_Timeline.md) | RAM/disk append/trim, saved runs, H3 resume from a part, sampling seeds and preview/export |
| [MiniMax H3 planning](MiniMax_H3_Audio_Planner.md) | Video Timeline Planner (Pipe) with Audio Plan Step and Segmented Conditioning for H3 lip-sync |
| [MiniMax H3 native clips](MiniMax_H3_Clips.md) | Text, visual-reference and first/last-image generation, optional loaded/reference/generated audio and disk VIDEO loops |

## Character workflows

Find the character panels under **Eclipse Advanced → Character** and their matching
Inputs and Outputs nodes under **Eclipse Advanced → Pipe**.

| Guide | What it covers |
| --- | --- |
| [Character references and sheets](Character_Reference_Nodes.md) | Prepare/Select/Pack roles, sheet assembly, manual/automatic crops and reports |
| [Character Shot Planner](Character_Shot_Planner.md) | Planner sections, connected overrides, persistent reservations, replay and aligned prompt/seed lists |
| [Image Snapback](Image_Snapback.md) | Restore the original background after an edit and keep selected changes with a mask |


## Additional video tools

- [Video Timeline Planner (Pipe)](Video_Timeline.md)
- [Video loops and controls](Loops.md)
