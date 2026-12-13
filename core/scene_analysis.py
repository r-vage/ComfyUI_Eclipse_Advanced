"""Measured scene boundaries, disk samples and validated performance descriptions."""
import json
import math
import re
import tempfile
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache
from itertools import groupby, pairwise
from pathlib import Path

import cv2
import numpy as np

from .image_helpers import flatten_images
from .json_store import write_json_object
from .logger import log
from .minimax_h3_native_plan import source_spans
from .minimax_h3_segment_plan import H3_FPS
from .scene_gradual import appearance_histogram, gradual_boundaries
from .scene_motion_text import (
    AnalyzedMotionDirection,
    TargetSceneDirection,
    has_source_detail,
    motion_only_text,
    observed_shot_camera,
    performance_motion_text,
    performance_prompt_issue,
    transferred_scene_text,
)
from .scene_sampling import Changes, timed_samples
from .video_run import run_name_prefix
from .video_stream import video_frame_source
from .video_timeline import PER_SOURCE, SceneCutTimes, scene_image_indices, timeline_fps
from .video_timing import _rgb_array, check_media_interrupt, media_progress

PLAN_TYPE = "ECLIPSE_SCENE_PLAN"
JOBS_TYPE = "ECLIPSE_SCENE_JOBS"
STATE_TYPE = "ECLIPSE_SCENE_DESCRIPTIONS"
FRAME_SOURCE_TYPE = "SMARTLLM_FRAME_SOURCE"
ANALYSIS_TYPE = "ECLIPSE_SCENE_ANALYSIS"
_LOG_PREFIX = "SceneAnalysis"


@dataclass(frozen=True)
class ScenePlan:
    source: object
    metadata: dict
    scenes: tuple
    changes: Changes | None = None
    source_joins: tuple[int, ...] = ()

    def __deepcopy__(self, memo):
        return self


def _scene_ranges(boundaries, times):
    return tuple({"scene_id": index, "start_frame": start, "end_frame_exclusive": end,
                  "start_seconds": float(times[start]), "end_seconds": float(times[end]),
                  "start_time": str(times[start]), "end_time": str(times[end])}
                 for index, (start, end) in enumerate(pairwise(boundaries)))


def _manual_cut_frames(text, times):
    """Snap trim-relative seconds to the closest presentation boundary, including VFR."""
    if text is None or not text.strip():
        return []
    frames = []
    for index, token in enumerate(text.split(","), 1):
        try:
            moment = Fraction(token.strip())
        except (ValueError, ZeroDivisionError) as error:
            raise ValueError(f"Manual cut {index} is invalid. Enter comma-separated seconds, for example 2, 4.5.") from error
        if not 0 < moment < times[-1]:
            raise ValueError(f"Manual cut {index} must be inside the trimmed video ({float(times[-1]):g} seconds).")
        frame = bisect_left(times, moment)
        if moment - times[frame - 1] < times[frame] - moment:
            frame -= 1
        previous = frames[-1] if frames else 0
        if frame <= previous or frame >= len(times) - 1:
            raise ValueError(f"Manual cut {index} must advance in time and leave at least one source frame per scene.")
        frames.append(frame)
    return frames


