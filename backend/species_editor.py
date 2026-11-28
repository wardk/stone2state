"""Run the local species catalogue editor and its Fauna & Flora preview."""
from __future__ import annotations

import argparse
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock
from urllib.parse import unquote, urlsplit
import webbrowser

from .regional_server import RegionalHandler
from .production_mode_guide import GUIDE, guide_bytes
from .species_catalogue import (
    APPROVED, RUNTIME, ROOT, CODE, DISPERSAL, GUILDS, LEGACY_FIELDS, LIVESTOCK_SYSTEMS, METRICS, USES,
    atomic_write, dump_yaml, load_yaml, merge_submission, product_land_capabilities, product_options, production_mode_labels,
    production_options, project, require_valid, runtime_bytes,
    validate,
)

DRAFT = ROOT / "output/species_catalog.draft.yaml"
PREVIEW = ROOT / "output/species_catalog.preview.json"


class Conflict(ValueError):
    pass


class EditorStore:
    def __init__(self, approved=APPROVED, runtime=RUNTIME, draft=DRAFT, preview=PREVIEW, guide=None):
        self.approved, self.runtime, self.draft, self.preview = approved, runtime, draft, preview
        self.guide = guide
        self.lock = Lock()

    def snapshot(self):
        approved_data = self.approved.read_bytes()
        approved = load_yaml(approved_data.decode("utf-8-sig"))
        require_valid(approved)
        live_data = self.runtime.read_bytes()
        live_catalogue = json.loads(live_data)
        draft_data = self.draft.read_bytes() if self.draft.exists() else None
        return {
            "revision": sha256(b"".join(sha256(data).digest() for data in
                                       (approved_data, live_data, draft_data or b""))).hexdigest(),
            "approved": approved,
            "draft": load_yaml(draft_data.decode("utf-8-sig")) if draft_data is not None else approved,
            "published": [*live_catalogue["species"], *live_catalogue.get("production_species", [])],
            "in_sync": runtime_bytes(approved) == live_data,
        }

    def reviewed(self, state, draft):
        if not isinstance(draft, dict) or not all(isinstance(draft.get(key), list) for key in ("species", "resources")):
            raise ValueError("Expected a draft with species and resources lists.")
        for collection in ("species", "resources"):
            if any(not isinstance(entry, dict) or not isinstance(entry.get("id"), str)
                   or not CODE.fullmatch(entry["id"]) for entry in draft[collection]):
                raise ValueError(f"Each {collection} record must have a valid ID.")
        issues = validate(draft)
        invalid = {item["path"].split(".")[1] for item in issues
                   if item["path"].startswith("species.")}
        return state | {
            "draft": draft, "issues": issues,
            "projected": [project(entry) for entry in draft["species"]
                          if entry.get("runtime") is True and entry["id"] not in invalid],
            "options": {"metrics": METRICS, "legacy": LEGACY_FIELDS, "guilds": GUILDS,
                        "dispersal": DISPERSAL, "uses": USES, "products": product_options(),
                        "production_systems": {key: item.name for key, item in production_options().items()},
                        "product_land_capabilities": product_land_capabilities(),
                        "production_modes": production_mode_labels(crop_only=True),
                        "livestock_systems": LIVESTOCK_SYSTEMS},
        }

    def read(self):
        with self.lock:
            state = self.snapshot()
            return self.reviewed(state, state["draft"])

    def apply(self, action, request):
        with self.lock:
            state = self.snapshot()
            if request.get("revision") != state["revision"]:
                raise Conflict("Catalogue files changed. Reload the editor before saving or publishing.")
            draft = request.get("draft")
            if action == "import":
                draft = merge_submission(draft, load_yaml(request["submission"]))
            response = self.reviewed(state, draft)
            if action in {"save", "import"}:
                atomic_write(self.draft, dump_yaml(draft))
                return response | {"revision": self.snapshot()["revision"]}
            if action == "validate":
                return response
            if action == "preview":
                require_valid(draft)
                atomic_write(self.preview, runtime_bytes(draft))
                return response
            if action != "publish":
                raise ValueError("Unknown editor action.")
            if not state["in_sync"]:
                raise Conflict("Approved YAML and runtime JSON differ. Rebuild the JSON before publishing.")

            selected = request.get("selected")
            if not isinstance(selected, list) or not selected or any(not isinstance(item, str) for item in selected):
                raise ValueError("Select records to approve.")
            selected = set(selected)
            pending = [row["id"] for key in ("species", "resources") for row in draft[key] if row["id"] in selected]
            if not selected <= set(pending):
                raise ValueError("Selection contains a record absent from the draft.")
            if len(pending) != len(selected):
                raise ValueError("Selected IDs must be unique across the catalogue.")
            approved = state["approved"]
            candidate = dict(approved)
            for key in ("species", "resources"):
                existing = {row["id"]: row for row in approved[key]}
                for record in draft[key]:
                    if record["id"] in selected:
                        existing[record["id"]] = record
                candidate[key] = list(existing.values())
            require_valid(candidate)
            guide = guide_bytes(candidate, self.guide) if self.guide is not None else None
            runtime = runtime_bytes(candidate)
            if self.snapshot()["revision"] != state["revision"]:
                raise Conflict("Catalogue files changed during review. Reload the editor.")
            # Save all draft work before replacing the approved pair. Restore the
            # original YAML if replacing the generated JSON fails.
            atomic_write(self.draft, dump_yaml(draft))
            previous_yaml = self.approved.read_bytes()
            previous_runtime = self.runtime.read_bytes()
            atomic_write(self.approved, dump_yaml(candidate))
            try:
                atomic_write(self.runtime, runtime)
            except OSError:
                atomic_write(self.approved, previous_yaml)
                raise
            if guide is not None:
                try:
                    atomic_write(self.guide, guide)
                except OSError:
                    atomic_write(self.approved, previous_yaml)
                    atomic_write(self.runtime, previous_runtime)
                    raise
            state = self.snapshot()
            return self.reviewed(state, state["draft"])


DEFAULT_STORE = EditorStore(guide=GUIDE)


class EditorHandler(RegionalHandler):
    world_path = ROOT / "output/world.json"
    regional_parent_path = ROOT / "output/regional_parent.json"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self):
        if not self.is_local_editor_request():
            return self.send_error(403)
        return super().do_GET()

    def send_head(self):
        path = unquote(urlsplit(self.path).path)
        allowed = {"/output/world.json", "/output/species_catalog.preview.json",
                   "/backend/data/species_catalog.json"}
        if not self.is_local_editor_request():
            return self.send_error(403)
        if path not in allowed:
            if not path.startswith("/frontend/") or ".." in path.split("/") or "\\" in path:
                return self.send_error(404)
            if not Path(self.translate_path(self.path)).resolve().is_relative_to(ROOT / "frontend"):
                return self.send_error(404)
        return super().send_head()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8018)
    parser.add_argument("--open", action="store_true", help="Open the editor in the default browser.")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), EditorHandler) as server:
        url = f"http://127.0.0.1:{server.server_port}/frontend/nature/editor/"
        print(f"Species catalogue editor: {url}", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
