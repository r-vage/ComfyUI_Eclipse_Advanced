"""Public Smart Model Loader settings for each timeline family."""
from math import isnan

from .video_source_guidance import H3_VIDEO, LTX_VIDEO, SCAIL, VACE
from .video_timeline import MODELS, NATIVE_SOURCE_AUDIO

SETTINGS_ID = "Video Timeline Settings [Eclipse Advanced]"
SETTINGS_TYPE = "ECLIPSE_VIDEO_TIMELINE_SETTINGS"
LOADER_PANEL = "(inherit)"
PRESET_FIELDS = {
    MODELS[0]: "preset_native",
    NATIVE_SOURCE_AUDIO: "preset_source_audio",
    MODELS[1]: "preset_lipsync",
    MODELS[2]: "preset_infinitetalk",
    H3_VIDEO: "preset_h3_video",
    LTX_VIDEO: "preset_ltx",
    VACE: "preset_vace",
    SCAIL: "preset_scail",
}


def _loader_provider():
    """Use the registered settings node without importing the optional pack."""
    import nodes

    return nodes.NODE_CLASS_MAPPINGS.get("Smart Model Loader Settings [SML2]")


def loader_presets():
    provider = _loader_provider()
    if provider is None:
        return [LOADER_PANEL]
    template = provider.INPUT_TYPES()["required"]["template"]
    return list(template[1]["options"])


def selected_preset(family, values):
    return values.get(PRESET_FIELDS.get(family), LOADER_PANEL)


def preset_fingerprint(model, prepare, saved_model, values):
    # ComfyUI supplies None for linked inputs during cache lookup. A saved run
    # can select any family until its model is known. Never pull the run here.
    families = (model,) if prepare else (saved_model,)
    if prepare is None:
        families = (model, saved_model)
    if None in families:
        families = PRESET_FIELDS
    presets = {selected_preset(family, values) for family in families}
    presets.discard(LOADER_PANEL)
    if None in presets:
        return float("nan")  # The preset name itself is connected and unresolved.
    if not presets or (provider := _loader_provider()) is None:
        return {}
    revisions = {}
    for preset in sorted(presets):
        revision = provider.fingerprint_inputs(template=preset)
        # A missing candidate must not invalidate every queue. The selected
        # preset is checked separately once prepare and saved_model resolve.
        revisions[preset] = None if isinstance(revision, float) and isnan(revision) else revision
    return revisions


def loader_settings(family, values):
    preset = selected_preset(family, values)
    parameters = {}
    if preset != LOADER_PANEL:
        parameters["template"] = preset
        provider = _loader_provider()
        if provider is not None:
            valid = provider.validate_inputs(template=preset)
            if valid is not True:
                raise ValueError(f"Check the {family} loader preset {preset!r}. {valid}")
    return {"version": 1, "kind": "smart", "parameters": parameters}
