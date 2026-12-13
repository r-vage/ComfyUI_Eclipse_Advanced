# Reference scene and motion analysis

The scene-analysis nodes measure a reference video's scene boundaries and describe the performance between them. Eclipse handles detection, sampling, collection and H3 export; [SmartLLM Nova](https://github.com/r-vage/ComfyUI_SmartLLM_Nova) supplies the image descriptions. The connections below can be added to your own graph.

Use Eclipse **Loop Start / Loop End** to process one sampled window per iteration.

`Load Video → Scene Detector → Scene Analysis Plan → Loop Start [Scene Frame Sampler → Smart LM Prompt Pipe → Smart LM Loader → Smart LM Output → Scene Description Collector] → Loop End`

Connect the sampler's `frame_source` and `context` to `frame_source` and `user_prompt` on Smart LM Prompt Pipe. Connect its `settings` to the loader's `pipe_opt`. Send the loader's `pipe` to Smart LM Output and its `text` to Scene Description Collector.

## Exporting the completed loop

| Goal | Connections to **Scene Analysis to H3** |
| --- | --- |
| Export directly, as in both N.7 workflows | Connect **Scene Analysis Plan → jobs** to `jobs` and the completed **Loop End → value** to `descriptions`. If Smart LM Unload follows the loop, use its output. Leave `analysis` disconnected. |
| Reuse an export | Connect **Load Scene Analysis → analysis** to `analysis`. Use the same reference trim for generation. |

Jobs contain the sampling schedule. The completed loop supplies the observations for each window. When you connect an `analysis`, the exporter uses the saved result and skips requesting the live loop.

**Scene Analysis Plan → Save run** controls whether the collector saves a reusable JSON when it receives the last valid window. Both N.7 workflows have it on. Newly added plan nodes start with it off. The connections stay the same either way. Temporary samples and diagnostic responses follow the normal analysis settings.

The collector checks the complete window sequence before saving. An incomplete loop leaves no saved analysis. Changing the performance prompt or the optional appearance override reuses the observations without saving another copy.

**Load Scene Analysis** lists saved version-2 JSON files in ComfyUI's `output/scene_analysis` folder, newest first. Choose a file or select **None** to clear it. **Refresh analyses** picks up new files and keeps the selected filename if it still exists. Edits are read on the next execution.

## Choosing the scene source

Connect **Scene Analysis to H3 → scene_prompts** to **Video Timeline Inputs → scene_prompts**. This list includes the opening. Send **pipe** to **Video Timeline Planner (Pipe)**. Connect `manual_transition_times` to `cut_times`. Times start at the beginning of the trimmed video.

For a new analysis, connect **Video Run Storage → prepare** to a **Video Run Gate** on the reference video before **Scene Detector**. Its result feeds **Scene Analysis Plan** directly. The gate skips analysis, saving and the three analysis previews when resuming, updating or loading. Gate the independent global direction preview separately.

The N.7 workflows select sources in this order.

1. **SmartLLM writer** uses the Wildcard Processor text. The H3 lyric storyboard task supplies shots and edit times. Other tasks send their text directly and use the manual timing field.
2. **Live analysis** supplies one prompt per analyzed scene, including the opening, with the corresponding cut times.
3. **Manual scenes** use **String List** with one scene per nonblank line, starting at scene 1.

Keep the lists intact. Route them through **Get All Active → Any Multi-Switch Lazy** in that order. Pair each source’s cut string with its label in a **Pipe 12CH Any** and select the pipes in the same order. A single scene can have a valid empty cut string.

Use **Video Run Storage → prepare** as the **generate** input of a **Video Run Gate** with its value disconnected. Connect the gate output to **run_after** on the text editors in the group. These editors can run independently for previews. This gate skips them when resuming, updating or loading a run.

## Detection and image detail

Connect **Manual cut times → string** to **Scene Detector → manual_cut_times**. Enter comma-separated seconds from the trimmed start. For example, `2, 4.5` starts the second scene at two seconds and the third at four and a half seconds. The detector snaps each time to the nearest source frame using presentation timestamps. Each scene needs at least one frame. Do not enter zero or the clip end.