def detect_scenes(video, longest_side=128, threshold=2.5, window_width=4,
                  min_content=15.0, min_scene_frames=1, *, detect_gradual=False,
                  gradual_threshold=2.3, gradual_min_change=0.2, manual_cut_times="", include_detected_cuts=False):
    if longest_side < 16 or threshold <= 0 or window_width < 1 or min_content < 0 or min_scene_frames < 1:
        raise ValueError("Invalid scene detector settings")
    if (not isinstance(detect_gradual, bool) or not math.isfinite(gradual_threshold) or gradual_threshold <= 0
            or not math.isfinite(gradual_min_change) or not 0 < gradual_min_change <= 1):
        raise ValueError("Invalid gradual scene detector settings")
    source = video_frame_source(video)
    count = len(source.timing)
    times = (*source.timing.timestamps, source.timing.duration)
    manual = _manual_cut_frames(manual_cut_times, times)
    detector = None
    if not manual or include_detected_cuts:
        try:
            from scenedetect import FrameTimecode
            from scenedetect.detectors import AdaptiveDetector
        except ImportError as error:
            raise RuntimeError("Scene Detector needs scenedetect>=0.7.2 in the ComfyUI environment") from error
        detector = AdaptiveDetector(adaptive_threshold=threshold, min_content_val=min_content,
                                    window_width=window_width, min_scene_len=min_scene_frames)
    scale = min(1, longest_side / max(source.width, source.height))
    size = (max(1, round(source.width * scale)), max(1, round(source.height * scale)))
    rate = Fraction(count, 1) / source.timing.duration
    cuts = []
    appearances = []
    changes = Changes(count)
    progress = media_progress(count, stage="Detecting scenes")
    iterator = iter(source.frames())
    decoded = 0
    try:
        for index, frame in enumerate(iterator):
            check_media_interrupt()
            pixels = _rgb_array(frame)
            pixels = cv2.resize(pixels, size, interpolation=cv2.INTER_AREA)
            # Adaptive sampling still needs the thumbnails for manually divided footage.
            changes.add(index, pixels)
            if detector is not None:
                if detect_gradual:
                    appearances.append(appearance_histogram(pixels))
                stamp = FrameTimecode(index, fps=rate)
                cuts.extend(c.frame_num for c in detector.process_frame(stamp, pixels[..., ::-1]))
            decoded += 1
            if progress:
                progress.update_absolute(decoded)
        if decoded and detector is not None:
            cuts.extend(c.frame_num for c in detector.post_process(stamp))
    finally:
        close = getattr(iterator, "close", None)
        if close:
            close()
    source.timing.validate_count(decoded)
    gradual_cuts = gradual_boundaries(appearances, cuts, window_width, min_scene_frames,
                                     gradual_threshold, gradual_min_change) if appearances else []
    cuts.extend(gradual_cuts)
    boundaries = [0, *sorted(set(manual).union(value for value in cuts if 0 < value < count)), count]
    scenes = _scene_ranges(boundaries, times)
    # Keep playlist joins separate from measured cuts until after the per-second limit.
    spans = source_spans(video, source.timing.duration, timing=source.timing)
    # Encoder rounding can leave a final clip with no frame in the decoded video.
    joins = tuple(bisect_left(times, start) for _, start, _ in spans[1:] if start <= times[count - 1])
    stream = video.get_stream_source() if callable(getattr(video, "get_stream_source", None)) else None
    metadata = {"frame_count": count, "width": source.width, "height": source.height,
                "duration_seconds": float(source.timing.duration), "source": str(stream) if isinstance(stream, (str, Path)) else "native VIDEO",
                "detector": {"method": "AdaptiveDetector", "longest_side": longest_side, "threshold": threshold,
                             "window_width": window_width, "min_content": min_content, "min_scene_frames": min_scene_frames},
                "timing": "presentation timestamps relative to the supplied VIDEO trim; end exclusive"}
    if detector is None:
        metadata["detector"] = {"method": "Manual"}
    elif detect_gradual:
        metadata["detector"].update(method="AdaptiveDetector + temporal appearance",
                                    gradual_threshold=gradual_threshold, gradual_min_change=gradual_min_change,
                                    gradual_cut_frames=gradual_cuts)
    if manual:
        metadata["detector"].update(manual_cut_frames=manual, include_detected_cuts=include_detected_cuts)
    metadata.update(trim_frame=getattr(source, "trim_frame", 0), trim_seconds=getattr(source, "trim_seconds", 0.0),
                    detection_sample_stride=changes.stride)
    return ScenePlan(source, metadata, scenes, changes, joins)


def limit_cuts_per_second(plan, cuts_per_second=-1):
    """Keep the first N detected cuts in each whole second of the source timeline."""
    if not isinstance(plan, ScenePlan):
        raise TypeError("Expected Scene Detector plan")
    if type(cuts_per_second) is not int or cuts_per_second < -1:
        raise ValueError("Cuts per second must be a whole number of -1 or greater")
    if cuts_per_second == -1:
        return plan

    times = plan.source.timing.timestamps
    manual = set(plan.metadata.get("detector", {}).get("manual_cut_frames", ()))
    frames = (s["start_frame"] for s in plan.scenes[1:] if s["start_frame"] not in manual)
    excluded = set()
    for _, cuts in groupby(frames, key=lambda frame: math.floor(times[frame])):
        excluded.update(frame for index, frame in enumerate(cuts) if index >= cuts_per_second)
    return _merge_scene_cuts(plan, excluded, {"mode": "per_second", "max_cuts_per_second": cuts_per_second})


def _merge_scene_cuts(plan, excluded, settings):
    retained = [index for index, scene in enumerate(plan.scenes) if scene["start_frame"] not in excluded]
    retained.append(len(plan.scenes))
    scenes = []
    for index, (start, stop) in enumerate(pairwise(retained)):
        first, last = plan.scenes[start], plan.scenes[stop - 1]
        merged = {**first, "scene_id": index, "end_frame_exclusive": last["end_frame_exclusive"],
                  "end_seconds": last["end_seconds"]}
        if "end_time" in last:
            merged["end_time"] = last["end_time"]
        scenes.append(merged)
    metadata = {**plan.metadata, "cut_limit": {
        **settings,
        "input_cut_count": len(plan.scenes) - 1, "retained_cut_count": len(scenes) - 1,
        "excluded_cut_frames": sorted(excluded.union(plan.metadata.get("cut_limit", {}).get("excluded_cut_frames", []))),
    }}
    return replace(plan, metadata=metadata, scenes=tuple(scenes))


def _sampling_plan(plan, cuts_per_second, preserve_source_boundaries):
    limited = limit_cuts_per_second(plan, cuts_per_second)
    if not preserve_source_boundaries or not limited.source_joins:
        return limited
    timing = limited.source.timing
    boundaries = {s["start_frame"] for s in limited.scenes}
    boundaries.update(limited.source_joins)
    boundaries.add(len(timing))
    scenes = _scene_ranges(sorted(boundaries), (*timing.timestamps, timing.duration))
    metadata = {**limited.metadata, "source_clip_boundaries": True}
    return replace(limited, metadata=metadata, scenes=scenes)


