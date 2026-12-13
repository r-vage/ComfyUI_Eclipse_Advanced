# ComfyUI scheduler names for media metadata and progress for frame batches.
import comfy

try:
    SCHEDULERS_ANY = comfy.samplers.KSampler.SCHEDULERS
except AttributeError:
    SCHEDULERS_ANY = []


def make_comfy_progress(total: int):
    # Create a ComfyUI ProgressBar for a batch loop.
    #
    # Usage:
    #   pbar = make_comfy_progress(n_frames)
    #   for i in range(n_frames):
    #       ...
    #       pbar.update(1)
    import comfy.utils  # type: ignore  # lazy — safe at module load time

    return comfy.utils.ProgressBar(max(total, 1))
