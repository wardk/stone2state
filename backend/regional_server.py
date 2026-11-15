"""Static viewer plus lazy 1 km refinement endpoints.

Run ``python -m backend.regional_server`` from the project root after exporting
``output/world.json``. The parent export is read on the first request.

``/api/refinement/overview`` serves the small 25 km raster of the inspector.
``/api/tile``, ``/api/tile/region`` and ``/api/tile/local`` serve tile-local
refinement (``docs/regional_refinement.md``): one 1 km tile, a 5 km
aggregate, and the 1 km window the inspector draws.
``/api/tile/mosaic`` serves a selected 125 km, 1 km-resolution layer.
"""
from __future__ import annotations

import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlsplit

from .parent_export import parent_fingerprint, parent_from_export
from .refinement_overview import build_refinement_overview
from .tile_views import TileSource

OVERVIEW_PATH = "/api/refinement/overview"
TILE_PATHS = ("/api/tile", "/api/tile/region", "/api/tile/local", "/api/tile/mosaic")


class RegionalHandler(SimpleHTTPRequestHandler):
    parent = None
    parent_mtime = None
    parent_values = "unrounded"
    fingerprint: str | None = None
    overview: bytes | None = None
    tile_source: TileSource | None = None
    lock = Lock()
    world_path = Path("output/world.json")
    regional_parent_path = Path("output/regional_parent.json")

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path not in (*TILE_PATHS, OVERVIEW_PATH):
            return super().do_GET()
        try:
            if url.path != OVERVIEW_PATH:
                query = parse_qs(url.query, strict_parsing=True)
                x, y = int(query["x"][0]), int(query["y"][0])
            handler = type(self)
            with handler.lock:
                world_mtime = handler.world_path.stat().st_mtime_ns
                source_path = (handler.regional_parent_path
                               if handler.regional_parent_path.exists() and
                               handler.regional_parent_path.stat().st_mtime_ns >= world_mtime
                               else handler.world_path)
                mtime = (str(source_path), source_path.stat().st_mtime_ns)
                if handler.parent is None or mtime != handler.parent_mtime:
                    with source_path.open(encoding="utf-8") as source:
                        handler.parent = parent_from_export(json.load(source))
                    handler.parent_mtime = mtime
                    # world.json holds rounded display values; seasonal budgets
                    # only close against the unrounded compact parent export.
                    handler.parent_values = ("unrounded" if source_path == handler.regional_parent_path
                                             else "rounded_display")
                    handler.fingerprint = parent_fingerprint(handler.parent)
                    handler.overview = None
                    handler.tile_source = None
                topology = handler.parent.topology
                if url.path == OVERVIEW_PATH:
                    if handler.overview is None:
                        handler.overview = json.dumps(build_refinement_overview(handler.parent),
                                                      separators=(",", ":"), allow_nan=False).encode()
                    payload = handler.overview
                else:
                    if handler.tile_source is None:
                        handler.tile_source = TileSource(handler.parent)
                    source = handler.tile_source
                    if url.path == "/api/tile":
                        if not (0 <= x < topology.grid_width and 0 <= y < topology.grid_height):
                            raise ValueError("selected parent cell is outside the world")
                        result = source.tile_payload(x, y)
                    elif url.path == "/api/tile/mosaic":
                        result = source.mosaic_view(x, y, query["layer"][0])
                    elif url.path == "/api/tile/region":
                        result = source.region_view(x, y)
                    else:
                        result = source.local_view(x, y)
                    result["parent_source"] = handler.parent_mtime[0].replace("\\", "/")
                    result["parent_values"] = handler.parent_values
                    result["parent_fingerprint"] = handler.fingerprint
                    payload = json.dumps(result, separators=(",", ":"), allow_nan=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (KeyError, IndexError, ValueError, FileNotFoundError) as error:
            payload = json.dumps({"error": str(error)}).encode()
            self.send_response(400)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int, nargs="?", default=8000)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("", args.port), RegionalHandler)
    print(f"Regional viewer: http://localhost:{args.port}/frontend/", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
