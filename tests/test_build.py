"""Sample selection, entity records (validated + emitted with the extension schema) and
expression rows, on a small synthetic project."""

import gzip

import pytest
from vfb_scrnaseq.ingest import GeoSample, GeoSeries

from vfb_epseq import build
from vfb_epseq.project import (ENTITY_LIST, SCHEMA, Sample, flybase_entity_ids, sample_genotype, sample_sex,
                               sample_stage, select_samples)


def _gsm(acc, title, dtype, driver):
    return GeoSample(acc, title, characteristics={"driver type": dtype, "external driver id": driver},
                     relations={"BioSample": "SAMN" + acc[3:]})


@pytest.fixture
def cfg(tmp_path):
    (tmp_path / "drivers.tsv").write_text(
        "# comment\ndriver\texpression_pattern\tnote\n"
        "SS1\tVFBexp_FBtp1FBtp2\t\nGMR\t\tno VFBexp class\n")
    return {"_dir": tmp_path,
            "source": {"geo_series": "GSE1", "first_author": "Davis", "year": 2020,
                       "publication": "FlyBase:FBrf0244935", "expression_atlas": "E-GEOD-1"},
            "dataset": {"label_prefix": "TAPIN-seq data from", "title": "t", "licence": "CC-BY-4.0"},
            "samples": {"tissue": "FBbt:00000004", "stage": "FBdv:00005369", "drivers": "drivers.tsv",
                        "driver_field": "external driver id", "driver_type_field": "driver type",
                        "exclude_driver_types": {"control": "controls"}, "sex": "mixed"},
            "expression": {"samples_per_file": 1, "author_values": "TPM"}}


def test_select_samples(cfg):
    series = GeoSeries("GSE1", samples=[
        _gsm("GSM1", "a_rep1", "single", "SS1"), _gsm("GSM2", "ctl", "control", "NA"),
        _gsm("GSM3", "r_rep1", "single", "GMR")])
    keep, out = select_samples(series, cfg)
    assert [s.title for s in keep] == ["a_rep1"] and keep[0].expression_pattern == "VFBexp_FBtp1FBtp2"
    assert {o["gsm"]: o["reason"] for o in out} == {"GSM2": "controls", "GSM3": "no VFBexp class"}
    series.samples.append(_gsm("GSM4", "new", "single", "SS9"))
    with pytest.raises(ValueError, match="SS9"):
        select_samples(series, cfg)


def test_select_samples_cell_types(cfg):
    (cfg["_dir"] / "cell_types.tsv").write_text(
        "author_cell_type\tcell_type\tlabel\tnote\n"
        "PAM-g5\tFBbt:00111015\t\t\nPAM-b1, PAM-b2\tFBbt:00110994|FBbt:00110993\t\t\n")
    cfg["samples"].update(cell_types="cell_types.tsv", cell_type_pattern=r"_(?P<cell_type>[^_]+)_{driver}_")
    series = GeoSeries("GSE1", samples=[
        _gsm("GSM1", "15_10_8_PAM-g5_SS1_nlsGFP_F", "single", "SS1"),
        _gsm("GSM2", "14_10_4_PAM-b1, PAM-b2_SS1_x", "single", "SS1")])
    keep, _ = select_samples(series, cfg)
    assert [(s.author_cell_type, s.cell_types) for s in keep] == [
        ("PAM-g5", ("FBbt:00111015",)), ("PAM-b1, PAM-b2", ("FBbt:00110994", "FBbt:00110993"))]
    series.samples.append(_gsm("GSM3", "1_2_KC-x_SS1_y", "single", "SS1"))
    with pytest.raises(ValueError, match="KC-x"):
        select_samples(series, cfg)


def test_select_samples_cell_type_field(cfg):
    """The author cell type from a GEO characteristic (samples.cell_type_field), matched by
    cell_type_pattern where set, else taken whole."""
    (cfg["_dir"] / "cell_types.tsv").write_text(
        "author_cell_type\tcell_type\tlabel\tnote\ngamma.d\tFBbt:00110932\t\t\n")
    gsm = _gsm("GSM1", "MB607_rep1", "single", "SS1")
    gsm.characteristics["cell type"] = "Kenyon cell subtype gamma.d"
    series = GeoSeries("GSE1", samples=[gsm])
    cfg["samples"].update(cell_types="cell_types.tsv", cell_type_field="cell type",
                          cell_type_pattern=r"^Kenyon cell subtype (?P<cell_type>\S+)$")
    keep, _ = select_samples(series, cfg)
    assert [(s.author_cell_type, s.cell_types) for s in keep] == [("gamma.d", ("FBbt:00110932",))]
    del cfg["samples"]["cell_type_pattern"]
    with pytest.raises(ValueError, match="Kenyon cell subtype gamma.d"):
        select_samples(series, cfg)


