"""Separate early reference selection, timeline wiring and planning controls."""
from comfy_api.latest import io
from comfy_execution.graph_utils import GraphBuilder, is_link

from ..core import CATEGORY
from ..core.h3_guidance_template import load_template, template_revision
from ..core.image_helpers import flatten_images, unwrap_value
from ..core.loop import missing_input
from ..core.video_reference_range import RANGE_TYPE
from ..core.video_scene_transitions import TRANSITIONS_TYPE
from ..core.video_source_guidance import (
    AUDIO_MODELS,
    AUDIO_MODES,
    FINAL_SOUNDTRACK,
    GUIDANCE_TYPE,
    GUIDE_AUDIO,
    GUIDED_MODELS,
    H3_VIDEO,
    MODEL_AUDIO,
)
from ..core.video_timeline import (
    AUTO_SHOT_TIMINGS,
    DEFAULT_GAP_SEARCH_SECONDS,
    DURATIONS,
    GUIDES,
    IMAGE_ASSIGNMENTS,
    MAX_GROUP_SECONDS,
    MIN_GROUP_SECONDS,
    NATIVE_MODES,
    NATIVE_SOURCE_AUDIO,
    SHOT_MODES,
    TIMELINE_MODELS,
    TIMELINE_TYPE,
    WRITER_MODES,
    plan_timeline,
)
from ..core.video_timeline_audio import TRACKS_TYPE
from ..core.video_timeline_settings import (
    LOADER_PANEL,
    PRESET_FIELDS,
    SETTINGS_ID,
    SETTINGS_TYPE,
    loader_presets,
    loader_settings,
    preset_fingerprint,
)

_CATEGORY = CATEGORY.MAIN.value + CATEGORY.VIDEO_TIMELINE.value
_PIPE = "ECLIPSE_VIDEO_TIMELINE_INPUTS"
_SHARED = ("model", "duration_source", "seconds", "guidance", "image_assignment", "shot_mode", "writer_mode")


def _source_inputs():
    # Keep socket order identical on the pipe and its list-aware expansion.
    return [
        io.String.Input("scene_prompts", optional=True, force_input=True,
                        tooltip="One direction per scene in order, starting with scene 1. Connect the complete scene_prompts list from Scene Analysis to H3 here."),
        io.String.Input("global_prompt", optional=True, force_input=True, default="", multiline=True),
        io.String.Input("cut_times", optional=True, force_input=True, default="", tooltip="Comma-separated cut times in source seconds when using video, otherwise in output seconds."),
        io.Video.Input("reference_video", optional=True),
        io.Image.Input("images", optional=True),
        io.Audio.Input("timing_audio", optional=True, lazy=True, tooltip="Duration for Audio track length. Native H3 can also use this track for automatic quiet-gap timing when there is no final soundtrack."),
        io.Audio.Input("conditioning_audio", optional=True, lazy=True, tooltip="Native H3 with source audio locks this recording to each part. An empty track lets H3 generate audio. Lip-sync and source-guided H3/LTX also use this input for audio guidance."),
        io.Audio.Input("soundtrack", optional=True, lazy=True, tooltip="Final recording. A short excerpt repeats to fit. Generate model audio in Video Source Guidance uses the H3/LTX model's own sound."),
        io.Audio.Input("activity_audio", display_name="Activity audio", optional=True, lazy=True,
                       tooltip="Optional timing guide, such as isolated vocals aligned to the same excerpt. Used only for automatic quiet-gap timing. With this disconnected, lip-sync uses Conditioning track and Native H3 uses Final soundtrack or Duration track."),
        io.Custom(TRANSITIONS_TYPE).Input("transitions", optional=True, tooltip="Optional outgoing shot, prompt and picture settings from Video Transition to Next."),
        io.Custom(GUIDANCE_TYPE).Input("source_guidance", optional=True, lazy=True,
            tooltip="Video-to-video guide type, part duration and control adapters. Connect Video Source Guidance or use automatic defaults."),
    ]


