#!/usr/bin/env python
"""Check each project's config `source` / `dataset` blocks against FlyBase, PubMed and GEO.

Online (weekly workflow .github/workflows/source-check.yml, or by hand after writing a
new project's config). The config is where a dataset's identifiers and description are
written by hand:

- FlyBase Chado (`source.publication`, FlyBase:FBrf...): the FBrf exists, links
  `source.pmid`, and its title, year and first author's surname are `source.title` /
  `source.year` / `source.first_author`. `source.publication_pending: true` marks an
  FBrf not yet in a public FlyBase release (reported, not failed);
- PubMed (`source.pmid`): title, DOI, PMCID, journal, year and first author;
- GEO (GDS esummary of `source.geo_series`): the series exists, its BioProject is
  `source.bioproject`, and it lists `source.pmid` if it lists any;
- `dataset.title` (the Dataset's description) is GEO's series title, optionally
  followed by a note (e.g. which samples are included), or the paper's title (PubMed).
  Any other text needs `dataset.title_source` saying where it is from (e.g. a GEO typo
  corrected, or Expression Atlas's description).

Titles and names compare case-, punctuation- and accent-insensitively. Writes nothing.

Usage:
    uv run python scripts/check_sources_online.py [--project P ...]   # exit 1 on a mismatch
"""

from __future__ import annotations

import _common  # noqa: F401  (puts src/ on the path)

import argparse
import json
import re
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

import yaml
from vfb_scrnaseq.chado import psql

REPO_ROOT = Path(__file__).resolve().parents[1]
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"


def norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _get(params: dict, tries: int = 3) -> dict:
    url = EUTILS + "esummary.fcgi?" + urllib.parse.urlencode({"retmode": "json", **params})
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)["result"]
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def pubmed(pmids: list[str]) -> dict:
    return _get({"db": "pubmed", "id": ",".join(pmids)}) if pmids else {}


def geo(accessions: list[str]) -> dict:
    """{GSE: GDS esummary record}; a GSE's GDS uid is 200000000 + its number."""
    if not accessions:
        return {}
    res = _get({"db": "gds", "id": ",".join(str(200000000 + int(a[3:])) for a in accessions)})
    return {res[u]["accession"]: res[u] for u in res.get("uids", [])}


def chado(fbrfs: list[str]) -> dict:
    """{FBrf: {year, first_author, pmid, title}} for the FBrfs Chado has."""
    fbrfs = [f for f in fbrfs if re.fullmatch(r"FBrf\d{7}", f)]
    if not fbrfs:
        return {}
    q = ("select p.uniquename, p.pyear, coalesce((select surname from pubauthor a where a.pub_id = p.pub_id "
         "order by rank limit 1), ''), coalesce((select min(x.accession) from pub_dbxref pd join dbxref x "
         "using (dbxref_id) join db using (db_id) where pd.pub_id = p.pub_id and db.name = 'pubmed'), ''), "
         "p.title from pub p where p.is_obsolete = false and p.uniquename in (%s)"
         % ",".join(f"'{f}'" for f in fbrfs))
    for _ in range(3):
        r = subprocess.run(psql() + ["-c", q], capture_output=True, text=True)
        if r.returncode == 0:
            break
        time.sleep(5)
    else:
        raise SystemExit(f"Chado query failed: {r.stderr.strip()}")
    out = {}
    for line in r.stdout.strip().splitlines():
        fbrf, year, author, pmid, title = line.split("\t")
        out[fbrf] = {"year": year, "first_author": author, "pmid": pmid, "title": title}
    return out


def surname(pubmed_name: str) -> str:
    """'Brunet Avalos C' -> 'Brunet Avalos' (PubMed puts initials last)."""
    parts = pubmed_name.split()
    return " ".join(parts[:-1]) if len(parts) > 1 else pubmed_name


def fbrf_of(src: dict) -> str:
    return str(src.get("publication") or "").removeprefix("FlyBase:")