def test_select_samples_driver_pattern(cfg):
    """With no driver characteristic, the driver comes from the title (samples.driver_pattern)."""
    del cfg["samples"]["driver_field"]
    cfg["samples"]["driver_pattern"] = r"^(?P<driver>[^>]+)>"
    series = GeoSeries("GSE1", samples=[_gsm("GSM1", "SS1>mCherry, bio rep 1", "single", ""),
                                        _gsm("GSM2", "SS9>mCherry, bio rep 1", "single", "")])
    with pytest.raises(ValueError, match="SS9"):
        select_samples(series, cfg)
    series.samples.pop()
    keep, _ = select_samples(series, cfg)
    assert [(s.driver_id, s.expression_pattern) for s in keep] == [("SS1", "VFBexp_FBtp1FBtp2")]


def test_select_samples_series_driver(cfg):
    """One driver and cell type for the whole series (samples.driver, cell_type), and samples told apart only by
    their title left out by driver_type_pattern."""
    for k in ("driver_field", "driver_type_field"):
        del cfg["samples"][k]
    cfg["samples"].update(driver="SS1", driver_type_pattern=r"(?P<type>ChIPseq|SHRep)",
                          exclude_driver_types={"ChIPseq": "ChIP-seq", "SHRep": "single-housed"})
    series = GeoSeries("GSE1", samples=[_gsm("GSM1", "H3K4me3_GH_ChIPseq_rep1 x", "", ""),
                                        _gsm("GSM2", "G2_GHRep1 y", "", ""),
                                        _gsm("GSM3", "S2_SHRep1 z", "", "")])
    (cfg["_dir"] / "cell_types.tsv").write_text(
        "author_cell_type\tcell_type\tlabel\tnote\ndopaminergic\tFBbt:00058206\t\t\n")
    cfg["samples"].update(cell_types="cell_types.tsv", cell_type="dopaminergic")
    keep, out = select_samples(series, cfg)
    assert [(s.title, s.driver_id, s.cell_types) for s in keep] == [("G2_GHRep1 y", "SS1", ("FBbt:00058206",))]
    assert {o["gsm"]: o["reason"] for o in out} == {"GSM1": "ChIP-seq", "GSM3": "single-housed"}


def test_read_text_symbol_column(tmp_path):
    """A table of gene id then samples, with a full header (expression.symbol_column: false)."""
    path = tmp_path / "counts.txt.gz"
    with gzip.open(path, "wt") as fh:
        fh.write("flybase_id\tA\tB\nFBgn1\t1\t2\nmcherry\t5\t6\n")
    table = build._read_text(path, symbol_column=False)
    assert table.columns == ["A", "B"]
    assert table.rows == [("FBgn1", "FBgn1", ["1", "2"])]


def test_read_text_gene_names(tmp_path, monkeypatch):
    """A CSV keyed by gene name, mapped through a GTF (expression.gene_names_gtf), with
    spreadsheet-mangled names restored (gene_name_fixes) and HTSeq summary rows skipped;
    an unknown name stops the read."""
    gtf = tmp_path / "g.gtf.gz"
    with gzip.open(gtf, "wt") as fh:
        fh.write('#!\n2L\tx\tgene\t1\t2\t.\t+\t.\tgene_id "FBgn1"; gene_name "Sep1";\n'
                 '2L\tx\tgene\t3\t4\t.\t+\t.\tgene_id "FBgn2"; gene_name "abc";\n')
    monkeypatch.setattr("vfb_epseq.project.cached_url", lambda url: gtf)
    path = tmp_path / "counts.csv.gz"
    with gzip.open(path, "wt") as fh:
        fh.write("Gene,A,B\nSep-01,1,2\nabc,3,4\n__no_feature,9,9\n")
    table = build._read_text(path, delimiter=",", gene_names_gtf="u", gene_name_fixes={"Sep-01": "Sep1"})
    assert table.columns == ["A", "B"]
    assert table.rows == [("FBgn1", "Sep1", ["1", "2"]), ("FBgn2", "abc", ["3", "4"])]
    with pytest.raises(ValueError, match="Sep-01"):
        build._read_text(path, delimiter=",", gene_names_gtf="u")


