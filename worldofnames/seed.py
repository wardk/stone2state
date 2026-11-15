"""Deterministic, order-independent sub-seeding.

Every generator derives its own RNG from the world seed plus a path describing *what* is
being generated. Asking for one name never perturbs another, so generation can be lazy.
"""
from __future__ import annotations

import hashlib
import random


def derive(world_seed: int, *path: object) -> int:
    h = hashlib.blake2b(digest_size=8)
    h.update(str(world_seed).encode())
    for part in path:
        h.update(b"\x1f")
        h.update(repr(part).encode())
    return int.from_bytes(h.digest(), "big")


def rng(world_seed: int, *path: object) -> random.Random:
    return random.Random(derive(world_seed, *path))


def weighted(r: random.Random, items, weights):
    """Pick one item by weight (items and weights are parallel sequences)."""
    items = list(items)
    weights = list(weights)
    if not items:
        raise ValueError("weighted() on empty sequence")
    return r.choices(items, weights=weights, k=1)[0]


def weighted_dict(r: random.Random, d: dict):
    return weighted(r, d.keys(), d.values())
