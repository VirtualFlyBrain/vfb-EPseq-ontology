"""Entity records, id keys and expression rows for a project.

Records use the slot names of the extension schema (schema/VFB_EPseq_schema.yaml);
vfb_scrnaseq.emit turns them into OWL. Ids are VFBseq ids minted in vfb-scRNAseq's
registry (scripts/write_keys.py -> vfb-scRNAseq scripts/mint_external_ids.py ->
projects/<name>/ids.tsv); NCBI/GEO accessions are xrefs.
"""

from __future__ import annotations

import csv
import gzip
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from vfb_scrnaseq.gene_ids import read_map

from vfb_epseq.project import Sample

VFB = "http://virtualflybrain.org/reports/"
LICENCES = {"CC-BY-4.0": "vfb:VFBlicense_CC_BY_4_0"}
KEY_COLUMNS = ["entity_type", "natural_key", "label", "accession"]


def _cite(cfg: dict) -> tuple[str, str]:
    """The citation in the Dataset label ("Davis (2020)") and appended to Sample labels
    (" (Davis 2020)"); with `source.label_accession`, the GEO series too ("Cypranowska (2025),
    GSE301255", " (Cypranowska 2025, GSE301255)"), for a paper with several series whose
    labels would otherwise clash."""
    src = cfg["source"]
    acc = f", {src['geo_series']}" if src.get("label_accession") else ""
    return (f"{src['first_author']} ({src['year']}){acc}",
            f" ({src['first_author']} {src['year']}{acc})")


def dataset_label(cfg: dict) -> str:
    return f"{cfg['dataset']['label_prefix']} {_cite(cfg)[0]}"


def sample_label(cfg: dict, s: Sample) -> str:
    return f"{s.name}{_cite(cfg)[1]}"


def keys(cfg: dict, samples: list[Sample]) -> list[dict]:
    """Natural keys to mint ids for, in vfb-scRNAseq's form (`<series>`, `<series>:<sample>`,
    and `<series>:<sample>:<library>` for a library of a pooled GEO sample)."""
    gse = cfg["source"]["geo_series"]
    rows = [{"entity_type": "Dataset", "natural_key": gse, "label": dataset_label(cfg), "accession": gse}]
    rows += [{"entity_type": "Sample", "natural_key": f"{gse}:{s.name}", "label": s.name,
              "accession": s.biosample} for s in samples]
    return rows