def test_sample_sex():
    """GEO's sex characteristic, else the title (sex_pattern), else samples.sex;
    mixed -> ''; none -> an error."""
    geo = GeoSample("GSM1", "x_d1_male_rep1", characteristics={"sex": "Female"})
    plain = GeoSample("GSM2", "x_d1_male_rep1")
    other = GeoSample("GSM3", "y_rep1")
    sc = {"sex": "mixed", "sex_pattern": "_d1_(?P<sex>female|male)_rep"}
    assert sample_sex(geo, sc) == "female"
    assert sample_sex(plain, sc) == "male"
    assert sample_sex(other, sc) == ""
    assert sample_sex(other, {"sex": "female"}) == "female"
    with pytest.raises(ValueError, match="samples.sex"):
        sample_sex(other, {})
    with pytest.raises(ValueError, match="not one of"):
        sample_sex(other, {"sex": "unknown"})


def test_sample_stage(cfg):
    """A stage per sample from a GEO characteristic (samples.stage_field, stages map), else
    samples.stage; an unmapped value stops the build. The Sample's stage is emitted."""
    sc = cfg["samples"]
    gsm = _gsm("GSM1", "a_rep1", "single", "SS1")
    gsm.characteristics["time-point"] = "6-8 hours After Egg Laying"
    assert sample_stage(gsm, sc) == "FBdv:00005369"
    sc.update(stage_field="time-point", stages={"6-8 hours After Egg Laying": "FBdv:00004450"})
    assert sample_stage(gsm, sc) == "FBdv:00004450"
    keep, _ = select_samples(GeoSeries("GSE1", samples=[gsm]), cfg)
    assert keep[0].stage == "FBdv:00004450"
    ent = build.entities(cfg, keep, build.IdLookup(cfg, {("Dataset", "GSE1"): "VFBseq_1",
                                                          ("Sample", "GSE1:a_rep1"): "VFBseq_2"}))[2]
    assert ent["stage"] == "FBdv:00004450"
    gsm.characteristics["time-point"] = "14-16 hours After Egg Laying"
    with pytest.raises(ValueError, match="14-16 hours"):
        sample_stage(gsm, sc)


def test_sample_genotype():
    """samples.genotype_includes for every sample, plus the sample's reporter
    (samples.reporter_field) from genotype_includes_by_reporter; [] leaves a reporter
    unlinked; a value not in the map is an error."""
    s = GeoSample("GSM1", "x", characteristics={"reporter": "nlstdTomato\xa0"})
    assert sample_genotype(s, {}) == ()
    assert sample_genotype(s, {"genotype_includes": ["FBal1"]}) == ("FBal1",)
    by = {"reporter_field": "reporter", "genotype_includes": ["FBal1"],
          "genotype_includes_by_reporter": {"nlstdTomato": ["FBal2", "FBal1"], "nlsGFP": []}}
    assert sample_genotype(s, by) == ("FBal1", "FBal2")
    gfp = GeoSample("GSM2", "y", characteristics={"reporter": "nlsGFP"})
    assert sample_genotype(gfp, by) == ("FBal1",)
    with pytest.raises(ValueError, match="genotype_includes_by_reporter"):
        sample_genotype(GeoSample("GSM3", "z", characteristics={"reporter": "myr::GFP"}), by)


def test_entity_list_current():
    """metadata/FlyBase_entity_list.txt (read by vfb-scRNAseq-gene-annotations) lists every
    entity the project configs link: rebuild a project (scripts/build.py) after a change."""
    assert ENTITY_LIST.read_text().split() == flybase_entity_ids()


SAMPLES = [Sample("a_rep1", "GSM1", "SAMN1", "SS1", "VFBexp_FBtp1FBtp2", "PAM-g5", ("FBbt:00111015",),
                  sex="female", genotype_includes=("FBal0368337",)),
           Sample("b_rep1", "GSM2", "SAMN2", "SS1", "VFBexp_FBtp1FBtp2")]