def sample_indices(start, end, mode, budget, every_nth):
    if end <= start or budget < 2 or every_nth < 1:
        raise ValueError("Invalid scene sampling range or settings")
    if mode == "uniform":
        values = np.linspace(start, end - 1, min(budget, end - start)).round().astype(int).tolist()
    elif mode == "every_nth":
        values = list(range(start, end, every_nth))
    else:
        raise ValueError("Sampling must be uniform or every_nth")
    return tuple(sorted({start, *values, end - 1}))


def frame_windows(indices, maximum, overlap):
    if maximum < 2 or not 0 <= overlap < maximum:
        raise ValueError("Window size must exceed overlap and contain at least two frames")
    start = 0
    while start < len(indices):
        window = indices[start:start + maximum]
        yield window
        if start + maximum >= len(indices):
            break
        start += maximum - overlap


@dataclass(frozen=True)
class SceneJobs:
    plan: ScenePlan
    jobs: tuple
    cache: object
    sampling: dict
    memory_frames: dict | None = None
    save_run: bool = False
    images: tuple = ()

    def assigned_image(self, index):
        if not self.images:
            return None
        scene = self.jobs[index]["scene_id"]
        return self.images[self.sampling["scene_images"][scene]][..., :3]

    def __deepcopy__(self, memo):
        return self


@dataclass(frozen=True)
class DiskFrameSource:
    owner: SceneJobs
    indices: tuple
    version: int = 1

    def __len__(self):
        return len(self.indices)

    @property
    def frame_seconds(self):
        times = self.owner.plan.source.timing.timestamps
        return tuple(float(times[i]) for i in self.indices)

    def iter_frames(self):
        for index in self.indices:
            check_media_interrupt()
            if self.owner.memory_frames is not None:
                yield self.owner.memory_frames[index]
            else:
                # uint8 on disk; only one source frame is resident during iteration.
                yield np.load(Path(self.owner.cache.name) / f"{index:09d}.npy", allow_pickle=False)

    def __deepcopy__(self, memo):
        return self


def _scene_starts(scenes, metadata):
    """Keep the exported timestamp and the source of each boundary together."""
    manual = set(metadata.get("detector", {}).get("manual_cut_frames", ()))
    return [(format(s["start_seconds"], ".9f"), s["start_frame"] in manual) for s in scenes]


def _image_selection(plan, count, settings):
    """Use the same exported cut times and output frame grid as the planner."""
    assignment = settings.get("image_assignment", PER_SOURCE)
    fps = timeline_fps(settings.get("model"))
    total = math.ceil(plan.source.timing.duration * fps)
    starts = _scene_starts(plan.scenes, plan.metadata)
    owners = (bisect_right(plan.source_joins, scene["start_frame"]) for scene in plan.scenes)
    indices = scene_image_indices([round(Fraction(t) * fps) for t, _ in starts], total, count, assignment,
                                  owners, (manual for _, manual in starts))
    return {"image_assignment": assignment, "scene_images": list(indices)}


