"""Plan, review and dispatch a single disk-backed video render loop."""
from comfy_api.latest import io

from ..core import CATEGORY
from ..core.image_helpers import unwrap_value
from ..core.loop import missing_input
from ..core.minimax_h3_clips import CLIP_PLAN_TYPE, clip_at, clip_conditioning
from ..core.minimax_h3_prompts import segment_prompt
from ..core.video_timeline import MODEL_BRANCH, TIMELINE_TYPE, model_path
from ..core.video_timeline_audio import (
    MASTER_SOURCES,
    TRACK_NAMES,
    TRACK_SOURCES,
    TRACKS_TYPE,
    audio_dependencies,
    select_audio,
)
from ..core.wan_timeline import WAN_KIND, resolve_wan_part, wan_motion_frames, wan_parts

_CATEGORY = CATEGORY.MAIN.value + CATEGORY.VIDEO_TIMELINE.value


def _optional_prompts(values):
    # A bypassed socket can produce [None]. An active writer returning [] still
    # needs the usual prompt-count diagnostic.
    return None if missing_input(values) else values


class RvVideo_TimelineAudio(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Video Timeline Audio [Eclipse Advanced]", display_name="Video Timeline Audio",
            category=CATEGORY.MAIN.value + CATEGORY.AUDIO.value, inputs=[io.Combo.Input("source", options=[
                "Recording or video", "Recording", "Reference video", "Isolated vocals", "None", "Use master"],
                tooltip="Choose a source or follow another Video Timeline Audio node connected to master."),
                io.Audio.Input("recording", optional=True, lazy=True), io.Video.Input("video", optional=True, lazy=True),
                io.Audio.Input("vocals", optional=True, lazy=True),
                io.Audio.Input("master", optional=True, lazy=True)], outputs=[io.Audio.Output("audio")],
                hidden=[io.Hidden.dynprompt, io.Hidden.unique_id, io.Hidden.execution_list])

    @classmethod
    def check_lazy_status(cls, source, **values):
        return audio_dependencies((source,), values, cls.hidden)

    @classmethod
    def execute(cls, source, recording=None, video=None, vocals=None, master=None):
        return io.NodeOutput(*select_audio((source,), recording, video, vocals, master))


class RvVideo_TimelineAudioTracks(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Video Timeline Audio Tracks [Eclipse Advanced]", display_name="Video Timeline Audio Tracks",
            category=CATEGORY.MAIN.value + CATEGORY.AUDIO.value,
            description="Choose one master for lyrics and vocal isolation. Each of the other tracks can inherit or select its own source.",
            inputs=[io.Combo.Input("master", options=list(MASTER_SOURCES), default=MASTER_SOURCES[0], socketless=True),
                    *[io.Combo.Input(name, display_name=label, options=list(TRACK_SOURCES), default="Inherit", socketless=True)
                      for name, label in zip(TRACK_NAMES, ("Duration", "Conditioning", "Soundtrack"), strict=True)],
                    io.Audio.Input("recording", optional=True, lazy=True),
                    io.Video.Input("video", optional=True, lazy=True),
                    io.Audio.Input("vocals", optional=True, lazy=True,
                        tooltip="Already isolated vocals. When isolating this node's master, send the result to Activity audio on Video Timeline Inputs instead.")],
            outputs=[io.Audio.Output("master"), *[io.Audio.Output(name) for name in TRACK_NAMES],
                     io.Custom(TRACKS_TYPE).Output("tracks",
                        tooltip="Connect to Video Timeline Inputs to route all three tracks and use downstream vocal isolation.")],
            hidden=[io.Hidden.dynprompt, io.Hidden.unique_id, io.Hidden.execution_list],
        )

    @classmethod
    def check_lazy_status(cls, master, timing_audio, conditioning_audio, soundtrack, **values):
        return audio_dependencies((master, timing_audio, conditioning_audio, soundtrack), values, cls.hidden)

    @classmethod
    def execute(cls, master="Recording or video", timing_audio="Inherit", conditioning_audio="Inherit",
                soundtrack="Inherit", recording=None, video=None, vocals=None):
        sources = tuple(master if choice == "Inherit" else choice
                        for choice in (timing_audio, conditioning_audio, soundtrack))
        audio = select_audio((master, *sources), recording, video, vocals)
        # Demucs consumes master. Resolve its result at the planner's inputs so
        # the graph never contains an edge from Demucs back to its own source.
        routes = {name: None if source == "Isolated vocals" and vocals is None else [cls.hidden.unique_id, index]
                  for index, (name, source) in enumerate(zip(TRACK_NAMES, sources, strict=True), 1)}
        return io.NodeOutput(*audio, routes)


