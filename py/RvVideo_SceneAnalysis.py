"""Scene-analysis nodes for the Eclipse sequential loop."""
from pathlib import Path

import folder_paths
from comfy_api.latest import io

from ..core import CATEGORY
from ..core.cache_artifacts import artifact_fingerprint, record_artifacts
from ..core.image_helpers import unwrap_value
from ..core.scene_analysis import (
    ANALYSIS_TYPE,
    FRAME_SOURCE_TYPE,
    JOBS_TYPE,
    PLAN_TYPE,
    STATE_TYPE,
    available_scene_analyses,
    build_scene_analysis,
    collect_scene_description,
    detect_scenes,
    get_scene_job,
    h3_scene_part_inputs,
    load_scene_analysis,
    prepare_scene_jobs,
    scene_analysis_review_report,
    scene_analysis_revision,
    selected_scene_analysis,
)
from ..core.scene_motion_text import TargetSceneDirection
from ..core.video_run import STORAGE_TYPE
from ..core.video_timeline import scene_image_report
from ..core.video_timeline_settings import SETTINGS_TYPE

_CATEGORY = CATEGORY.MAIN.value + CATEGORY.VIDEO_SCENE.value


class RvVideo_SceneDetector(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Scene Detector [Eclipse Advanced]", display_name="Scene Detector", category=_CATEGORY,
                         description="Split the trimmed video at manual times or detect hard cuts and blended transitions. Each scene is sampled separately before the writer runs.",
                         inputs=[io.Video.Input("video", tooltip="Reference video to inspect. Cuts are timed from the start of this VIDEO, including its trim. Use matching audio and trim when transferring these timings to generation. A file-backed VIDEO keeps decoding memory bounded."),
                                 io.Int.Input("longest_side", default=128, min=16, max=4096,
                                              tooltip="Longest edge in pixels for CPU scene detection. Start with 128; increase it if subtle visual changes are missed. This is separate from Smart LM's Longest side setting for faces and gestures."),
                                 io.Float.Input("threshold", default=2.5, min=0.1, max=100, step=0.1,
                                                tooltip="Adaptive cut sensitivity. Lower values accept weaker changes and usually find more cuts; higher values require stronger changes. Start with 2.5. Adjust Max cuts per second in Scene Analysis Plan to limit cut frequency after detection."),
                                 io.Int.Input("window_width", default=4, min=1, max=30,
                                              tooltip="Number of neighbouring source frames on each side used to estimate the local change baseline. This affects cut detection; Scene Analysis Plan controls how many frames reach the LM."),
                                 io.Float.Input("min_content", default=15, min=0, max=255,
                                                tooltip="Minimum absolute visual change for adaptive hard cuts, in addition to the adaptive threshold. Raise it to suppress tiny changes; values that are too high can miss cuts between similar shots. Gradual transitions use the separate gradual controls."),
                                 io.Int.Input("min_scene_frames", default=1, min=1, max=10000,
                                              tooltip="Minimum spacing between detected scenes, measured in original video frames. At 30 FPS, 30 frames is about one second. Scene Analysis Plan can also limit cuts in each second of source time."),
                                 io.Float.Input("gradual_threshold", default=2.3, min=0.1, max=100, step=0.1, optional=True,
                                                tooltip="How strongly appearance must change compared with surrounding motion. Lower values accept weaker blends but can add false cuts."),
                                 io.Float.Input("gradual_min_change", default=0.2, min=0.01, max=1, step=0.01, optional=True,
                                                tooltip="Minimum persistent colour-distribution change for a blended transition. Lower values find subtler changes. Motion and lighting can still cause false detections; review the resulting scenes."),
                                 io.String.Input("manual_cut_times", optional=True, force_input=True,
                                                 tooltip="Comma-separated seconds from the trimmed video start. Cuts snap to the nearest source frame and survive cut limits. Leave empty or bypass the text node for automatic detection."),
                                 io.Boolean.Input("include_detected_cuts", display_name="Include detected cuts", optional=True, default=False,
                                                  tooltip="With manual cuts, also include detected hard cuts and blends. Max cuts per second applies only to detected cuts. Without manual times detection always runs.")],
                         outputs=[io.Custom(PLAN_TYPE).Output("scene_plan", tooltip="Measured scenes, source clip joins and sampling data. Connect to Scene Analysis Plan for counts and sampling.")])

    @classmethod
    def execute(cls, video, longest_side=128, threshold=2.5, window_width=4, min_content=15,
                min_scene_frames=1, gradual_threshold=2.3, gradual_min_change=0.2,
                manual_cut_times="", include_detected_cuts=False):
        plan = detect_scenes(video, longest_side, threshold, window_width, min_content, min_scene_frames,
                             detect_gradual=True, gradual_threshold=gradual_threshold,
                             gradual_min_change=gradual_min_change, manual_cut_times=manual_cut_times,
                             include_detected_cuts=include_detected_cuts)
        return io.NodeOutput(plan)


