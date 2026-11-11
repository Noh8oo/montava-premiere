"""Translate a brush stroke using nearby foreground features."""
import cv2
import numpy as np


class BrushTrack:
    def __init__(self, gray, alpha, stroke):
        height, width = gray.shape
        self.shape = (width - 1, height - 1)
        self.origin = np.asarray(stroke["points"]) * self.shape
        self.offset = np.zeros(2)
        self.previous = gray
        margin = max(24, round(stroke["radius"] * min(width, height) * 3))
        left, top = np.maximum(0, self.origin.min(axis=0).astype(int) - margin)
        right, bottom = np.minimum((width, height), self.origin.max(axis=0).astype(int) + margin + 1)
        mask = np.zeros_like(gray)
        mask[top:bottom, left:right] = (alpha[top:bottom, left:right] >= 96).astype(np.uint8) * 255
        self.features = cv2.goodFeaturesToTrack(gray, 32, .015, 5, mask=mask)

    def step(self, gray, alpha):
        if self.features is None or len(self.features) < 4:
            return None
        old = self.features
        self.features = None  # A lost stroke stays stopped.
        if np.mean(cv2.absdiff(gray, self.previous) > 40) > .55:
            return None
        found, forward, error = cv2.calcOpticalFlowPyrLK(self.previous, gray, old, None)
        if found is None or forward is None or error is None:
            return None
        eligible = (forward.ravel() == 1) & (error.ravel() < 22) & np.isfinite(found).all(axis=(1, 2))
        found, old = found[eligible], old[eligible]
        height, width = gray.shape
        xy = np.rint(found[:, 0]).astype(int)
        inside = (xy[:, 0] >= 0) & (xy[:, 0] < width) & (xy[:, 1] >= 0) & (xy[:, 1] < height)
        found, old, xy = found[inside], old[inside], xy[inside]
        foreground = alpha[xy[:, 1], xy[:, 0]] >= 64
        found, old = found[foreground], old[foreground]
        if len(found) < 4:
            return None
        returned, backward, _ = cv2.calcOpticalFlowPyrLK(gray, self.previous, found, None)
        if returned is None or backward is None:
            return None
        valid = (backward.ravel() == 1) & (np.linalg.norm(returned[:, 0] - old[:, 0], axis=1) < 1.5)
        displacement = (found[:, 0] - old[:, 0])[valid]
        if len(displacement) < 4:
            return None
        median = np.median(displacement, axis=0)
        agreement = np.linalg.norm(displacement - median, axis=1) < 3
        if agreement.sum() < max(4, len(displacement) * .65) or np.linalg.norm(median) > 32:
            return None
        self.offset += np.median(displacement[agreement], axis=0)
        points = self.origin + self.offset
        if np.any(points < 0) or np.any(points > self.shape):
            return None
        self.features = found[valid][agreement]
        self.previous = gray
        return (points / self.shape).tolist()
