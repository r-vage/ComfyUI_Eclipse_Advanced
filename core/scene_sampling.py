"""Small bounded CPU evidence from the detection pass."""
import math

import cv2
import numpy as np


class Changes:
    def __init__(self, count):
        # Keep at most 32 MiB of grayscale samples even on feature-length input.
        self.stride = max(1, math.ceil(count / 32768))
        self.frames = {}

    def add(self, index, rgb):
        if index % self.stride:
            return
        thumb = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), (32, 32), interpolation=cv2.INTER_AREA)
        self.frames[index] = (thumb, float(cv2.Laplacian(thumb, cv2.CV_32F).var()))

    def select(self, start, end, budget):
        chosen = {start, end - 1}
        first = start + (-start % self.stride)
        pool = list(range(first, end, self.stride))
        if len(pool) < 3 or len(chosen) >= budget:
            return tuple(sorted(chosen))
        # Compare with the closest already represented pose, updating distances
        # only for the newly selected sample. Favor clear localized motion.
        images = np.stack([self.frames[i][0] for i in pool])
        sharpness = np.array([self.frames[i][1] for i in pool])
        quality = np.sqrt(np.minimum(1, (sharpness + 1) / (np.percentile(sharpness, 75) + 1)))
        positions = np.array(pool)
        distances = np.full(len(pool), np.inf)
        spacing = np.full(len(pool), end - start)
        eligible = images.any(axis=(1, 2))

        def include(i):
            diff = np.abs(images.astype(np.int16) - images[i])
            local = diff.reshape(len(pool), 8, 4, 8, 4).mean(axis=(2, 4)).reshape(len(pool), -1)
            change = (local.mean(axis=1) + np.partition(local, -6, axis=1)[:, -6:].mean(axis=1)) / 2
            np.minimum(distances, change, out=distances)
            np.minimum(spacing, np.abs(positions - positions[i]), out=spacing)
            eligible[i] = False

        include(0)
        include(-1)
        while len(chosen) < budget and eligible.any():
            scores = distances * (.35 + .65 * quality) * np.minimum(1, spacing * (len(chosen) + 2) / (end - start))
            best = int(np.argmax(np.where(eligible, scores, -1)))
            if scores[best] < 2:
                break
            chosen.add(pool[best])
            include(best)
        return tuple(sorted(chosen))


def timed_samples(times, start, end, fps, budget):
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("Sample FPS must be finite and positive")
    selected = []
    previous = -1
    for index in range(start, end):
        slot = math.floor(float(times[index] - times[start]) * fps + 1e-8)
        if slot > previous:
            selected.append(index)
            previous = slot
    if selected[-1] != end - 1:
        selected.append(end - 1)
    if len(selected) > budget:
        selected = [selected[i] for i in np.linspace(0, len(selected) - 1, budget).round().astype(int)]
    return tuple(selected)