IDS = {("Dataset", "GSE1"): "VFBseq_00000001", ("Sample", "GSE1:a_rep1"): "VFBseq_00000002",
       ("Sample", "GSE1:b_rep1"): "VFBseq_00000003"}


def test_keys_and_labels(cfg):
    rows = build.keys(cfg, SAMPLES)
    assert rows[0] == {"entity_type": "Dataset", "natural_key": "GSE1",
                       "label": "TAPIN-seq data from Davis (2020)", "accession": "GSE1"}
    assert rows[1]["natural_key"] == "GSE1:a_rep1" and rows[1]["accession"] == "SAMN1"


def test_labels_with_accession(cfg):
    """source.label_accession appends the GEO series to the Dataset and Sample labels."""
    cfg["source"]["label_accession"] = True
    assert build.dataset_label(cfg) == "TAPIN-seq data from Davis (2020), GSE1"
    assert build.sample_label(cfg, SAMPLES[0]) == "a_rep1 (Davis 2020, GSE1)"


def test_missing_id(cfg):
    with pytest.raises(KeyError, match="write_keys"):
        build.IdLookup(cfg, {}).dataset()


def test_entities_emit(cfg, tmp_path):
    from vfb_scrnaseq.emit import emit_owl
    cfg["dataset"]["assay_type"] = "FBcv:0009018"
    cfg["samples"]["tissue_by_cell_type"] = {"PAM-g5": ["FBbt:00007000"]}
    ents = build.entities(cfg, SAMPLES, build.IdLookup(cfg, IDS))
    text = emit_owl(ents, tmp_path / "out.ofn", schema_path=SCHEMA).read_text()
    s = "VFBseq:00000002"
    for ax in (f"ClassAssertion(FBcv:0003024 {s})", f"ClassAssertion(vfb:VFBexp_FBtp1FBtp2 {s})",
               f"ClassAssertion(ObjectSomeValuesFrom(RO:0002131 FBbt:00007000) {s})",          # override
               "ClassAssertion(ObjectSomeValuesFrom(RO:0002131 FBbt:00000004) VFBseq:00000003)",
               f"ClassAssertion(ObjectSomeValuesFrom(RO:0002473 FBbt:00111015) {s})",
               f"ClassAssertion(ObjectSomeValuesFrom(BFO:0000050 FBbt:00007011) {s})",   # sex
               f"AnnotationAssertion(dc:source {s} VFBseq:00000001)",
               f'AnnotationAssertion(rdfs:label {s} "a_rep1 (Davis 2020)")',
               'neo_custom:accession "SAMN1"', 'neo_custom:accession "E-GEOD-1"',
               "ClassAssertion(FBcv:0003023 VFBseq:00000001)",
               "ClassAssertion(ObjectSomeValuesFrom(OBI:0000312 FBcv:0009018) VFBseq:00000001)"):
        assert ax in text, ax
    assert text.count("RO:0002473") == 1                       # b_rep1 has no cell type
    # the reporter, has_genotype; no hasScRNAseqSample label (VFBquery's scRNAseq queries)
    assert f"ClassAssertion(ObjectSomeValuesFrom(GENO:0000222 FlyBase:FBal0368337) {s})" in text
    assert text.count("GENO:0000222 FlyBase:") == 1             # b_rep1 has none
    assert "hasScRNAseqSample" not in text
    assert text.count("BFO:0000050 FBbt:0000701") == 1         # b_rep1: mixed sexes
    for label in ("DataSet", "BulkRNAseq_DataSet", "hasBulkRNAseq"):   # VFBquery gates on these
        assert f'AnnotationAssertion(neo_property:nodeLabel VFBseq:00000001 "{label}")' in text, label
    assert 'AnnotationAssertion(neo_custom:expression_unit VFBseq:00000001 "TPM")' in text
    assert build.expression_unit({"expression": {"author_values": "counts"}}) == "CPM"
    assert f'AnnotationAssertion(IAO:0000115 VFBseq:00000001 "t")' in text      # no conversion note
    # the pub is declared as a :pub node, so the load links the Dataset to it
    pub = build.entities(cfg, SAMPLES, build.IdLookup(cfg, IDS))[1]
    assert pub == {"type": "Publication", "id": cfg["source"]["publication"], "neo_label": ["pub"]}
    assert f'neo_property:nodeLabel {cfg["source"]["publication"]} "pub")' in text


