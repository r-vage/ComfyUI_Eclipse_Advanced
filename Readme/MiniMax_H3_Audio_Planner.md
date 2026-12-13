# MiniMax H3 audio plan and conditioning

Choose **H3 lip-sync** in **Video Timeline Settings**. **MiniMax H3 Audio Plan Step (Pipe)** and **MiniMax H3 Segmented Conditioning (Pipe)** are under **🌒 Eclipse Advanced → MiniMax**. Use **Audio → Video Timeline Audio Tracks** to select the duration track, conditioning track and final soundtrack. A vocal stem can guide the mouth movements while the full mix plays in the output. [Video timeline setup](Video_Timeline.md)

## Visual tour

![MiniMax Segmented Conditioning with connected task overrides and family-specific sections](assets/nova-minimax-conditioning.png)

The panels use the shared Advanced panel controls in standard canvas and Nodes 2.0. Mode bars
collapse to a selection summary; sections can be collapsed or pinned open. Text
areas retain their own sizes, and Report shows the last execution. Settings are
stored by name, independently of the visible sections.

| Panel | Layout | Optional overrides |
| --- | --- | --- |
| Audio Plan Step | Compact Task and Report sections. | `task_index` |
| Segmented Conditioning | FL2VA/Ref2VA and guide switches in Mode. Canvas, Prompts, Guides and Report sections. | `prompts`, `prompt_index`, `conditioning_family`, `has_start_guide`, `start_guide_frame_index`, `has_last_image`, `endpoint_frame_index`, `width`, `height`, `ref_image_size`, `visual_condition_strength` |

Connected non-`None` values override the corresponding panel setting. Zero,
false and empty text are valid overrides. `None` uses the saved local value.
The separate optional `first_part_prompt` input supplies the opening direction for plans that use it.

## Wire the render loop

Find the following Inputs and Outputs nodes under **🌒 Eclipse Advanced → Pipe**.

1. Connect **MiniMax H3 Audio Plan Step Inputs** → **MiniMax H3 Audio Plan Step (Pipe)** → **MiniMax H3 Audio Plan Step Outputs**.
2. Also connect the step panel's `pipe` output to `step` on **MiniMax H3 Segmented Conditioning Inputs**. This passes both images, guide flags, frame indices, prompt index, family and reference size together. An individual supplied value overrides the step. With neither source, the local setting applies. Supply `source_image` directly when omitting the step.
3. Connect **MiniMax H3 Segmented Conditioning Inputs** to **MiniMax H3 Segmented Conditioning (Pipe)** and use its `positive` output directly. The `prompts` socket accepts the entire ordered list.

### Loop connections

- Pass the reviewed timeline to **Video Loop Start**. Connect the loop's plan, zero-based part index, ordered images and conditioning audio to **Audio Plan Step Inputs**. For continuation, pass the accumulated frame timeline or the previous decoded frames.
- Connect CLIP, VAE, the plan and task index to **Segmented Conditioning Inputs** so the conditioner can resolve each part's prompt. For FL2VA, positional guides use the frame indices supplied by the step. Ref2VA uses the active original image as a visual reference.
- Connect the same H3 audio VAE to **Audio Plan Step Inputs** and **VAE Encode Audio**. The step resamples the conditioning excerpt and fits its right edge to full VAE blocks so the first sample stays aligned with the planned frame. Leaving `audio_vae` open returns the original-rate excerpt.
- Pass `crop_start_frames` and `keep_frames` to **Decode and Append Timeline** at 24 FPS. Warmup can consume render frames before the first retained picture. The planner report lists the visible duration.

### Plan Step output contract

The sockets on **MiniMax H3 Audio Plan Step Outputs** keep their original order.

1. `audio_slice`
2. `continuity_clip`
3. `has_continuity`
4. `source_image`
5. `has_start_guide`
6. `start_guide_frame_index`
7. `last_image`
8. `has_last_image`
9. `endpoint_frame_index`
10. `render_frames`
11. `crop_start_frames`
12. `keep_frames`
13. `prompt_index`
14. `conditioning_family`
15. `ref_image_size`

The step validates the guide audio, image count, render sizes and accumulated frame count against the plan.