def prepare_scene_jobs(plan, sampling="uniform", samples_per_scene=8, every_nth=2,
                       max_frames=8, overlap=2, cache_root=None, storage=None,
                       sample_fps=4.0, max_windows=0, memory_mb=0, *,
                       cuts_per_second=-1, preserve_source_boundaries=True, save_run=False, images=None, settings=None):
    plan = _sampling_plan(plan, cuts_per_second, preserve_source_boundaries)
    pictures = tuple(flatten_images(images))
    selection = _image_selection(plan, len(pictures), settings or {}) if pictures else {}
    jobs = []
    wanted = set()
    times = plan.source.timing.timestamps
    if samples_per_scene < 2 or max_windows < 0 or memory_mb < 0 or not 0 <= overlap < max_frames:
        raise ValueError("Invalid sample, window or memory budget")
    budget = min(samples_per_scene, max_frames + (max_windows - 1) * (max_frames - overlap)) if max_windows else samples_per_scene
    for scene in plan.scenes:
        start, end = scene["start_frame"], scene["end_frame_exclusive"]
        if sampling == "fps":
            indices = timed_samples(times, start, end, sample_fps, budget)
        elif sampling == "adaptive":
            if plan.changes is None:
                raise ValueError("Run Scene Detector again to gather adaptive samples.")
            check_media_interrupt()
            indices = plan.changes.select(start, end, budget)
        else:
            indices = sample_indices(start, end, sampling, budget, every_nth)
            if max_windows and len(indices) > budget and sampling == "every_nth":
                raise ValueError("Every Nth exceeds the window limit. Increase the stride or window budget.")
        for window_id, window in enumerate(frame_windows(indices, max_frames, overlap)):
            jobs.append({"scene_id": scene["scene_id"], "window_id": window_id,
                         "frame_indices": list(window), "frame_seconds": [float(times[index]) for index in window]})
            if plan.metadata.get("trim_frame") or plan.metadata.get("trim_seconds"):
                jobs[-1].update(source_frame_indices=[i + plan.metadata.get("trim_frame", 0) for i in window],
                                source_frame_seconds=[float(times[i]) + plan.metadata.get("trim_seconds", 0) for i in window])
            wanted.update(window)
    cache = tempfile.TemporaryDirectory(prefix="eclipse-scenes-", dir=cache_root)
    # Response JSON still has a diagnostic location in RAM mode. Only selected
    # images are kept resident; detection and source decoding remain streaming.
    memory_frames = {} if storage is not None and storage.mode == "memory" else None
    if memory_frames is not None and memory_mb and (
            len(wanted) * plan.source.width * plan.source.height * 3 > memory_mb * 1024**2):
        cache.cleanup()
        raise ValueError("Selected frames exceed the RAM budget. Use disk storage or reduce samples per scene.")
    iterator = iter(plan.source.frames())
    try:
        saved = set()
        progress = media_progress(len(times), stage="Caching selected scene frames")
        for index, frame in enumerate(iterator):
            check_media_interrupt()
            if index in wanted:
                pixels = _rgb_array(frame)
                if memory_frames is None:
                    np.save(Path(cache.name) / f"{index:09d}.npy", pixels, allow_pickle=False)
                else:
                    memory_frames[index] = pixels.copy()
                saved.add(index)
            if progress:
                progress.update_absolute(index + 1)
        if saved != wanted:
            raise ValueError("Source changed or omitted selected frames; detect scenes again")
    except BaseException:
        cache.cleanup()
        raise
    finally:
        close = getattr(iterator, "close", None)
        if close:
            close()
    return SceneJobs(plan, tuple(jobs), cache, {"mode": sampling, "samples_per_scene": samples_per_scene,
                                              "every_nth": every_nth, "max_frames": max_frames, "overlap": overlap,
                                              "sample_fps": sample_fps, "max_windows": max_windows,
                                              "memory_mb": memory_mb, **selection}, memory_frames, save_run, pictures)


def get_scene_job(jobs, index):
    if not isinstance(jobs, SceneJobs) or not 0 <= index < len(jobs.jobs):
        raise ValueError(f"Invalid scene window index {index}")
    job = jobs.jobs[index]
    context = {**job, "scene": jobs.plan.scenes[job["scene_id"]],
               "instructions": (
                   "Observe these images as one scene window in the listed order. "
                   "The first frame may already be mid-gesture: describe its existing pose separately "
                   "from movement visible within this window. Do not invent an approach, preparation "
                   "or return to rest. Compare visible body, hand/finger, head and gaze changes; "
                   "summarize distinct changes, not one event per sample. State uncertainty "
                   "if the samples do not establish the motion or a boundary pose is not visible. "
                   "Follow the selected task's response format; this context does not require JSON. "
                   "When the task requests scene_id/window_id, copy them from this context. "
                   "Follow the selected analysis task's appearance "
                   "policy. For motion analysis, describe framing, head, hands, body, gaze, eyes and brows. "
                   "Give the opening shot size and the camera angle when visible. Compare the framing "
                   "at the start, middle and end. Describe an observed camera move, its direction and "
                   "ending framing alongside the gesture. Distinguish camera movement from subject movement. "
                   "Leave out mouth and lip movement, smiles, teeth, tongue, hair and clothing in motion observations. "
                   "When requested, use only the separately supplied target traits in target_prompt. "
                   "When these accompany a gesture, describe just the visible gesture. "
                   "For full T2V description, include visible appearance and expression. "
                   "Describe only visible evidence; do not create cuts. "
                   "Times are relative to the trimmed source VIDEO.")}
    excluded = [frame for frame in jobs.plan.metadata.get("cut_limit", {}).get("excluded_cut_frames", [])
                if job["frame_indices"][0] < frame <= job["frame_indices"][-1]]
    if excluded:
        context["excluded_source_cuts"] = [
            {"frame": frame, "seconds": float(jobs.plan.source.timing.timestamps[frame])} for frame in excluded]
        context["instructions"] += (
            " This window crosses source edits excluded by the cut limit. A sudden pose change across "
            "an excluded_source_cuts boundary is an edit, not evidence of physical movement. "
            "Do not invent a connecting action between those samples; record that uncertainty.")
    return DiskFrameSource(jobs, tuple(job["frame_indices"])), json.dumps(context, ensure_ascii=False)


_TEXT_FIELDS = ("framing", "camera_motion", "start_pose", "end_pose")
_LIST_FIELDS = ("actions", "gaze_expression", "uncertainties")


def _input_evidence(value):
    if "input_evidence" not in value:
        return None
    evidence = value["input_evidence"]
    positions = evidence.get("positions") if isinstance(evidence, dict) else None
    omitted = evidence.get("omitted_black_positions", []) if isinstance(evidence, dict) else None
    if (not isinstance(positions, list) or not isinstance(omitted, list)
            or any(type(position) is not int or position < 0 for position in positions + omitted)
            or positions != sorted(set(positions)) or omitted != sorted(set(omitted))
            or set(positions).intersection(omitted) or evidence.get("image_count") != len(positions)
            or (not positions and not (omitted and evidence.get("skipped_reason") == "all_black"))
            or (positions and evidence.get("skipped_reason") == "all_black")):
        raise ValueError("Invalid measured input evidence")
    return evidence