def _controls(*, shared_only=False):
    for field in [
        io.Combo.Input("model", options=list(TIMELINE_MODELS)),
        io.Combo.Input("duration_source", options=list(DURATIONS)),
        io.Float.Input("seconds", default=5, min=-1, max=86400, step=0.1,
                       tooltip="With reference video, keep up to this many seconds per clip or in total. Use −1 for the available footage."),
        io.Combo.Input("guidance", options=list(GUIDES),
                       tooltip="Native H3 and H3 lip-sync use this image mode. InfiniteTalk uses one image per scene. For video-to-video choose the driving control on Video Source Guidance."),
        io.Int.Input("h3_capacity", default=362, min=124, max=362, step=17),
        io.Int.Input("wan_context", default=81, min=5, max=4097, step=4),
        io.Int.Input("wan_overlap", default=9, min=1, max=33,
                     tooltip="Motion frames carried into each WAN extension. An early cut uses a shorter available motion tail until enough frames have accumulated."),
        io.Float.Input("opening_warmup", default=0., min=0., max=10., step=.1,
                       tooltip="Hidden opening seconds for H3 endpoint guidance and H3 video to video. Video to video holds the opening source pose until the visible footage starts."),
        io.Float.Input("warmup", default=0., min=0., max=10., step=.1,
                       tooltip="Hidden seconds for later H3 renders or WAN scene transitions. H3 video to video carries the preceding motion across technical splits and holds the incoming pose at a new shot."),
        io.Int.Input("skip_tail_frames", default=0, min=0, max=4096,
                     tooltip="Skip a final technical continuation retaining at most this many visible frames. Zero preserves full duration."),
        io.Combo.Input("image_assignment", optional=True, options=list(IMAGE_ASSIGNMENTS), default=IMAGE_ASSIGNMENTS[0],
                       tooltip="Per source clip keeps one picture through each clip. In order and Cycle advance at each scene. Equal time uses the nearest available cuts to divide the duration between pictures, including automatically detected cuts. At manual cuts only advances at entered times and holds the last picture. H3 First and last pairs consecutive scene images."),
        io.Combo.Input("shot_mode", display_name="H3 shot mode", optional=True, options=list(SHOT_MODES), default=SHOT_MODES[0],
                       tooltip="Separate at cuts starts a render at each cut. Group timed shots combines shots up to the max group duration and available render capacity. Image changes and playlist joins start a new group. H3 interprets internal cut times. WAN uses its own transitions."),
        io.Float.Input("max_group_seconds", display_name="Max group duration (s)", optional=True,
                       default=MAX_GROUP_SECONDS, min=MIN_GROUP_SECONDS, max=MAX_GROUP_SECONDS, step=0.01,
                       tooltip="Group timed shots only. Maximum visible seconds per H3 render, rounded down to whole frames at 24 FPS. Groups end at cuts when possible. A longer shot continues with its own prompt. Hidden warmup and padding use render capacity separately."),
        io.Combo.Input("automatic_shot_timing", display_name="Automatic shot timing", optional=True,
                       options=list(AUTO_SHOT_TIMINGS), default=AUTO_SHOT_TIMINGS[0],
                       tooltip="Without a reference video or explicit cuts, keep evenly spaced shots, or switch at the start of a quiet gap or when activity resumes. Unmatched switches keep their even target. Connect isolated vocals to Activity audio to follow pauses in singing."),
        io.Float.Input("quiet_search_seconds", display_name="Quiet-gap search (s)", optional=True,
                       default=DEFAULT_GAP_SEARCH_SECONDS, min=0, max=30, step=0.1,
                       tooltip="Seconds on either side of each automatic target to search. A gap needs at least 0.5 s of low activity and 0.2 s of resumed activity."),
        io.Combo.Input("writer_mode", display_name="Scene writer output", optional=True, options=list(WRITER_MODES), default=WRITER_MODES[0],
                       tooltip="Add target appearance pairs each still's appearance with the motion and cuts already planned. Use Appearance Description in Smart LM. Model default writes complete shots for Native H3, H3 lip-sync and WAN InfiniteTalk. Video-to-video always adds target appearance."),
    ]:
        if shared_only and field.id not in _SHARED:
            continue
        field.socketless = True
        if not shared_only and field.id in _SHARED:
            field.display_name = "Local " + (field.display_name or field.id.replace("_", " ")).lower()
            field.tooltip = ("Video Timeline Settings overrides this local value when connected. "
                             + (field.tooltip or "")).strip()
        yield field


