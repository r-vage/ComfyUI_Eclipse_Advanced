"""Conditioning and step nodes for segmented H3 rendering."""
from comfy_api.latest import io

from ..core.frame_timeline import TIMELINE_TYPE
from ..core.image_helpers import unwrap_value
from ..core.minimax_h3_panels import MiniMaxPanel, panel_schema
from ..core.minimax_h3_segment_plan import PLAN_KIND
from ..core.panel_pipe import PanelInputs, PanelOutputs


class RvVideo_MiniMaxH3SegmentedStepPanel(MiniMaxPanel):
    KIND = "segmented_step"
    PIPE_TYPE = "ECLIPSE_H3_AUDIO_STEP"

    @classmethod
    def panel_fields(cls):
        schema = panel_schema(cls.KIND, [
            io.Custom(PLAN_KIND).Input("plan"), io.Audio.Input("conditioning_audio", tooltip="Exactly the guide audio used by the planner."),
            io.Image.Input("image_batch"), io.Image.Input("previous_frames", optional=True),
            io.Custom(TIMELINE_TYPE).Input("timeline", optional=True, tooltip="Stored retained frames. Connect this or previous_frames; only requested continuity is read."),
        ], [io.Audio.Output("audio_slice"), io.Image.Output("continuity_clip"), io.Boolean.Output("has_continuity"),
            io.Image.Output("source_image"), io.Boolean.Output("has_start_guide"), io.Int.Output("start_guide_frame_index"),
            io.Image.Output("last_image"), io.Boolean.Output("has_last_image"), io.Int.Output("endpoint_frame_index"),
            io.Int.Output("render_frames"), io.Int.Output("crop_start_frames"), io.Int.Output("keep_frames"),
            io.Int.Output("prompt_index"), io.String.Output("conditioning_family"), io.String.Output("ref_image_size")])
        schema.inputs.insert(-1, io.Vae.Input("audio_vae", optional=True,
            tooltip="Connect the H3 audio VAE to fit audio_slice to its latent blocks while preserving the first sample. Leave open for the original-rate recording excerpt."))
        return schema


class RvPipe_H3AudioStepInputs(PanelInputs):
    PANEL = RvVideo_MiniMaxH3SegmentedStepPanel


class RvPipe_H3AudioStepOutputs(PanelOutputs):
    PANEL = RvVideo_MiniMaxH3SegmentedStepPanel


class RvVideo_MiniMaxH3SegmentedConditioningPanel(MiniMaxPanel):
    KIND = "segmented_conditioning"
    PIPE_TYPE = "ECLIPSE_H3_SEGMENT_CONDITIONING"
    PIPE_OUTPUT = False

    @classmethod
    def panel_fields(cls):
        schema = panel_schema(cls.KIND, [
            io.Clip.Input("clip"), io.Vae.Input("vae"),
            io.Image.Input("source_image", optional=True, tooltip="Required unless supplied by the step pipe."),
            io.Image.Input("last_image", optional=True),
            io.Custom(PLAN_KIND).Input("segment_plan", optional=True, tooltip="Connect the plan and task_index from Video Loop Start to use the reviewed scene prompt and any saved part edit."),
            io.Int.Input("task_index", optional=True, force_input=True, min=0, max=65535,
                         tooltip="Absolute render part index from Video Loop Start. Connect segment_plan to resolve this part."),
        ], [io.Conditioning.Output("positive")])
        schema.description = ("Encode the current H3 lip-sync part with its planned image guides and reviewed prompt. "
                              "A saved part edit takes priority for that render. Older plans can supply separate opening and later directions.")
        schema.inputs.insert(-1, io.String.Input("first_part_prompt", optional=True, force_input=True,
                             tooltip="Opening direction for plans that supply separate global and part text. Reviewed timelines already contain the opening prompt."))
        schema.inputs.insert(-1, io.Custom(RvVideo_MiniMaxH3SegmentedStepPanel.PIPE_TYPE + "_OUTPUTS").Input(
            "step", optional=True, extra_dict={"panelFields": sorted(_STEP_GUIDES)},
            tooltip="Audio Plan Step (Pipe) supplies the images, guide flags and frames, prompt index, "
            "conditioning family and reference size. Individual non-None inputs take priority."))
        return schema


class RvPipe_H3SegmentedConditioningInputs(PanelInputs):
    PANEL = RvVideo_MiniMaxH3SegmentedConditioningPanel

    @classmethod
    def execute(cls, step=None, **inputs):
        # This collector runs in list mode. Leave complete prompt lists and image batches intact.
        values = unwrap_value(step)
        if values is not None:
            fields = RvPipe_H3AudioStepOutputs.RETURN_NAMES
            for field, value in zip(fields, values, strict=True):
                if field in _STEP_GUIDES and unwrap_value(inputs.get(field)) is None:
                    inputs[field] = value
        if unwrap_value(inputs.get("source_image")) is None:
            raise ValueError("Connect source_image or a MiniMax H3 Audio Plan Step pipe.")
        return io.NodeOutput(inputs)


_STEP_GUIDES = frozenset({
    "source_image", "last_image", "has_start_guide", "start_guide_frame_index", "has_last_image",
    "endpoint_frame_index", "prompt_index", "conditioning_family", "ref_image_size",
})
