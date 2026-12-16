"""Restore unchanged regions of an edit from its original scene."""

import torch
import torch.nn.functional as F


def _match_shade(edit, original, border):
    """Estimate a constant Lab correction on the original side of the edit boundary."""
    from kornia.color import lab_to_rgb, rgb_to_lab

    lab = rgb_to_lab(edit.movedim(-1, 0))
    # Only the border samples of the original are needed for the correction.
    samples = rgb_to_lab(original[border].T.unsqueeze(1)).squeeze(1)
    bias = (samples - lab[:, border]).mean(dim=1, keepdim=True)
    return lab_to_rgb(lab + bias.unsqueeze(-1)).movedim(0, -1)


def _restore_frame(edit, original, mask, change_threshold, blur, feather, shade_match):
    difference = (edit - original).abs().mean(dim=-1) * 255
    if blur > 0:
        from kornia.filters import gaussian_blur2d

        width = round(8 * blur + 1) | 1
        # Reflection padding must be smaller than the corresponding image edge.
        padding = "reflect" if min(difference.shape) > width // 2 else "replicate"
        difference = gaussian_blur2d(
            difference[None, None], (width, width), (blur, blur), border_type=padding,
        )[0, 0]

    keep = difference >= change_threshold
    if mask is not None:
        keep.logical_or_(mask > 0.5)
    if not keep.any():
        return original
    if keep.all():
        return edit
    if not feather and not shade_match:
        return torch.where(keep[..., None], edit, original)

    from scipy.ndimage import distance_transform_edt

    # Euclidean distance in pixels, zero inside the retained edit.
    distance = torch.as_tensor(distance_transform_edt((~keep).cpu().numpy()), device=edit.device, dtype=edit.dtype)
    if shade_match:
        border = (~keep) & (distance <= max(1, round(feather)))
        if border.count_nonzero() > 50:
            edit = _match_shade(edit, original, border)
    if not feather:
        return torch.where(keep[..., None], edit, original)

    # Smoothstep gives the blend a flat slope at both edges.
    weight = (1 - distance / feather).clamp_(0, 1)
    weight = weight.square() * (3 - 2 * weight)
    return torch.lerp(original, edit, weight.unsqueeze(-1))


@torch.inference_mode()
def image_snapback(image, reference, mask, change_threshold, blur, feather, shade_match):
    """Apply the first reference to every edit, reusing the last available mask."""
    size = reference.shape[1:3]
    if image.shape[1:3] != size:
        if image.shape[1:3] != tuple(edge - edge % 32 for edge in size):
            return image
        image = F.interpolate(image.movedim(-1, 1), size=size, mode="bicubic").movedim(1, -1).clamp_(0, 1)
    if change_threshold == 0:
        return image

    # RGB determines the change map. Retain the edit's own alpha, if present.
    dtype = torch.float32 if image.dtype in (torch.float16, torch.bfloat16) else image.dtype
    original = reference[0, ..., :3].to(device=image.device, dtype=dtype)
    if mask is not None:
        mask = mask.reshape(-1, 1, *mask.shape[-2:]).to(device=image.device, dtype=dtype)
        if mask.shape[-2:] != size:
            mask = F.interpolate(mask, size=size, mode="nearest")

    result = torch.empty_like(image)
    for index, frame in enumerate(image):
        area = None if mask is None else mask[min(index, len(mask) - 1), 0]
        result[index, ..., :3] = _restore_frame(
            frame[..., :3].to(dtype), original, area, change_threshold, blur, feather, shade_match,
        )
    result[..., 3:] = image[..., 3:]
    return result
