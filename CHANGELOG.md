# Changelog

## 2026-12-19

### Version: 1.0.5

- **Feat**
  - Load Video and Load Audio save new clips in input/videos and audio files in input/audio. Load Audio lists subfolders and reuses identical files on upload or drop. Both loaders can find files moved from the input root into their media folder.
- **Fix**
  - Load Audio keeps the incoming preview when ComfyUI assigns a new graph ID on reload.
- **Changed files**
  - core/audio_loading.py, core/media_upload.py, core/server_endpoints.py, core/video_loader.py
  - js/eclipse-audio-player.js, js/eclipse-video-playlist.js, pyproject.toml

### Version: 1.0.4

- **Fix**
  - Load Image Timeline and Load Video reuse byte-identical input files on upload or drop, including matches in subfolders and numbered copies. Different content gets a separate filename. Repeated drops still add separate slots.
- **Changed files**
  - core/media_upload.py
  - core/server_endpoints.py
  - js/eclipse-image-browser.js
  - js/eclipse-image-timeline-form.js
  - js/eclipse-video-playlist.js
  - pyproject.toml

## 2026-12-18

### Version: 1.0.3

- **Fix**
  - Use the new eclipse icon for Eclipse Advanced in the ComfyUI Registry.
- **Changed files**
  - Readme/icon_eclipse.png
  - Readme/icon_eclipse_large.webp
  - pyproject.toml

## 2026-12-16

### Version: 1.0.2

- **Feat (New)**
  - Image Snapback under Character restores unchanged areas from the original scene after an edit. Use an optional mask to keep subtle changes and adjust detection, edge blending and shade matching.
- **Fix**
  - Ending a touchpad pinch over a node panel no longer snaps the canvas to 1% zoom.
- **Changed files**
  - core/image_snapback.py
  - js/eclipse-widget-utils.js
  - py/RvImage_Snapback.py
  - pyproject.toml

## 2026-12-15

### Version: 1.0.1

- **Feat**
  - BiRefNet Background Removal limits mask prediction to 2048 pixels on the longest edge by default. Smaller inputs skip resizing. Return original resolution keeps the source dimensions by default. Turn it off for a smaller foreground and mask.
- **Fix**
  - BiRefNet estimates GPU memory from the inference size, batch and model. FP16 inference keeps attention masks in the correct precision. Extra color pickers in older saves no longer overwrite the resolution controls.
  - Turning off Recolor manually colored nodes keeps the applied theme colors. You can edit individual titles and backgrounds again, including inside subgraphs.
- **Changed files**
  - core/birefnet_model.py
  - js/eclipse-birefnet.js
  - js/node-design-theme.js
  - py/RvImage_BiRefNetBackgroundRemoval.py
  - pyproject.toml

## 2026-12-13

### Version: 1.0.0