class RvVideo_TimelineGenerationPrompts(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Video Timeline Generation Prompts [Eclipse Advanced]", display_name="Video Timeline Generation Prompts",
            category=_CATEGORY, is_input_list=True,
            inputs=[
                io.Custom(TIMELINE_TYPE).Input("timeline"),
                io.String.Input("descriptions", optional=True, force_input=True,
                                tooltip="One text per planned shot, in display order. Set Story clips to 1 on a SmartLLM writer after the planner. Leave disconnected to use the original scene directions."),
                io.String.Input("sound_description", optional=True, force_input=True,
                                tooltip="Native H3 and H3 video to video. Enter ambient sound as plain text, or use overall_soundscape: and non_diegetic_music: on separate lines. Each filled section overrides the corresponding scene audio after the visuals."),
                io.String.Input("writer_results", optional=True, force_input=True, lazy=True,
                                tooltip="From Video Timeline Writer Inputs via Smart LM. With Add target appearance or video-to-video, each picture description accompanies its planned shots. A full scene writer supplies one replacement per shot."),
                io.Custom("SMARTLLM_APPEARANCE").Input("appearance", optional=True, lazy=True,
                    tooltip="Use matching reference traits after image assignment. Requests writer_results only for missing pictures."),
            ],
            outputs=[io.String.Output("prompts", is_output_list=True)],
            description="Place the global direction before the scene action. Native H3 preserves the writer's visual heading and shot cue when present. A plain single shot stays in prose. Soundscape and music follow the visuals. Grouped H3 lip-sync condenses long generated motion descriptions and cues vocal articulation in each performance shot. Its soundscape is N/A.")

    @classmethod
    def check_lazy_status(cls, timeline, descriptions=None, **inputs):
        # A pending link on a list-input node is (None,). A resolved, muted writer can return [None].
        draft = unwrap_value(timeline)
        if draft.uses_appearance_writer:
            if not draft.target_image_indices:
                return []
            appearance = inputs.get("appearance", ())
            if missing_input(appearance) and not isinstance(appearance, list):
                return ["appearance"]
            if appearance and len(draft.matched_appearance(appearance)) == len(draft.target_image_indices):
                return []
        pending = inputs.get("writer_results", ())
        if not missing_input(pending) or isinstance(pending, list):
            return []
        if not draft.uses_appearance_writer and _optional_prompts(descriptions) is not None:
            return []
        return ["writer_results"]

    @classmethod
    def execute(cls, timeline, descriptions=None, sound_description=None, writer_results=None, appearance=None):
        return io.NodeOutput(unwrap_value(timeline).generation_prompts(
            _optional_prompts(descriptions), sound_description=unwrap_value(sound_description) or "",
            writer_results=_optional_prompts(writer_results), appearance=appearance))


class RvVideo_TimelineIO(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Video Timeline I/O [Eclipse Advanced]", display_name="Video Timeline I/O",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value, is_input_list=True,
            inputs=[io.Custom(TIMELINE_TYPE).Input("timeline"), io.String.Input("reviewed_prompts", force_input=True),
                    io.AnyType.Input("timing_review", optional=True,
                                     tooltip="Wait for the enabled transcript timing preview before starting a new run.")],
            outputs=[io.Custom(TIMELINE_TYPE).Output("timeline"), io.Audio.Output("soundtrack"),
                     io.Audio.Output("conditioning_audio")])

    @classmethod
    def execute(cls, timeline, reviewed_prompts, timing_review=None):
        reviewed = unwrap_value(timeline).reviewed(reviewed_prompts)
        return io.NodeOutput(reviewed, reviewed.soundtrack, reviewed.guide)


