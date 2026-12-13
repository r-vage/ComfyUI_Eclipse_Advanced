"""Reference image inputs for H3 descriptions."""
from comfy_api.latest import io

from ..core import CATEGORY
from ..core.image_helpers import flatten_images, unwrap_value


class RvVideo_H3ImageInputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="H3 Image Inputs [Eclipse Advanced]", display_name="H3 Image Inputs",
            category=CATEGORY.MAIN.value + CATEGORY.MINIMAX.value,
            is_input_list=True,
            inputs=[io.Boolean.Input("require_images", default=False,
                                     tooltip="Enable before image description to report missing images clearly."),
                    io.Image.Input("images", optional=True)],
            outputs=[io.Image.Output("images", is_output_list=True), io.Boolean.Output("has_images"),
                     io.Boolean.Output("include_source_appearance",
                                       tooltip="Optional override for Scene Analysis to H3. False when images are supplied, true otherwise. Leave disconnected to follow the recorded task.")])

    @classmethod
    def execute(cls, require_images=False, images=None):
        frames = flatten_images(images)
        if unwrap_value(require_images) and not frames:
            raise ValueError("Image description is enabled: load an image and enable the Images group.")
        return io.NodeOutput(frames, bool(frames), not frames)
