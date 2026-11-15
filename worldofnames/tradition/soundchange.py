"""Sound changes: ordered, feature-based, context-sensitive rewrite rules.

Applied in order to proto-forms, they produce regular correspondences by construction
(*kalt- > kald, xalda ...). Each change also records whether the tradition's spelling
reflects it; unwritten changes leave historical spellings behind.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable

from ..phonetics.segments import LONG, SEGMENTS, TILDE, variant

Word = tuple[str, ...]


@dataclass(frozen=True)
class SoundChange:
    kind: str
    label: str
    fn: Callable[[Word], Word]
    written: bool = True

    def apply(self, word: Word) -> Word:
        out = self.fn(tuple(word))
        if not out or not any(SEGMENTS[p].kind == "V" for p in out):
            return tuple(word)
        return out

    def __repr__(self) -> str:
        return f"<{self.label}{'' if self.written else ' (unwritten)'}>"


# --- context helpers ---------------------------------------------------------------------
def V(w: Word, i: int) -> bool:
    return 0 <= i < len(w) and SEGMENTS[w[i]].kind == "V"


def C(w: Word, i: int) -> bool:
    return 0 <= i < len(w) and SEGMENTS[w[i]].kind == "C"


def nvowels(w: Word) -> int:
    return sum(1 for p in w if SEGMENTS[p].kind == "V")


def rewrite(word: Word, f) -> Word:
    """Simultaneous rewrite: f(word, i) returns None (keep) or a replacement tuple."""
    out: list[str] = []
    for i, p in enumerate(word):
        rep = f(word, i)
        out.extend((p,) if rep is None else rep)
    return tuple(out)


def mapping(table: dict[str, str | tuple], ctx=lambda w, i: True):
    def fn(word: Word) -> Word:
        def f(w, i):
            if w[i] in table and ctx(w, i):
                rep = table[w[i]]
                return (rep,) if isinstance(rep, str) else rep
            return None
        return rewrite(word, f)
    return fn


def _arrow(table: dict, ctx: str = "") -> str:
    lhs = " ".join(table)
    rhs = " ".join(v if isinstance(v, str) else ("".join(v) or "∅") for v in table.values())
    return f"{lhs} > {rhs}" + (f" / {ctx}" if ctx else "")


def _stops(inv, voiced=None):
    return [p for p in sorted(inv) if SEGMENTS[p].manner in ("stop", "affricate") and p != "ʔ"
            and not SEGMENTS[p].aspirated and (voiced is None or SEGMENTS[p].voiced == voiced)]


def _front(p: str) -> bool:
    s = SEGMENTS[p]
    return (s.kind == "V" and s.back == 0) or p == "j"


def _high_front(p: str) -> bool:
    return p in ("i", "iː", "ɪ", "j", "ĩ", "y", "yː")


def _change(kind: str, table: dict, ctx_label: str, ctx, written: bool):
    table = {k: v for k, v in table.items() if v is not None}
    if not table:
        return None
    return SoundChange(kind, _arrow(table, ctx_label), mapping(table, ctx), written)


# --- factories ---------------------------------------------------------------------------
def intervocalic_voicing(r, inv):
    t = {p: variant(p, voiced=True) for p in _stops(inv, False)}
    return _change("intervocalic_voicing", t, "V_V", lambda w, i: V(w, i - 1) and V(w, i + 1),
                   r.random() < 0.8)


def intervocalic_spirantization(r, inv):
    m = {"b": r.choice(["β", "v"]), "d": "ð", "g": "ɣ", "ɟ": "ʝ"}
    t = {p: m[p] for p in inv if p in m}
    return _change("spirantization_vv", t, "V_V", lambda w, i: V(w, i - 1) and V(w, i + 1),
                   r.random() < 0.5)


def final_devoicing(r, inv):
    t = {p: variant(p, voiced=False) for p in sorted(inv)
         if SEGMENTS[p].is_obstruent and SEGMENTS[p].voiced}
    return _change("final_devoicing", t, "_#", lambda w, i: i == len(w) - 1, r.random() < 0.5)


def palatalization(r, inv):
    out = r.choices([("tʃ", "dʒ"), ("ts", "dz"), ("ʃ", "ʒ")], [6, 2, 1])[0]
    t = {}
    if "k" in inv:
        t["k"] = out[0]
    if "g" in inv:
        t["g"] = out[1]
    return _change("palatalization", t, "_[front]", lambda w, i: i + 1 < len(w) and _front(w[i + 1]),
                   r.random() < 0.5)


def assibilation(r, inv):
    t = {p: q for p, q in (("t", "ts"), ("d", "dz")) if p in inv}
    return _change("assibilation", t, "_i", lambda w, i: i + 1 < len(w) and _high_front(w[i + 1]),
                   True)


def spirantization(r, inv):
    m = {"p": r.choice(["f", "ɸ", "f"]), "t": "θ", "k": "x", "q": "χ",
         "pʰ": "f", "tʰ": "θ", "kʰ": "x"}
    avail = [p for p in m if p in inv]
    if not avail:
        return None
    chosen = avail if r.random() < 0.3 else [r.choice(avail)]
    t = {p: m[p] for p in chosen}
    return _change("spirantization", t, "", lambda w, i: not (i > 0 and w[i - 1] == "s"), True)


def stop_devoicing(r, inv):
    t = {p: variant(p, voiced=False) for p in _stops(inv, True)}
    return _change("stop_devoicing", t, "", lambda w, i: True, True)


def s_debuccalization(r, inv):
    if "s" not in inv:
        return None
    return _change("s_debuccalization", {"s": "h"}, "#_V, V_V",
                   lambda w, i: V(w, i + 1) and (i == 0 or V(w, i - 1)), r.random() < 0.8)


def h_loss(r, inv):
    if "h" not in inv:
        return None
    return _change("h_loss", {"h": ()}, "", lambda w, i: True, r.random() < 0.35)


def apocope(r, inv):
    def fn(w):
        if len(w) >= 3 and V(w, len(w) - 1) and C(w, len(w) - 2) and nvowels(w) >= 2 \
                and not SEGMENTS[w[-1]].long:
            return w[:-1]
        return w
    return SoundChange("apocope", "V[-long] > ∅ / _#", fn, r.random() < 0.5)


def paragoge(r, inv):
    cands = [v for v in ("e", "a", "ə", "i", "u", "o") if v in inv]
    if not cands:
        return None
    v = cands[0] if r.random() < 0.6 else r.choice(cands)

    def fn(w):
        return w + (v,) if C(w, len(w) - 1) else w
    return SoundChange("paragoge", f"∅ > {v} / C_#", fn, True)


def raising(r, inv):
    pick = r.choice(["both", "e", "o", "chain"])
    t: dict = {}
    if pick in ("both", "e"):
        t.update({"e": "i", "eː": "iː"})
    if pick in ("both", "o"):
        t.update({"o": "u", "oː": "uː"})
    if pick == "chain":
        t.update({"ɛ": "e", "ɔ": "o", "ɛː": "eː", "ɔː": "oː"})
    t = {k: v for k, v in t.items() if k in inv}
    return _change("raising", t, "", lambda w, i: True, True)


def lowering(r, inv):
    t = {k: v for k, v in {"i": "e", "u": "o"}.items() if k in inv}
    if t and r.random() < 0.5:
        t = dict([r.choice(sorted(t.items()))])
    return _change("lowering", t, "", lambda w, i: True, True)


def a_shift(r, inv):
    target = r.choice(["o", "ɔ", "æ", "e"])
    t = {}
    if r.random() < 0.5 and "aː" in inv:
        t["aː"] = target + LONG
    else:
        t["a"] = target
        if "aː" in inv:
            t["aː"] = target + LONG
    t = {k: v for k, v in t.items() if k in inv and v in SEGMENTS}
    return _change("a_shift", t, "", lambda w, i: True, True)


def u_fronting(r, inv):
    t = {"u": "y", "uː": "yː"}
    if r.random() < 0.4:
        t.update({"o": "ø", "oː": "øː"})
    t = {k: v for k, v in t.items() if k in inv}
    return _change("u_fronting", t, "", lambda w, i: True, True)


def umlaut(r, inv):
    m = {"a": r.choice(["e", "ɛ", "æ"]), "o": "ø", "u": "y", "aː": "ɛː", "oː": "øː", "uː": "yː"}
    t = {k: v for k, v in m.items() if k in inv}

    def ctx(w, i):
        j = i + 1
        while C(w, j):
            j += 1
        return j > i + 1 and ((j < len(w) and _high_front(w[j])) or "j" in w[i + 1:j])
    return _change("umlaut", t, "_C[i]", ctx, r.random() < 0.6)


def length_loss(r, inv):
    t = {p: p[:-1] for p in inv if p.endswith(LONG) and SEGMENTS[p].kind == "V"}
    return _change("length_loss", t, "", lambda w, i: True, r.random() < 0.5)


def final_nasal_loss(r, inv):
    def fn(w):
        if len(w) >= 3 and SEGMENTS[w[-1]].manner == "nasal" and V(w, len(w) - 2):
            nv = variant(w[-2], nasal=True)
            return w[:-2] + ((nv,) if nv else (w[-2],))
        return w
    return SoundChange("final_nasal_loss", "VN > Ṽ / _#", fn, r.random() < 0.6)


def cluster_assimilation(r, inv):
    def fn(w):
        def f(w, i):
            s = SEGMENTS[w[i]]
            if i + 1 < len(w) and s.manner == "stop" and SEGMENTS[w[i + 1]].manner == "stop" \
                    and w[i + 1] != w[i] and i > 0:
                return (w[i + 1],)
            return None
        return rewrite(w, f)
    return SoundChange("cluster_assimilation", "C₁[stop]C₂[stop] > C₂C₂", fn, True)


def nasal_assimilation(r, inv):
    def fn(w):
        def f(w, i):
            if w[i] in ("n", "m") and i + 1 < len(w) and C(w, i + 1):
                place = SEGMENTS[w[i + 1]].place
                target = {"bilabial": "m", "labiodental": "m", "alveolar": "n", "velar": "ŋ",
                          "palatal": "ɲ", "postalveolar": "n"}.get(place)
                if target and target != w[i] and SEGMENTS[w[i + 1]].is_obstruent:
                    return (target,)
            return None
        return rewrite(w, f)
    return SoundChange("nasal_assimilation", "N > [αplace] / _C[αplace]", fn, r.random() < 0.3)


def postnasal_voicing(r, inv):
    t = {p: variant(p, voiced=True) for p in _stops(inv, False)}
    return _change("postnasal_voicing", t, "N_",
                   lambda w, i: i > 0 and SEGMENTS[w[i - 1]].manner == "nasal", True)


def prothesis(r, inv):
    v = next((x for x in ("e", "i", "a", "ə") if x in inv), None)
    if not v or "s" not in inv:
        return None

    def fn(w):
        if len(w) > 2 and w[0] == "s" and C(w, 1):
            return (v,) + w
        return w
    return SoundChange("prothesis", f"∅ > {v} / #_sC", fn, True)


def w_to_v(r, inv):
    if "w" not in inv:
        return None
    target = r.choice(["v", "v", "β", "gw" if "g" in inv else "v"])
    rep = ("g", "w") if target == "gw" else target
    return _change("w_to_v", {"w": rep}, "#_" if target == "gw" else "",
                   (lambda w, i: i == 0) if target == "gw" else (lambda w, i: True), True)


def j_fortition(r, inv):
    if "j" not in inv:
        return None
    return _change("j_fortition", {"j": r.choice(["dʒ", "ʒ", "dʒ"])}, "#_",
                   lambda w, i: i == 0, True)


def aspiration(r, inv):
    t = {p: p + "ʰ" for p in ("p", "t", "k") if p in inv}
    return _change("aspiration", t, "#_", lambda w, i: i == 0 and V(w, i + 1), False)


def rhotacism(r, inv):
    rho = next((x for x in ("r", "ɾ", "ʁ", "ɹ") if x in inv), "r")
    t = {p: rho for p in ("s", "z") if p in inv}
    return _change("rhotacism", t, "V_V", lambda w, i: V(w, i - 1) and V(w, i + 1), True)


def uvular_r(r, inv):
    t = {p: "ʁ" for p in ("r", "ɾ") if p in inv}
    return _change("uvular_r", t, "", lambda w, i: True, False)


def th_stopping(r, inv):
    t = {k: v for k, v in {"θ": "t", "ð": "d"}.items() if k in inv}
    return _change("th_stopping", t, "", lambda w, i: True, True)


def final_reduction(r, inv):
    def fn(w):
        if len(w) >= 3 and V(w, len(w) - 1) and nvowels(w) >= 2 and not SEGMENTS[w[-1]].long \
                and w[-1] != "ə":
            return w[:-1] + ("ə",)
        return w
    return SoundChange("final_reduction", "V > ə / _#", fn, r.random() < 0.4)


def degemination(r, inv):
    def fn(w):
        out = [w[0]]
        for p in w[1:]:
            if p == out[-1] and SEGMENTS[p].kind == "C":
                continue
            out.append(p)
        return tuple(out)
    return SoundChange("degemination", "CᵢCᵢ > Cᵢ", fn, r.random() < 0.5)


def fricative_voicing(r, inv):
    t = {p: variant(p, voiced=True) for p in sorted(inv)
         if SEGMENTS[p].manner == "fricative" and not SEGMENTS[p].voiced and p != "h"}
    return _change("fricative_voicing", t, "V_V", lambda w, i: V(w, i - 1) and V(w, i + 1),
                   r.random() < 0.6)


def hiatus_elision(r, inv):
    def fn(w):
        def f(w, i):
            if V(w, i) and V(w, i + 1):
                return ()
            return None
        return rewrite(w, f)
    return SoundChange("hiatus_elision", "V > ∅ / _V", fn, True)


def nasal_vowel_denasal(r, inv):
    t = {p: p.replace(TILDE, "") for p in inv if TILDE in p}
    return _change("denasalization", t, "", lambda w, i: True, True)


FACTORIES = [
    intervocalic_voicing, intervocalic_spirantization, final_devoicing, palatalization,
    assibilation, spirantization, stop_devoicing, s_debuccalization, h_loss, apocope, paragoge,
    raising, lowering, a_shift, u_fronting, umlaut, length_loss, final_nasal_loss,
    cluster_assimilation, nasal_assimilation, postnasal_voicing, prothesis, w_to_v, j_fortition,
    aspiration, rhotacism, uvular_r, th_stopping, final_reduction, degemination,
    fricative_voicing, hiatus_elision, nasal_vowel_denasal,
]


def apply_all(word: Word, changes) -> Word:
    for ch in changes:
        word = ch.apply(word)
    return word


def _edge_clusters(words) -> set[Word]:
    """Word-initial and word-final consonant clusters of two or more segments."""
    out: set[Word] = set()
    for w in words:
        i = 0
        while i < len(w) and not V(w, i):
            i += 1
        j = len(w)
        while j > 0 and not V(w, j - 1):
            j -= 1
        if i >= 2:
            out.add(w[:i])
        if len(w) - j >= 2:
            out.add(w[j:])
    return out


def choose_changes(r: random.Random, pool: list[Word], n: int, exclude_kinds=(),
                   f: float = 0.0, allowed: set[str] | None = None,
                   allowed_clusters: set[Word] | None = None) -> list[SoundChange]:
    """Pick `n` changes that visibly affect the pool (between ~4% and 70% of words).

    For familiar families (high `f`), changes that would introduce sounds outside `allowed`,
    or word-edge clusters outside `allowed_clusters`, are usually skipped, so near traditions
    keep a familiar sound system.
    """
    chosen: list[SoundChange] = []
    facts = list(FACTORIES)
    r.shuffle(facts)
    cur = list(pool)
    for fac in facts:
        if len(chosen) >= n:
            break
        if fac.__name__ in exclude_kinds:
            continue
        inv = {p for w in cur for p in w}
        ch = fac(r, inv)
        if ch is None:
            continue
        new = [ch.apply(w) for w in cur]
        if allowed is not None:
            introduced = {p for w in new for p in w} - inv
            if introduced - allowed and r.random() < f:
                continue
        if allowed_clusters is not None:
            new_clusters = _edge_clusters(new) - _edge_clusters(cur) - allowed_clusters
            if new_clusters and r.random() < f:
                continue
        frac = sum(a != b for a, b in zip(cur, new)) / max(len(cur), 1)
        if 0.04 <= frac <= 0.7:
            chosen.append(ch)
            cur = new
    return chosen