class RvVideo_TimelineSelect(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Video Timeline Select [Eclipse Advanced]", display_name="Video Timeline Select",
            category=_CATEGORY, description="Request only the branch selected by the current or restored render plan.",
            inputs=[io.AnyType.Input("plan", tooltip="Resolved render plan or model_family from Video Timeline Outputs or Load Video Run."), *[io.AnyType.Input(k, optional=True, lazy=True)
                                               for k in ("native", "segmented", "wan", "guided")]],
            outputs=[io.AnyType.Output("value")], hidden=[io.Hidden.dynprompt, io.Hidden.unique_id])

    @classmethod
    def check_lazy_status(cls, plan, **values):
        key = MODEL_BRANCH[model_path(plan)]
        connected = cls.hidden.dynprompt.get_node(cls.hidden.unique_id)["inputs"]
        if key not in connected:
            raise ValueError(f"Connect or enable the {model_path(plan)} input of Video Timeline Select.")
        return [key] if values.get(key) is None else []

    @classmethod
    def execute(cls, plan, native=None, segmented=None, wan=None, guided=None):
        branches = {"native": native, "segmented": segmented, "wan": wan, "guided": guided}
        return io.NodeOutput(branches[MODEL_BRANCH[model_path(plan)]])


class RvVideo_TimelineNativeConditioning(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Video Timeline Native Conditioning [Eclipse Advanced]",
            display_name="Video Timeline Native Conditioning", category=CATEGORY.MAIN.value + CATEGORY.MINIMAX.value,
            inputs=[io.Custom(CLIP_PLAN_TYPE).Input("plan"), io.Int.Input("index", force_input=True),
                    io.Clip.Input("clip"), io.Vae.Input("vae"), io.Int.Input("width", force_input=True),
                    io.Int.Input("height", force_input=True), io.Image.Input("images", optional=True),
                    io.Video.Input("previous", optional=True, tooltip="The retained parts supply motion and generated sound for a continued shot."),
                    io.Vae.Input("audio_vae", optional=True, tooltip="Encodes the conditioning track for Native H3 with source audio. Also carries generated sound across a motion-guided join when no soundtrack or guide is selected."),
                    io.AnyType.Input("reference_mode", optional=True)],
            outputs=[io.Conditioning.Output("positive"), io.Latent.Output("latent"),
                     io.Int.Output("keep_frames"), io.Int.Output("crop_start")])

    @classmethod
    def execute(cls, plan, index, clip, vae, width, height, images=None, previous=None,
                audio_vae=None, reference_mode="first_and_last"):
        positive, latent, keep, _ = clip_conditioning(plan, index, clip, vae, width, height, 0,
                                                     reference_mode, images, audio_vae, previous)
        return io.NodeOutput(positive, latent, keep, clip_at(plan, index).crop_start)


class RvVideo_TimelineWanStep(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Video Timeline WAN Step [Eclipse Advanced]", display_name="Video Timeline WAN Step",
            category=CATEGORY.MAIN.value + CATEGORY.VIDEO_WAN.value,
            inputs=[io.Custom(WAN_KIND).Input("plan"), io.Int.Input("index", force_input=True),
                    io.Image.Input("images"), io.AnyType.Input("previous", optional=True),
                    io.Combo.Input("blend_mode", options=["linear", "pyramid"])],
            outputs=[io.Image.Output("start_image"), io.Image.Output("motion_tail"), io.Int.Output("keep_frames"),
                     io.Int.Output("crop_start"), io.Int.Output("audio_start"), io.Int.Output("context_length"),
                     io.Int.Output("motion_frame_count"), io.String.Output("prompt")])

    @classmethod
    def execute(cls, plan, index, images, previous=None, blend_mode="linear"):
        step = resolve_wan_part(plan, index, images, previous, blend_mode)
        part = wan_parts(plan)[index]
        motion_frames = wan_motion_frames(part["start_frame"], plan["overlap_frames"])
        return io.NodeOutput(*step, plan["context_length"], motion_frames,
                             segment_prompt("", part["image_index"], plan=plan, task=part))