def check(cfg: dict, fb: dict, pm: dict, gd: dict) -> tuple[list[str], list[str]]:
    """(problems, notes) for one project's config."""
    src, ds = cfg.get("source") or {}, cfg.get("dataset") or {}
    probs, notes = [], []
    fbrf, pending = fbrf_of(src), bool(src.get("publication_pending"))
    pub = fb.get(fbrf)
    if fbrf and not pub:
        (notes if pending else probs).append(
            f"{fbrf} not in FlyBase Chado" + (" (publication_pending)" if pending else ""))
    if pub and pending:
        notes.append(f"{fbrf} is now in Chado: remove publication_pending")
    acc = str(src.get("geo_series") or "")
    g = gd.get(acc) if acc else None
    geo_pmids = {str(p) for p in (g or {}).get("pubmedids", [])}
    pmid = str(src.get("pmid") or "")
    paper = pm.get(pmid) if pmid else None
    if pmid and (not paper or "error" in paper):
        probs.append(f"PMID {pmid} not found in PubMed")
    if pub:
        if pmid and pub["pmid"] != pmid:
            probs.append(f"pmid: FlyBase {fbrf} links {pub['pmid'] or 'none'}, config {pmid}")
        if src.get("title") and norm(pub["title"]) != norm(src["title"]):
            probs.append(f"title: FlyBase {fbrf} {pub['title']!r}, config {src['title']!r}")
        if src.get("year") and str(src["year"]) != pub["year"]:
            probs.append(f"year: FlyBase {fbrf} {pub['year']}, config {src['year']}")
        if src.get("first_author") and norm(pub["first_author"]) != norm(src["first_author"]):
            probs.append(f"first author: FlyBase {fbrf} {pub['first_author']}, config {src['first_author']}")
    if paper and "error" not in paper:
        ids = {a["idtype"]: a["value"] for a in paper.get("articleids", [])}
        if src.get("title") and norm(paper["title"]) != norm(src["title"]):
            probs.append(f"title: PubMed {paper['title']!r}, config {src['title']!r}")
        if src.get("doi") and ids.get("doi", "").lower() != str(src["doi"]).lower():
            probs.append(f"doi: PubMed {ids.get('doi')}, config {src['doi']}")
        if src.get("pmcid") and ids.get("pmc") != src["pmcid"]:
            probs.append(f"pmcid: PubMed {ids.get('pmc')}, config {src['pmcid']}")
        j = norm(src.get("journal"))
        if j and not any(norm(paper.get(k)).startswith(j) or j.startswith(norm(paper.get(k)))
                         for k in ("source", "fulljournalname")):
            probs.append(f"journal: PubMed {paper.get('fulljournalname')}, config {src['journal']}")
        years = {paper.get("pubdate", "")[:4], paper.get("epubdate", "")[:4]} - {""}
        if src.get("year") and str(src["year"]) not in years:
            probs.append(f"year: PubMed {pmid} {sorted(years)}, config {src['year']}")
        if src.get("first_author") and paper.get("authors"):
            fa = surname(paper["authors"][0]["name"])
            if norm(fa) != norm(src["first_author"]):
                probs.append(f"first author: PubMed {pmid} {fa}, config {src['first_author']}")
    if acc and not g:
        probs.append(f"{acc} not found in GEO")
    if g:
        if src.get("bioproject") and g.get("bioproject") != src["bioproject"]:
            probs.append(f"bioproject: GEO {acc} {g.get('bioproject') or 'none'}, config {src['bioproject']}")
        if pmid and geo_pmids and pmid not in geo_pmids:
            probs.append(f"pmid: GEO {acc} lists {sorted(geo_pmids)}, config {pmid}")
    title = norm(ds.get("title"))
    if title and not ds.get("title_source"):
        ok = []
        if g:
            ok.append(title.startswith(norm(g.get("title"))))
        if src.get("title"):
            ok.append(title == norm(src["title"]))
        if ok and not any(ok):
            probs.append("dataset.title is neither GEO's series title (plus a note) nor the paper's "
                         "title; set dataset.title_source to say where it is from")
    return probs, notes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", nargs="*", help="default: every project")
    args = ap.parse_args()
    names = args.project or sorted(p.parent.name for p in (REPO_ROOT / "projects").glob("*/config.yaml"))
    cfgs = {n: yaml.safe_load((REPO_ROOT / "projects" / n / "config.yaml").read_text()) for n in names}
    srcs = [c.get("source") or {} for c in cfgs.values()]
    fb = chado(sorted({fbrf_of(s) for s in srcs if s.get("publication")}))
    gd = geo(sorted({s["geo_series"] for s in srcs if str(s.get("geo_series", "")).startswith("GSE")}))
    pm = pubmed(sorted({str(s["pmid"]) for s in srcs if s.get("pmid")}))
    failed = 0
    for n, cfg in cfgs.items():
        probs, notes = check(cfg, fb, pm, gd)
        print(f"  {'FAIL' if probs else 'ok  '} {n}")
        for p in probs:
            print(f"         {p}")
        for x in notes:
            print(f"         note: {x}")
        failed += bool(probs)
    print(f"\n{failed} project(s) with mismatches" if failed else "\nOK - every source matches FlyBase, PubMed and GEO.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
