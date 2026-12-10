"""scripts/check_sources_online.py's comparison logic, offline (fake FlyBase / PubMed / GEO records)."""

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
spec = importlib.util.spec_from_file_location("cso", REPO / "scripts" / "check_sources_online.py")
cso = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cso)


def _records():
    cfg = {"source": {"geo_series": "GSE5", "bioproject": "PRJNA9", "publication": "FlyBase:FBrf0000001",
                      "pmid": "1", "doi": "10.1/x", "pmcid": "PMC2", "title": "A paper", "journal": "Nature",
                      "first_author": "Özel", "year": 2021},
           "dataset": {"title": "A series title. Only the controls are included."}}
    fb = {"FBrf0000001": {"year": "2021", "first_author": "Ozel", "pmid": "1", "title": "A paper."}}
    pm = {"1": {"title": "A paper.", "pubdate": "2021 Jan", "authors": [{"name": "Özel MN"}],
                "articleids": [{"idtype": "doi", "value": "10.1/X"}, {"idtype": "pmc", "value": "PMC2"}],
                "source": "Nature", "fulljournalname": "Nature"}}
    gd = {"GSE5": {"bioproject": "PRJNA9", "pubmedids": ["1"], "title": "A series title"}}
    return cfg, fb, pm, gd


def test_matching_sources_pass():
    assert cso.check(*_records()) == ([], [])


def test_mismatches_fail():
    cfg, fb, pm, gd = _records()
    cfg["source"]["year"] = 2020
    gd["GSE5"]["bioproject"] = "PRJNA8"
    cfg["dataset"]["title"] = "Something else"
    probs, _ = cso.check(cfg, fb, pm, gd)
    assert len(probs) == 4          # FlyBase year, PubMed year, BioProject, title
    cfg["dataset"]["title_source"] = "FlyBase dataset description"
    assert len(cso.check(cfg, fb, pm, gd)[0]) == 3


def test_pending_publication():
    cfg, fb, pm, gd = _records()
    cfg["source"]["publication_pending"] = True
    probs, notes = cso.check(cfg, {}, pm, gd)
    assert probs == [] and any("pending" in n for n in notes)
    cfg["source"].pop("publication_pending")
    assert cso.check(cfg, {}, pm, gd)[0] == ["FBrf0000001 not in FlyBase Chado"]


def test_paper_ids_checked_against_pubmed():
    cfg, fb, pm, gd = _records()
    cfg["source"]["doi"] = "10.1/y"
    cfg["source"]["title"] = "Another paper"
    probs, _ = cso.check(cfg, fb, pm, gd)
    assert any(p.startswith("doi") for p in probs) and sum(p.startswith("title") for p in probs) == 2