def _caption_observation(value):
    # Public scene_caption v1 envelope: JSON produced by the caller, while the
    # model writes ordinary task text. Never fabricate a structured pose audit.
    if type(value.get("version")) is not int or value["version"] != 1:
        raise ValueError("Expected scene_caption version 1")
    if value.get("description_mode") != "full":
        raise ValueError("Scene captions retain task text; description_mode must be full")
    for key in ("performance_prompt", "source_task", "source_response"):
        if not isinstance(value.get(key), str) or not value[key].strip():
            raise ValueError(f"Scene caption {key} must contain text")
    result = {key: value[key] for key in ("format", "version", "scene_id", "window_id", "description_mode",
                                        "performance_prompt", "source_task", "source_response")}
    evidence = _input_evidence(value)
    if evidence is not None:
        result["input_evidence"] = evidence
    return result


def validate_observation(raw, scene_id, window_id):
    if not isinstance(raw, str) or len(raw) > 65536:
        raise ValueError("Expected JSON text smaller than 64 KiB")
    raw = raw.strip()
    if raw.startswith("```") and raw.endswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)[:-3].strip()
    try:
        value = json.loads(raw)
    except ValueError as error:
        raise ValueError("Expected scene JSON. For ordinary image/H3 tasks, choose Scene caption in Smart LM Loader’s Result format. "
                         "For structured scene tasks, check Max tokens or retry this window") from error
    if not isinstance(value, dict):
        raise TypeError("Expected one scene observation object")
    for key, expected in (("scene_id", scene_id), ("window_id", window_id)):
        if type(value.get(key)) is not int or value[key] != expected:
            raise ValueError(f"Response {key} must be {expected}")
    if value.get("job_context") is False:
        raise ValueError("Connect the matching Scene Frame Sampler context to the Smart LM prompt.")
    if value.get("format") == "scene_caption":
        return _caption_observation(value)
    mode = value.get("description_mode")
    if mode is not None and mode not in ("motion", "full"):
        raise ValueError("Unknown scene description_mode; expected motion or full")
    # Appearance notes are optional even for unmarked saves. A usable paragraph
    # can still be exported when the model missed or misformatted that field.
    for key in _TEXT_FIELDS:
        if not isinstance(value.get(key), str):
            raise TypeError(f"Observation {key} must be text")
        if not value[key].strip():
            raise ValueError(f"Observation {key} is blank; describe visible evidence or state uncertainty")
    for key in _LIST_FIELDS:
        # A scalar phrase is one observation, not a reason to discard a window.
        # Keep its wording intact; commas need not separate distinct actions.
        if isinstance(value.get(key), str):
            value[key] = [value[key]] if value[key].strip() else []
        if not isinstance(value.get(key), list) or not all(isinstance(item, str) for item in value[key]):
            raise ValueError(f"Observation {key} must be a list of text")
    if not any(value[key].strip() for key in ("framing", "start_pose", "end_pose")):
        raise ValueError("Observation contains no usable framing or pose evidence")
    if not isinstance(value.get("performance_prompt"), str) or not value["performance_prompt"].strip():
        raise ValueError(performance_prompt_issue(value.get("performance_prompt")))
    warnings = value.get("review_warnings", [])
    if not isinstance(warnings, list) or any(not isinstance(item, str) for item in warnings):
        raise TypeError("Observation review_warnings must be a list of text")
    warnings = list(warnings)
    # Older cached results used contract_error for content complaints. Validate
    # the actual data above and retain usable text for review instead of losing it.
    if isinstance(value.get("contract_error"), str) and value["contract_error"].strip():
        warnings.append(value["contract_error"])
    issue = performance_prompt_issue(value["performance_prompt"])
    if issue:
        warnings.append(issue)
    result = {key: value[key] for key in ("scene_id", "window_id", *_TEXT_FIELDS, *_LIST_FIELDS, "performance_prompt")}
    if "target_image_key" in value:
        key = value["target_image_key"]
        if mode != "motion" or not isinstance(key, str) or not re.fullmatch(r"(?:[a-f0-9]{64})?", key):
            raise ValueError("Expected a motion observation with a target picture key or an empty key for motion only.")
        result["target_image_key"] = key
        if key:
            target = value.get("target_prompt")
            if not isinstance(target, str) or not target.strip():
                raise ValueError("A target picture needs a nonempty target_prompt.")
            result["target_prompt"] = target.strip()
    if "appearance" in value:
        result["appearance"] = value["appearance"]
        if mode == "motion":
            warnings.append("Motion analysis returned source appearance metadata; review the text before use.")
        elif not isinstance(value["appearance"], str) or not value["appearance"].strip():
            warnings.append("Appearance audit is blank or not text; retained for review. Generation uses performance_prompt.")
    if warnings:
        result["review_warnings"] = _unique(warnings)
    if mode is not None:
        result["description_mode"] = mode
    evidence = _input_evidence(value)
    if evidence is not None:
        result["input_evidence"] = evidence
    return result


