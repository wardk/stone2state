"""Feature distance between segments, used for loan adaptation and nearest-sound mapping."""
from __future__ import annotations

from .segments import MANNER_POS, PLACE_POS, SEGMENTS


def distance(a: str, b: str) -> float:
    if a == b:
        return 0.0
    sa, sb = SEGMENTS[a], SEGMENTS[b]
    if sa.kind != sb.kind:
        # glides are close to high vowels; everything else is far
        pair = {sa.ipa.rstrip("ː"), sb.ipa.rstrip("ː")}
        if pair in ({"j", "i"}, {"w", "u"}):
            return 2.0
        return 10.0
    if sa.kind == "V":
        return (abs(sa.height - sb.height) * 0.5 + abs(sa.back - sb.back) * 0.7
                + (sa.rounded != sb.rounded) * 0.8 + (sa.long != sb.long) * 0.6
                + (sa.nasal != sb.nasal) * 0.7)
    return (abs(PLACE_POS[sa.place] - PLACE_POS[sb.place]) * 0.5
            + abs(MANNER_POS[sa.manner] - MANNER_POS[sb.manner]) * 0.8
            + (sa.voiced != sb.voiced) * 1.0 + (sa.aspirated != sb.aspirated) * 0.5)


def nearest(ipa: str, inventory) -> str:
    """Closest segment to `ipa` within `inventory` (deterministic tie-break by IPA string)."""
    if ipa in inventory:
        return ipa
    return min(sorted(inventory), key=lambda p: distance(ipa, p))


def word_distance(a, b) -> float:
    """Simple alignment cost (Levenshtein with feature-weighted substitution)."""
    n, m = len(a), len(b)
    prev = [j * 3.0 for j in range(m + 1)]
    for i in range(1, n + 1):
        cur = [i * 3.0] + [0.0] * m
        for j in range(1, m + 1):
            cur[j] = min(prev[j] + 3.0, cur[j - 1] + 3.0,
                         prev[j - 1] + min(distance(a[i - 1], b[j - 1]), 4.0))
        prev = cur
    return prev[m]