def write_keys(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=KEY_COLUMNS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read_ids(path: Path) -> dict[tuple[str, str], str]:
    """ids.tsv (written by vfb-scRNAseq's mint_external_ids.py) -> {(type, natural key): id}."""
    with path.open() as fh:
        return {(r["entity_type"], r["natural_key"]): r["id"] for r in csv.DictReader(fh, delimiter="\t")}


class IdLookup:
    def __init__(self, cfg: dict, ids: dict[tuple[str, str], str]):
        self.gse, self.ids = cfg["source"]["geo_series"], ids

    def _get(self, etype: str, key: str) -> str:
        try:
            return self.ids[(etype, key)]
        except KeyError:
            raise KeyError(f"no id for {etype} {key!r}: run scripts/write_keys.py and mint the ids") from None

    def dataset(self) -> str:
        return self._get("Dataset", self.gse)

    def sample(self, s: Sample) -> str:
        return self._get("Sample", f"{self.gse}:{s.name}")


# Node labels of an EPseq Dataset, as vfb-scRNAseq's DATASET_NEO_LABELS (scRNAseq_DataSet,
# hasScRNAseq): VFBquery offers the bulk RNA-seq queries on them. Genes, driver classes and
# FBbt types get hasBulkRNAseq at release polishing, from the loaded Samples.
DATASET_NEO_LABELS = ["DataSet", "BulkRNAseq_DataSet", "hasBulkRNAseq"]

# What the authors' values are (expression.author_values) -> (scaling, unit loaded). One method
# per kind of input, so every dataset with the same input is converted the same way
# (docs/DESIGN.md "Expression values"): TPM as given; counts to counts per million; FPKM / RPKM
# to TPM. Both scalings are per sample, over the sample's FBgn rows (`expression`).
AUTHOR_VALUES = {"TPM": (None, "TPM"), "counts": ("cpm", "CPM"), "FPKM": ("tpm", "TPM"), "RPKM": ("tpm", "TPM")}
# Where the unit loaded is not the authors' unit under another name, the Dataset's description says so,
# always in these words.
CONVERSION_NOTES = {v: f"Expression levels are TPM, rescaled within each sample from the authors' {v}."
                    for v in ("FPKM", "RPKM")}


def author_values(cfg: dict) -> str:
    """expression.author_values, checked: one of AUTHOR_VALUES. The scaling follows from it and
    is never set by hand (no expression.normalise)."""
    x = cfg["expression"]
    if "normalise" in x:
        raise ValueError("expression.normalise is not set by hand: set expression.author_values "
                         f"({', '.join(AUTHOR_VALUES)}) and the build scales accordingly")
    v = x.get("author_values")
    if v not in AUTHOR_VALUES:
        raise ValueError(f"expression.author_values: {v!r} (one of {', '.join(AUTHOR_VALUES)})")
    return v


def expression_unit(cfg: dict) -> str:
    """Unit of the expression levels loaded: CPM from the authors' counts, else TPM (the
    authors' TPM, or their FPKM / RPKM rescaled per sample)."""
    return AUTHOR_VALUES[author_values(cfg)][1]


def dataset_description(cfg: dict) -> str:
    """The Dataset's description: dataset.title, plus CONVERSION_NOTES where the values were
    converted to another unit."""
    title = cfg["dataset"]["title"].strip()
    note = CONVERSION_NOTES.get(author_values(cfg))
    return f"{title}{'' if title.endswith('.') else '.'} {note}" if note else title


# Sex as the FBbt organism a Sample is part of (vfb-scRNAseq schema `sex`, sex_options).
SEX_ORGANISM = {"female": "FBbt:00007011", "male": "FBbt:00007004"}


def entities(cfg: dict, samples: list[Sample], ids: IdLookup) -> list[dict]:
    src, ds, sc = cfg["source"], cfg["dataset"], cfg["samples"]
    ds_iri = VFB + ids.dataset()
    out = [{
        "type": "EPseqDataset", "id": ds_iri, "name": dataset_label(cfg), "title": dataset_description(cfg),
        "neo_label": DATASET_NEO_LABELS, "site": "vfb:GEO", "accession": src["geo_series"],
        "publication": src["publication"], "expression_unit": expression_unit(cfg),
        "licence": LICENCES[ds["licence"]],   # the stated one, else the standard CC BY (required)
        **({"assay_type": ds["assay_type"]} if ds.get("assay_type") else {}),
        **({"expression_atlas_xref": src["expression_atlas"]} if src.get("expression_atlas") else {}),
    }, {
        # Declare the pub (FlyBase FBrf) as a :pub node, as vfb-scRNAseq does: the load links
        # the Dataset's dc:references only to a declared individual, and the release's pub
        # import then fills in its FlyBase details.
        "type": "Publication", "id": src["publication"], "neo_label": ["pub"],
    }]
    for s in samples:
        out.append({
            "type": "DriverSample", "id": VFB + ids.sample(s), "name": sample_label(cfg, s),
            "associated_dataset": ds_iri, "neo_label": ["Sample"],
            "sample_tissue": sc.get("tissue_by_cell_type", {}).get(s.author_cell_type, [sc["tissue"]]),
            "stage": s.stage or sc["stage"],
            **({"sex": SEX_ORGANISM[s.sex]} if s.sex else {}),   # none for mixed sexes
            "expression_pattern": f"vfb:{s.expression_pattern}",
            **({"cell_type": list(s.cell_types)} if s.cell_types else {}),
            # the reporter (GENO:0000222 has_genotype, from samples.genotype_includes); the driver is the expression pattern class
            **({"reporter": [f"FlyBase:{x}" for x in s.genotype_includes]} if s.genotype_includes else {}),
            "geo_xref": [s.gsm], **({"biosample_xref": [s.biosample]} if s.biosample else {}),
        })
    return out


def gene_map(path: Path) -> dict[str, tuple[str, str]]:
    """gene_id_map.tsv -> {input FBgn: (current FBgn, current symbol)} for kept genes."""
    _, rows = read_map(path)
    return {r["input_fbgn"]: (r["current_fbgn"], r["current_symbol"]) for r in rows if r["current_fbgn"]}


@dataclass
class TpmTable:
    """An expression table: one column key per sample and one row per input gene id
    (FBgn, symbol, values as in the source: strings from a text table, floats from a
    spreadsheet). `meta`: a spreadsheet's per-column metadata rows (down to the header row),
    keyed by their label in the first column, aligned with `columns` and filled forward
    (a value applies to the columns after it until the next one, as in merged cells)."""
    columns: list[str]
    rows: list[tuple[str, str, list]]
    meta: dict[str, list] = field(default_factory=dict)


def _read_text(path: Path, symbol_column: bool = True, delimiter: str = "\t",
               gene_names_gtf: str | None = None, gene_name_fixes: dict | None = None) -> TpmTable:
    """Delimited (gzipped) genes x samples (`expression.delimiter`, default tab): gene id,
    symbol, then one column per sample; or gene id then one column per sample (the id
    stands for the symbol), where the header has one field fewer than the rows (R's
    write.table, row names = gene ids) or `symbol_column` is false
    (`expression.symbol_column: false`). With `gene_names_gtf` (a URL; `expression.gene_names_gtf`),
    the first column is gene names, mapped to the GTF's gene ids (the annotation the authors
    counted against), the name kept as the symbol; HTSeq's `__` summary rows are skipped and
    any other name not in the GTF stops the read. `gene_name_fixes`
    (`expression.gene_name_fixes`) restores names a spreadsheet mangled ({"Sep-01": "Sep1"}). Non-gene rows (e.g. ERCC spike-ins) are skipped."""
    with gzip.open(path, "rt") as fh:
        rows = csv.reader(fh, delimiter=delimiter)
        header = next(rows)
        body = list(rows)
    if gene_names_gtf:
        from vfb_epseq.project import cached_url
        names = gtf_gene_ids(cached_url(gene_names_gtf))
        fixes = gene_name_fixes or {}
        body = [[fixes.get(r[0], r[0]), *r[1:]] for r in body if not r[0].startswith("__")]
        unknown = [r[0] for r in body if r[0] not in names]
        if unknown:
            raise ValueError(f"gene names not in {gene_names_gtf}: {unknown[:10]} ({len(unknown)})")
        cols = header[1:] if len(header) == len(body[0]) else header
        return TpmTable(cols, [(names[r[0]], r[0], r[1:]) for r in body if names[r[0]].startswith("FBgn")])
    body = [r for r in body if r[0].startswith("FBgn")]
    if body and len(header) == len(body[0]) - 1:
        return TpmTable(header, [(r[0], r[0], r[1:]) for r in body])
    if not symbol_column:
        return TpmTable(header[1:], [(r[0], r[0], r[1:]) for r in body])
    return TpmTable(header[2:], [(r[0], r[1], r[2:]) for r in body])


def _read_xlsx(path: Path, x: dict) -> TpmTable:
    """A spreadsheet of genes or transcripts x samples (e.g. RSEM transcript TPM, gene
    counts). Sample keys are read from row `column_row` (1-based) of the sample columns;
    gene id / symbol from the header row's `gene_column` / `symbol_column` (optional; the
    gene id where absent). Rows of one gene are summed (a gene's TPM is the sum of its
    transcripts'); rows with no FBgn (spike-ins, non-FlyBase sequences, transgenes) are
    skipped."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        rows = list(wb[x["sheet"]].iter_rows(values_only=True))
    finally:
        wb.close()
    keys, header = rows[x["column_row"] - 1], rows[x["header_row"] - 1]
    gi = header.index(x["gene_column"])
    si = header.index(x["symbol_column"]) if x.get("symbol_column") else gi
    cols = [i for i in range(len(header)) if i > max(gi, si) and keys[i] not in (None, "")
            and str(header[i] or "").startswith(x.get("sample_prefix", ""))]
    genes: dict[str, tuple[str, list[float]]] = {}
    for r in rows[x["header_row"]:]:
        g = r[gi] if gi < len(r) else None
        if not (isinstance(g, str) and g.startswith("FBgn")):
            continue
        sym, acc = genes.setdefault(g, (r[si] if si != gi and r[si] else g, [0.0] * len(cols)))
        for j, c in enumerate(cols):
            v = r[c]
            if v not in (None, ""):
                acc[j] += float(v)
    meta = {}
    for r in rows[:x["header_row"]]:
        if r and isinstance(r[0], str) and r[0].strip():
            vals, last = [], None
            for c in cols:
                v = r[c] if c < len(r) else None
                last = v if v not in (None, "") else last
                vals.append(last)
            meta[r[0].strip()] = vals
    return TpmTable([str(keys[c]) for c in cols], [(g, sym, v) for g, (sym, v) in genes.items()], meta)


def gtf_gene_ids(path: Path) -> dict[str, str]:
    """{gene_name: gene_id} from a (gzipped) GTF, e.g. the Ensembl annotation the authors
    counted against. Raises if a name belongs to several genes (it would not be one gene)."""
    out: dict[str, set] = defaultdict(set)
    with gzip.open(path, "rt") as fh:
        for ln in fh:
            if ln.startswith("#"):
                continue
            attrs = ln.rstrip("\n").split("\t")[8]
            gid, name = re.search(r'gene_id "([^"]+)"', attrs), re.search(r'gene_name "([^"]+)"', attrs)
            if gid:
                out[name.group(1) if name else gid.group(1)].add(gid.group(1))
    multi = sorted(n for n, ids in out.items() if len(ids) > 1)
    if multi:
        raise ValueError(f"GTF gene names with several gene ids: {multi[:10]}")
    return {n: next(iter(ids)) for n, ids in out.items()}


def _read_tar(path: Path, t: dict, cfg: dict) -> TpmTable:
    """A GEO RAW.tar of per-sample files (gzipped, tab-separated, '#' lines skipped, one
    header line): the members matching `member` (a regex whose `column` group is the
    sample's column key, e.g. its GSM), gene ids from column `id_column`, values from
    `value_column` (default the last column). With `header: false` (no header line), gene
    ids are the first column and values the last. Quotes around a field (R's write.table)
    are dropped. With `gene_names_gtf` (a URL), the ids are
    gene names, mapped to the GTF's gene ids (the annotation the authors counted against);
    names not in it stop the read. Genes missing from a sample's file count as 0."""
    import tarfile
    from vfb_epseq.project import cached_url
    pat = re.compile(t["member"])
    cols: list[str] = []
    vals: dict[str, dict[str, str]] = {}
    with tarfile.open(path) as tar:
        for m in sorted(tar.getmembers(), key=lambda m: m.name):
            mm = pat.fullmatch(m.name)
            if not mm:
                continue
            col = mm["column"]
            cols.append(col)
            with gzip.open(tar.extractfile(m), "rt") as fh:
                lines = ([f.strip('"') for f in ln.rstrip("\n").split("\t")]
                         for ln in fh if not ln.startswith("#"))
                if t.get("header", True):
                    header = next(lines)
                    gi = header.index(t["id_column"])
                    vi = header.index(t["value_column"]) if t.get("value_column") else len(header) - 1
                else:
                    gi, vi = 0, -1
                for r in lines:
                    vals.setdefault(r[gi], {})[col] = r[vi]
    if not cols:
        raise ValueError(f"no members of {path.name} match {t['member']!r}")
    names = gtf_gene_ids(cached_url(t["gene_names_gtf"])) if t.get("gene_names_gtf") else None
    rows, unknown = [], []
    for gid, by in vals.items():
        fbgn, sym = gid, gid
        if names is not None:
            if gid not in names:
                unknown.append(gid)
                continue
            fbgn = names[gid]
        if fbgn.startswith("FBgn"):
            rows.append((fbgn, sym, [by.get(c, "0") for c in cols]))
    if unknown:
        raise ValueError(f"gene names not in {t['gene_names_gtf']}: {unknown[:10]} ({len(unknown)})")
    return TpmTable(cols, rows)


def read_tpm(cfg: dict, path: Path) -> TpmTable:
    x = cfg["expression"]
    if path.suffix == ".xlsx":
        return _read_xlsx(path, x["xlsx"])
    if path.suffix == ".tar":
        return _read_tar(path, x["tar"], cfg)
    return _read_text(path, x.get("symbol_column", True), x.get("delimiter", "\t"), x.get("gene_names_gtf"),
                      x.get("gene_name_fixes"))


def tpm_features(table: TpmTable) -> list[tuple[str, str]]:
    """(FBgn, symbol) of each gene row, for update_gene_ids.py."""
    return [(g, sym) for g, sym, _ in table.rows]


def _fmt(v) -> str:
    """Source strings as they are; summed floats rounded (clears float noise)."""
    return v if isinstance(v, str) else f"{round(v, 6):.15g}"


def sample_column(cfg: dict, s: Sample) -> str:
    """The table column of a sample: its own (`expression.sample_columns`, or a pooled
    library's), its GSM (`expression.column_key: gsm`), else the GEO title, or the `column` group of `expression.sample_column`
    matched against it (e.g. a sample id prefix)."""
    if s.column:
        return s.column
    if cfg["expression"].get("column_key") == "gsm":
        return s.gsm
    pat = cfg["expression"].get("sample_column")
    if not pat:
        return s.title
    m = re.match(pat, s.title)
    if not m:
        raise ValueError(f"sample_column does not match title {s.title!r}")
    return m["column"]


def expression(cfg: dict, table: TpmTable, samples: list[Sample], ids: IdLookup,
               genes: dict[str, tuple[str, str]]) -> Iterator[list[tuple]]:
    """Per-file chunks of expression rows (sample id, label, FBgn, symbol, TPM, None).

    TPM 0 is left out; unmapped ids (split / withdrawn) are dropped. Where several input
    ids map to one current gene (merged genes), `expression.merged_genes` says how:
    `identical` (default; for tables where overlapping models may be given the same
    reads): rows identical in every sample count once, and a gene whose input rows
    differ is dropped, since the overlap between the old models is unknown; `sum`: for
    tables where each read is assigned once (e.g. RSEM's EM), the rows are summed.

    The scaling follows from `expression.author_values` (AUTHOR_VALUES): counts are scaled
    to counts per million, FPKM / RPKM to TPM (within a sample TPM is FPKM over the sample's
    FPKM total, so the authors' values keep their ratios), TPM is loaded as given. Both
    scalings divide by the sum of the sample's gene rows in the table: every FBgn row,
    before id mapping, so dropped ids don't rescale the rest; rows with no FBgn (spike-ins,
    transgenes, transcript-keyed or unannotated loci) are not counted."""
    col = {t: i for i, t in enumerate(table.columns)}
    scol = {s.name: sample_column(cfg, s) for s in samples}
    missing = [t for t, c in scol.items() if c not in col]
    if missing:
        raise ValueError(f"samples not in the expression table: {missing}")
    by: dict[str, list[list]] = defaultdict(list)
    for g, _, vals in table.rows:
        if g in genes:
            by[genes[g][0]].append(vals)
    mode = cfg["expression"].get("merged_genes", "identical")
    kept: dict[str, list] = {}
    for cur, vs in by.items():
        if len(vs) == 1:
            kept[cur] = vs[0]
        elif mode == "sum":
            kept[cur] = [sum(float(v or 0) for v in t) for t in zip(*vs)]
        elif mode == "identical":
            if len({tuple(v) for v in vs}) == 1:
                kept[cur] = vs[0]
        else:
            raise ValueError(f"expression.merged_genes: {mode!r} (identical or sum)")
    norm = AUTHOR_VALUES[author_values(cfg)][0]
    scale = [1.0] * len(table.columns)
    if norm:
        totals = [sum(float(v or 0) for v in t) for t in zip(*(vals for _, _, vals in table.rows))]
        scale = [1e6 / t if t else 0.0 for t in totals]
    symbols = {cur: sym for cur, sym in genes.values()}
    n = cfg["expression"]["samples_per_file"]
    for i in range(0, len(samples), n):
        chunk = []
        for s in samples[i:i + n]:
            sid, c = ids.sample(s), col[scol[s.name]]
            for cur in sorted(kept):
                v = kept[cur][c]
                if v and float(v) > 0:
                    v = float(v) * scale[c] if norm else v
                    chunk.append((sid, s.name, cur, symbols[cur], _fmt(v), None))
        yield chunk
