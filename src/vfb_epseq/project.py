"""A project's config, inputs (GEO SOFT + TPM table, cached in .cache/) and samples.

All dataset-specific knowledge is in ``projects/<name>/config.yaml``,
``projects/<name>/drivers.tsv`` and (optionally) ``cell_types.tsv``; this module stays
dataset-agnostic.
"""

from __future__ import annotations

import csv
import gzip
import re
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import yaml
from vfb_scrnaseq.ingest import GeoSeries, fetch_soft, parse_soft

REPO_ROOT = Path(__file__).resolve().parents[2]
CACHE = REPO_ROOT / ".cache"
SCHEMA = REPO_ROOT / "schema" / "VFB_EPseq_schema.yaml"
GEO_SUPPL = "https://ftp.ncbi.nlm.nih.gov/geo/series/{stub}nnn/{acc}/suppl/{file}"


def project_dir(project: str) -> Path:
    return REPO_ROOT / "projects" / project


def load_config(project: str) -> dict:
    cfg = yaml.safe_load((project_dir(project) / "config.yaml").read_text())
    cfg["_dir"] = project_dir(project)
    return cfg


def geo_series(cfg: dict) -> GeoSeries:
    """The GEO series (SOFT, full view), fetched once into .cache/."""
    acc = cfg["source"]["geo_series"]
    path = CACHE / f"{acc}_family.soft.gz"
    if not path.exists():
        CACHE.mkdir(exist_ok=True)
        text = fetch_soft(acc)
        with gzip.open(path, "wt") as fh:
            fh.write(text)
    with gzip.open(path, "rt") as fh:
        return parse_soft(fh.read())


def tpm_path(cfg: dict) -> Path:
    """The TPM table (GEO supplementary file), downloaded once into .cache/."""
    acc, name = cfg["source"]["geo_series"], cfg["expression"]["tpm_file"]
    path = CACHE / name
    if not path.exists():
        CACHE.mkdir(exist_ok=True)
        url = GEO_SUPPL.format(stub=acc[:-3], acc=acc, file=name)
        tmp = path.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=300) as r, tmp.open("wb") as fh:  # noqa: S310
            shutil.copyfileobj(r, fh)
        tmp.rename(path)
    return path


def cached_url(url: str) -> Path:
    """A file at `url` (e.g. a reference GTF), downloaded once into .cache/."""
    path = CACHE / url.rsplit("/", 1)[-1]
    if not path.exists():
        CACHE.mkdir(exist_ok=True)
        tmp = path.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=300) as r, tmp.open("wb") as fh:  # noqa: S310
            shutil.copyfileobj(r, fh)
        tmp.rename(path)
    return path


def _read_tsv(path: Path) -> list[dict]:
    with path.open() as fh:
        return list(csv.DictReader((ln for ln in fh if not ln.startswith("#")), delimiter="\t"))


def read_drivers(path: Path) -> dict[str, tuple[str, str]]:
    """drivers.tsv -> {GEO driver name: (VFBexp class or '', note)}."""
    return {r["driver"]: (r["expression_pattern"], r["note"]) for r in _read_tsv(path)}


def read_cell_types(path: Path) -> dict[str, tuple[str, ...]]:
    """cell_types.tsv -> {author cell type: FBbt ids ('|'-separated in the file)}."""
    return {r["author_cell_type"]: tuple(c for c in r["cell_type"].split("|") if c)
            for r in _read_tsv(path)}


@dataclass
class Sample:
    title: str            # the authors' sample name (GEO title; keys its TPM table column)
    gsm: str
    biosample: str
    driver_id: str        # the GEO characteristic named by samples.driver_field
    expression_pattern: str
    author_cell_type: str = ""
    cell_types: tuple[str, ...] = ()   # FBbt ids the sample is composed primarily of
    library: str = ""     # one library / replicate column of a GEO sample (samples.libraries, replicate_columns)
    column: str = ""      # expression table column, where not derived from the title
    sex: str = ""         # female / male; '' for mixed sexes (`sample_sex`)
    genotype_includes: tuple[str, ...] = ()   # FlyBase reporter entities (`sample_genotype`)
    stage: str = ""       # FBdv id (`sample_stage`)

    @property
    def name(self) -> str:
        """The sample's name: its GEO title, plus the library within a pooled GEO sample."""
        return f"{self.title}:{self.library}" if self.library else self.title


def _author_cell_type(sc: dict, s, driver: str) -> str | None:
    """The authors' cell type: the GEO characteristic samples.cell_type_field where set,
    else the sample title; matched by samples.cell_type_pattern where set (a regex with a
    `cell_type` group; `{driver}` stands for the sample's driver), else taken whole; or,
    where neither names it (one cell type for the whole series), samples.cell_type."""
    if sc.get("cell_type"):
        return sc["cell_type"]
    text = (s.characteristic(sc["cell_type_field"]) or "") if sc.get("cell_type_field") else s.title
    if not sc.get("cell_type_pattern"):
        return text.strip() or None
    pattern = sc["cell_type_pattern"].replace("{driver}", re.escape(driver))
    m = re.search(pattern, text)
    return m.group("cell_type").strip() if m else None


