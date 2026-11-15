"""Pronunciation layer: phonological names → audio."""
from __future__ import annotations

import numpy as np

from .klatt import SR, synthesize
from .realize import plan, tracks
from .wav import to_wav


def speak(words, tradition, seed: int = 0) -> np.ndarray:
    """Synthesize a sequence of phoneme tuples in the given tradition's prosody."""
    frames = plan(words, tradition)
    tr = tracks(frames, tradition.prosody["f0"], tradition.prosody["accent"])
    return synthesize(tr, SR, seed)


__all__ = ["speak", "to_wav", "SR"]
