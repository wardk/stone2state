"""NamingEngine: the façade the world simulator talks to. Lazy, cached, deterministic."""
from __future__ import annotations

from collections import deque

from . import seed as sd
from .anchor import AnchorTradition, load_anchor
from .construct import Builder, Name, make
from .family import Genealogy
from .history.adaptation import adapt
from .history.contact import apply_contact
from .history.context import EntityRef, WorldContext
from .history.layers import exonym, resolve, stage_at
from .speech import speak, to_wav
from .tradition.tradition import NWord, Tradition


class NamingEngine:
    """Names for a world.

    `anchor` names the player's language (a JSON file in `anchors/`, or a path); None disables
    it. `home_region` is where the player starts: families nearer to it lean towards the
    anchor's sounds and spelling, distant ones stay exotic.
    """

    def __init__(self, world_seed: int, world: WorldContext, anchor: str | None = "frisian",
                 home_region: str | None = None):
        self.world_seed = world_seed
        self.world = world
        self.anchor = AnchorTradition(load_anchor(anchor)) if anchor else None
        regions = list(world.regions())
        self.home_region = home_region or (regions[0] if regions else None)
        self._familiarity: dict[str, float] | None = None
        self.genealogy = Genealogy(world_seed, world.cultures(),
                                   anchor=self.anchor.data if self.anchor else None,
                                   familiarity=self.familiarity)
        self._base: dict[str, Tradition] = {}
        self._trad: dict[str, Tradition] = {}
        self._names: dict[str, Name] = {}
        self._ethn: dict[str, Name] = {}
        self._clans: dict[tuple, NWord] = {}

    # --- familiarity -------------------------------------------------------------------------
    def familiarity(self, root: str) -> float:
        """1.0 for the family nearest the player's home, 0.0 for the farthest."""
        if self._familiarity is None:
            self._familiarity = self._compute_familiarity()
        return self._familiarity.get(root, 0.0)

    def _compute_familiarity(self) -> dict[str, float]:
        if self.home_region is None:
            return {}
        dist = {self.home_region: 0}
        queue = deque([self.home_region])
        while queue:
            reg = queue.popleft()
            for nb in self.world.neighbors(reg):
                if nb not in dist:
                    dist[nb] = dist[reg] + 1
                    queue.append(nb)
        parent = {c.id: c.parent for c in self.world.cultures()}

        def root(cid):
            while parent.get(cid) is not None:
                cid = parent[cid]
            return cid
        def nearest(present_only: bool) -> dict[str, int]:
            out: dict[str, int] = {}
            for reg in self.world.regions():
                for layer in self.world.layers(reg):
                    if present_only and layer.end is not None:
                        continue
                    r = root(layer.culture)
                    out[r] = min(out.get(r, 10 ** 6), dist.get(reg, 10 ** 6))
            return out
        # where a family lives today counts; extinct families fall back to where they lived
        near = {**nearest(False), **nearest(True)}
        far = max(near.values(), default=0)
        return {r: 1.0 - d / far if far else 1.0 for r, d in near.items()}

    # --- traditions --------------------------------------------------------------------------
    def base_tradition(self, culture: str) -> Tradition:
        """The tradition as inherited, before contact borrowing."""
        if self.anchor is not None and culture == self.anchor.id:
            return self.anchor
        if culture not in self._base:
            self._base[culture] = Tradition(self.genealogy, culture)
        return self._base[culture]

    def tradition(self, culture: str) -> Tradition:
        if self.anchor is not None and culture == self.anchor.id:
            return self.anchor
        if culture not in self._trad:
            tr = Tradition(self.genealogy, culture)
            apply_contact(self, tr)
            self._trad[culture] = tr
        return self._trad[culture]

    # --- names ---------------------------------------------------------------------------------
    def name_for(self, entity_id: str) -> Name:
        if entity_id not in self._names:
            ent = self.world.entity(entity_id)
            if ent.kind == "person":
                self._names[entity_id] = self._person(ent)
            else:
                self._names[entity_id] = resolve(self, ent)
        return self._names[entity_id]

    def exonym(self, entity_id: str, culture: str) -> Name:
        return exonym(self, self.world.entity(entity_id), culture)

    def familiar(self, entity_id: str) -> Name:
        """The name in the player's language: translated when transparent, else adapted."""
        if self.anchor is None:
            return self.name_for(entity_id)
        return self.exonym(entity_id, self.anchor.id)

    def ethnonym(self, culture: str, in_culture: str | None = None) -> Name:
        if culture not in self._ethn:
            tr = self.tradition(culture)
            b = Builder(tr, sd.rng(self.world_seed, "ethnonym", culture))
            self._ethn[culture] = make(tr, "people", b.people())
        own = self._ethn[culture]
        if in_culture is None or in_culture == culture:
            return own
        dst = self.tradition(in_culture)
        r = sd.rng(self.world_seed, "ethnonym", culture, in_culture)
        words = adapt(own.words, self.tradition(culture), dst, r, "people")
        return make(dst, "people", words, "exonym", f"for {own.spelling}",
                    history=own.history)

    def coin(self, ent: EntityRef, culture: str, at: int) -> Name:
        """A fresh native name for an entity in one culture at a point in time.

        Features avoid repeating names of same-kind siblings with lower ids; only
        lower ids are consulted, keeping resolution acyclic and order-independent.
        """
        taken: set[str] = set()
        mods: set[tuple] = set()
        if ent.kind != "person":
            for sid in sorted(self.world.entities(ent.region)):
                if sid >= ent.id:
                    break
                if self.world.entity(sid).kind == ent.kind:
                    sib = self.name_for(sid)
                    taken.update(s.spelling for s in sib.history)
                    mods.add(_modifier(sib))
        name = self._coin_once(ent, culture, at, 0)
        for attempt in range(1, 25):
            # prefer a name that neither repeats a sibling nor reuses its modifier
            if name.spelling not in taken and (_modifier(name) not in mods or attempt > 4):
                break
            name = self._coin_once(ent, culture, at, attempt)
        return name

    def _coin_once(self, ent: EntityRef, culture: str, at: int, attempt: int) -> Name:
        tr = self.tradition(culture)
        r = sd.rng(self.world_seed, "coin", ent.id, culture, attempt)
        b = Builder(tr, r)
        k = ent.kind
        if k == "river":
            words = b.within(b.river)
        elif k == "mountain":
            words = b.within(b.mountain)
        elif k in ("mountain_range", "continent", "island", "lake", "ocean", "sea"):
            words = b.within(lambda: b.geographic(k))
        elif k == "settlement":
            founder = Builder(tr, sd.rng(self.world_seed, "founder", ent.id, culture)).given("m")
            river = self._local(ent.region, "river", culture, at)
            people = self.ethnonym(culture).words[0]
            mountain = self._local(ent.region, "mountain", culture, at)
            words = b.within(lambda: b.settlement(river=river, founder=founder, people=people,
                                                  mountain=mountain))
        elif k == "region":
            people = self.ethnonym(culture).words[0]
            river = self._local(ent.region, "river", culture, at)
            words = b.within(lambda: b.region(people, river))
        else:
            raise ValueError(f"cannot coin a name for kind {k!r}")
        return make(tr, k, words, since=at)

    def _local(self, region: str, kind: str, culture: str, at: int) -> NWord | None:
        """The (first) local feature of a kind, as this culture would say it at time `at`."""
        ids = sorted(e for e in self.world.entities(region) if self.world.entity(e).kind == kind)
        if not ids:
            return None
        name = self.name_for(ids[0])
        st = stage_at(name, at)
        if st.tradition == culture:
            return st.words[0]
        r = sd.rng(self.world_seed, "local", ids[0], culture, at)
        return adapt([st.words[0]], self.tradition(st.tradition), self.tradition(culture), r,
                     kind)[0]

    def _person(self, ent: EntityRef) -> Name:
        culture = ent.attrs.get("culture")
        if culture is None:
            t = ent.founded if ent.founded is not None else 10 ** 9
            ls = [l for l in self.world.layers(ent.region) if l.active(t)] or \
                list(self.world.layers(ent.region))
            culture = sorted(ls, key=lambda l: l.start)[-1].culture
        tr = self.tradition(culture)
        sex = ent.attrs.get("sex", "m")
        b = Builder(tr, sd.rng(self.world_seed, "person", ent.id))
        father_given = None
        if ent.attrs.get("father"):
            fn = self.name_for(ent.attrs["father"])
            fg = fn.meta["given"]
            if fn.tradition != culture:
                r = sd.rng(self.world_seed, "father", ent.id)
                fg = adapt([fg], self.tradition(fn.tradition), tr, r, "person")[0]
            father_given = fg
        clan = None
        if ent.attrs.get("clan"):
            clan = self._clan(culture, ent.attrs["clan"], ent.attrs.get("home"))
        words, given = b.person(sex, father_given, clan)
        # players meet people by their short name; the full form is for formal contexts
        short = {"short": tr.spell([given]), "short_ipa": tr.ipa([given])}
        return make(tr, "person", words, meta={"given": given, "sex": sex, **short},
                    since=ent.founded)

    def _clan(self, culture: str, key: str, home: str | None) -> NWord:
        k = (culture, key)
        if k not in self._clans:
            tr = self.tradition(culture)
            settle = None
            if home:
                hn = self.name_for(home)
                if hn.tradition == culture:
                    settle = hn.words[0]
            b = Builder(tr, sd.rng(self.world_seed, "clan", culture, key))
            self._clans[k] = b.clan(settle)
        return self._clans[k]

    # --- pronunciation -------------------------------------------------------------------------
    def pronounce(self, name: Name) -> bytes:
        tr = self.tradition(name.tradition)
        samples = speak([w.phon for w in name.words], tr,
                        seed=sd.derive(self.world_seed, "voice", name.spelling) % (2 ** 32))
        return to_wav(samples)


def _modifier(name: Name) -> tuple:
    """The phonemes of a name's first element (its modifier, for modifier+head names)."""
    words = name.words
    return words[0].morphs[0].phon if words and words[0].morphs else ()
