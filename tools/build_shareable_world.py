"""Build one offline HTML file from the current world export and viewer."""

from __future__ import annotations

import base64
import re
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
SOURCE = ROOT / "output" / "world.json"
TARGET = ROOT / "output" / "stone2state-share.html"


def embedded_world(target) -> None:
    compressor = zlib.compressobj(level=6, wbits=31)
    pending = bytearray()

    def flush_lines() -> None:
        while len(pending) >= 768 * 1024:
            chunk = bytes(pending[: 768 * 1024])
            del pending[: 768 * 1024]
            target.write(base64.b64encode(chunk).decode("ascii") + "\n")

    with SOURCE.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            pending.extend(compressor.compress(chunk))
            flush_lines()
    pending.extend(compressor.flush())
    flush_lines()
    if pending:
        target.write(base64.b64encode(pending).decode("ascii") + "\n")


def main() -> None:
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    css = (FRONTEND / "style.css").read_text(encoding="utf-8")
    sailing = (FRONTEND / "sailing.js").read_text(encoding="utf-8")
    world_columns = (FRONTEND / "world_columns.js").read_text(encoding="utf-8")
    app = (FRONTEND / "app.js").read_text(encoding="utf-8")

    html = re.sub(r'<link rel="stylesheet" href="style.css[^\"]*">',
                  lambda _: f"<style>\n{css}\n</style>", html, count=1)
    html = re.sub(r'\s*<a class="legacy-link" href="[^\"]+">[^<]*</a>', "", html)
    html = html.replace("<body>", '<body>\n<div class="share-notice">Offline copy of the current world · Regional and local refinement require the local server.</div>')
    html = html.replace("</style>", """\n.share-notice{padding:8px 16px;background:#214d5a;color:#fff;font:13px system-ui;text-align:center}
.atlas-source,#openRegion,#openRefinement{display:none!important}
</style>""", 1)

    loader = """<script>
async function loadEmbeddedWorld(){
  const source=document.getElementById('embedded-world');
  const parts=[];
  for(const line of source.textContent.trim().split('\\n')){
    const raw=atob(line.trim());
    const bytes=new Uint8Array(raw.length);
    for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
    parts.push(bytes);
  }
  source.remove();
  const compressed=new Blob(parts);
  return new Response(compressed.stream().pipeThrough(new DecompressionStream('gzip'))).json();
}
</script>
<script>\n""" + world_columns.replace("</script", "<\\/script") + "\n</script>\n<script>\n" + sailing.replace("</script", "<\\/script") + "\n</script>\n<script>\n" + app.replace(
        'fetch("../output/world.json",{cache:"no-store"}).then(r=>{if(!r.ok)throw Error(r.status);return r.json();})',
        'loadEmbeddedWorld()'
    ).replace("</script", "<\\/script") + "\n</script>"
    assert "loadEmbeddedWorld().then(world=>" in loader
    html = re.sub(r'<script src="world_columns.js[^\"]*"></script>\s*<script src="sailing.js[^\"]*"></script>\s*<script src="app.js[^\"]*"></script>',
                  lambda _: loader, html, count=1)

    marker = "<script id=\"embedded-world\" type=\"application/octet-stream\">\n"
    with TARGET.open("w", encoding="utf-8", newline="\n") as target:
        before, after = html.split("<script>\nasync function loadEmbeddedWorld", 1)
        target.write(before)
        target.write(marker)
        embedded_world(target)
        target.write("</script>\n<script>\nasync function loadEmbeddedWorld" + after)
    print(f"Created {TARGET} ({TARGET.stat().st_size / 1024 / 1024:.1f} MiB)")


if __name__ == "__main__":
    main()
