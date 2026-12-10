#!/usr/bin/env python
"""Write (or check) a project's provenance.json: its generated parts from the config,
the committed build outputs and the cached inputs; its curated parts kept as they are.

provenance.json follows vfb-scRNAseq's provenance schema (vfb_scrnaseq/schemas/
provenance.schema.json). Nothing that a source record or a build output already states
is typed into it by hand:

Generated (rewritten on every run):
  summary       from the config and the committed outputs (ids.tsv Samples,
                samples_left_out.tsv, drivers.tsv, cell_types.tsv, the project's FBgn list,
                the expression unit from `expression.author_values`)
  data_sources  the publication (`source` title / DOI / PMID / PMCID / FBrf) and the GEO
                series (`source.geo_series`, BioProject, Expression Atlas) with its input
                files in .cache/ (SOFT, `expression.tpm_file`, any `gene_names_gtf`): URL,
                and, where the file is cached, sha256, size and download date. Other
                data sources (added by hand, e.g. a previous load) are kept.
  software      vfb-scrnaseq (the pinned rev in pyproject.toml), FlyBase Chado (release
                from gene_id_map.tsv's header), NCBI GEO, ROBOT
  pipeline      this repository and its commit when written

Curated (kept; edit by hand): created_at, decisions, checks, people, ontologies, models.
updated_at becomes today whenever the generated parts change.

--check rewrites nothing: it fails if the generated parts are out of date (ignoring
file checksums, sizes and dates, and the GEO title, which need .cache/ and so are only
compared where the cached file exists) or the file does not validate against the schema.

Usage:
    uv run python scripts/write_provenance.py --project davis_2020
    uv run python scripts/write_provenance.py --check            # every project (CI)
"""

from __future__ import annotations

import _common  # noqa: F401  (puts src/ on the path)

import argparse
import copy
import csv
import datetime
import gzip
import hashlib
import json
import re
import subprocess
import sys
from importlib import resources
from pathlib import Path

import jsonschema
import yaml
from vfb_epseq.build import AUTHOR_VALUES
from vfb_epseq.project import CACHE, GEO_SUPPL
from vfb_scrnaseq.ingest import soft_url

REPO_ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/VirtualFlyBrain/vfb-EPseq-ontology"
CURATED = ("created_at", "decisions", "checks", "people", "ontologies", "models")
CACHE_ONLY = ("sha256", "bytes", "accessed_at")


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open() as fh:
        return list(csv.DictReader((l for l in fh if not l.startswith("#")), delimiter="\t"))