def collect_scene_description(jobs, index, texts, state=()):
    get_scene_job(jobs, index)
    if len(state) != index:
        raise ValueError(f"Scene collector expected window {len(state)}, received {index}; wire the collector through the loop")
    texts = [texts] if isinstance(texts, str) else texts
    job = jobs.jobs[index]
    if not texts or len(texts) > len(job["frame_indices"]):
        raise ValueError(f"Scene {job['scene_id']} window {job['window_id']}: unexpected response count")
    path = Path(jobs.cache.name) / f"response-{index:05d}.json"
    # Preserve malformed responses for inspection; never log model text.
    write_json_object(path, {"job": job, "responses": list(texts)})
    try:
        observations = [validate_observation(text, job["scene_id"], job["window_id"]) for text in texts]
        for observation in observations:
            if observation.get("review_warnings"):
                log.warning(_LOG_PREFIX, f"Scene {job['scene_id']} window {job['window_id']}: "
                            "description kept for manual review. See the Scene Analysis to H3 report.")
            evidence = observation.get("input_evidence")
            if evidence:
                if evidence.get("timing") == "measured presentation timestamps" and evidence.get("positions"):
                    expected = [job["frame_seconds"][i] for i in evidence["positions"] if i < len(job["frame_seconds"])]
                    if expected != evidence.get("seconds"):
                        raise ValueError("Measured observation timestamps do not match this window")
                for key, prefix in (("positions", "frame"), ("omitted_black_positions", "omitted_frame")):
                    positions = evidence.get(key, [])
                    if positions and max(positions) >= len(job["frame_indices"]):
                        raise ValueError("Observed or omitted frame position is outside this window")
                    evidence[prefix + "_indices"] = [job["frame_indices"][position] for position in positions]
                    evidence[prefix + "_seconds"] = [job["frame_seconds"][position] for position in positions]
    except (TypeError, ValueError) as error:
        raise ValueError(f"Scene {job['scene_id']} window {job['window_id']}: {error}. Response saved at {path}") from error
    collected = (*state, {**job, "observations": observations})
    # Only the last window has the whole run. Re-exporting the prompts must not save another copy.
    if jobs.save_run and len(collected) == len(jobs.jobs):
        path = save_scene_analysis(build_scene_analysis(jobs, collected))
        log.info(_LOG_PREFIX, f"Saved {len(jobs.plan.scenes)} scenes from {len(collected)} windows to {path}")
    return collected


def _unique(items):
    return list(dict.fromkeys(value.strip() for value in items if value.strip()))


def performance_instruction(observations):
    """Join the paragraphs written in the analysis calls, never rebuild audit fields."""
    appearances = [item["appearance"] for item in observations if isinstance(item.get("appearance"), str)]
    paragraphs = []
    for item in observations:
        if not isinstance(item.get("performance_prompt"), str) or not item["performance_prompt"].strip():
            raise ValueError(performance_prompt_issue(item.get("performance_prompt")))
        # Explicit task policies produce the intended paragraph in the analysis
        # call. Retain bounded cleanup only for older, unmarked observations.
        text = item["performance_prompt"]
        if item.get("description_mode") is None:
            text = performance_motion_text(text, appearances) or text
        paragraph = _h3_paragraph([text])
        # Shared samples can produce identical neighboring summaries. A later
        # recurrence after another window remains in its observed order.
        if not paragraphs or paragraph.casefold() != paragraphs[-1].casefold():
            paragraphs.append(paragraph)
    if len(paragraphs) > 1:
        condensed = []
        for paragraph in paragraphs:
            sentences = re.split(r"(?<=[.!?])\s+", paragraph)
            if condensed and sentences[0].casefold() == condensed[-1].casefold():
                sentences.pop(0)
            condensed.extend(sentences)
        return " ".join(condensed)
    return " ".join(paragraphs)


def build_scene_analysis(jobs, state):
    if len(state) != len(jobs.jobs):
        raise ValueError(f"Analysis incomplete: {len(state)} of {len(jobs.jobs)} windows; no scene was dropped")
    scenes = []
    for scene in jobs.plan.scenes:
        windows = [item for item in state if item["scene_id"] == scene["scene_id"]]
        expected = [item for item in jobs.jobs if item["scene_id"] == scene["scene_id"]]
        if len(windows) != len(expected) or any({key: item[key] for key in template} != template for item, template in zip(windows, expected)):
            raise ValueError(f"Scene {scene['scene_id']} has missing or reordered windows")
        observations = [observation for window in windows for observation in window["observations"]]
        scenes.append({**scene, "windows": windows, "instruction": performance_instruction(observations),
                       "uncertainties": _unique(value for item in observations for value in item.get("uncertainties", []))})
    bundle = {"format": "eclipse_scene_analysis", "version": 2, "source": jobs.plan.metadata,
              "sampling": jobs.sampling, "scenes": scenes}
    validate_scene_analysis(bundle)
    return bundle


