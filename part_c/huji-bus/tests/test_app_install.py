"""The site can be installed as an app: the manifest is complete and every file the
service worker saves for offline use exists (one missing file would make its install fail)."""
import json
import pathlib
import re
import struct

ROOT = pathlib.Path(__file__).resolve().parent.parent


def png_size(path):
    head = path.read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n", path
    return struct.unpack(">II", head[16:24])


def test_manifest_and_offline_files():
    m = json.loads((ROOT / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert m["display"] == "standalone" and m["start_url"] == "./" and m["scope"] == "./"
    assert m["short_name"] == "huji-bus" and m["theme_color"] and m["background_color"]
    icons = {(i["sizes"], i.get("purpose", "any")): i["src"] for i in m["icons"]}
    for key in [("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")]:
        w, h = png_size(ROOT / icons[key])
        assert f"{w}x{h}" == key[0], icons[key]

    html = (ROOT / "index.html").read_text(encoding="utf-8")
    assert '<link rel="manifest" href="manifest.webmanifest">' in html
    assert "serviceWorker.register('sw.js')" in html

    sw = (ROOT / "sw.js").read_text(encoding="utf-8")
    shell = re.findall(r"'([^']+)'", sw[sw.index("const SHELL"):sw.index("];")])
    assert "index.html" in shell and "data/trips.json" in shell and "wasm/sort.wasm" in shell
    for f in shell:
        if f != "./":
            assert (ROOT / f).is_file(), f
    # every local file the page loads is saved for offline use
    for f in re.findall(r'(?:src|href)="(?:\./)?((?:js|vendor|icons)/[^"]+|favicon\.svg)"', html):
        assert f in shell, f
    for f in re.findall(r'"\./(vendor/[^"]+)"', html):
        assert f in shell, f