class RvVideo_SceneAnalysisPlan(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Scene Analysis Plan [Eclipse Advanced]", display_name="Scene Analysis Plan", category=_CATEGORY,
                         is_input_list=True,
                         search_aliases=["Scene Cut Limit", "Scene Cuts per Second", "Scene Source Boundaries", "Save Scene Analysis"],
                         description="Limit cuts, preserve playlist joins and sample frames for the analysis loop. Enable Save run to keep the completed descriptions and timings for reuse.",
                         inputs=[io.Custom(PLAN_TYPE).Input("scene_plan", tooltip="Connect Scene Detector. Adjust cut limits and playlist joins here without repeating detection."),
                                 io.Combo.Input("sampling", options=["uniform", "every_nth", "adaptive", "fps"], default="uniform",
                                                tooltip="uniform spreads up to samples_per_scene images across each scene. every_nth takes every Nth original frame and ignores samples_per_scene. Adaptive selects clear changes. FPS follows the presentation clock. All modes preserve endpoints."),
                                 io.Int.Input("samples_per_scene", default=8, min=2, max=10000,
                                              tooltip="Total image budget per scene for uniform, adaptive and FPS; ignored in every_nth mode. To send up to 16 images together, set BOTH this value and max_frames to 16. Short scenes can provide fewer images. More samples capture finer movement but can add LM work."),
                                 io.Int.Input("every_nth", default=2, min=1, max=10000,
                                              tooltip="Used only in every_nth sampling mode. 1 selects every original frame; 2 selects every second frame. Selection restarts at each scene and keeps both endpoints. Smart LM's Every Nth is a second filter over these selected images; keep it at 1 to avoid sampling twice."),
                                 io.Int.Input("max_frames", default=8, min=2, max=256,
                                              tooltip="Maximum selected images in one LM request window. It does not increase samples_per_scene. For up to 16 images per request in uniform mode, set BOTH controls to 16 and use Smart LM Together with Every Nth = 1. Larger windows use more LM memory; longer selections split into overlapping windows."),
                                 io.Int.Input("overlap", default=2, min=0, max=255,
                                              tooltip="Selected images shared by adjacent windows of the same scene. This helps the LM follow movement across a window boundary, but increases repeated work. Must be smaller than max_frames. It has no effect when the scene fits in one window and never creates video cuts."),
                                 io.Custom(STORAGE_TYPE).Input("storage", optional=True,
                                              tooltip="Optional Video Run Storage control. RAM retains selected source images in CPU memory. Disk uses temporary analysis image files; Keep in output applies to generated video parts, not this analysis cache. Response JSON is saved for diagnostics in either mode."),
                                 io.Float.Input("sample_fps", optional=True, default=4.0, min=0.1, max=120.0, step=0.1,
                                                tooltip="FPS mode samples at this rate from each opening, up to the sample budget."),
                                 io.Int.Input("max_windows", optional=True, default=0, min=0, max=10000,
                                              tooltip="Maximum planner windows per scene. Zero uses the full sample budget."),
                                 io.Int.Input("memory_mb", optional=True, default=0, min=0, max=1048576,
                                              tooltip="Maximum MiB for selected frames in RAM storage. Zero leaves the cache uncapped."),
                                 io.Int.Input("cuts_per_second", display_name="Max cuts per second", optional=True,
                                              default=-1, min=-1, max=2**53 - 1, step=1,
                                              tooltip="−1 keeps all detected cuts. 0 removes all detected cuts. A positive value keeps the earliest detections per second. Manual cuts are always kept."),
                                 io.Boolean.Input("preserve_source_boundaries", display_name="Preserve source clip boundaries",
                                                  optional=True, default=True,
                                                  tooltip="Restore playlist joins after limiting cuts. Even with a limit of 0, each clip starts a new scene."),
                                 io.Boolean.Input("save_run", display_name="Save run", default=False, optional=True,
                                                  tooltip="Save one timestamped JSON in output/scene_analysis when the collector completes the last window. Use Refresh analyses in Load Scene Analysis to select it. Temporary analysis files are independent."),
                                 io.Image.Input("images", optional=True,
                                                tooltip="Connect the same image batch or list as the timeline. Each window uses the picture assigned to its scene. Leave empty for motion only."),
                                 io.Custom(SETTINGS_TYPE).Input("settings", optional=True,
                                                tooltip="Connect Video Timeline Settings to share Image assignment with the render. The default is Per source clip.")],
                         outputs=[io.Custom(JOBS_TYPE).Output("jobs", tooltip="Connect the same jobs to the sampler, collector and Scene Analysis to H3. Pass the completed loop result to descriptions on Scene Analysis to H3."),
                                  io.Int.Output("window_count", tooltip="Use as the loop's iteration count. A long scene can have multiple windows."),
                                  io.Custom(STATE_TYPE).Output("empty_descriptions", tooltip="Empty text accumulator for the first loop iteration. Carry the collector's updated descriptions through subsequent iterations."),
                                  io.String.Output("report", tooltip="Detected cuts, blended transitions, source frames, final scenes, windows, save setting and cache location.")])

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return artifact_fingerprint()

    @classmethod
    def execute(cls, scene_plan, sampling="uniform", samples_per_scene=8, every_nth=2, max_frames=8, overlap=2, storage=None,
                sample_fps=4.0, max_windows=0, memory_mb=0, cuts_per_second=-1, preserve_source_boundaries=True,
                save_run=False, images=None, settings=None):
        scene_plan = unwrap_value(scene_plan)
        jobs = prepare_scene_jobs(
            scene_plan, unwrap_value(sampling), unwrap_value(samples_per_scene), unwrap_value(every_nth),
            unwrap_value(max_frames), unwrap_value(overlap), folder_paths.get_temp_directory(), unwrap_value(storage),
            unwrap_value(sample_fps), unwrap_value(max_windows), unwrap_value(memory_mb),
            cuts_per_second=unwrap_value(cuts_per_second), preserve_source_boundaries=unwrap_value(preserve_source_boundaries),
            save_run=unwrap_value(save_run), images=images, settings=unwrap_value(settings))
        paths = [jobs.cache.name]
        if jobs.memory_frames is None:
            indices = {index for job in jobs.jobs for index in job["frame_indices"]}
            paths.extend(Path(jobs.cache.name) / f"{index:09d}.npy" for index in indices)
        record_artifacts(jobs, paths)
        location = "Selected frames in CPU RAM" if jobs.memory_frames is not None else f"Disk cache: {jobs.cache.name}"
        kept = jobs.plan.metadata.get("cut_limit", {}).get("retained_cut_count", len(scene_plan.scenes) - 1)
        restored = len(jobs.plan.scenes) - 1 - kept
        detector = scene_plan.metadata.get("detector", {})
        manual = len(detector.get("manual_cut_frames", ()))
        blended = len(detector.get("gradual_cut_frames", ()))
        report = (f"{scene_plan.metadata['frame_count']} source frames, {manual} manual cuts, "
                  f"{blended} blended transitions. Save run is {'on' if jobs.save_run else 'off'}. "
                  f"Kept {kept - manual} of {len(scene_plan.scenes) - 1 - manual} detected cuts. Restored {restored} source joins. "
                  f"{len(jobs.plan.scenes)} scenes, {len(jobs.jobs)} windows, at most {jobs.sampling['max_frames']} frames per request. {location}")
        if selection := scene_image_report(jobs.sampling):
            report += "\n" + selection
        return io.NodeOutput(jobs, len(jobs.jobs), (), report)