def validate_scene_analysis(bundle):
    if not isinstance(bundle, dict) or bundle.get("format") != "eclipse_scene_analysis" or bundle.get("version") != 2:
        raise ValueError("Expected Eclipse scene analysis version 2 with performance_prompt; rerun the reference analysis")
    scenes = bundle.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("Scene analysis must contain at least one scene")
    source = bundle.get("source", {})
    previous_frame, previous_time = 0, 0.0
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict) or type(scene.get("scene_id")) is not int or scene["scene_id"] != index:
            raise ValueError("Scene IDs must be consecutive from zero")
        start, end = scene.get("start_frame"), scene.get("end_frame_exclusive")
        begin, finish = scene.get("start_seconds"), scene.get("end_seconds")
        if type(start) is not int or type(end) is not int or start != previous_frame or end <= start:
            raise ValueError(f"Scene {index} frame ranges must be contiguous and nonempty")
        if any(type(value) not in (float, int) or not math.isfinite(value) for value in (begin, finish)):
            raise ValueError(f"Scene {index} has invalid measured timestamps")
        if not math.isclose(begin, previous_time, abs_tol=1e-8) or finish <= begin:
            raise ValueError(f"Scene {index} timestamps must be contiguous and increasing")
        if not isinstance(scene.get("instruction"), str) or not scene["instruction"].strip():
            raise ValueError(f"Scene {index} is missing its performance instruction")
        windows = scene.get("windows")
        if not isinstance(windows, list) or not windows:
            raise ValueError(f"Scene {index} is missing analysis windows; rerun the reference analysis")
        for window_id, window in enumerate(windows):
            if (not isinstance(window, dict) or window.get("scene_id") != index
                    or window.get("window_id") != window_id):
                raise ValueError(f"Scene {index} has missing or reordered windows")
            observations = window.get("observations")
            if not isinstance(observations, list) or not observations:
                raise ValueError(f"Scene {index} window {window_id} is missing observations")
            for observation in observations:
                validate_observation(json.dumps(observation), index, window_id)
        previous_frame, previous_time = end, finish
    if previous_frame != source.get("frame_count") or not math.isclose(previous_time, source.get("duration_seconds", -1), abs_tol=1e-8):
        raise ValueError("Scene ranges do not cover the complete measured source")
    return bundle


def _h3_paragraph(parts):
    sentences = []
    for part in parts:
        part = " ".join(part.split())
        if part:
            sentences.append(part if part.endswith((".", "!", "?")) else part + ".")
    return " ".join(sentences)


def _target_shot_instruction(observations, appearances):
    """Introduce the portrait once, then follow the shot's motion in order."""
    parts = []
    introduced = False
    # Overlapping windows can describe the same movement. A leading black
    # window has identical motion and target text and cannot introduce a person.
    for motion, windows in groupby(observations, key=lambda item: item["performance_prompt"]):
        target = None
        if not introduced:
            target = next((w["target_prompt"] for w in windows if w["target_prompt"] != motion), None)
            introduced = target is not None
        if not target and (appearances or has_source_detail(motion)):
            motion = transferred_scene_text(motion, appearances) or motion
        parts.append({"performance_prompt": target or motion, "description_mode": "motion"})
    return performance_instruction(parts)


def _h3_shot_direction(scene, include_source_appearance, warnings):
    observations = [item for window in scene["windows"] for item in window["observations"]]
    modes = {item.get("description_mode") for item in observations}
    appearances = [item["appearance"] for item in observations if isinstance(item.get("appearance"), str)]
    original = scene["instruction"]
    keys = {item.get("target_image_key") for item in observations}
    if keys != {None}:
        if len(keys) != 1:
            raise ValueError("Keep the same target picture selection across a scene's windows.")
        key = keys.pop()
        # An empty key explicitly selects motion only, even when the render still is connected.
        if original != performance_instruction(observations):
            return TargetSceneDirection(original)
        neutral = transferred_scene_text(original, appearances) or original
        if not key:
            return TargetSceneDirection(_h3_paragraph([neutral]))
        motion = AnalyzedMotionDirection(_h3_paragraph([neutral]), observed_shot_camera(observations))
        composed = _target_shot_instruction(observations, appearances)
        return TargetSceneDirection(composed, key, motion)
    # SmartLLM records the task on each window. Keep full captions intact
    # and filter motion or unmarked shots, unless the caller overrides it.
    if include_source_appearance is None:
        include_source_appearance = modes == {"full"}
    if not include_source_appearance:
        direction = transferred_scene_text(original, appearances)
        if not direction:
            warnings.append(f"Scene {scene['scene_id']}: filtering left no usable direction. "
                            "The original prompt is available to edit.")
            return _h3_paragraph([original])
        if has_source_detail(direction):
            warnings.append(f"Scene {scene['scene_id']}: a source detail shares a phrase with a visible action. "
                            "The phrase was kept for manual editing.")
            return _h3_paragraph([direction])
        if "full" in modes:
            warnings.append(f"Scene {scene['scene_id']}: filtered a full description. Review the part for source appearance.")
        paragraph = _h3_paragraph([direction])
        if _h3_paragraph([original]) != performance_instruction(observations):
            return paragraph
        return AnalyzedMotionDirection(paragraph, observed_shot_camera(observations))
    if modes == {None}:
        appearance = _unique(value for value in appearances if value.strip().rstrip(".").casefold()
                             not in {"not visible", "not observed", "uncertain", "unknown", "none", "n/a"})
        return _h3_paragraph([*appearance, motion_only_text(original, appearances) or original])
    if "motion" in modes:
        warnings.append(f"Scene {scene['scene_id']}: motion analysis omits source appearance. "
                        "The saved prompt is available to edit.")
    return _h3_paragraph([original])