Manual times divide the source before sampling, without rewriting the video. Enable **Include detected cuts** to add automatic cuts and blends. With blank or bypassed times the detector always uses automatic detection. **Preserve source clip boundaries** can add playlist joins in either mode.

Scene Detector scans **every decoded source frame**, on CPU, at a default longest side of **128 px**. It uses PySceneDetect AdaptiveDetector with threshold 2.5, window width 4, minimum content 15 and minimum scene length 1 frame. Install `scenedetect>=0.7.2,<0.8` in the ComfyUI environment. The detector preserves presentation timing from native VIDEO, including trims and variable frame durations. Cuts are measured boundaries, not language-model guesses. Sensitivity is adjustable; fades, very similar shots and flashes can need different settings.

**Scene Detector** also uses a temporal appearance check for short blended
transitions, including an outfit change hidden in continuous movement. It combines
adaptive hard-cut results with colour-distribution comparisons before and after
each candidate. A persistent change can start a new scene even when adjacent
frames change too gradually for adaptive cut detection. Connect the detector's
single `scene_plan` output to **Scene Analysis Plan**. Its `report` gives the
source frame count, detected scenes and blended transitions, retained cuts,
restored joins, final scene count and number of analysis windows.

- `gradual_threshold` defaults to **2.3** and compares the appearance change with
  surrounding variation. Lower values accept weaker changes.
- `gradual_min_change` defaults to **0.2** and requires a minimum difference
  between the before/after distributions. Lower values accept subtler changes.
- `window_width` also controls the temporal comparison: with its default of 4,
  each side averages eight source frames beyond a four-frame gap. This is a
  source-frame window, so its duration depends on the source frame rate.

The check runs on CPU without a model download and stores small colour summaries
per frame. It ignores luminance changes alone and suppresses extra candidates
near existing hard cuts. A blended candidate must also change faster around its
boundary than on either side: the average frame-to-frame colour change across
the central gap must exceed each outer window's rate by 50%. This rejects steady
colour drift from smooth zooms or pans, including when that movement starts or
stops, while retaining short, concentrated appearance changes. Hard-cut detection
is unaffected. It remains a heuristic: abrupt reframing or changing illumination
can still resemble a transition, while similar colours, long dissolves or edits
during strong surrounding motion can be missed. Review detected boundaries before
describing or rendering a new source. The report counts added blended transitions
separately.

To analyze a timed excerpt, connect **Video Timeline Duration → reference_range** to **Load Video**, then connect its VIDEO to **Scene Detector**. A 15-second total limit makes the detector, per-second cut limit and description windows all use the first 15 seconds. Setting the cut rate to `-1` keeps all detected cuts within that excerpt.

Detection happens **before** Scene Analysis Plan and the description loop. Each
side of a detected transition receives its own sampled window and description;
motion within one unchanged appearance does not automatically require a new
description. Keep the selected LM task and matching appearance policy appropriate
to the intended output. Loading an old saved analysis reuses its old boundaries;
rerun live analysis to use newly detected transitions.

In **Scene Analysis Plan**, set **Max cuts per second** to a whole number. The limit applies to detections before sampling. Manual times are kept and do not count toward the limit.

- **−1 (Auto)** keeps every detected source cut. This is the default.
- **0** removes all detected cuts. To get one scene across the entire playlist, also leave manual cuts blank and turn off **Preserve source clip boundaries**.
- **1 or more** keeps up to that many cuts in each second, earliest first. Values above five work the same way.

Counting starts at the beginning of the trimmed video and resets at each whole second. For example, with a limit of **2**, detections at 0.10, 0.20, 0.80 and 1.00 seconds produce cuts at **0.10, 0.20 and 1.00**. A second with fewer detections keeps them all. The final partial second follows the same rule.

Excluded cuts merge adjacent scenes. Their source frames remain available to the LM as discontinuities when a sampled window crosses them. Changing the limit reuses cached detection and reruns sampling for the new scene ranges. **Preserve source clip boundaries** is on by default. It restores playlist joins after limiting cuts, even at **0**. The detector supplies these joins in the scene plan, so only one video connection is needed.

