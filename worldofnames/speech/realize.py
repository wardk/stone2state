"""Phonological form → acoustic parameter tracks (1 ms frames).

Each segment gets steady-state targets (formants, source amplitudes, noise colour) and a
duration shaped by vowel length, stress, final lengthening and the tradition's rhythm. Tracks
are then smoothed, which yields formant transitions between neighbouring sounds.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..phonetics.segments import SEGMENTS

LOCUS = {  # F2 locus and frication noise centre per place
    "bilabial": (900, 1500), "labiodental": (1100, 6500), "dental": (1500, 7000),
    "alveolar": (1750, 5500), "postalveolar": (2100, 3000), "retroflex": (1650, 2700),
    "palatal": (2300, 3600), "velar": (1900, 2200), "uvular": (1300, 1300),
    "pharyngeal": (1150, 1100), "glottal": (1500, 1500), "labiovelar": (750, 1500),
}
NOISE_GAIN = {"alveolar": 1.0, "postalveolar": 1.0, "retroflex": 0.8, "palatal": 0.7,
              "velar": 0.6, "uvular": 0.6, "pharyngeal": 0.5, "labiodental": 0.25,
              "dental": 0.25, "bilabial": 0.25, "glottal": 0.3, "labiovelar": 0.2}
TRACKS = ("F1", "F2", "F3", "B1", "B2", "B3", "AV", "AH", "AN", "FN", "BN")


@dataclass
class Frame:
    """Steady-state parameter values for a stretch of one segment."""
    ms: float
    F1: float = 500
    F2: float = 1500
    F3: float = 2500
    B1: float = 80
    B2: float = 100
    B3: float = 150
    AV: float = 0.0   # voicing amplitude
    AH: float = 0.0   # aspiration (through formants)
    AN: float = 0.0   # frication (parallel band-pass)
    FN: float = 4000
    BN: float = 1500
    pitch_peak: float = 0.0


def vowel_formants(s) -> tuple[float, float, float]:
    f1 = 250 + s.height * 95
    if s.back == 0:
        f2 = 2250 - s.height * 80
        f3 = 2950
    elif s.back == 1:
        f2 = 1500 - s.height * 20
        f3 = 2600
    else:
        f2 = 880 + s.height * 40
        f3 = 2500
    if s.rounded:
        f2 -= 300 if s.back == 0 else 100
        f3 -= 200
    return f1, f2, f3


def segment_frames(p: str, nxt: str | None, dur_scale: float, voiced_next: bool,
                   initial: bool) -> list[Frame]:
    s = SEGMENTS[p]
    if s.kind == "V":
        f1, f2, f3 = vowel_formants(s)
        base = 105 * (1.8 if s.long else 1.0) * dur_scale
        b1 = 160 if s.nasal else 80
        return [Frame(base, f1, f2, f3, b1, 100, 150, AV=1.0 if not s.nasal else 0.75)]
    locus, fn = LOCUS[s.place]
    gain = NOISE_GAIN[s.place]
    vf = None
    if nxt and SEGMENTS[nxt].kind == "V":
        vf = vowel_formants(SEGMENTS[nxt])
    m = s.manner
    if p == "ʔ":
        return [Frame(45, AV=0.0), Frame(5, AV=0.2)]
    if p == "h":
        f1, f2, f3 = vf or (500, 1500, 2500)
        return [Frame(65, f1, f2, f3, 200, 200, 250, AH=0.5)]
    if m == "stop":
        closure = Frame(55, 300, locus, 2500, 120, 150, 200, AV=0.12 if s.voiced else 0.0)
        burst = Frame(8, 400, locus, 2600, 200, 200, 250, AN=0.9 * max(gain, .5), FN=fn,
                      BN=2000)
        frames = [closure, burst]
        if s.aspirated or (not s.voiced and initial):
            f1, f2, f3 = vf or (500, locus, 2500)
            frames.append(Frame(55 if s.aspirated else 18, f1, f2, f3, 250, 200, 250, AH=0.55))
        return frames
    if m == "affricate":
        fn2 = LOCUS[s.place][1]
        return [Frame(45, 300, locus, 2500, 120, 150, 200, AV=0.12 if s.voiced else 0),
                Frame(60, 300, locus, 2500, 150, 150, 200, AV=0.3 if s.voiced else 0,
                      AN=0.85, FN=fn2, BN=1200)]
    if m in ("fricative", "lateral_fricative"):
        return [Frame(95, 350, locus, 2500, 150, 150, 200, AV=0.35 if s.voiced else 0.0,
                      AN=gain * (0.75 if s.voiced else 1.0), FN=fn,
                      BN=1000 if gain >= 0.7 else 3000)]
    if m == "nasal":
        f2 = {"bilabial": 1100, "alveolar": 1600, "retroflex": 1500, "palatal": 2200,
              "velar": 2000}.get(s.place, 1500)
        return [Frame(70, 260, f2, 2500, 120, 300, 300, AV=0.4)]
    if m == "lateral":
        return [Frame(60, 360, 1050 if s.place != "palatal" else 2000, 2700, 90, 150, 200,
                      AV=0.55)]
    if m == "trill":
        return [Frame(22, 420, 1300, 1700, 120, 150, 200, AV=0.5), Frame(14, 420, 1300, 1700,
                                                                          AV=0.15),
                Frame(22, 420, 1300, 1700, 120, 150, 200, AV=0.5)]
    if m == "tap":
        return [Frame(28, 420, 1400, 1800, 120, 150, 200, AV=0.3)]
    # approximants
    if p == "j":
        return [Frame(55, 280, 2200, 2950, 80, 120, 150, AV=0.6)]
    if p == "w":
        return [Frame(55, 300, 700, 2300, 80, 120, 150, AV=0.6)]
    return [Frame(60, 350, 1250, 1650, 100, 150, 200, AV=0.55)]  # ɹ and similar


def plan(words, tradition) -> list[Frame]:
    """Frames for an utterance of one or more words (phoneme tuples)."""
    pros = tradition.prosody
    tempo = pros["tempo"]
    stress_timed = pros["rhythm"] == "stress"
    frames: list[Frame] = [Frame(60)]
    for wi, phon in enumerate(words):
        sylls, st = tradition.syllables(phon)
        flat = [(si, p) for si, sy in enumerate(sylls) for p in sy]
        for k, (si, p) in enumerate(flat):
            nxt = flat[k + 1][1] if k + 1 < len(flat) else None
            stressed = si == st
            scale = 1.0
            if SEGMENTS[p].kind == "V":
                if stressed:
                    scale *= 1.35 if stress_timed else 1.1
                elif stress_timed:
                    scale *= 0.8
                if si == len(sylls) - 1:
                    scale *= 1.25
            fs = segment_frames(p, nxt, scale, False, k == 0)
            for f in fs:
                f.ms /= tempo
                if stressed and SEGMENTS[p].kind == "V":
                    f.pitch_peak = 1.0
            frames += fs
        frames.append(Frame(110 if wi < len(words) - 1 else 80))
    return frames


def tracks(frames: list[Frame], f0: float, accent: str) -> dict[str, np.ndarray]:
    n = int(sum(f.ms for f in frames)) + 1
    out = {k: np.zeros(n) for k in TRACKS}
    peak = np.zeros(n)
    t = 0
    for f in frames:
        a, b = int(t), int(t + f.ms)
        for k in TRACKS:
            out[k][a:b] = getattr(f, k)
        peak[a:b] = f.pitch_peak
        t += f.ms
    # fill formants of silent frames from neighbours to avoid jumps
    def smooth(x, w):
        if w <= 1:
            return x
        k = np.ones(w) / w
        pad = np.pad(x, (w, w), mode="edge")
        return np.convolve(pad, k, mode="same")[w:-w]
    for k in ("F1", "F2", "F3", "B1", "B2", "B3", "FN", "BN"):
        out[k] = smooth(out[k], 28)
    for k in ("AV", "AH", "AN"):
        out[k] = smooth(out[k], 7)
    # F0: declination + accent bumps
    x = np.linspace(0, 1, n)
    base = f0 * (1.0 - 0.18 * x)
    bump = smooth(peak, 90)
    if accent == "pitch":
        fall = np.roll(bump, 120)
        f0t = base * (1 + 0.32 * bump - 0.12 * fall)
    else:
        f0t = base * (1 + 0.22 * bump)
    out["F0"] = f0t
    return out