def test_expression(cfg, tmp_path):
    tpm = tmp_path / "tpm.txt.gz"
    with gzip.open(tpm, "wt") as fh:
        fh.write("gene_id\tgene_name\ta_rep1\tb_rep1\tctl\n"
                 "FBgn1\tg1\t1.5\t0\t9\n"          # 0 left out
                 "FBgn2\told2\t2\t3\t9\n"          # merged with FBgn3, different values: dropped
                 "FBgn3\told3\t0.25\t1\t9\n"
                 "FBgn4\tdup\t4\t5\t9\n"           # FBgn4 and FBgn5 identical: counted once
                 "FBgn5\tdup2\t4\t5\t9\n"
                 "FBgn6\tsplit\t7\t7\t9\n"         # not in the map: dropped
                 "ERCC-1\tERCC-1\t1\t1\t1\n")
    genes = {"FBgn1": ("FBgn1", "g1"), "FBgn2": ("FBgn9", "m"), "FBgn3": ("FBgn9", "m"),
             "FBgn4": ("FBgn8", "d"), "FBgn5": ("FBgn8", "d")}
    table = build.read_tpm(cfg, tpm)
    assert build.tpm_features(table)[-1] == ("FBgn6", "split")
    chunks = list(build.expression(cfg, table, SAMPLES, build.IdLookup(cfg, IDS), genes))
    assert len(chunks) == 2                                   # samples_per_file 1
    got = {(r[0], r[2]): r[4] for c in chunks for r in c}
    assert got == {("VFBseq_00000002", "FBgn1"): "1.5", ("VFBseq_00000002", "FBgn8"): "4",
                   ("VFBseq_00000003", "FBgn8"): "5"}
    cfg["expression"]["merged_genes"] = "sum"
    got = {(r[0], r[2]): r[4] for c in build.expression(cfg, table, SAMPLES, build.IdLookup(cfg, IDS), genes)
           for r in c}
    assert got[("VFBseq_00000002", "FBgn9")] == "2.25" and got[("VFBseq_00000002", "FBgn8")] == "8"