Smart LM uses a separate **Longest side** in its **Image handling** section below Model. Start with **512 px** for faces and gestures, then review the descriptions. Zero keeps automatic model sizing; a positive value is bounded by the loader/model limits. Original IMAGE passthrough remains unchanged. Dynamic patch alignment can round dimensions down, and incompatible fixed/minimum processor sizes produce a clear error where their requirements are available. Remote backends still control their own final preprocessing.

**Image handling** opens and collapses independently of Model and can be pinned open. Its settings are independent of task, Direct Chat and system overrides. **Together: On** describes the ordered frames in one request; **Off** describes each supplied image separately. Use On for motion across a scene window. Together uses the supplied selection, without the legacy last-N `frame_count` truncation. Older loader configurations retain a compatibility mode. H3 first/last reference tasks require Together when configuring a new loader with two reference images.

**Every Nth frame** in Smart LM applies to Together and always retains the first and last supplied image. It operates on the supplied selection: N=2 on eight uniformly selected frames sends positions 0, 2, 4, 6 and 7, not every second original video frame. Use N=1 to retain all selected frames. Brief gestures and expressions can still fall between samples or be missed by the model.

## Sampling and bounded memory

**Scene Analysis Plan** always retains the opening and closing frames,
including a single frame when the shot lasts only one frame. Each shot starts a
new selection. A window ends before the next shot starts.

| Sampling | Selection |
| --- | --- |
| `uniform` | Spread the sample budget evenly over the shot. |
| `every_nth` | Take every Nth source frame using the original frame indices. |
| `adaptive` | Use small grayscale previews gathered during detection to favor clear, distinct poses. A hold can use fewer samples. |
| `fps` | Sample at the requested rate against measured presentation times, including variable frame rates. |

For a timed Qwen3-VL loop choose **fps**, **4 FPS**, **256 samples per scene**,
**16 max frames** and **2 overlap**. Set **Max cuts per second** to **-1** to
keep every detected cut. In Smart LM Loader choose **Native Video**, **Scene
Motion Analysis**, **Scene observation**, **512 px** and stride **1**. The frame
source supplies measured times. Native Video consumes those samples directly.
Use **adaptive** for short gestures that fall between regular samples.

**Max windows** limits planned requests per shot independently of the sample
budget. Zero leaves the limit open. An every-Nth selection that exceeds this
limit needs a larger stride or more windows. **Memory MB** caps the selected
RGB8 frame cache in RAM. Zero leaves it uncapped. This limit excludes model
memory and temporary decoding buffers. Disk mode streams selected frames to
the cache. Model context limits and corrective retries can add calls. The
saved analysis keeps the original observations, sample indices, times and
available source trim offsets alongside the editable paragraph.

Selections larger than `max_frames` become overlapping windows. The defaults are eight frames per request and two shared samples between windows. Windows retain their scene ID and never create additional cuts. Use `window_count` as the loop's total and connect its zero-based index to both Scene Frame Sampler and Scene Description Collector. Initialize the loop state with `empty_descriptions`, carry the collector's updated descriptions into the next iteration, and send the final state plus the same `jobs` to Scene Analysis to H3.

Connect Start's `loop` to End's `loop`, the collector to End's `value`, and Start's
`previous` to the collector's accumulated descriptions. Select **block downstream**
on End to keep partial results from reaching Scene Analysis to H3.
Completed unchanged windows can reuse ComfyUI's cache. This generic loop
does not persist partial analysis progress across server restarts; video render
resume instead restores the completed, resolved analysis prompts saved with the
run. See [Eclipse loops](Loops.md).

For up to **16 images together**, set **samples_per_scene = 16** and **max_frames = 16**, then use Smart LM **Together** with **Every Nth = 1**. Increasing only `max_frames` does not increase the uniform sample budget. Short scenes can provide fewer images. All scene-analysis nodes have input/output tooltips with practical settings and connection guidance.