def _driver_id(s, sc: dict) -> str:
    """The sample's driver name: the GEO characteristic samples.driver_field, or, where no
    characteristic names it, the `driver` group of samples.driver_pattern matched against
    the title, or, where neither names it (one driver for the whole series), samples.driver
    ('' if none gives one; a missing driver stops select_samples)."""
    if sc.get("driver"):
        return sc["driver"]
    if sc.get("driver_field"):
        return (s.characteristic(sc["driver_field"]) or "").strip()
    m = re.search(sc["driver_pattern"], s.title)
    return m.group("driver").strip() if m else ""


def _driver_type(s, sc: dict) -> str:
    """The sample's driver type, matched against exclude_driver_types: the GEO
    characteristic samples.driver_type_field, or the `type` group of
    samples.driver_type_pattern searched in the title, where no characteristic tells the
    samples apart ('' if neither gives one)."""
    if sc.get("driver_type_field"):
        return (s.characteristic(sc["driver_type_field"]) or "").strip()
    if sc.get("driver_type_pattern"):
        m = re.search(sc["driver_type_pattern"], s.title)
        return m.group("type").strip() if m else ""
    return ""


SEXES = ("female", "male", "mixed")


def sample_sex(s, sc: dict) -> str:
    """female / male, or '' for mixed sexes: GEO's sex characteristic, else the title
    (samples.sex_pattern, a regex with a `sex` group), else samples.sex (female / male /
    mixed, curator-confirmed from the paper). Raises where none gives it, so no dataset
    is left sexless unchecked (as vfb-scRNAseq's `sample_build.sex`)."""
    val = (s.sex_hint or "").strip().lower()
    if not val and sc.get("sex_pattern"):
        m = re.search(sc["sex_pattern"], s.title)
        val = m.group("sex").lower() if m else ""
    val = val or sc.get("sex", "")
    if val not in SEXES:
        raise ValueError(f"{s.accession} {s.title!r}: sex {val!r} not one of {SEXES}"
                         if val else
                         f"{s.accession}: no sex in GEO; set samples.sex (female / male / mixed, "
                         f"from the paper) or samples.sex_pattern")
    return "" if val == "mixed" else val


def sample_genotype(s, sc: dict) -> tuple[str, ...]:
    """FlyBase genetic entities (FBal / FBti / FBtp) in the sample's genotype besides its
    driver, which the Sample's expression pattern class already gives: the reporter the
    sorted cells carried. samples.genotype_includes applies to every sample; with
    samples.reporter_field, the sample's value of that GEO characteristic is looked up in
    samples.genotype_includes_by_reporter (a value mapped to [] is left unlinked, with the
    reason in a comment). Raises on a value missing from the map, so a new one is curated."""
    ids = list(sc.get("genotype_includes", []))
    if sc.get("reporter_field"):
        value = (s.characteristic(sc["reporter_field"]) or "").strip()
        by_reporter = sc.get("genotype_includes_by_reporter", {})
        if value not in by_reporter:
            raise ValueError(f"{s.accession} {s.title!r}: reporter {value!r} not in "
                             f"samples.genotype_includes_by_reporter (curate it, or map it to [])")
        ids += [x for x in by_reporter[value] or [] if x not in ids]
    return tuple(ids)


def sample_stage(s, sc: dict) -> str:
    """The sample's FBdv stage: with samples.stage_field, that GEO characteristic's value
    looked up in samples.stages (value -> FBdv id; raises on a value missing from the map,
    so a new one is curated), else samples.stage."""
    if not sc.get("stage_field"):
        return sc["stage"]
    value = (s.characteristic(sc["stage_field"]) or "").strip()
    stages = sc.get("stages", {})
    if value not in stages:
        raise ValueError(f"{s.accession} {s.title!r}: {sc['stage_field']} {value!r} not in samples.stages (curate it)")
    return stages[value]


ENTITY_LIST = REPO_ROOT / "metadata" / "FlyBase_entity_list.txt"


def flybase_entity_ids() -> list[str]:
    """Every FlyBase genetic entity the projects' Samples link (samples.genotype_includes and
    genotype_includes_by_reporter), sorted: metadata/FlyBase_entity_list.txt, which
    vfb-scRNAseq-gene-annotations reads to add them, labelled from FlyBase, to VFB."""
    ids = set()
    for path in sorted((REPO_ROOT / "projects").glob("*/config.yaml")):
        sc = yaml.safe_load(path.read_text()).get("samples", {})
        ids.update(sc.get("genotype_includes", []))
        for v in sc.get("genotype_includes_by_reporter", {}).values():
            ids.update(v or [])
    return sorted(ids)


def write_entity_list() -> Path:
    ENTITY_LIST.write_text("".join(f"{x}\n" for x in flybase_entity_ids()))
    return ENTITY_LIST


def needs_table(cfg: dict) -> bool:
    """Whether select_samples needs the expression table (samples.libraries or
    samples.replicate_columns)."""
    return bool(cfg["samples"].get("libraries") or cfg["samples"].get("replicate_columns"))