class RvVideo_SceneFrameSampler(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Scene Frame Sampler [Eclipse Advanced]", display_name="Scene Frame Sampler", category=_CATEGORY,
                         description="Select a window by loop index. Send frame_source and context through Smart LM Prompt Pipe. No IMAGE batch is cached by the loop.",
                         inputs=[io.Custom(JOBS_TYPE).Input("jobs", tooltip="Connect the jobs output from Scene Analysis Plan. The sampler reads only the current window's selection."),
                                 io.Int.Input("index", default=0, min=0, force_input=True,
                                              tooltip="Zero-based loop index, from 0 to window_count minus 1. Connect the same index to Scene Description Collector so frames and descriptions stay matched.")],
                         outputs=[io.Custom(FRAME_SOURCE_TYPE).Output("frame_source", tooltip="Connect to Smart LM Prompt Pipe's frame_source input. Together analyses the ordered selection as one sequence. Every Nth = 1 keeps all selected images. Frames are loaded and resized only for the current request."),
                                  io.String.Output("context", tooltip="Connect to Smart LM Prompt Pipe's user_prompt input. Contains matching scene/window IDs, source frame times and observation guidance. Keep it paired with this sampler's frame_source."),
                                  io.Image.Output("assigned_image", tooltip="Connect to Smart LM Prompt Pipe's Image input for Scene Motion with Target Appearance. Every window of a scene shares its picture.")])

    @classmethod
    def execute(cls, jobs, index):
        return io.NodeOutput(*get_scene_job(jobs, index), jobs.assigned_image(index))