def h3_scene_part_inputs(bundle, performance_prompt="", include_source_appearance: bool | None = None,
                         *, review_warnings=None):
    validate_scene_analysis(bundle)
    if include_source_appearance is not None and not isinstance(include_source_appearance, bool):
        raise TypeError("Connect a Boolean to include_source_appearance or leave it disconnected for automatic selection.")
    scenes = bundle["scenes"]
    cuts = [scene["start_seconds"] for scene in scenes[1:]]
    frames = [round(value * H3_FPS) for value in cuts]
    # Match the audio planner's ceiling for the final partial output frame.
    total = math.ceil(bundle["source"]["duration_seconds"] * H3_FPS)
    if any(not 0 < value < total for value in frames) or len(set(frames)) != len(frames):
        raise ValueError("Detected cuts collide on H3's 24 FPS timeline; review scene sensitivity before planning")
    warnings = [] if review_warnings is None else review_warnings
    first, *instructions = [_h3_shot_direction(scene, include_source_appearance, warnings) for scene in scenes]
    boundaries = _scene_starts(scenes[1:], bundle["source"])
    times = SceneCutTimes(", ".join(t for t, _ in boundaries), (t for t, manual in boundaries if manual))
    return times, instructions, _h3_paragraph([performance_prompt or ""]), first


def scene_analysis_review_report(bundle, export_warnings=()):
    warnings = list(export_warnings)
    for scene in bundle["scenes"]:
        for window in scene["windows"]:
            for observation in window["observations"]:
                checked = validate_observation(json.dumps(observation), scene["scene_id"], window["window_id"])
                warnings.extend(f"Scene {scene['scene_id']} window {window['window_id']}: {warning}"
                                for warning in checked.get("review_warnings", []))
    warnings = _unique(warnings)
    if not warnings:
        return ""
    return (f"\nReview needed ({len(warnings)} warnings). Prompts are kept for copying and editing "
            "in the manual inputs.\n" + "\n".join(warnings))


def scene_analysis_directory():
    import folder_paths

    return Path(folder_paths.get_output_directory()) / "scene_analysis"


def selected_scene_analysis(file):
    if not file or file == "None":
        raise ValueError("Choose a saved scene analysis. Click Refresh analyses to update the file list.")
    if not isinstance(file, str) or Path(file).name != file or "\\" in file or not file.endswith(".json"):
        raise ValueError("Choose a JSON file in output/scene_analysis.")
    path = scene_analysis_directory() / file
    if path.is_symlink() or not path.is_file():
        raise ValueError("Scene analysis is unavailable. Click Refresh analyses and select an existing file.")
    return path


def scene_analysis_revision(path):
    info = path.stat()
    return info.st_mtime_ns, info.st_size, info.st_ino, info.st_ctime_ns


@lru_cache(maxsize=512)
def _is_scene_export(path, revision):
    # ComfyUI requests schemas repeatedly. Cache only the file type, never the scene text.
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, RecursionError):
        return False
    return (isinstance(value, dict) and value.get("format") == "eclipse_scene_analysis"
            and value.get("version") == 2 and isinstance(value.get("scenes"), list) and bool(value["scenes"]))


def available_scene_analyses():
    files = []
    for path in scene_analysis_directory().glob("*.json"):
        try:
            if path.is_symlink() or not path.is_file():
                continue
            revision = scene_analysis_revision(path)
            if _is_scene_export(path, revision):
                files.append((revision[0], path.name))
        except OSError:
            continue
    return [name for _, name in sorted(files, reverse=True)]


def save_scene_analysis(bundle, path=None):
    validate_scene_analysis(bundle)
    if path is not None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json_object(path, bundle)
        return str(path)

    directory = scene_analysis_directory()
    directory.mkdir(parents=True, exist_ok=True)
    # Reserve the name exclusively, then let the JSON store replace the empty file atomically.
    with tempfile.NamedTemporaryFile(dir=directory, prefix=run_name_prefix(), suffix=".json", delete=False) as handle:
        path = Path(handle.name)
    try:
        write_json_object(path, bundle)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return str(path)


def load_scene_analysis(path):
    # Export files are immutable snapshots, not mutable configuration stores.
    # Read-only media folders must not need a sibling lock directory to import.
    return validate_scene_analysis(json.loads(Path(path).read_text(encoding="utf-8")))
