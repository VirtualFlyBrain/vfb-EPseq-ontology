"""scripts/write_provenance.py: every project's provenance.json is current and valid."""

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
spec = importlib.util.spec_from_file_location("wp", REPO / "scripts" / "write_provenance.py")
wp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wp)
PROJECTS = sorted(p.parent.name for p in (REPO / "projects").glob("*/config.yaml"))


def test_every_project_has_current_provenance():
    assert {p: wp.check(p) for p in PROJECTS if wp.check(p)} == {}


def test_publication_copied_from_config():
    import yaml
    for p in PROJECTS:
        src = yaml.safe_load((REPO / "projects" / p / "config.yaml").read_text())["source"]
        pub = json.loads((REPO / "projects" / p / "provenance.json").read_text())["data_sources"][0]
        assert pub["id"] == src["doi"] and pub["label"] == src["title"]
        assert f"PMID:{src['pmid']}" in pub["xrefs"]


def test_hand_added_sources_and_checksums_kept():
    rec = json.loads((REPO / "projects" / "davis_2020" / "provenance.json").read_text())
    rec["data_sources"].append({"id": "FBlc0000000", "type": "previous_load", "label": "x"})
    rec["data_sources"][1]["files"][0]["sha256"] = "0" * 64
    merged = wp.merge(rec, wp.generated("davis_2020"))
    assert merged["data_sources"][-1]["id"] == "FBlc0000000"
    soft = merged["data_sources"][1]["files"][0]
    assert soft["sha256"] == "0" * 64 or (wp.CACHE / soft["path"]).exists()
