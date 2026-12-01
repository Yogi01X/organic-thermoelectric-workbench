import json
from pathlib import Path

from paperwork.guide_view import load_guide_manifest
from scripts.export_public_guide import PUBLIC_DIR, expected_public_files, public_asset_names, render_public


def test_public_export_is_relative_read_only_and_complete():
    body = render_public()
    assert "Traceable literature-to-data pipeline" in body
    assert 'href="./guide.css"' in body
    assert 'src="./guide.js"' in body
    assert 'src="./source-library.png"' in body
    for forbidden in ("/guide/assets/", "127.0.0.1", "OneDrive", "yg423", 'href="/polymers', 'href="/structures', 'href="/properties', 'href="/quality'):
        assert forbidden not in body
    marker = '<script type="application/json" id="guide-data">'
    payload = json.loads(body.split(marker, 1)[1].split("</script>", 1)[0])
    assert payload["mode"] == "static"
    assert all("live_url" not in scene for scene in payload["scenes"])
    assert set(public_asset_names()) == {
        "guide.css", "guide.js", "mindmap.png", "source-library.png", "polymer-registry.png",
        "structure-registry.png", "property-matrix.png", "property-matrix-before.png",
    }


def test_property_filter_replay_has_two_real_frames():
    scene = next(item for item in load_guide_manifest()["scenes"] if item["id"] == "property-matrix")
    assert scene["before_image"] == "property-matrix-before.png"
    assert scene["image"] == "property-matrix.png"
    assert "36 of 226" in scene["completed_action"]


def test_generated_public_files_match_guide_source_and_exclude_documents():
    expected = expected_public_files()
    assert expected
    for name, content in expected.items():
        assert Path(name).suffix in {".html", ".css", ".js", ".png"}
        assert (PUBLIC_DIR / name).is_file(), name
        assert (PUBLIC_DIR / name).read_bytes() == content, name