def _n(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


def _lines(path: Path) -> int:
    return sum(1 for l in path.open() if l.strip()) if path.exists() else 0


def _find(obj, key):
    """Every value of `key` anywhere in a nested config."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                yield v
            yield from _find(v, key)
    elif isinstance(obj, list):
        for v in obj:
            yield from _find(v, key)


def _geo_title(acc: str) -> str | None:
    path = CACHE / f"{acc}_family.soft.gz"
    if not path.exists():
        return None
    with gzip.open(path, "rt", errors="replace") as fh:
        for line in fh:
            if line.startswith("!Series_title"):
                return line.split("=", 1)[1].strip()
    return None


def _file(name: str, url: str, description: str) -> dict:
    entry = {"path": name, "description": description, "url": url}
    path = CACHE / name
    if path.exists():
        entry["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        entry["bytes"] = path.stat().st_size
        entry["accessed_at"] = datetime.date.fromtimestamp(path.stat().st_mtime).isoformat()
    return entry


def _pinned_rev() -> str:
    m = re.search(r'vfb-scrnaseq = \{[^}]*rev = "([0-9a-f]+)"', (REPO_ROOT / "pyproject.toml").read_text())
    return m.group(1) if m else ""


def _flybase_release(project: str) -> str:
    path = REPO_ROOT / "projects" / project / "gene_id_map.tsv"
    head = path.open().readline() if path.exists() else ""
    m = re.search(r"(FB\d{4}_\d{2})", head)
    d = re.search(r"data last modified (\d{4}-\d{2}-\d{2})", head)
    return f"{m.group(1)} (data last modified {d.group(1)})" if m and d else (m.group(1) if m else "")


def _gene_map_date(project: str) -> str | None:
    path = REPO_ROOT / "projects" / project / "gene_id_map.tsv"
    m = re.search(r"queried (\d{4}-\d{2}-\d{2})", path.open().readline()) if path.exists() else None
    return m.group(1) if m else None


def generated(project: str) -> dict:
    proj = REPO_ROOT / "projects" / project
    cfg = yaml.safe_load((proj / "config.yaml").read_text())
    src, ds, ex = cfg["source"], cfg["dataset"], cfg.get("expression") or {}
    acc = src["geo_series"]
    fbrf = str(src["publication"]).removeprefix("FlyBase:")
    unit = AUTHOR_VALUES[ex.get("author_values", "TPM")][1]
    n_samples = sum(1 for r in _rows(proj / "ids.tsv") if r["entity_type"] == "Sample")
    n_left = len(_rows(proj / "samples_left_out.tsv"))
    n_classes = len({r["expression_pattern"] for r in _rows(proj / "drivers.tsv") if r.get("expression_pattern")})
    n_types = sum(1 for r in _rows(proj / "cell_types.tsv") if (r.get("cell_type") or "").strip())
    n_genes = _lines(REPO_ROOT / "expression" / f"FBgn_list_{project}.txt")
    values = ex.get("author_values", "TPM")
    converted = "" if values == "TPM" else f", converted from the authors' {values}"
    summary = (
        f"{src['first_author']} et al. {src['year']} ({src['journal']}): driver-sorted bulk RNA-seq "
        f"from GEO {acc} (BioProject {src['bioproject']}). {_n(n_samples, 'Sample')} loaded, each an "
        f"instance of its driver's expression pattern class ({_n(n_classes, 'class', 'classes')} in "
        f"drivers.tsv); {_n(n_left, 'GEO sample')} left out (samples_left_out.tsv, with reasons). "
        f"{_n(n_types, 'author cell type')} mapped to FBbt (cell_types.tsv). Expression as {unit}"
        f"{converted}: {n_genes:,} genes (FBgn_list_{project}.txt).")

    pub = {"id": str(src["doi"]), "type": "publication", "label": src["title"],
           "xrefs": [f"PMID:{src['pmid']}", f"PMCID:{src['pmcid']}", f"FlyBase:{fbrf}"],
           "description": f"{src['first_author']} et al. {src['year']}, {src['journal']}.",
           "url": f"https://doi.org/{src['doi']}"}
    files = [_file(f"{acc}_family.soft.gz", soft_url(acc), "GEO SOFT file (series and sample metadata).")]
    if ex.get("tpm_file"):
        files.append(_file(ex["tpm_file"], GEO_SUPPL.format(stub=acc[:-3], acc=acc, file=ex["tpm_file"]),
                           f"The authors' expression values (expression.author_values: {values})."))
    for gtf in sorted(set(_find(ex, "gene_names_gtf"))):
        files.append(_file(gtf.rsplit("/", 1)[-1], gtf, "Reference GTF mapping the authors' gene names to FBgn."))
    xrefs = [f"BioProject:{src['bioproject']}"]
    if src.get("expression_atlas"):
        xrefs.append(f"ExpressionAtlas:{src['expression_atlas']}")
    geo = {"id": acc, "type": "dataset", "label": _geo_title(acc) or acc, "xrefs": xrefs,
           "description": "GEO series: sample metadata (drivers, reporters, stage, sex) and the "
                          "authors' expression values.",
           "url": f"https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc={acc}", "files": files}

    software = [
        {"id": "vfb-scrnaseq", "type": "library", "label": "vfb-scrnaseq",
         "commit": _pinned_rev(), "url": "https://github.com/VirtualFlyBrain/vfb-scRNAseq",
         "description": "Shared schema, OWL emission, gene-id mapping and GEO ingest (pinned rev)."},
        {"id": "flybase-chado", "type": "service", "label": "FlyBase Chado",
         "version": _flybase_release(project), "url": "https://chado.flybase.org",
         "description": "Gene ids mapped to current FlyBase genes (update_gene_ids.py)."},
        {"id": "ncbi-geo", "type": "service", "label": "NCBI GEO", "url": "https://www.ncbi.nlm.nih.gov/geo/",
         "description": "Series SOFT metadata and supplementary files."},
        {"id": "robot", "type": "tool", "label": "ROBOT", "url": "https://robot.obolibrary.org",
         "description": "OWL functional syntax to OWL/XML conversion (scripts/build.py)."},
    ]
    if (d := _gene_map_date(project)):
        software[1]["accessed_at"] = d
    return {"summary": summary, "data_sources": [pub, geo], "software": software}


def _git_commit() -> tuple[str, bool]:
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT,
                          capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=REPO_ROOT,
                                capture_output=True, text=True).stdout.strip())
    return head, dirty


def merge(existing: dict, gen: dict) -> dict:
    """The generated parts over the existing record; hand-added data sources kept, and file
    checksums kept where the file is not cached here."""
    out = copy.deepcopy(existing)
    old_sources = {s["id"]: s for s in existing.get("data_sources", [])}
    sources = []
    for s in gen["data_sources"]:
        old = old_sources.pop(s["id"], {})
        if s["type"] == "dataset" and s["label"] == s["id"] and old.get("label"):
            s["label"] = old["label"]                      # GEO title, SOFT not cached
        old_files = {f["path"]: f for f in old.get("files", [])}
        for f in s.get("files", []):
            for k in CACHE_ONLY:
                if k not in f and k in old_files.get(f["path"], {}):
                    f[k] = old_files[f["path"]][k]
        sources.append(s)
    sources += old_sources.values()                       # added by hand
    out.update({"summary": gen["summary"], "data_sources": sources, "software": gen["software"]})
    return out


def _comparable(rec: dict) -> dict:
    """The generated parts, without what needs .cache/ to compute."""
    rec = copy.deepcopy({k: rec.get(k) for k in ("summary", "data_sources", "software")})
    for s in rec["data_sources"] or []:
        if s.get("type") == "dataset" and not (CACHE / f"{s['id']}_family.soft.gz").exists():
            s.pop("label", None)
        for f in s.get("files", []):
            if not (CACHE / f["path"]).exists():
                for k in CACHE_ONLY:
                    f.pop(k, None)
    return rec


def schema() -> dict:
    return json.loads(resources.files("vfb_scrnaseq").joinpath("schemas/provenance.schema.json").read_text())


def write(project: str) -> bool:
    path = REPO_ROOT / "projects" / project / "provenance.json"
    today = datetime.date.today().isoformat()
    existing = json.loads(path.read_text()) if path.exists() else {
        "project": project, "created_at": today, "updated_at": today, "decisions": [], "checks": [],
        "people": [], "ontologies": []}
    new = merge(existing, generated(project))
    changed = _comparable(new) != _comparable(existing) or not path.exists()
    if changed:
        commit, dirty = _git_commit()
        new["updated_at"] = today
        new["pipeline"] = {"id": "vfb-epseq-ontology", "url": REPO_URL, "commit": commit,
                           "uncommitted_changes": dirty}
    order = ["project", "created_at", "updated_at", "summary", "decisions", "checks", "people",
             "pipeline", "ontologies", "data_sources", "software", "models"]
    new = {k: new[k] for k in order if k in new}
    jsonschema.validate(new, schema())
    text = json.dumps(new, indent=2, ensure_ascii=False) + "\n"
    if not path.exists() or path.read_text() != text:
        path.write_text(text)
        return True
    return False


def check(project: str) -> list[str]:
    path = REPO_ROOT / "projects" / project / "provenance.json"
    if not path.exists():
        return ["no provenance.json (run write_provenance.py)"]
    rec = json.loads(path.read_text())
    probs = []
    try:
        jsonschema.validate(rec, schema())
    except jsonschema.ValidationError as e:
        probs.append(f"schema: {e.message}")
    if rec.get("project") != project:
        probs.append(f"project is {rec.get('project')!r}")
    old, new = _comparable(rec), _comparable(merge(rec, generated(project)))
    for k in old:
        if old[k] != new[k]:
            probs.append(f"{k} out of date (run write_provenance.py --project {project})")
    return probs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", nargs="*", help="default: every project")
    ap.add_argument("--check", action="store_true", help="fail if out of date; write nothing")
    args = ap.parse_args()
    projects = args.project or sorted(p.parent.name for p in (REPO_ROOT / "projects").glob("*/config.yaml"))
    failed = 0
    for project in projects:
        if args.check:
            probs = check(project)
            print(f"  {'FAIL' if probs else 'ok  '} {project}")
            for p in probs:
                print(f"         {p}")
            failed += bool(probs)
        else:
            print(f"  {'wrote' if write(project) else 'same '} {project}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