class RvVideo_TimelineSettings(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        presets = loader_presets()
        return io.Schema(
            node_id=SETTINGS_ID, display_name="Video Timeline Settings",
            category=_CATEGORY,
            description="Choose the render path and duration before loading footage. Connect settings to Video Timeline Inputs and reference_range to Load Video.",
            inputs=[*_controls(shared_only=True),
                    io.Combo.Input("guided_audio", options=list(AUDIO_MODES), socketless=True,
                                   tooltip="Audio mode for H3 and LTX video to video. WAN VACE and SCAIL use Final soundtrack."),
                    *[io.Combo.Input(name, display_name="Loader preset", options=presets, default=LOADER_PANEL,
                                     optional=True, socketless=True, extra_dict={"timelineFamily": family},
                                     tooltip=f"Smart Model Loader template for {family}. (inherit) keeps the shared loader panel.")
                      for family, name in PRESET_FIELDS.items()],
                    io.Boolean.Input("prepare", optional=True, force_input=True,
                                     tooltip="Connect Video Run Storage's prepare output to skip guide previews on saved runs."),
                    io.String.Input("saved_model", optional=True, force_input=True, lazy=True,
                                    tooltip="Use Load Video Run's model_family for the loader preset on Resume and Update.")],
            outputs=[io.Custom(SETTINGS_TYPE).Output("settings"),
                     io.Custom(RANGE_TYPE).Output("reference_range"),
                     io.Combo.Output("audio_mode", options=list(AUDIO_MODES),
                                     tooltip="Connect to Audio mode on Video Source Guidance."),
                     io.Custom("SML2_LOADER_SETTINGS").Output("loader_settings",
                                     tooltip="Connect to pipe_opt on the shared Smart Model Loader."),
                     io.Boolean.Output("prepare_guides",
                                     tooltip="Enable guide processing on new video-to-video runs only.")],
        )

    @classmethod
    def validate_inputs(cls, preset_native=LOADER_PANEL, preset_source_audio=LOADER_PANEL,
                        preset_lipsync=LOADER_PANEL, preset_infinitetalk=LOADER_PANEL,
                        preset_h3_video=LOADER_PANEL, preset_ltx=LOADER_PANEL,
                        preset_vace=LOADER_PANEL, preset_scail=LOADER_PANEL):
        # Override combo membership only for remembered presets. The effective
        # family can depend on a lazy saved run, so check its file in execute.
        choices = (preset_native, preset_source_audio, preset_lipsync, preset_infinitetalk,
                   preset_h3_video, preset_ltx, preset_vace, preset_scail)
        if any(value is not None and not isinstance(value, str) for value in choices):
            return "Loader presets must be names."
        return True

    @classmethod
    def fingerprint_inputs(cls, model, prepare=True, saved_model=None, **controls):
        return preset_fingerprint(model, prepare, saved_model, controls)

    @classmethod
    def check_lazy_status(cls, prepare=True, saved_model=None, **_):
        return ["saved_model"] if not prepare and saved_model is None else []

    @classmethod
    def execute(cls, model, duration_source, seconds, guided_audio=FINAL_SOUNDTRACK,
                prepare=True, saved_model=None, **controls):
        selection = {"duration_source": duration_source, "seconds": seconds}
        settings = {"model": model, **selection, **{k: v for k, v in controls.items() if k in _SHARED}}
        family = model if prepare else saved_model
        return io.NodeOutput(settings, selection, guided_audio if model in AUDIO_MODELS else FINAL_SOUNDTRACK,
                             loader_settings(family, controls), bool(prepare and model in GUIDED_MODELS))


class RvVideo_TimelineInputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        sources = _source_inputs()
        for field in sources:
            # Resolve links only after merging the settings and local controls.
            field.rawLink = True
            field.lazy = True
        return io.Schema(
            node_id="Video Timeline Inputs [Eclipse Advanced]", display_name="Video Timeline Inputs",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value,
            description="Collect scene lists, reference footage, tracks and optional settings for one timeline.",
            inputs=[io.Custom(SETTINGS_TYPE).Input("settings", optional=True), *sources,
                    io.Custom(TRACKS_TYPE).Input("tracks", optional=True,
                        tooltip="Audio Tracks fills unconnected track inputs. Send vocals isolated from its master to Activity audio.")],
            outputs=[io.Custom(_PIPE).Output("pipe")],
        )

    @classmethod
    def fingerprint_inputs(cls, **sources):
        # ComfyUI normally caches equivalent upstream nodes by value. These
        # deferred links must also follow a rewired node's actual graph ID.
        return {key: link for key, link in sources.items() if is_link(link)}

    @classmethod
    def execute(cls, settings=None, tracks=None, **sources):
        for name, link in (tracks or {}).items():
            resolved = link if link is not None else sources.get("activity_audio")
            if resolved is not None:
                sources.setdefault(name, resolved)
        return io.NodeOutput({**(settings or {}), **sources})


class RvVideo_TimelinePipePlanner(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Video Timeline Planner (Pipe) [Eclipse Advanced]", display_name="Video Timeline Planner (Pipe)",
            category=_CATEGORY, enable_expand=True,
            description="Plan one timeline. Connected Settings control the render path, duration, guidance, image assignment, shot mode and writer. Without Settings use the local widgets.",
            inputs=[io.Custom(_PIPE).Input("pipe"), *_controls()],
            outputs=[io.Custom(TIMELINE_TYPE).Output("timeline")],
        )

    @classmethod
    def fingerprint_inputs(cls, **_):
        # Connected settings can select Ref2VA independently of the local model.
        return template_revision(load_template())

    @classmethod
    def execute(cls, pipe, **controls):
        graph = GraphBuilder()
        sources = dict(pipe)
        for key in _SHARED:
            if key in sources:
                controls[key] = sources.pop(key)
        resolver = graph.node(RvVideo_TimelineResolve.GET_SCHEMA().node_id, settings=controls, **sources)
        return io.NodeOutput(resolver.out(0), expand=graph.finalize())


class RvVideo_TimelineResolve(io.ComfyNode):
    """Internal expansion. ComfyUI must see individual links to request audio and guides lazily."""

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Video Timeline Resolve [Eclipse Advanced]", display_name="Video Timeline Resolve",
            category=_CATEGORY, is_input_list=True, is_dev_only=True,
            inputs=[io.Custom(SETTINGS_TYPE).Input("settings"), *_source_inputs()],
            outputs=[io.Custom(TIMELINE_TYPE).Output("timeline")],
            hidden=[io.Hidden.dynprompt, io.Hidden.unique_id],
        )

    @classmethod
    def fingerprint_inputs(cls, settings=None, **_):
        if missing_input(settings) or unwrap_value(settings)["model"] == H3_VIDEO:
            return template_revision(load_template())
        return None

    @classmethod
    def check_lazy_status(cls, settings, timing_audio=None, conditioning_audio=None,
                          reference_video=None, cut_times=None, soundtrack=None, scene_prompts=None,
                          images=None, activity_audio=None, source_guidance=None, **_):
        requested = []
        # ComfyUI passes (None,) for a pending link on a list-input node.
        options = unwrap_value(settings)
        family = options["model"]
        connected = cls.hidden.dynprompt.get_node(cls.hidden.unique_id)["inputs"]
        if (family in GUIDED_MODELS and "source_guidance" in connected and missing_input(source_guidance)
                and not isinstance(source_guidance, list)):
            # Its audio mode determines which upstream recordings are actually required.
            return ["source_guidance"]
        native = family in NATIVE_MODES or family in GUIDED_MODELS
        audio_mode = (unwrap_value(source_guidance).get("audio_mode")
                      if family in AUDIO_MODELS and not missing_input(source_guidance) else None)
        gap_timing = (options.get("automatic_shot_timing", AUTO_SHOT_TIMINGS[0]) != AUTO_SHOT_TIMINGS[0]
                      and options.get("quiet_search_seconds", DEFAULT_GAP_SEARCH_SECONDS) > 0
                      and missing_input(reference_video) and (missing_input(cut_times) or not unwrap_value(cut_times, "").strip())
                      and (len(scene_prompts or ()) > 1 or len(flatten_images(images)) > 1))
        pending_soundtrack = ("soundtrack" in connected and missing_input(soundtrack) and not isinstance(soundtrack, list)
                              and audio_mode != MODEL_AUDIO)
        if pending_soundtrack:
            requested.append("soundtrack")
        pending_stem = ("activity_audio" in connected and missing_input(activity_audio)
                        and not isinstance(activity_audio, list))
        if gap_timing and pending_stem:
            requested.append("activity_audio")
        use_timing_track = (gap_timing and native and not pending_stem and not pending_soundtrack
                            and missing_input(activity_audio) and missing_input(soundtrack))
        if (missing_input(timing_audio) and not isinstance(timing_audio, list)
                and (options["duration_source"] == DURATIONS[1] or use_timing_track)):
            requested.append("timing_audio")
        if ((not native or audio_mode == GUIDE_AUDIO or family == NATIVE_SOURCE_AUDIO)
                and missing_input(conditioning_audio) and not isinstance(conditioning_audio, list)):
            requested.append("conditioning_audio")
        return [name for name in requested if name in connected]

    @classmethod
    def execute(cls, settings, scene_prompts=None, images=None, **sources):
        timeline = plan_timeline(**unwrap_value(settings), **{k: unwrap_value(v) for k, v in sources.items()},
                                 scene_prompts=[] if missing_input(scene_prompts) else scene_prompts, images=images)
        return io.NodeOutput(timeline)


