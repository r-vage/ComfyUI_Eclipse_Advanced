# Explicit layouts for the remaining fixed-input utility panels.
# Values, bounds and processing stay owned by each operation's schema/engine.


def bar(key, label, choice=None, toggles=(), **options):
    return {"key": key, "label": label, "choice": choice, "toggles": list(toggles), **options}


def section(key, label, rows, **options):
    return {"key": key, "label": label, "rows": rows, **options}


LAYOUTS = {
    "image_timeline": {
        "bars": [bar("mode", "Transitions", "mode")],
        "labelled_choices": ["style", "blend_mode"],
        "sections": [
            section("video", "Video", [["width", "height"], ["fps", "duration"], ["fit"]]),
            section("transitions", "Manual transitions", [["manual_transition_times"]], when=["mode", "Manual"]),
            section("silence", "Quiet-gap alignment", [["transition_edge"], ["search_window_seconds"],
                                                      ["min_silence_duration", "resume_hold_duration"]], when=["mode", "Silence"]),
            section("blending", "Blending", [["blend_mode"], ["blend_duration"]]),
            section("style", "Global style", [["style"], ["style_strength", "style_period"]]),
        ],
        "when": {"blend_duration": ["blend_mode", {"not": "cut"}],
                 "style_strength": ["style", {"not": "off"}],
                 "style_period": {"all": [["style", {"not": "off"}], ["style", {"not": "cool_desaturated"}]]}},
        "result": {"index": 0, "label": "Timeline report"},
        "note": "IO Image Timeline supplies images, audio and overrides. Blend windows preserve the soundtrack's duration.",
    },
    "audio_align": {
        "bars": [bar("mode", "Mode", "mode", ["align_to_silence"])],
        "sections": [
            section("timing", "Timing", [["fps", "context_length"], ["overlap_frames"]]),
            section("targets", "Targets", [["manual_targets"], ["target_unit"], ["image_count"]]),
            section("silence", "Silence", [["search_window", "window_duration"]],
                    when={"any": [["mode", "auto_detect_pauses"], ["align_to_silence", True]]}),
        ],
        "when": {"manual_targets": ["mode", "align_manual_targets"], "target_unit": ["mode", "align_manual_targets"],
                 "image_count": ["mode", "auto_detect_pauses"], "align_to_silence": ["mode", "align_manual_targets"],
                 "search_window": {"all": [["mode", "align_manual_targets"], ["align_to_silence", True]]}},
        "overrides": ["fps", "context_length", "overlap_frames", "manual_targets", "image_count"],
        "result": {"index": 1, "label": "Report"},
    },
    "audio_loop": {"rows": [["duration", "fps"], ["context_length", "overlap_frames"]],
                   "overrides": ["duration", "fps", "context_length", "overlap_frames"],
                   "note": "Connected audio supplies the duration. Loop count excludes the initial generation."},
    "transcribe": {"bars": [bar("device", "Device", "device", ["stop"], run=True)], "rows": [["language"], ["word_timing"]],
                   "labelled_choices": ["word_timing"],
                   "result": {"index": 0, "label": "Transcript"}},
    "shot_slice": {"rows": [["start", "count"]], "overrides": ["start", "count"],
                   "note": "Start is zero-based within the plan; count 0 selects the remaining shots."},
    "frame_consistency": {
        "bars": [bar("include", "Include", toggles=["section_normalise", "hist_match", "luminance_normalise",
                                                     "temporal_smooth", "sharpen_recover"])],
        "sections": [section("reference", "Reference", [["reference_frame"]],
                             when={"any": [["hist_match", True], ["luminance_normalise", True]]}),
                     section("sections", "Section colour", [["window_size"]], when=["section_normalise", True]),
                     section("histogram", "Histogram", [["hist_strength"]], when=["hist_match", True]),
                     section("temporal", "Temporal smoothing", [["temporal_radius"]], when=["temporal_smooth", True]),
                     section("sharpen", "Sharpening", [["sharpen_base", "sharpen_ramp"]], when=["sharpen_recover", True])],
        "overrides": ["window_size", "reference_frame"],
    },
    "timeline_append": {"rows": [["crop_start", "keep_frames"], ["fps"]],
                        "overrides": ["crop_start", "keep_frames", "fps"]},
    "timeline_trim": {"rows": [["start", "count"]], "overrides": ["start", "count"]},
    "video_loop": {"rows": [["total_frames"], ["context_length", "overlap_frames"]],
                   "overrides": ["total_frames", "context_length", "overlap_frames"]},
    "keep_loop": {"rows": [["total_frames", "image_loop_count"], ["context_length", "overlap_frames"]],
                  "overrides": ["total_frames", "context_length", "overlap_frames", "image_loop_count"]},
    "trim_shortest": {"bars": [bar("mode", "Mode", "trim_mode")], "rows": [["fps"]], "overrides": ["fps"]},
    "video_upscale": {"rows": [["model_name"]],
                      "sections": [section("size", "Output size", [["resize_to"], ["resize_width", "resize_height"]]),
                                   section("processing", "Processing", [["device"], ["batch_size", "tile_size"]])],
                      "when": {"resize_width": ["resize_to", "custom"], "resize_height": ["resize_to", "custom"]},
                      "overrides": ["resize_width", "resize_height"], "refresh": ["model_name"],
                      "result": {"index": 1, "label": "Report"}},
    "wan_conditioning": {"rows": [["width", "height"], ["length", "motion_frame_count"], ["audio_start", "audio_scale"]],
                         "overrides": ["width", "height", "length", "motion_frame_count", "audio_start", "audio_scale"]},
}

