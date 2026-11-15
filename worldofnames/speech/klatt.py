"""A small Klatt-style formant synthesizer.

Glottal pulses (Rosenberg shape) plus aspiration noise drive a cascade of time-varying
resonators (F1-F3, fixed F4/F5). Frication noise is shaped by a parallel band-pass resonator.
Output is lip-radiated (first difference) and normalised.
"""
from __future__ import annotations

import numpy as np

SR = 16000
FRIC_LEVEL = 0.025
ASP_LEVEL = 0.08


def _coeffs(f, bw, sr):
    T = 1.0 / sr
    C = -np.exp(-2 * np.pi * bw * T)
    B = 2 * np.exp(-np.pi * bw * T) * np.cos(2 * np.pi * f * T)
    A = 1 - B - C
    return A, B, C


def resonate(x: np.ndarray, f, bw, sr: int = SR) -> np.ndarray:
    f = np.broadcast_to(np.asarray(f, float), x.shape)
    bw = np.broadcast_to(np.asarray(bw, float), x.shape)
    A, B, C = _coeffs(f, bw, sr)
    xs, As, Bs, Cs = x.tolist(), A.tolist(), B.tolist(), C.tolist()
    out = [0.0] * len(xs)
    y1 = y2 = 0.0
    for i in range(len(xs)):
        v = As[i] * xs[i] + Bs[i] * y1 + Cs[i] * y2
        out[i] = v
        y2 = y1
        y1 = v
    return np.asarray(out)


def peak_gain(f, bw, sr: int = SR):
    A, B, C = _coeffs(f, bw, sr)
    z = np.exp(-2j * np.pi * f / sr)
    return np.abs(A / (1 - B * z - C * z * z))


def glottal(f0: np.ndarray, sr: int = SR) -> np.ndarray:
    phase = np.cumsum(f0 / sr) % 1.0
    g = np.zeros_like(phase)
    rise = phase < 0.4
    fall = (phase >= 0.4) & (phase < 0.6)
    g[rise] = 0.5 * (1 - np.cos(np.pi * phase[rise] / 0.4))
    g[fall] = np.cos(0.5 * np.pi * (phase[fall] - 0.4) / 0.2)
    return g


def synthesize(tr: dict[str, np.ndarray], sr: int = SR, seed: int = 0) -> np.ndarray:
    n_ms = len(tr["F0"])
    n = n_ms * sr // 1000
    pos = np.arange(n) * 1000.0 / sr
    grid = np.arange(n_ms)
    p = {k: np.interp(pos, grid, v) for k, v in tr.items()}
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(n)

    src = glottal(p["F0"], sr) * p["AV"] + noise * p["AH"] * ASP_LEVEL
    y = resonate(src, p["F1"], p["B1"], sr)
    y = resonate(y, p["F2"], p["B2"], sr)
    y = resonate(y, p["F3"], p["B3"], sr)
    y = resonate(y, 3500.0, 250.0, sr)
    y = resonate(y, 4500.0, 300.0, sr)

    fric_in = noise * p["AN"] / np.maximum(peak_gain(p["FN"], p["BN"], sr), 1e-6)
    fric = resonate(fric_in, p["FN"], p["BN"], sr) * FRIC_LEVEL

    out = np.diff(y + fric, prepend=0.0)
    peak = np.max(np.abs(out)) or 1.0
    out = out / peak * 0.9
    fade = min(len(out) // 4, sr // 200)
    if fade:
        ramp = np.linspace(0, 1, fade)
        out[:fade] *= ramp
        out[-fade:] *= ramp[::-1]
    return out