def test_xlsx(cfg, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "m"
    ws.append([None, None, None, "Driver", "SS1", "SS1", "SS2"])
    ws.append([None, None, None, "PID", "1_1", "1_2", "9_9"])
    ws.append(["transcript", "gene_ID", "gene_symbol", None, "Sample_PID_1_1", "Sample_1_2", "Sample_9_9"])
    ws.append(["FBtr1", "FBgn1", "g1", None, 0.1, 1, 5])
    ws.append(["FBtr2", "FBgn1", "g1", None, 0.2, 0, 5])    # transcripts summed per gene
    ws.append(["DQ1", None, None, None, 7, 7, 7])           # no FBgn: skipped
    ws.append(["FBtr3", "FBgn2", "g2", None, 0, 2.5, 5])
    path = tmp_path / "t.xlsx"
    wb.save(path)
    cfg["expression"].update(xlsx={"sheet": "m", "column_row": 2, "header_row": 3, "gene_column": "gene_ID",
                                   "symbol_column": "gene_symbol", "sample_prefix": "Sample_"},
                             sample_column=r"(?P<column>\d+_\d+)_")
    table = build.read_tpm(cfg, path)
    assert table.columns == ["1_1", "1_2", "9_9"] and build.tpm_features(table) == [("FBgn1", "g1"), ("FBgn2", "g2")]
    samples = [Sample("1_1_KC_SS1", "GSM1", "", "SS1", "VFBexp_FBtp1FBtp2"),
               Sample("1_2_KC_SS1", "GSM2", "", "SS1", "VFBexp_FBtp1FBtp2")]
    ids = build.IdLookup(cfg, {("Sample", "GSE1:1_1_KC_SS1"): "VFBseq_00000002",
                               ("Sample", "GSE1:1_2_KC_SS1"): "VFBseq_00000003"})
    genes = {"FBgn1": ("FBgn1", "g1"), "FBgn2": ("FBgn2", "g2")}
    got = {(r[0], r[2]): r[4] for c in build.expression(cfg, table, samples, ids, genes) for r in c}
    assert got == {("VFBseq_00000002", "FBgn1"): "0.3", ("VFBseq_00000003", "FBgn1"): "1",
                   ("VFBseq_00000003", "FBgn2"): "2.5"}
    with pytest.raises(ValueError, match="does not match"):
        build.sample_column(cfg, Sample("x", "GSM9", "", "SS1", ""))


def test_pooled_libraries_and_cpm(cfg, tmp_path):
    """A GEO sample pooling libraries gives one Sample per library (driver and cell type
    from the spreadsheet's metadata rows, filled forward); counts are scaled to CPM."""
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "c"
    ws.append(["sample_id", "S_1", "A1_pool", "A2_pool", "B1_pool"])
    ws.append(["driver line", "SS1", "SS1", None, "SS2"])
    ws.append(["neuron_type/gene_id", "aIPg", "pC1d", None, "pC1d & pC1e"])
    ws.append(["ERCC-1", 50, 50, 50, 50])                    # no FBgn: not counted
    ws.append(["FBgn1", 1, 3, 0, 1])
    ws.append(["FBgn2", 3, 1, 4, 0])
    path = tmp_path / "c.xlsx"
    wb.save(path)
    (cfg["_dir"] / "drivers.tsv").write_text(
        "driver\texpression_pattern\tnote\nSS1\tVFBexp_FBtp1FBtp2\t\nSS2\tVFBexp_FBtp3FBtp4\t\n")
    (cfg["_dir"] / "cell_types.tsv").write_text(
        "author_cell_type\tcell_type\tlabel\tnote\naIPg\tFBbt:1\t\t\npC1d\tFBbt:2\t\t\npC1d & pC1e\tFBbt:3\t\t\n")
    cfg["samples"].update(cell_types="cell_types.tsv", cell_type_pattern=r"^(?P<cell_type>[A-Za-z]+?)SS\d+_",
                          libraries={"GSM2": {"column_suffix": "_pool"}},
                          library_driver_row="driver line", library_cell_type_row="neuron_type/gene_id")
    cfg["expression"].update(xlsx={"sheet": "c", "column_row": 1, "header_row": 3,
                                   "gene_column": "neuron_type/gene_id"},
                             sample_columns={"GSM1": "S_1"}, author_values="counts")
    table = build.read_tpm(cfg, path)
    assert table.columns == ["S_1", "A1_pool", "A2_pool", "B1_pool"]
    assert table.meta["driver line"] == ["SS1", "SS1", "SS1", "SS2"]          # filled forward
    series = GeoSeries("GSE1", samples=[_gsm("GSM1", "aIPgSS4_rep1", "single", "SS1"),
                                        _gsm("GSM2", "pool_reps", "single", "SS1, SS2")])
    with pytest.raises(ValueError, match="pass the expression table"):
        select_samples(series, cfg)
    keep, _ = select_samples(series, cfg, table)
    assert [(s.name, s.driver_id, s.cell_types) for s in keep] == [
        ("aIPgSS4_rep1", "SS1", ("FBbt:1",)), ("pool_reps:A1", "SS1", ("FBbt:2",)),
        ("pool_reps:A2", "SS1", ("FBbt:2",)), ("pool_reps:B1", "SS2", ("FBbt:3",))]
    rows = build.keys(cfg, keep)
    assert rows[2] == {"entity_type": "Sample", "natural_key": "GSE1:pool_reps:A1", "label": "pool_reps:A1",
                       "accession": "SAMN2"}
    assert build.sample_label(cfg, keep[1]) == "pool_reps:A1 (Davis 2020)"
    ids = build.IdLookup(cfg, {("Sample", "GSE1:" + s.name): f"VFBseq_{i}" for i, s in enumerate(keep)})
    genes = {"FBgn1": ("FBgn1", "g1"), "FBgn2": ("FBgn2", "g2")}
    got = {(r[1], r[2]): r[4] for c in build.expression(cfg, table, keep, ids, genes) for r in c}
    assert got == {("aIPgSS4_rep1", "FBgn1"): "250000", ("aIPgSS4_rep1", "FBgn2"): "750000",
                   ("pool_reps:A1", "FBgn1"): "750000", ("pool_reps:A1", "FBgn2"): "250000",
                   ("pool_reps:A2", "FBgn2"): "1000000", ("pool_reps:B1", "FBgn1"): "1000000"}


def test_normalise_tpm(cfg, tmp_path):
    """The authors' FPKM rescaled per sample to TPM (author_values: FPKM): each value over the
    sample's total of FBgn rows, so ratios are kept; the unit is TPM, and the Dataset's
    description says the values were converted. The scaling is never set by hand."""
    path = tmp_path / "fpkm.txt.gz"
    with gzip.open(path, "wt") as fh:
        fh.write("gene_id\tgene_name\ta_rep1\tb_rep1\n"
                    "FBgn1\tg1\t30\t1\nFBgn2\tg2\t10\t3\nFBtr9\tt9\t60\t60\n")  # no FBgn: not counted
    cfg["expression"]["author_values"] = "FPKM"
    genes = {"FBgn1": ("FBgn1", "g1"), "FBgn2": ("FBgn2", "g2")}
    got = {(r[1], r[2]): r[4] for c in build.expression(cfg, build.read_tpm(cfg, path), SAMPLES,
                                                         build.IdLookup(cfg, IDS), genes) for r in c}
    assert got == {("a_rep1", "FBgn1"): "750000", ("a_rep1", "FBgn2"): "250000",
                   ("b_rep1", "FBgn1"): "250000", ("b_rep1", "FBgn2"): "750000"}
    assert build.expression_unit(cfg) == "TPM"
    assert build.dataset_description(cfg) == "t. Expression levels are TPM, rescaled within each sample from the authors' FPKM."
    cfg["expression"]["author_values"] = "fpkm"
    with pytest.raises(ValueError, match="one of TPM, counts, FPKM, RPKM"):
        list(build.expression(cfg, build.read_tpm(cfg, path), SAMPLES, build.IdLookup(cfg, IDS), genes))
    cfg["expression"].update(author_values="FPKM", normalise="tpm")
    with pytest.raises(ValueError, match="not set by hand"):
        build.expression_unit(cfg)


def test_tar_per_sample_files(cfg, tmp_path, monkeypatch):
    """Per-sample count files in a GEO RAW.tar, keyed by gene name and mapped to FBgn
    through the authors' GTF; columns keyed by GSM."""
    import io
    import tarfile
    import vfb_epseq.project as project
    gtf = tmp_path / "g.gtf.gz"
    with gzip.open(gtf, "wt") as fh:
        fh.write('#!genome\n'
                 'X\tF\texon\t1\t9\t.\t+\t.\tgene_id "FBgn1"; gene_name "a";\n'
                 'X\tF\texon\t20\t29\t.\t+\t.\tgene_id "FBgn1"; gene_name "a";\n'
                 'X\tF\texon\t40\t49\t.\t+\t.\tgene_id "FBgn2"; gene_name "b";\n')
    monkeypatch.setattr(project, "cached_url", lambda url: gtf)
    tar_path = tmp_path / "GSE1_RAW.tar"
    with tarfile.open(tar_path, "w") as tar:
        for name, text in [("GSM1_x_1_counts.txt.gz", "# cmd\nGeneid\tChr\tCounts\na\tX\t3\nb\tX\t1\n"),
                           ("GSM2_x_2_counts.txt.gz", "# cmd\nGeneid\tChr\tCounts\na\tX\t0\nb\tX\t5\n"),
                           ("GSM1_x_1_RNAseq_editing.txt.gz", "chr\tpos\nX\t1\n")]:
            data = gzip.compress(text.encode())
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    cfg["expression"].update(tar={"member": r"(?P<column>GSM\d+)_[^_]+_\d+_counts\.txt\.gz", "id_column": "Geneid",
                                  "value_column": "Counts", "gene_names_gtf": "https://example.org/g.gtf.gz"},
                             column_key="gsm", author_values="counts")
    table = build.read_tpm(cfg, tar_path)
    assert table.columns == ["GSM1", "GSM2"]
    assert table.rows == [("FBgn1", "a", ["3", "0"]), ("FBgn2", "b", ["1", "5"])]
    genes = {"FBgn1": ("FBgn1", "a"), "FBgn2": ("FBgn2", "b")}
    got = {(r[0], r[2]): r[4] for c in build.expression(cfg, table, SAMPLES, build.IdLookup(cfg, IDS), genes)
           for r in c}
    assert got == {("VFBseq_00000002", "FBgn1"): "750000", ("VFBseq_00000002", "FBgn2"): "250000",
                   ("VFBseq_00000003", "FBgn2"): "1000000"}
    with gzip.open(gtf, "at") as fh:
        fh.write('X\tF\texon\t60\t69\t.\t+\t.\tgene_id "FBgn3"; gene_name "b";\n')
    with pytest.raises(ValueError, match="several gene ids"):
        build.read_tpm(cfg, tar_path)


def test_tar_no_header(cfg, tmp_path):
    """Per-sample files with no header line (tar.header: false): quoted ids first, values last."""
    import io
    import tarfile
    tar_path = tmp_path / "GSE1_RAW.tar"
    with tarfile.open(tar_path, "w") as tar:
        for name, text in [("GSM1_r1.txt.gz", '"FBgn1"\t1.5\n"FBgn2"\t0\n'),
                           ("GSM2_r2.txt.gz", '"FBgn1"\t2\n"FBgn2"\t3\n')]:
            data = gzip.compress(text.encode())
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    cfg["expression"].update(tar={"member": r"(?P<column>GSM\d+)_r\d\.txt\.gz", "header": False})
    table = build.read_tpm(cfg, tar_path)
    assert table.columns == ["GSM1", "GSM2"]
    assert table.rows == [("FBgn1", "FBgn1", ["1.5", "2"]), ("FBgn2", "FBgn2", ["0", "3"])]


def test_replicate_columns_and_row_names(cfg, tmp_path):
    """A GEO sample whose biological replicates are separate table columns gives one Sample
    per replicate; a table whose header lacks the gene id column (R row names) is read."""
    tpm = tmp_path / "counts.txt.gz"
    with gzip.open(tpm, "wt") as fh:
        fh.write("C2_1\tC2_2\tTm1_T1_1\tC3_1\n"
                 "FBgn1\t1\t3\t5\t7\n"
                 "FBgn2\t3\t1\t0\t1\n")
    table = build.read_tpm(cfg, tpm)
    assert table.columns == ["C2_1", "C2_2", "Tm1_T1_1", "C3_1"]
    assert build.tpm_features(table) == [("FBgn1", "FBgn1"), ("FBgn2", "FBgn2")]
    (cfg["_dir"] / "drivers.tsv").write_text(
        "driver\texpression_pattern\tnote\nC2\tVFBexp_FBtp1FBtp2\t\nT1 and Tm1\tVFBexp_FBtp3\t\n")
    (cfg["_dir"] / "cell_types.tsv").write_text(
        "author_cell_type\tcell_type\tlabel\tnote\nC2\tFBbt:1\t\t\nTm1_T1\tFBbt:2|FBbt:3\t\t\n")
    cfg["samples"].update(driver_field="cell type", cell_types="cell_types.tsv",
                          cell_type_pattern=r"^(?P<cell_type>.+)_RNASeq$",
                          replicate_columns=r"{cell_type}_\d+")
    series = GeoSeries("GSE1", samples=[
        GeoSample("GSM1", "C2_RNASeq", characteristics={"cell type": "C2"}, relations={"BioSample": "SAMN1"}),
        GeoSample("GSM2", "Tm1_T1_RNASeq", characteristics={"cell type": "T1 and Tm1"},
                  relations={"BioSample": "SAMN2"})])
    with pytest.raises(ValueError, match="needs the expression table"):
        select_samples(series, cfg)
    keep, _ = select_samples(series, cfg, table)
    assert [(s.name, s.column, s.cell_types) for s in keep] == [
        ("C2_RNASeq:C2_1", "C2_1", ("FBbt:1",)), ("C2_RNASeq:C2_2", "C2_2", ("FBbt:1",)),
        ("Tm1_T1_RNASeq:Tm1_T1_1", "Tm1_T1_1", ("FBbt:2", "FBbt:3"))]
    ids = build.IdLookup(cfg, {("Sample", "GSE1:" + s.name): f"VFBseq_{i}" for i, s in enumerate(keep)})
    genes = {"FBgn1": ("FBgn1", "g1"), "FBgn2": ("FBgn2", "g2")}
    got = {(r[1], r[2]): r[4] for c in build.expression(cfg, table, keep, ids, genes) for r in c}
    assert got[("C2_RNASeq:C2_2", "FBgn1")] == "3" and ("Tm1_T1_RNASeq:Tm1_T1_1", "FBgn2") not in got