class RvVideo_SceneDescriptionCollector(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Scene Description Collector [Eclipse Advanced]", display_name="Scene Description Collector", category=_CATEGORY,
                         description="Collect structured scene observations or scene captions. For ordinary image/H3 tasks, choose Tasks → Result format → Scene caption in Smart LM Loader. Each response is matched to its scene and window.",
                         inputs=[io.Custom(JOBS_TYPE).Input("jobs", tooltip="Use the same Scene Analysis Plan jobs as the frame sampler. The collector checks each response against that window schedule."),
                                 io.Int.Input("index", default=0, min=0, force_input=True,
                                              tooltip="The same zero-based loop index used by Scene Frame Sampler. Windows must be collected once and in order."),
                                 io.String.Input("text", force_input=True,
                                                 tooltip="Connect text from Smart LM Output. Choose Scene caption for ordinary image/H3 tasks. Dedicated scene tasks already return structured JSON. Keep one task throughout the loop. Missing text or mismatched IDs stop with a recovery-file path."),
                                 io.Custom(STATE_TYPE).Input("descriptions", tooltip="Text accumulator carried by the loop. Begin with Scene Analysis Plan's empty_descriptions, then pass the previous collector output into the next iteration.")],
                         outputs=[io.Custom(STATE_TYPE).Output("descriptions", tooltip="Carry the collected text through the loop. The last window saves the analysis if Save run is on in Scene Analysis Plan. Connect the completed result from Loop End to Scene Analysis to H3.")], is_input_list=True)

    @classmethod
    def execute(cls, jobs, index, text, descriptions):
        return io.NodeOutput(collect_scene_description(jobs[0], index[0], text, descriptions[0]))


class RvVideo_LoadSceneAnalysis(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Load Scene Analysis [Eclipse Advanced]", display_name="Load Scene Analysis", category=_CATEGORY,
                         description="Load a saved analysis for prompt export without rerunning scene detection or the LM. The reference video itself is not needed to read the JSON; generated cut timings still require matching source audio and trim.",
                         inputs=[io.Combo.Input("file", options=["None", *available_scene_analyses()], default="None",
                                                tooltip="Choose a saved analysis in output/scene_analysis, newest first. Refresh analyses updates the list and keeps your choice if the file still exists.")],
                         outputs=[io.Custom(ANALYSIS_TYPE).Output("analysis", tooltip="Scene Analysis to H3 follows the recorded task automatically. To recover details missing from a motion-only analysis, rerun Scene Description (T2V).")])

    @classmethod
    def fingerprint_inputs(cls, file):
        try:
            path = selected_scene_analysis(file)
            return str(path), scene_analysis_revision(path)
        except (OSError, ValueError):
            return file, None

    @classmethod
    def execute(cls, file):
        return io.NodeOutput(load_scene_analysis(selected_scene_analysis(file)))


