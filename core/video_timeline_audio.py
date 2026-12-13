"""Recording priority and independent selections for timeline audio."""

TRACKS_TYPE = "ECLIPSE_VIDEO_AUDIO_TRACKS"
MASTER_SOURCES = ("Recording or video", "Recording", "Reference video", "None")
TRACK_SOURCES = ("Inherit", *MASTER_SOURCES[:-1], "Isolated vocals", "None")
TRACK_NAMES = ("timing_audio", "conditioning_audio", "soundtrack")


def audio_dependencies(sources, values, hidden):
    """Request the recording before considering embedded sound, even on a cold cache."""
    node_id = hidden.unique_id
    connected = hidden.dynprompt.get_node(node_id)["inputs"]

    def pending(name):
        return (name in connected and values.get(name) is None
                and hidden.execution_list.get_cache(connected[name][0], node_id) is None)

    needs = []
    if ("Recording" in sources or "Recording or video" in sources) and pending("recording"):
        needs.append("recording")
    if ("Reference video" in sources or ("Recording or video" in sources and "recording" not in needs
                                        and values.get("recording") is None)) and pending("video"):
        needs.append("video")
    if "Isolated vocals" in sources and pending("vocals"):
        needs.append("vocals")
    if "Use master" in sources and pending("master"):
        needs.append("master")
    return needs


def select_audio(sources, recording=None, video=None, vocals=None, master=None):
    """Decode the embedded recording at most once for all four roles."""
    embedded = None
    if video is not None and ("Reference video" in sources or ("Recording or video" in sources and recording is None)):
        from .video_stream import video_frame_source

        track = video_frame_source(video)
        if track.has_audio and getattr(video, "eclipse_source_has_audio", True):
            embedded = track.audio()
    choices = {"Recording or video": recording if recording is not None else embedded, "Recording": recording,
               "Reference video": embedded, "Isolated vocals": vocals, "None": None, "Use master": master}
    return tuple(choices[source] for source in sources)