The detector streams frames; the planner makes one additional streaming pass to cache only selected frames as uint8 data on disk. Scene Frame Sampler passes `SMARTLLM_FRAME_SOURCE` references, not IMAGE tensors. Smart LM materializes only the current request, resizes before batching, and returns an empty IMAGE list for this lazy input. Ordinary IMAGE input still passes through normally. Loop state contains descriptions and metadata. Cache files remain valid while graph outputs refer to them and are deleted when those owners are released. A file-backed VIDEO is required for bounded source decoding; a VIDEO built from an already loaded image batch still owns that batch.

## Descriptions and recovery

The optional **Video Run Storage → storage** input on Scene Analysis Plan shares
the generation loop's Disk/RAM control. Disk off keeps selected uint8 images in
CPU RAM, increasing memory use without writing image-cache files. Detection still
streams the source, and Smart LM still processes one window at a time. Disk on
uses temporary analysis images regardless of Keep files; that option retains
generated video parts. Diagnostic response JSON is written in either mode.

### Use a portrait with the filmed performance

In either N.7 workflow, turn on **Reference video**, **Live analysis** and **Include
target image**. Enable the pictures in **Load Image Timeline** and choose
[Image assignment](Video_Timeline.md#reference-images-at-scene-cuts) in **Video
Timeline Settings**. This one choice controls the analysis and the render.

For automatic changes within one video, leave **Manual cut times** blank and
choose **Equal time at scene cuts**. With three portraits, the changes fall near
one third and two thirds of the clip. **Per source clip** keeps the first portrait
throughout a single video. To change portraits at specific times while keeping
other cuts for motion, enter those times, enable **Include detected cuts** and
choose **At manual cuts only**.

Check the scene count in **Scene Analysis Plan**. A long scene can take several
SmartLLM windows. If the detector finds no cuts in one clip, all its windows
keep the same portrait. Enter cut times to split that performance into scenes.

To wire your own graph, connect the same pictures and **Video Timeline Settings**
to **Scene Analysis Plan** and **Video Timeline Inputs**. Connect the sampler's
`assigned_image` to **Image** on Smart LM Prompt Pipe alongside `frame_source` and
`user_prompt`. Under **Tasks**, select **Scene Motion with Target Appearance** and **Scene
observation**. The plan's report lists picture numbers in scene order. All
windows of a scene share one picture. SmartLLM describes each distinct portrait
once per execution and takes camera movement, opening pose and actions from
the footage. For a long scene, **Scene Analysis to H3** introduces the portrait
in the first window with a distinct target description. Later windows add their
movement in order. **Save run** keeps both original paragraphs for every window.

Turn off **Include target image** for motion alone. The render still receives
the pictures. Saved analysis keeps motion and the composed paragraph separately.
In **Add target appearance** mode, the planner reuses each matching paragraph.
When a scene changes pictures, the second writer can describe the new picture
using the original movement. A saved motion-only choice stays motion-only until
you run live analysis again.

### Other scene tasks

Select **Scene Motion Analysis** for image-to-video. It requests the opening shot size and visible camera angle, then follows camera movement and the performer independently. A zoom includes its direction and ending framing when visible. A hand reaching toward the lens belongs to the performer. The task also records posture, hand and finger gestures, gaze and non-mouth facial expression. The target reference supplies hair and clothing, and the audio guides the mouth. The task asks for these exclusions in the generation paragraph and its supporting observations. A valid response with unwanted details remains available for review.

Select **Scene Description (T2V)** for a complete visual description. Its paragraph includes relevant visible appearance, clothing, setting, lighting, framing and movement. The additional `appearance` field is optional supporting metadata: omitting it does not stop collection or request another model call. If it is blank or uses a structured format, it is retained with a review warning. Generation uses the unchanged `performance_prompt` paragraph. The task remains grounded in the supplied images and does not infer sound or unseen events. Both tasks write their paragraph in the same call as the observations for each window. Smart LM Loader's Grid or native VIDEO mode can combine several windows with a final text-only synthesis; a single window needs no extra call. The existing single correction attempt remains available for invalid output. Task selection is recorded as `description_mode` by Smart LM, independently of what the model returns.

For ordinary image tasks such as Detailed/Ultra Detailed Description or MiniMax H3,
choose **Tasks → Result format → Scene caption** in Smart LM Loader and **Together: On** in Image
handling. The loader builds a `scene_caption` version-1 JSON envelope in code from
the task's normal answer, without asking the model for JSON or adding an inference
call. The collector stores its scene paragraph and full original response, without
inventing pose/action audit fields. H3 uses its visual-description field for the
paragraph and retains the full response for review. Scene Analysis to H3
automatically keeps the selected task's wording for captions.
Select **Text** for ordinary prose. Saved Scene JSON settings retain their previous behavior.

Connect sampler `context` to the Prompt Pipe's **user_prompt**, not its system_prompt. It supplies scene/window IDs and measured frame information without prescribing an output format. Keep the same task throughout the loop. A custom system prompt intentionally replaces the selected task instructions, while grouping and sizing remain in effect; choose Scene caption to package its ordinary text for the collector.

Starting and ending poses are snapshots of positions already present. A scene can start partway through a gesture: hands already beside the head do not imply raising them there. Actions describe only the visible continuation between samples, including finger or wrist movement while the arms stay in place. The performance paragraph describes an existing pose and continuing motion naturally, without inventing preparation, a complete gesture cycle or a return to rest.

The collector verifies IDs, fields, the required paragraph and window order. It retains usable text that includes unwanted appearance, excessive detail or questionable pose wording, along with `review_warnings`. These warnings appear in the Scene Analysis to H3 report. They do not stop the loop or trigger another LM call. You can copy the resulting part prompts into the manual inputs and edit them.

If the model returns `actions`, `gaze_expression` or `uncertainties` as a text string, Smart LM and the collector accept it as one list item without changing the wording or splitting at commas. A blank string becomes an empty list. This formatting difference needs no correction call and does not stop collection, including for cached responses. The collector keeps its original received response in the recovery file.

For the dedicated structured scene tasks, incomplete JSON, missing required text, non-text action/expression/uncertainty values, mismatched IDs or incomplete coverage still stop with a scene/window-specific error and a recovery JSON path. These structural failures use the existing single correction attempt in Smart LM; no scene is silently discarded. Application-built captions instead validate their envelope, text, IDs and available request evidence; formatting inside the model's text cannot break the JSON. Saved **version-2** analyses support both observation types and contain measured boundaries, window selections and generation paragraphs. New motion results need no appearance field; full descriptions can include it as supporting metadata. Older unmarked results can also export a valid paragraph when appearance notes are missing or malformed. Version-1 exports and observations without `performance_prompt` require a new analysis. Smart LM adds actual request positions and dimensions as `input_evidence`; these are mapped back to source frame IDs/timestamps, so its stride is auditable.

Both tasks summarize distinct movements instead of producing one event per sample or listing every speech-like mouth shape. They contain no example pose for the model to copy. Smart LM filters exactly black frames after stride and resizing, before inference. Starting/ending poses refer to the first/last image actually sent. Dark images with any nonzero pixel are kept, and the ordinary IMAGE passthrough is unchanged. Other tasks retain their image behavior.

`input_evidence.positions` lists sent positions and `omitted_black_positions` lists filtered positions, both zero-based within the sampler's original selection. The collector maps both to source frame IDs and timestamps. If every selected image is black, inference is skipped and the node emits an explicit observation with `image_count: 0` and `skipped_reason: all_black`. The corresponding H3 part remains `Black screen.`. No measured scene boundary or audio timing moves, and no part disappears from the timeline. Model loading may still occur before the selection is prepared.

Saved files use the video run naming pattern with a UTC timestamp and a unique suffix, such as `20261212_181604_1liew08p.json`. Check the reference trim, dimensions and duration when comparing runs.

## H3 connections

For N scenes, **Scene Analysis to H3** returns N ordered `scene_prompts` and N−1 measured cut times. A single scene still produces one prompt. Each later description belongs to the scene beginning at the corresponding cut.

Leave **include_source_appearance** disconnected for automatic export. Each scene follows the task recorded in its observations, including when you load a saved analysis.

| SmartLLM task or result | What reaches H3 |
|---|---|
| Scene Motion with Target Appearance | The assigned portrait and movement, or movement alone if **Include target image** was off. The Boolean override leaves this choice intact. |
| Scene Motion Analysis | Movement and camera cues. The exporter filters recognized source hair, clothing and mouth cues, including in the opening. |
| Scene Description (T2V) or Scene caption | The full paragraph, including source appearance. |

To reuse a full description for a different portrait, connect a Boolean set to **False**. For example, “the right hand moves forward while the mouth opens wider” becomes “the right hand moves forward.” **True** keeps available source wording. It cannot restore details the model never described. An older unmarked version-2 analysis defaults to filtered motion. True also includes any usable stored appearance notes for those scenes.

For an image-dependent override, connect **H3 Image Inputs → include_source_appearance**. It sends False when pictures are supplied and True otherwise. Both N.7 workflows leave the socket disconnected.

Connect a string to the optional `performance_prompt` input to supply a direction for the whole video, such as lip-syncing to the audio. Leaving this socket disconnected gives an empty `main_prompt` and leaves the individual scene prompts intact. If you already supply the global direction to Video Timeline Inputs, you can leave this socket disconnected.

**Video Timeline Generation Prompts** combines the global direction with each scene or H3 shot group. Connect the reviewed prompts through **Video Timeline I/O**. During lip-sync, connect `segment_plan` and `task_index` on **MiniMax H3 Segmented Conditioning Inputs** so each render receives its planned text.

With first-frame guidance and zero opening warmup, the first visible frame uses the reference pose. A positive opening warmup gives the subject time to move before the retained video starts. Keep the opening pose and reference consistent when a particular first frame matters.

The exporter works on the scene paragraphs in their original order. If source detail cannot be separated from a recognized body action, the phrase is kept and flagged for editing. If filtering would leave a part empty, the exporter returns its original paragraph and identifies the scene in the report. Other unrecognized wording also remains editable. All-black selections keep their measured part and the paragraph `Black screen.`.

Prompts are single paragraphs so the line-based prompt selector keeps each part together. Load an existing version-2 JSON with **Load Scene Analysis** and run **Scene Analysis to H3** to apply the filter without another LLM call. For grouped H3 lip-sync, the prompt builder carries recorded framing and camera movement into each shortened shot description. A saved angle or zoom can be reused immediately. An observation missing those details needs another analysis or a manual edit. A completed video run keeps its saved prompts until you explicitly edit them.

To edit the assembled prompts before rendering, connect **Video Timeline Generation Prompts → Prompt Review → Video Timeline I/O**. Enable **Pause** before queueing and press **Continue** after editing. [Prompt Review](https://github.com/r-vage/ComfyUI_Eclipse_Nova/blob/main/Readme/Prompt_Review.md)

| Adapter output | Destination |
| --- | --- |
| `manual_transition_times` | Video Timeline Inputs → `cut_times` |
| `scene_prompts` | Video Timeline Inputs → `scene_prompts` |
| `main_prompt` | Video Timeline Inputs → `global_prompt` |
| `first_part_prompt`, `next_part_prompts` | Separate previews of the opening and later scenes |
| `report` | Show Any or another text preview for counts and review warnings |

Use the same reference trim for analysis and generation. Choose how images follow the measured cuts in Video Timeline Settings. A technical split inside a scene keeps its prompt. [Image assignment and timing](Video_Timeline.md)

The exporter checks cut positions against the H3 24 FPS timeline. Load Scene Analysis can reuse saved boundaries and observations without running detection or the LLM.

## Choosing detail and memory settings

At 128 px, PySceneDetect 0.7.2 reproduced the reviewed boundaries of two reference clips with 29 and 14 cuts. This is a starting point, not a universal detection limit: inspect the measured boundaries on each new source and adjust resolution or sensitivity when needed.

Use a higher Smart LM resolution or denser sampling when details are missing, while keeping each window within the model's memory budget. A larger image alone does not guarantee accurate finger motion or expressions; a reviewed opening gesture remained incomplete at both 512 and 1024 px. The model can also misread partially obscured poses. Compare the descriptions with the source before transferring them to generation.

Thinking is optional on supported models. Its tokens share the output allowance with the answer; increase **Max tokens** if the model runs out of room for complete scene JSON. Usable descriptions with content warnings remain available for manual editing.
