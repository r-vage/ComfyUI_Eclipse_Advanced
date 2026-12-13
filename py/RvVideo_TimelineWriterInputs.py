"""Route the timeline's assigned pictures and scene requests to its optional writer."""
from comfy_api.latest import io

from ..core import CATEGORY
from ..core.image_helpers import unwrap_value
from ..core.video_timeline import TIMELINE_TYPE


class RvVideo_TimelineWriterInputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Video Timeline Writer Inputs [Eclipse Advanced]", display_name="Video Timeline Writer Inputs",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value, is_input_list=True,
            inputs=[
                io.Custom(TIMELINE_TYPE).Input("timeline"),
                io.Image.Input("scene_images", optional=True),
                io.String.Input("description_prompts", optional=True, force_input=True),
                io.Custom("SMARTLLM_APPEARANCE").Input("appearance", optional=True,
                    tooltip="Skip already described target pictures. Connect this same result to Generation Prompts."),
            ],
            outputs=[io.Image.Output("images", is_output_list=True), io.String.Output("user_prompt", is_output_list=True)],
            description="Add target appearance sends each assigned still once to the Appearance Description task. Full scene writing sends a picture and local direction per shot. Choose Scene writer output on Video Timeline Settings and the matching task on Smart LM Loader.",
        )

    @classmethod
    def execute(cls, timeline, scene_images=None, description_prompts=None, appearance=None):
        return io.NodeOutput(*unwrap_value(timeline).writer_inputs(scene_images, description_prompts, appearance))