- **Feat (New)**
  - Initial release of Eclipse Advanced for ComfyUI. Install it on its own or alongside Eclipse Nova. Its nodes appear in the 🌒 Eclipse Advanced menu and use dedicated /eclipse-advanced/ routes.
  - Open Captions, Guidance, Timeline, MiniMax, WAN, Scene and Runs & Loops directly from the Eclipse Advanced menu. Find the timeline, caption, conditioning, character pack and shot planner I/O nodes under Pipe and both timeline audio selectors under Audio.
  - Send the MiniMax H3 Audio Plan Step pipe directly to the step socket on Segmented Conditioning Inputs. Individual values override the step. Empty sockets and None keep the available step or panel values.
  - Plan video timelines, detect scene cuts, resume renders and save video with audio and generation metadata.
  - Load, record and transcribe audio, then render timed lyric captions.
  - Media nodes use PyAV 18.x starting at 18.1.1 on Python 3.11 and newer. Python 3.10 uses PyAV 17.x starting at 17.1.0.
  - Prepare character references, assemble or split reference sheets, and plan shots.
  - Choose from nine node and panel themes or load a custom palette. Select a theme or click Apply current theme to reset the titles and backgrounds of every Advanced node, including manually colored nodes in subgraphs. Linking to Eclipse Nova is optional.
  - Enable Use sliders in Settings → Eclipse Advanced → Appearance to add sliders to bounded numeric fields. You can still type exact values.
  - Timeline, Scene and Audio have separate title colors in all nine themes. Linked packs follow Shared template colors in Eclipse Nova. Reapplying the linked theme resets manual colors even when the selection is unchanged.
  - Connect manual_cut_times to Scene Detector to split the trimmed video before analysis. Enable Include detected cuts to add automatic detections. Manual cuts survive the per-second limit.
  - Scene Analysis Plan can sample by measured FPS or select clear changes found during detection. Set sample, window and RAM limits, limit cuts per second and restore source clip boundaries without repeating detection.
  - Scene Analysis to H3 accepts a saved analysis or jobs and completed descriptions directly from the loop. It provides all scene prompts starting with the opening, plus separate opening and later previews. Connect the optional performance_prompt socket for a global direction.
  - Enable Save run in Scene Analysis Plan to save one timestamped JSON after the final window. Load Scene Analysis lists files in output/scene_analysis, newest first. Refresh analyses keeps the selected file if it still exists.
  - Video Timeline matches SmartLLM appearance descriptions to assigned pictures. Reuse matching traits and keep the existing scene writer for missing results.
  - Scene Analysis to H3 keeps motion reusable when SmartLLM writes a shot for a target portrait. The timeline skips the appearance writer for matching portraits and explicit motion-only analyses. Changing the portrait lets the writer use the original movement.
  - Scene Analysis to H3 follows each recorded task automatically. Motion filters source details, full descriptions and captions keep them, and target scenes retain the recorded portrait choice.
  - Share Image assignment from Video Timeline Settings with Scene Analysis Plan. Scene Frame Sampler sends the assigned picture to SmartLLM for every window of a scene. Equal time uses the nearest available cuts. At manual cuts only keeps the current picture through automatic cuts.
  - Choose the render path and reference range once with Video Timeline Settings. Connect Video Timeline Inputs to Video Timeline Planner (Pipe) and read the plan, tracks and writer lists through Video Timeline Outputs. Disconnect Settings to use the planner’s local controls.
  - Video Timeline Audio Tracks combines the master, duration, conditioning and soundtrack choices. Each track can inherit the master or use its own source, including isolated vocals.
  - Video Timeline Settings remembers a Smart Model Loader preset per model. The settings and planner show the controls for the selected mode. Guide previews run only on new video-to-video jobs when connected to prepare_guides.
  - Video Timeline Settings refreshes the loader when a preset or its model files change. Missing presets for inactive modes no longer block a run.
- **Fix**
  - Scene Analysis to H3 introduces the target portrait once per scene. Later windows add their movement without repeating the portrait. Saved analyses retain the original text for every window.
  - Opening a workflow preserves manual colors by default. Recolor manually colored nodes can temporarily apply the palette on load.
  - Load Image Timeline no longer offers an inactive file deletion button. Removing an image slot leaves the source file in place.
  - Preserve deleted files in existing shot-planner folders and install newly introduced examples. A damaged installation record leaves local edits intact and no longer blocks startup.
- **Refactor**
  - Remove unused image, configuration and browser helpers left after the split. Scope panel controls to Eclipse Advanced.
- **Chore**
  - Seed empty font folders with Allura, Oswald, Roboto and Share Tech Mono. Continue to list custom fonts installed in models/fonts.
- **Breaking**
  - Replace the direct MiniMax H3 Audio Plan Step, WAN LipSync Conditioning, Character Reference Pack, Character Sheet Pack and Character Shot Planner nodes with their matching Inputs → (Pipe) → Outputs nodes. MiniMax H3 Segmented Conditioning uses Inputs → (Pipe) and still returns positive directly.
  - Replace Video Timeline Planner with Video Timeline Inputs → Video Timeline Planner (Pipe) → Video Timeline Outputs. Supply the complete scene_prompts list including the opening.
  - The appearance_mode dropdown is now an optional include_source_appearance Boolean socket. Leave it disconnected for automatic export. The matching H3 Image Inputs output keeps its position.
  - In saved Nova workflows, change the node type suffix from [Eclipse Nova] to [Eclipse Advanced] for the moved nodes.
  - Drop the _v2 suffix from Append Video Clip and H3 Image Inputs. Change Render Lyric Captions_v2 to Render Lyric Captions (Pipe).
  - Replace the retired Render Lyric Captions node with IO Lyric Captions → Render Lyric Captions (Pipe) → IO Lyric Captions.
  - Replace Scene Cuts per Second and Scene Source Boundaries with the controls in Scene Analysis Plan. Connect Scene Detector directly to the plan.
  - Remove Save Scene Analysis and connect jobs and completed descriptions directly to Scene Analysis to H3. Scene Detector now outputs only scene_plan. Use the Scene Analysis Plan report for counts and detection details.
- **Changed files**
  - py/, core/, js/, .defaults/, fonts/, licenses/
  - prestartup_script.py, pyproject.toml, requirements.txt, requirements-qwen.txt
