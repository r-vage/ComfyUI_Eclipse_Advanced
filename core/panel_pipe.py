"""Split one panel contract into typed Inputs, a settings panel and optional Outputs."""
from comfy_api.latest import io

from .keys import CATEGORY

_CATEGORY = CATEGORY.MAIN.value + CATEGORY.PIPE.value


class PipePanel:
    PIPE_TYPE: str
    PIPE_OPTIONAL = False
    PIPE_OUTPUT = True

    @classmethod
    def define_schema(cls):
        schema = cls.panel_fields()
        name = schema.display_name.removesuffix(" (Pipe)")
        schema.inputs = [
            io.Custom(cls.PIPE_TYPE + "_INPUTS").Input("pipe", optional=cls.PIPE_OPTIONAL,
                tooltip=f"Connect {name} Inputs. A missing value keeps the local setting."),
            schema.inputs[-1],
        ]
        # List-aware Inputs have already collected the complete list into one pipe.
        schema.is_input_list = False
        if cls.PIPE_OUTPUT:
            schema.outputs = [io.Custom(cls.PIPE_TYPE + "_OUTPUTS").Output("pipe",
                tooltip=f"Connect {name} Outputs to read the individual results.")]
        return schema

    @classmethod
    def pack(cls, result):
        if not cls.PIPE_OUTPUT:
            return result
        return io.NodeOutput(result.result, ui=result.ui)


class PanelInputs(io.ComfyNode):
    PANEL: type[PipePanel]

    @classmethod
    def define_schema(cls):
        fields = cls.PANEL.panel_fields()
        title = fields.display_name.removesuffix(" (Pipe)") + " Inputs"
        return io.Schema(
            node_id=f"{title} [Eclipse Advanced]", display_name=title, category=_CATEGORY,
            description=f"Connect to {fields.display_name}. Supplied values override its settings. "
                        "Unconnected inputs and None leave the local values in effect.",
            inputs=fields.inputs[:-1], is_input_list=fields.is_input_list,
            outputs=[io.Custom(cls.PANEL.PIPE_TYPE + "_INPUTS").Output("pipe")],
        )

    @classmethod
    def execute(cls, **inputs):
        return io.NodeOutput(inputs)


class PanelOutputs(io.ComfyNode):
    PANEL: type[PipePanel]

    @classmethod
    def define_schema(cls):
        fields = cls.PANEL.panel_fields()
        title = fields.display_name.removesuffix(" (Pipe)") + " Outputs"
        return io.Schema(
            node_id=f"{title} [Eclipse Advanced]", display_name=title, category=_CATEGORY,
            description=f"Read individual results from {fields.display_name}.",
            inputs=[io.Custom(cls.PANEL.PIPE_TYPE + "_OUTPUTS").Input("pipe")],
            outputs=fields.outputs,
        )

    @classmethod
    def execute(cls, pipe):
        return io.NodeOutput(*pipe)
