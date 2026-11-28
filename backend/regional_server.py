"""Static viewer plus lazy 1 km refinement endpoints.

Run ``python -m backend.regional_server`` from the project root after exporting
``output/world.json``. The parent export is read on the first request.

``/api/refinement/overview`` serves the small 25 km raster of the inspector.
``/api/tile``, ``/api/tile/region`` and ``/api/tile/local`` serve tile-local
refinement (``docs/regional_refinement.md``): one 1 km tile, a 5 km
aggregate, and the 1 km window the inspector draws.
``/api/tile/mosaic`` serves a selected 125 km, 1 km-resolution layer.
``/api/species-editor`` serves the local species catalogue editor.
``/api/food/tile`` evaluates a selected tile's reference or named food scenario.
"""
from __future__ import annotations

import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
import json
from pathlib import Path
from subprocess import TimeoutExpired
from threading import Lock
from urllib.parse import parse_qs, urlsplit

from .parent_export import parent_fingerprint, parent_from_export
from .food_service import FOOD_INPUTS_FILENAME, evaluate_tile_food, read_food_inputs
from .refinement_overview import build_refinement_overview
from .tile_views import TileSource

OVERVIEW_PATH = "/api/refinement/overview"
TILE_PATHS = ("/api/tile", "/api/tile/region", "/api/tile/local", "/api/tile/mosaic")
EDITOR_PATH = "/api/species-editor"
FOOD_PATH = "/api/food/tile"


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
    editor_store = None
    food_inputs = None
    food_inputs_revision = None

    def handle_food(self, query_string):
        try:
            query = parse_qs(query_string, strict_parsing=True)
            handler = type(self)
            path = handler.world_path.with_name(FOOD_INPUTS_FILENAME)
            if not path.exists():
                return self.editor_response(404, {"error": "Regenerate the world export to serve food traces."})
            revision = (path.stat().st_mtime_ns, handler.world_path.stat().st_mtime_ns)
            with handler.lock:
                if handler.food_inputs_revision != revision:
                    handler.food_inputs = read_food_inputs(path)
                    handler.food_inputs_revision = revision
                world = handler.food_inputs
            export_id = world["reference_food_support"]["export_id"]
            if int(query["seed"][0]) != world["seed"] or query.get("export", [None])[0] != export_id:
                return self.editor_response(409, {"error": "The selected world differs from the server food export."})
            result = evaluate_tile_food(
                world, int(query["x"][0]), int(query["y"][0]), query.get("mode", ["reference"])[0],
                query.get("water", ["conservative"])[0], float(query.get("hectares", ["0"])[0]),
                query.get("rotation", ["0"])[0] == "1", query.get("unavailable", []),
            )
            return self.editor_response(200, result)
        except (OSError, RuntimeError, TimeoutExpired):
            return self.editor_response(503, {"error": "Server production evaluation is unavailable."})
        except (KeyError, ValueError, TypeError) as error:
            return self.editor_response(400, {"error": str(error)})

    def is_local_editor_request(self):
        port = self.server.server_port
        hosts = {"localhost", "127.0.0.1", "[::1]"}
        allowed = {f"{host}:{port}" for host in hosts}
        if port == 80:
            allowed.update(hosts)
        return ip_address(self.client_address[0]).is_loopback and self.headers.get("Host", "").lower() in allowed

    def editor_response(self, status, value):
        data = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_editor(self, action=None):
        if not self.is_local_editor_request():
            return self.editor_response(403, {"error": "Open the editor on the server computer using localhost."})
        if action is not None and self.headers.get("Origin") != f"http://{self.headers['Host'].lower()}":
            return self.editor_response(403, {"error": "Open the editor from the same local server address."})
        try:
            from .species_editor import DEFAULT_STORE, Conflict
        except ModuleNotFoundError as error:
            if error.name != "yaml":
                raise
            return self.editor_response(503, {
                "error": "PyYAML is missing. Install the project requirements in the server's Python environment and restart it.",
            })

        store = self.editor_store if self.editor_store is not None else DEFAULT_STORE
        try:
            if action is None:
                return self.editor_response(200, store.read())
            if self.headers.get_content_type() != "application/json":
                return self.editor_response(415, {"error": "Expected an application/json request."})
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8_000_000:
                return self.editor_response(413, {"error": "Expected a request body under 8 MB."})
            request = json.loads(self.rfile.read(length))
            json.dumps(request, allow_nan=False)
            if not isinstance(request, dict):
                raise ValueError("Expected a JSON object.")
            return self.editor_response(200, store.apply(action, request))
        except Conflict as error:
            return self.editor_response(409, {"error": str(error)})
        except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
            return self.editor_response(400, {"error": str(error)})

    def do_POST(self):
        path = urlsplit(self.path).path
        if path.startswith(EDITOR_PATH + "/"):
            return self.handle_editor(path[len(EDITOR_PATH) + 1:])
        return self.send_error(501, "Unsupported method ('POST')")

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path == FOOD_PATH:
            return self.handle_food(url.query)
        if url.path == EDITOR_PATH:
            return self.handle_editor()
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
    print(f"Regional viewer: http://localhost:{server.server_port}/frontend/", flush=True)
    print(f"Species catalogue editor: http://localhost:{server.server_port}/frontend/nature/editor/", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