LABELS = {
    "fps": "FPS", "source_fps": "Source FPS", "target_fps": "Target FPS", "context_length": "Context frames",
    "rife_model": "RIFE model", "rife_transition_frames": "Transition frames", "rife_fast_mode": "Fast mode",
    "rife_ensemble": "Ensemble", "rife_scale_factor": "RIFE scale", "bbox_fill": "Fill bounds",
    "contour_fill": "Fill contours", "section_normalise": "Section colour", "hist_match": "Histogram",
    "luminance_normalise": "Luminance", "temporal_smooth": "Temporal", "sharpen_recover": "Sharpen",
    "file_name_prefix": "Filename prefix", "align_to_silence": "Align silence", "hist_strength": "Strength",
    "String": "Text", "Regex": "Regex", "ReplaceWith": "Replacement", "model_name": "Model",
    "width_factor": "Columns", "height_factor": "Rows", "align_override": "Alignment",
    "search_window": "Search window (loops)", "window_duration": "Window (seconds)",
}

CHOICE_LABELS = {
    "off": "Off", "cool_desaturated": "Cool desaturated", "ghost_zoom": "Ghost zoom",
    "light_leak": "Flash / light leak", "block_glitch": "Block glitch", "zoom_blur": "Zoom blur",
    "dip_to_black": "Dip to black", "pulse_black": "Black pulses", "ghost_edit": "Ghost edit", "glitch_edit": "Glitch edit",
    "black_pulse_flash": "Black pulse flash",
    "whisper": "Whisper", "qwen3": "Qwen3", "qwen3_compare": "Qwen3 · compare only",
    "align_manual_targets": "Manual", "auto_detect_pauses": "Auto", "source": "Source", "new_images": "New",
    "both": "Both", "disable": "Off", "prefix": "Prefix", "postfix": "Suffix", "shortest": "Shortest",
    "video_to_audio": "Video to audio", "audio_to_video": "Audio to video", "auto": "Auto", "default": "Default", "cpu": "CPU",
    "shrink": "Crop", "grow": "Pad", "resize": "Resize", "start": "Start", "end": "End",
    "linear": "Linear", "pyramid": "Pyramid",
}
