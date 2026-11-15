"""Tradition families: a shallow genealogical model.

A culture tree (supplied by the world) is mapped onto naming traditions. The root of each tree
is a family with a proto-phonology, a proto-lexicon of name elements and default conventions.
Every descendant node adds a few ordered sound changes. A tradition's forms are its proto-forms
run through all changes on its path, so related traditions share elements with regular
correspondences. No ancestral language is ever generated beyond the elements naming needs.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import seed as sd
from .orthography import STYLES
from .phonetics.segments import SEGMENTS
from .tradition.elements import AFFIXES, CONCEPTS, GIVEN_STOCK, OLD_ROOTS
from .tradition.inventory import proto_inventory
from .tradition.phonotactics import ProtoPhonotactics, is_v
from .tradition.soundchange import SoundChange, apply_all, choose_changes

Word = tuple[str, ...]
POOL_SIZE = 160


@dataclass(frozen=True)
class CultureSpec:
    """A culture node as known to the world simulator."""
    id: str
    parent: str | None = None
    extinct: bool = False


@dataclass
class Family:
    world_seed: int
    root_id: str
    proto: ProtoPhonotactics
    compound_order: str          # "mod-head" or "head-mod"
    gender: bool
    person_style: str            # dithematic / patronymic / clan / mono
    patronymic: str              # "suffix" (Xson) or "prefix" (ben X)
    ortho_style: str
    familiarity: float = 0.0     # 1 = the player's home, 0 = farthest away
    _roots: dict = field(default_factory=dict, repr=False)

    @classmethod
    def generate(cls, world_seed: int, root_id: str, f: float = 0.0,
                 anchor=None) -> "Family":
        r = sd.rng(world_seed, "family", root_id)
        c, v, w = proto_inventory(r, f, anchor)
        proto = ProtoPhonotactics.generate(r, c, v, w, f, anchor)
        p_modhead = 0.65
        if anchor is not None:
            target = 0.95 if anchor.compound_order == "mod-head" else 0.05
            p_modhead = (1 - f) * p_modhead + f * target
        fam = cls(
            world_seed=world_seed, root_id=root_id, proto=proto,
            compound_order="mod-head" if r.random() < p_modhead else "head-mod",
            gender=r.random() < 0.5,
            person_style=r.choices(["dithematic", "patronymic", "clan", "mono"],
                                   [35, 35, 15, 15])[0],
            patronymic="suffix" if r.random() < 0.6 else "prefix",
            ortho_style=r.choice(STYLES),
            familiarity=f,
        )
        if anchor is not None and f > 0.6:
            fam.ortho_style = "anchor"
        return fam

    def root(self, key) -> Word:
        """Proto-form for a concept, affix, given-name root ("given:i") or old root ("old:i")."""
        if key in self._roots:
            return self._roots[key]
        r = sd.rng(self.world_seed, "family", self.root_id, "root", key)
        p = self.proto
        if isinstance(key, str) and key in AFFIXES:
            form = self._affix(r, AFFIXES[key][1])
        elif isinstance(key, str) and key in CONCEPTS:
            cat, nsyl = CONCEPTS[key]
            if nsyl is None and cat in ("theme", "settle"):
                # compounding elements stay short so compounds stay pronounceable
                nsyl = 1 if p.complexity != "simple" or r.random() < 0.5 else 2
            form = p.word(r, nsyl)
        elif isinstance(key, str) and key.startswith("old:"):
            form = p.word(r, r.choice([1, 2, 2]))
        elif isinstance(key, str) and key.startswith("given:"):
            form = p.word(r, r.choice([1, 2, 2]) if p.complexity != "complex" else
                          r.choice([1, 1, 2]))
        else:
            form = p.word(r)
        self._roots[key] = form
        return form

    def _affix(self, r, shape: str) -> Word:
        p = self.proto
        vowels = [x for x in p.vowels if not SEGMENTS[x].long]
        vw = [p.weights.get(x, .1) for x in vowels]
        onsets = [c for c in p.consonants if c not in ("ʔ", "h")]
        ow = [p.weights.get(x, .1) for x in onsets]
        codas = p.coda_singles if p.coda_singles and p.final_coda else []

        def V():
            return r.choices(vowels, vw)[0]

        def O():
            return r.choices(onsets, ow)[0]

        def K():
            return r.choice(codas) if codas else None

        out: list[str] = []
        for i, ch in enumerate(shape):
            if ch == "V":
                out.append(V())
            elif ch == "C":
                last = i == len(shape) - 1
                if last:
                    k = K()
                    if k:
                        out.append(k)
                    else:
                        out += [O(), V()]
                else:
                    out.append(O())
        return tuple(out)


class Genealogy:
    """Culture tree → families, sound-change paths and reflexes. Everything lazy and cached."""

    def __init__(self, world_seed: int, specs, anchor=None, familiarity=None):
        self.world_seed = world_seed
        self.specs: dict[str, CultureSpec] = {s.id: s for s in specs}
        self._families: dict[str, Family] = {}
        self._own: dict[str, list[SoundChange]] = {}
        self._pool: dict[str, list[Word]] = {}
        self._evolved: dict[tuple, Word] = {}
        self.anchor = anchor
        self.familiarity = familiarity or (lambda root: 0.0)

    def children(self, cid: str) -> list[str]:
        return [s.id for s in self.specs.values() if s.parent == cid]

    def path(self, cid: str) -> list[str]:
        out = []
        cur: str | None = cid
        while cur is not None:
            out.append(cur)
            cur = self.specs[cur].parent
        return out[::-1]

    def root_of(self, cid: str) -> str:
        return self.path(cid)[0]

    def depth(self, cid: str) -> int:
        return len(self.path(cid)) - 1

    def related(self, a: str, b: str) -> int:
        """Number of shared ancestors (0 = different families)."""
        pa, pb = self.path(a), self.path(b)
        n = 0
        for x, y in zip(pa, pb):
            if x != y:
                break
            n += 1
        return n

    def family(self, cid: str) -> Family:
        root = self.root_of(cid)
        if root not in self._families:
            f = self.familiarity(root) if self.anchor is not None else 0.0
            self._families[root] = Family.generate(self.world_seed, root, f, self.anchor)
        return self._families[root]

    # --- sound change paths -----------------------------------------------------------------
    def proto_pool(self, root: str) -> list[Word]:
        fam = self.family(root)
        r = sd.rng(self.world_seed, "pool", root)
        words = [fam.proto.word(r) for _ in range(POOL_SIZE)]
        # realistic medial clusters: root + suffix combinations
        for i in range(POOL_SIZE // 3):
            a = fam.root(r.choice(list(CONCEPTS)))
            b = fam.root(r.choice(list(AFFIXES)))
            words.append(a + b)
        words += [fam.root(k) for k in self.lexicon_keys()]
        # probes: every cluster the proto-phonotactics allows, in initial, medial, final position
        p = fam.proto
        v = max(p.vowels, key=lambda x: (p.weights.get(x, 0), x))
        c0 = max((c for c in p.consonants if c not in ("ʔ", "h", "j", "w")),
                 key=lambda x: (p.weights.get(x, 0), x))
        for oc in p.onset_clusters:
            words += [oc + (v,), (c0, v) + oc + (v,)]
        for cd in [(c,) for c in p.coda_singles] + list(p.coda_clusters):
            words.append((c0, v) + cd + (c0, v))
            if p.final_coda:
                words.append((c0, v) + cd)
        return words

    @staticmethod
    def lexicon_keys() -> list[str]:
        return list(CONCEPTS) + list(AFFIXES) + [f"given:{i}" for i in range(GIVEN_STOCK)] + \
            [f"old:{i}" for i in range(OLD_ROOTS)]

    def own_changes(self, cid: str) -> list[SoundChange]:
        if cid not in self._own:
            spec = self.specs[cid]
            if spec.parent is None:
                self._own[cid] = []
            else:
                r = sd.rng(self.world_seed, "changes", cid)
                n = r.choice([2, 3, 3, 4]) if self.depth(cid) == 1 else r.choice([1, 2, 2, 3])
                exclude = {c.kind for p in self.path(cid)[:-1] for c in self.own_changes(p)}
                fam = self.family(cid)
                allowed = clusters = None
                if self.anchor is not None:
                    # familiar families avoid changes that create unfamiliar sounds/clusters
                    allowed = self.anchor.phonemes | {p for p, s in SEGMENTS.items()
                                                      if s.weight >= 0.3}
                    clusters = set(self.anchor.onsets) | set(self.anchor.codas)
                self._own[cid] = choose_changes(r, self.pool(spec.parent), n, exclude,
                                                fam.familiarity, allowed, clusters)
        return self._own[cid]

    def changes(self, cid: str) -> list[SoundChange]:
        return [c for p in self.path(cid) for c in self.own_changes(p)]

    def spelling_changes(self, cid: str) -> list[SoundChange]:
        """Ancestors' changes in full, plus only the changes this tradition wrote down."""
        anc = [c for p in self.path(cid)[:-1] for c in self.own_changes(p)]
        return anc + [c for c in self.own_changes(cid) if c.written]

    def pool(self, cid: str) -> list[Word]:
        if cid not in self._pool:
            base = self.proto_pool(self.root_of(cid))
            self._pool[cid] = [self.evolve(cid, w) for w in base]
        return self._pool[cid]

    def evolve(self, cid: str, proto: Word) -> Word:
        key = (cid, proto)
        if key not in self._evolved:
            spec = self.specs[cid]
            if spec.parent is None:
                out = tuple(proto)
            else:
                out = apply_all(self.evolve(spec.parent, proto), self.own_changes(cid))
            self._evolved[key] = out
        return self._evolved[key]

    def evolve_spelling(self, cid: str, proto: Word) -> Word:
        spec = self.specs[cid]
        if spec.parent is None:
            return tuple(proto)
        return apply_all(self.evolve(spec.parent, proto),
                         [c for c in self.own_changes(cid) if c.written])

    def reflex(self, cid: str, key) -> tuple[Word, Word]:
        proto = self.family(cid).root(key)
        return self.evolve(cid, proto), self.evolve_spelling(cid, proto)

    def stress(self, cid: str) -> str:
        """Stress rule: inherited from the family, occasionally shifted along the path."""
        rule = self.family(cid).proto.stress
        for p in self.path(cid)[1:]:
            r = sd.rng(self.world_seed, "stress", p)
            if r.random() < 0.15:
                rule = r.choice(["initial", "penult", "final", "weight"])
        return rule


def has_vowel(w: Word) -> bool:
    return any(is_v(p) for p in w)