def _library_samples(s, sc: dict, table) -> list[tuple[str, str, str, str]]:
    """(library, column, driver, author cell type) for each library of a GEO sample that
    pools several, one expression-table column each: the columns ending in the sample's
    `column_suffix`, with driver and cell type from the table's metadata rows
    (samples.library_driver_row / library_cell_type_row)."""
    if table is None:
        raise ValueError(f"{s.accession} pools libraries (samples.libraries): pass the expression table")
    suffix = sc["libraries"][s.accession]["column_suffix"]
    drv, ct = table.meta[sc["library_driver_row"]], table.meta[sc["library_cell_type_row"]]
    out = [(c[:-len(suffix)], c, str(drv[j]).strip(), str(ct[j]).strip())
           for j, c in enumerate(table.columns) if c.endswith(suffix)]
    if not out:
        raise ValueError(f"no expression table columns end in {suffix!r} ({s.accession})")
    return out


def _replicate_samples(s, sc: dict, table) -> list[tuple[str, str, str, str | None]]:
    """(replicate, column, driver, author cell type) for each replicate of a GEO sample
    whose biological replicates are separate expression-table columns: the columns
    matching samples.replicate_columns, a regex in which `{cell_type}` stands for the
    sample's author cell type (from its title, samples.cell_type_pattern). One Sample per
    replicate, so no values are combined."""
    if table is None:
        raise ValueError(f"{s.accession}: samples.replicate_columns needs the expression table")
    driver = _driver_id(s, sc)
    author = _author_cell_type(sc, s, driver)
    if author is None:
        return [("", "", driver, None)]          # reported as a missing author cell type
    pattern = re.compile(sc["replicate_columns"].replace("{cell_type}", re.escape(author)))
    out = [(c, c, driver, author) for c in table.columns if pattern.fullmatch(c)]
    if not out:
        raise ValueError(f"no expression table columns match {pattern.pattern!r} ({s.accession} {s.title})")
    return out


def select_samples(series: GeoSeries, cfg: dict, table=None) -> tuple[list[Sample], list[dict]]:
    """(samples to load, [{title, gsm, reason}] left out), in GEO order.

    The driver is the GEO characteristic samples.driver_field (or samples.driver_pattern
    on the title, or samples.driver: `_driver_id`); samples whose driver type
    (samples.driver_type_field or driver_type_pattern, `_driver_type`) is in
    exclude_driver_types are left out. With
    samples.cell_types, each sample's author cell type (from its title) is mapped to FBbt.
    A GEO sample in samples.libraries pools several libraries, each with its own table
    column, driver and cell type (from the table's metadata rows; needs `table`): it gives
    one Sample per library. With samples.replicate_columns, a GEO sample whose biological
    replicates are separate table columns gives one Sample per replicate. Each Sample's sex
    is from `sample_sex`, its reporter entities from `sample_genotype`, its stage from
    `sample_stage`. Raises on a driver missing from drivers.tsv or an author cell
    type missing from cell_types.tsv (new ones need curating), or a sample with no sex."""
    sc = cfg["samples"]
    columns = cfg.get("expression", {}).get("sample_columns", {})
    drivers = read_drivers(cfg["_dir"] / sc["drivers"])
    cell_types = read_cell_types(cfg["_dir"] / sc["cell_types"]) if sc.get("cell_types") else None
    exclude = sc.get("exclude_driver_types", {})
    keep, left_out, missing, missing_types = [], [], set(), set()
    for s in series.samples:
        dtype = _driver_type(s, sc)
        if dtype in exclude:
            left_out.append({"title": s.title, "gsm": s.accession, "reason": exclude[dtype].strip()})
            continue
        if s.accession in sc.get("libraries", {}):
            parts = _library_samples(s, sc, table)
        elif sc.get("replicate_columns"):
            parts = _replicate_samples(s, sc, table)
        else:
            parts = [("", columns.get(s.accession, ""), _driver_id(s, sc), None)]
        sex = sample_sex(s, sc)
        genotype = sample_genotype(s, sc)
        stage = sample_stage(s, sc)
        for library, column, driver_id, author in parts:
            name = f"{s.title}:{library}" if library else s.title
            if driver_id not in drivers:
                missing.add(driver_id)
                continue
            vfbexp, note = drivers[driver_id]
            if not vfbexp:
                left_out.append({"title": name, "gsm": s.accession, "reason": note or "no VFBexp class"})
                continue
            fbbt = ()
            if cell_types is not None:
                if author is None:
                    author = _author_cell_type(sc, s, driver_id)
                if author is None or author not in cell_types:
                    missing_types.add(author or f"(no match in {s.title!r})")
                    continue
                fbbt = cell_types[author]
            keep.append(Sample(s.title, s.accession, s.relations.get("BioSample", ""), driver_id, vfbexp,
                               author or "", fbbt, library, column, sex, genotype, stage))
    if missing:
        raise ValueError(f"drivers not in {sc['drivers']} (curate them): {sorted(missing)}")
    if missing_types:
        raise ValueError(f"author cell types not in {sc['cell_types']} (curate them): {sorted(missing_types)}")
    return keep, left_out