class RvVideo_TimelineOutputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Video Timeline Outputs [Eclipse Advanced]", display_name="Video Timeline Outputs",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value, is_input_list=True,
            description="Read the planned scenes, timing, tracks and matched SmartLLM writer lists from one timeline.",
            inputs=[io.Custom(TIMELINE_TYPE).Input("timeline"),
                    io.Custom("SMARTLLM_APPEARANCE").Input("appearance", optional=True,
                        tooltip="Skip already described targets. Also connect these results to Generation Prompts.")],
            outputs=[
                io.Custom(TIMELINE_TYPE).Output("timeline"),
                io.String.Output("scene_prompts", is_output_list=True,
                                 tooltip="Initial generation text per scene or H3 shot group, in review order."),
                io.Image.Output("scene_images", is_output_list=True, tooltip="One assigned image per original shot, paired with description_prompts."),
                io.String.Output("report"),
                io.Int.Output("total_frames"),
                io.Float.Output("fps"),
                io.Float.Output("duration"),
                io.String.Output("model_family", tooltip="Selected render family for shared model settings."),
                io.String.Output("description_prompts", is_output_list=True,
                                 tooltip="Scene-only requests for the optional prompt writer. Global direction is applied at final prompt review."),
                io.Audio.Output("soundtrack"), io.Audio.Output("conditioning_audio"),
                io.Image.Output("writer_images", is_output_list=True),
                io.String.Output("writer_prompts", is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, timeline, appearance=None):
        timeline = unwrap_value(timeline)
        values = timeline.planner_outputs()
        writer = timeline.writer_inputs(values[2], values[8], appearance)
        return io.NodeOutput(*values, timeline.soundtrack, timeline.guide, *writer)
