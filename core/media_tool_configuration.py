# System Audio Recorder configuration and validation.
import json

from .resolution_sizing import number, require_choice, require_fields, require_number
from .system_audio import SystemAudioError, _processing_config

WIDGET_TYPE = "ECLIPSE_ADVANCED_MEDIA_TOOL"
DEFAULTS = {"filename_prefix": "audio/system_recording", "format": "wav", "mp3_bitrate": "320 kbps",
            "output_device": "default", "strip_start_silence": True, "silence_threshold_db": -70.0}
NUMBERS = {"silence_threshold_db": number("Threshold (dBFS)", -70, -96, -20, .1)}
CHOICES = {"format": ["wav", "wav + mp3", "mp3"], "mp3_bitrate": ["128 kbps", "192 kbps", "256 kbps", "320 kbps"]}


def default_configuration():
    return {"version": 1, "kind": "recorder", "parameters": DEFAULTS.copy(), "recording_token": ""}


def editor_spec():
    return {"kind": "recorder", "title": "System Audio Recorder", "defaults": DEFAULTS, "numbers": NUMBERS,
            "choices": CHOICES, "toggles": {"strip_start_silence": "Trim silence"}}


def validate_configuration(raw):
    if not isinstance(raw, str) or len(raw) > 16384:
        raise ValueError("Configuration must be JSON text smaller than 16 KiB.")
    try:
        config = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise ValueError("Invalid configuration JSON.") from error
    require_fields(config, default_configuration())
    if type(config["version"]) is not int or config["version"] != 1 or config["kind"] != "recorder":
        raise ValueError("Expected version 1 System Audio Recorder configuration.")
    params = config["parameters"]
    require_fields(params, DEFAULTS, name="Parameters")
    for key, field in NUMBERS.items():
        require_number(params[key], field)
    for key, choices in CHOICES.items():
        require_choice(params[key], choices, key.replace("_", " ").capitalize())
    if type(params["strip_start_silence"]) is not bool:
        raise ValueError("strip_start_silence must be enabled or disabled.")
    for key, value, limit in (("Output device", params["output_device"], 128),
                              ("Recording token", config["recording_token"], 128)):
        if not isinstance(value, str) or len(value) > limit or "\0" in value:
            raise ValueError(f"Invalid {key.lower()}.")
    if not params["output_device"]:
        raise ValueError("Select an output device.")
    try:
        _processing_config(filename_prefix=params["filename_prefix"], output_format=params["format"],
                           bitrate=params["mp3_bitrate"], strip_start_silence=params["strip_start_silence"],
                           silence_threshold_db=params["silence_threshold_db"])
    except SystemAudioError as error:
        raise ValueError(str(error)) from error
    return config