class RvVideo_SceneAnalysisToH3(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Scene Analysis to H3 [Eclipse Advanced]", display_name="Scene Analysis to H3", category=_CATEGORY,
                         description="Export prompts and cuts from saved or live analysis. Appearance follows each scene's recorded task. Connect scene_prompts and manual_transition_times to Video Timeline Inputs.",
                         inputs=[io.Custom(ANALYSIS_TYPE).Input("analysis", optional=True,
                                                 tooltip="Connect Load Scene Analysis to use a saved run. It takes priority over live jobs and descriptions."),
                                 io.String.Input("performance_prompt", optional=True, force_input=True,
                                                 tooltip="Optional direction for the whole video. Leave disconnected for an empty main_prompt. Scene prompts are independent."),
                                 io.Custom(JOBS_TYPE).Input("jobs", optional=True, lazy=True,
                                                 tooltip="Connect Scene Analysis Plan → jobs and supply the completed descriptions. Save run on the plan controls whether the analysis is kept."),
                                 io.Custom(STATE_TYPE).Input("descriptions", optional=True, lazy=True,
                                                 tooltip="Connect the final descriptions from Loop End or the following Smart LM Unload. Use the same jobs as the collector."),
                                 io.Boolean.Input("include_source_appearance", optional=True, force_input=True,
                                                  tooltip="Leave disconnected to keep full descriptions and captions and filter source details from motion. True keeps available source wording. False filters source appearance and mouth cues. Target-image and explicit motion-only choices always take priority.")],
                         outputs=[io.String.Output("manual_transition_times", tooltip="Measured cut times in seconds from the trimmed reference start. Connect to cut_times on Video Timeline Inputs. Timings are checked against H3's 24 FPS timeline."),
                                  io.String.Output("next_part_prompts", is_output_list=True,
                                                   tooltip="Later scenes only. For the complete list including the opening, use scene_prompts."),
                                  io.String.Output("main_prompt", tooltip="Global performance direction. Connect to global_prompt on Video Timeline Inputs. It applies to every part."),
                                  io.String.Output("first_part_prompt", tooltip="Opening scene only. The complete scene_prompts list already includes this scene."),
                                  io.String.Output("report", tooltip="Scene count, appearance handling and content review warnings."),
                                  io.String.Output("scene_prompts", is_output_list=True,
                                                   tooltip="All scenes in order, including the opening. Connect to scene_prompts on Video Timeline Inputs.")])

    @classmethod
    def check_lazy_status(cls, analysis=None, **inputs):
        if analysis is not None or "jobs" not in inputs or "descriptions" not in inputs:
            return []
        return [key for key in ("jobs", "descriptions") if inputs[key] is None]

    @classmethod
    def execute(cls, analysis=None, performance_prompt="", jobs=None, descriptions=None,
                include_source_appearance=None):
        if analysis is None:
            if jobs is None or descriptions is None:
                raise ValueError("Connect an analysis or both Scene Analysis Plan jobs and the completed loop descriptions.")
            analysis = build_scene_analysis(jobs, descriptions)
        warnings = []
        times, parts, main, first = h3_scene_part_inputs(analysis, performance_prompt, include_source_appearance,
                                                         review_warnings=warnings)
        prompts = [first, *parts]
        if all(isinstance(prompt, TargetSceneDirection) for prompt in prompts):
            policy = "Preserved the recorded target image or motion-only choice."
        elif include_source_appearance is None:
            policy = "Appearance follows each scene's recorded task."
        elif include_source_appearance:
            policy = "Keeping available source wording outside target scenes."
        else:
            policy = "Filtering source appearance and mouth cues outside target scenes."
        report = (f"{len(prompts)} scene prompts including the opening. {policy} "
                  "Cut times and observations are unchanged." + scene_analysis_review_report(analysis, warnings))
        return io.NodeOutput(times, parts, main, first, report, prompts)
