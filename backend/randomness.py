from __future__ import annotations

import hashlib


def derive_seed(
    world_seed: int,
    layer: str,
    parent_id: str = "world",
    detail_level: str = "coarse",
) -> int:
    """Derive a stable seed without depending on Python's randomized hash()."""
    encoded = tuple(part.encode("utf-8") for part in (str(world_seed), layer, parent_id, detail_level))
    payload = b"".join(len(part).to_bytes(4, "big") + part for part in encoded)
    digest = hashlib.blake2b(payload, digest_size=8, person=b"rpg-worldgen").digest()
    return int.from_bytes(digest, "big", signed=False)
