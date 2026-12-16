"""Model-independent postprocessing for character edits."""

from comfy_api.latest import io

from ..core import CATEGORY
from ..core.image_snapback import image_snapback
from ..core.node_debug import debug_node


class RvImage_Snapback(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Image Snapback [Eclipse Advanced]",
            display_name="Image Snapback",
            category=CATEGORY.MAIN.value + CATEGORY.CHARACTER.value,
            description=(
                "Restore unchanged areas of an edited image from the original scene. "
                "Edits rounded down to a 32-pixel grid regain the original size. Other size mismatches pass through."
            ),
            inputs=[
                io.Image.Input("image", tooltip="Decoded edit or batch of variations of one scene."),
                io.Image.Input("reference", tooltip="Original scene before editing. The first image applies to every variation."),
                io.Mask.Input("mask", optional=True, tooltip="White keeps the edit even below the threshold. Black uses automatic detection."),
                io.Float.Input("change_threshold", default=15.0, min=0.0, max=255.0, step=0.5, advanced=True,
                               tooltip="Minimum blurred RGB difference on a 0–255 scale. Lower it to keep subtle edits. Zero keeps the entire edit."),
                io.Float.Input("blur", default=8.0, min=0.0, max=64.0, step=0.5, advanced=True,
                               tooltip="Gaussian sigma in pixels for smoothing the difference map before detection."),
                io.Float.Input("feather", default=60.0, min=0.0, max=512.0, step=1.0, advanced=True,
                               tooltip="Blend distance in pixels outside the detected area. Zero gives a hard edge."),
                io.Boolean.Input("shade_match", default=True, advanced=True,
                                 tooltip="Use the surrounding pixels to match the edit's brightness and color to the scene."),
            ],
            outputs=[io.Image.Output("image", tooltip="Restored image or batch with the edit's alpha channel preserved.")],
        )

    @classmethod
    @debug_node("ImageSnapback")
    def execute(cls, image, reference, change_threshold=15.0, blur=8.0, feather=60.0, shade_match=True, mask=None):
        return io.NodeOutput(image_snapback(image, reference, mask, change_threshold, blur, feather, shade_match))
