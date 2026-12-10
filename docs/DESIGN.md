# Design

## Relation to vfb-scRNAseq

Migrated in place from an ODK repo in November 2026 (one dataset, so no new repo).
vfb-scRNAseq is a uv git dependency, pinned to a commit, for:

- **Schema:** `schema/VFB_EPseq_schema.yaml` imports the master schema as `vfb_scrnaseq`
  (resolved to the installed package) and adds `EPseqDataset` (Dataset + Expression
  Atlas xref), `DriverSample` (Sample + `expression_pattern`, GEO and BioSample xrefs)
  and its container. `vfb_scrnaseq.emit` validates and emits with it.
- **Gene ids:** `vfb_scrnaseq.gene_ids` (FlyBase Chado), same statuses and rules as
  vfb-scRNAseq.
- **GEO:** `vfb_scrnaseq.ingest` reads the series SOFT file (sample titles,
  characteristics, BioSample and SRA relations).
- **Ids:** minted in vfb-scRNAseq's `id_registry/registry.json` via its
  `scripts/mint_external_ids.py`, so the two repos never issue the same id. Natural keys
  follow its form: `<GEO series>` for the Dataset, `<GEO series>:<sample title>` for a
  Sample. CI checks `ids.tsv` against the registry on vfb-scRNAseq main.

**Ids are not final until published on the live VFB site** (virtualflybrain.org). Until
an entity is in a VFB release, anything about it may change: re-keyed, re-minted or
dropped, with its config, mappings and output files. Once it is live its id is fixed.

Before the migration, samples and the dataset had NCBI BioSample / BioProject IRIs
(`http://www.ncbi.nlm.nih.gov/biosample/SAMN...`); these are now xrefs.

## Source check

`scripts/check_sources_online.py` (weekly, `.github/workflows/source-check.yml`; run it by
hand on a new config) checks each config's `source` and `dataset.title` against FlyBase
Chado (the FBrf exists, links `source.pmid`; its title, year and first author), PubMed
(`source.pmid`: title, DOI, PMCID, journal, year, first author) and GEO (the series exists;
its BioProject; it lists the PMID if it lists any). `dataset.title` (the Dataset's
description) must be GEO's series title, optionally followed by a note, or the paper's
title; anything else needs `dataset.title_source` saying where it is from (Aso 2019: GEO's
title with its typo corrected; Davis 2020: FlyBase dataset FBlc0005772's description).
`source.publication_pending: true` marks an FBrf not yet in a FlyBase release (Boiko 2017):
reported, not failed. First run (2026-12-10): all 13 projects agree. The paper's `pmid`,
`doi`, `pmcid`, `title` and `journal` were added to every config then, from FlyBase and
PubMed.

## Provenance

Each project has a `provenance.json` in vfb-scRNAseq's provenance schema (2026-12-10).
`scripts/write_provenance.py` writes its generated parts, never typed by hand: the summary
(counts from `ids.tsv`, `samples_left_out.tsv`, `drivers.tsv`, `cell_types.tsv` and the
project's FBgn list), the data sources (the publication from the config's `source`; the GEO
series with its input files in `.cache/`: URL, and sha256 / size / download date where
cached), the software (the pinned vfb-scrnaseq rev, the FlyBase release from
`gene_id_map.tsv`) and the pipeline commit. `scripts/build.py` runs it at the end of every
build. The curated parts are kept as written: decisions, checks, people, ontologies, model.
`write_provenance.py --check` (CI) fails if the generated parts are out of date or the file
does not validate; checksums and the GEO title need `.cache/`, so they are compared only
where it is present.

The first records were back-filled on 2026-12-10 from this document and git history (each
says so): decisions the document does not date carry the date of the project's first
commit. The FBbt / FBdv / FBcv releases used at build time were never recorded, so
`ontologies` gives the releases every term was verified against on 2026-12-10 (all current,
none obsolete). From now on, add each new decision and check to the record as it is made.

## Publishing

Output files are named by project (`<author>_<year>`), as in vfb-scRNAseq (2026-11-11;
previously by BioProject). The vfb-k8s `epseq-publish` Argo workflow (run on demand, like
`scrnaseq-publish`) publishes `metadata/vfb_EPseq_metadata_<project>.owl` as
`VFB_EPseq_metadata_<project>.owl`, and `expression/vfb_EPseq_expression_<project>_<n>.owl.gz`
unzipped as `VFB_EPseq_exp_<project>_<n>.owl`:

    argo -n pipeline submit --from wftmpl/epseq-publish -p layout=project \
      -p projects="davis_2020 aso_2019 schretter_2020 sapiro_2019 konstantinides_2018 shih_2019 cypranowska_2025_gse301255 cypranowska_2025_gse250462 ozel_2021 fontana_2012"

The next data release loads them. collectdata's `vfb_fullontologies.txt` matches
`VFB_EPseq_metadata_*`; the dumps `PDB_EXTERNAL_ONTS` and vfb-data-release globs match
`VFB_EPseq_exp_*.owl`. vfb-scRNAseq-gene-annotations reads `expression/FBgn_list.txt`.

The legacy BioProject-named files (`VFB_EPseq_PRJNA480794.owl`,
`VFB_EPseq_exp_PRJNA480794_*.owl`), which the old Jenkins job published from
`metadata_release_files/` and `src/ontology/`, were removed from the OWL dir by the first
`epseq-publish` (2026-11-30) and from this repo after the 2026-11-30 data release.

## Model

- **Dataset** (FBcv:0003023): label `<method> data from <Author> (<year>)` (`Bulk RNA-seq`
  from Aso 2019 on; the isolation method goes in the description), optional assay type
  (`dataset.assay_type`, e.g. FBcv:0009018 *cell type-specific RNA-sequencing analysis*), description,
  publication (the FlyBase FBrf, declared as a `pub` node as in vfb-scRNAseq: the load links
  `dc:references` only to a declared individual), licence (required: the one stated with the data, else the standard CC BY 4.0), GEO and Expression Atlas xrefs. Node
  labels `DataSet`, `BulkRNAseq_DataSet` and `hasBulkRNAseq` (as vfb-scRNAseq's
  `scRNAseq_DataSet` / `hasScRNAseq`), which VFBquery's bulk RNA-seq queries are offered on.
  The genes the Samples express, their driver classes and their FBbt types (with parent
  cell classes) get `hasBulkRNAseq` at release polishing (vfb-pipeline-polishing
  `finalStep.py`), from the loaded Samples, as `hasScRNAseq` does for Clusters.
- **Sample** (FBcv:0003024): one per driver-sorted GEO sample, label `<sample title>
  (<Author> <year>)`. Instance of the driver's `VFBexp_` expression pattern class (VFB
  links the sample to the driver through it); overlaps the dissected tissue; stage; sex
  (*part of* the FBbt female / male organism, as in vfb-scRNAseq: from GEO's sex
  characteristic, else the title via `samples.sex_pattern`, else `samples.sex`, confirmed
  from the paper; `mixed` leaves it unset, and a sample with none fails the build); the
  dataset (`dc:source`); GEO (GSM) and BioSample xrefs. Where the authors give the cell
  type their driver labels, the sample is *composed primarily of* (RO:0002473) it, as a
  Cluster is in vfb-scRNAseq (`cell_types.tsv`: author type -> FBbt).
- **Genotype (reporter):** the driver is given by the expression pattern class (it
  *expresses* the driver's FBtp / FBti, or has the split's two hemidrivers), so it is not
  linked again. The reporter the sorted cells carried is linked as in vfb-scRNAseq's
  `genotype_includes` (GENO:0000222 *has_genotype* some FlyBase allele; alleles for now),
  emitted from the extension's `reporter` slot so the allele does not get vfb-scRNAseq's
  `hasScRNAseqSample` node label. Config: `samples.genotype_includes` (every sample) and,
  where GEO names the reporter per sample, `samples.reporter_field` +
  `genotype_includes_by_reporter` (a value mapped to `[]` is left unlinked, with the reason
  in a comment; an unmapped value fails the build). Only unambiguous reporters are linked
  (curator 2026-12-03): Henry et al. 2012's "UAS-unc84-2XGFP" is three FlyBase constructs
  (3x / 5x / 10xUAS), so a bare name is left out. Other parts of the genotype (FLPs, GAL80s)
  could go here too, but an intersection restricting the driver belongs in the expression
  pattern class (none modelled yet). `metadata/FlyBase_entity_list.txt` (every linked
  entity, written by `scripts/build.py`; a test checks it is current) is read by
  vfb-scRNAseq-gene-annotations to add the alleles, labelled from FlyBase, to VFB.
- **Expression:** `expresses` (RO:0002292) a gene, annotated with `expression_level`
  (the authors' TPM, or CPM where the authors give counts) and `hide_in_terminfo` true.
  No extent (bulk RNA-seq). The Dataset records the unit (`expression_unit`: `TPM` or
  `CPM`, a node property in VFB), since levels compare only within a Dataset.

Not yet modelled (todo): Assays (the SRA runs), an assay type for TAPIN-seq / INTACT, and the 8
dissected lamina / optic lobe samples as tissue samples (FBbt tissue, no expression
pattern class).

## Drivers and cell types (all projects)

- **Driver -> VFBexp class** (`drivers.tsv`, keyed by the GEO characteristic
  `samples.driver_field`, or by the `driver` group of `samples.driver_pattern` on the title where
  no characteristic names the driver, or `samples.driver` where neither names it and one driver
  captured every sample, as stated in the GEO protocols). Samples to leave out (controls, perturbations,
  other assays in the same series) are named by `exclude_driver_types`, keyed by the GEO characteristic
  `samples.driver_type_field`, or, where only the title tells them apart, by the `type` group of
  `samples.driver_type_pattern`, with the reason. A split line can match several VFBexp classes: the same AD in
  attP40 (`P{}`) and VK00027 (`PBac{}`), FBcos with the halves swapped, or later combined
  constructs. Take the line's AD and DBD insertions from Janelia's combinations file
  (`flylight-split-gal4-curation` `data/flylight_combination_lines_VFB.tsv`) and check them
  against the line name (Aso 2014a: DBD in attP2; AD in su(Hw)attP8 / attP40 / VK00027 for
  suffix A / B / C); record AD, DBD and evidence per line. Look classes up by FBtp pair,
  not by line name: a class may carry only another line's name (lines sharing an AD+DBD
  pair are one class). A driver not in the table stops the build; one with no class
  (e.g. a GAL4 restricted by FLP, which has no intersection class) leaves its samples out.
- **Classic GAL4 lines** (named loosely, e.g. `TH-GAL4`): take the construct or
  insertion from FlyBase's curation of the paper where it lists one per driver, else the
  paper's cited source; never a guess from the name alone.
- **Driver classes not in VFB** are loaded through the curation repo (`records/new_eps`
  for a single driver, `records/new_splits` for an AD + DBD pair) on the curator's branch:
  a test-mode curation-load first, run mode (kbw) only on the curator's go-ahead, then
  archive the record and check the class in the KB. Check pdb, not just the KB, before
  loading: the data release's FlyBase expression import (VFB_neo4j
  `generate_expression_patterns`) makes the class for every driver and split FlyBase has
  expression curation for, straight into pdb, so it is never in the KB. Load only classes
  the import doesn't make. A kbw copy of an imported class adds nothing (the import re-sets
  its label and synonyms each release) and would be left as an orphan if FlyBase obsoleted
  or merged the driver. Until the class is in VFB, the
  driver's `drivers.tsv` row has no class and its samples are left out. Conventions
  (curator 2026-11-16), matching what pdb already has:
  - **Synonyms:** single drivers get none in the record: the class takes the FlyBase
    feature's synonyms (+ " expression pattern") at load, so their capture is left to
    FlyBase curators. Split classes get no synonyms from FlyBase, so the record gives the
    line's name(s) as the paper uses them (e.g. `Tm5ab-Gal4`; pdb's C2 split has `C2b-Gal4`).
    These synonyms only last for splits the import doesn't make: the import overwrites an
    imported split's synonyms with FlyBase's.
  - **Cross-references:** `dbxrefs` only for sites showing the line itself (FlyLight,
    FlyLightSplit, NeuronBridge; a new VFB Site can be added where one fits). No stock
    centre links (e.g. Bloomington): FlyBase links stocks to the constructs. Leave the
    column out when no row has one (peevish counts blank values as duplicates).
  - **No direct pub link** on the class: in pdb, expression pattern classes cite papers
    only through FlyBase expression curation (`pub` on `overlaps` / `part_of` edges) and
    synonym references. The paper reaches the class through the dataset and its samples;
    VFBquery has no EPseq queries yet (todo: pattern -> samples -> dataset -> pub and back).
- **No narrower type** (a pan-neuronal driver such as elav-GAL4, or a line whose cells are
  mixed neurons): *adult neuron* (FBbt:00047095) where the cells are known to be neurons.
  Unlike an scRNAseq cluster (held when typeable only as *neuron*), the sample still has its
  driver, so the generic class adds to it (curator 2026-11-12). Untyped only where even
  that isn't stated (Davis Kdm2).
- **Pooled GEO samples** (`samples.libraries`): a GEO sample that pools several libraries,
  each with its own column, line and cell type in the authors' table, gives one Sample per
  library (natural key `<GEO series>:<sample title>:<library>`; the GSM and BioSample are
  shared xrefs). Values are never combined across libraries.
- **Replicates as columns** (`samples.replicate_columns`): where a GEO sample holds a line's
  biological replicates as separate columns of the authors' table, each replicate is its
  own Sample (natural key `<GEO series>:<sample title>:<column>`), as for pooled libraries;
  replicates are never averaged or summed (curator 2026-11-16, general rule).
- **Expression values:** the authors' gene-level values only. A dataset with only
  transcript- or exon-level values is not loaded (curator 2026-11-12: e.g. Abruzzi 2017,
  ESAT per-transcript values where isoforms sharing a 3' end get the same reads); summing
  transcripts is fine only where each read is assigned once (RSEM, Salmon), as the authors'
  own gene value.
- **Converting values: one method per kind of input** (curator 2026-12-05). Each project
  declares what the authors gave, `expression.author_values`, and the build picks the
  conversion from it (`AUTHOR_VALUES` in `src/vfb_epseq/build.py`); it is never chosen per
  dataset:
  - `TPM`: loaded as given.
  - `counts` (no normalised values): scaled to counts per million (CPM), as for scRNAseq.
  - `FPKM` / `RPKM`: rescaled to TPM (exact within a sample: the authors' values keep their
    ratios, and the unit matches the other datasets).

  Both scalings are per sample, over the sum of the sample's FBgn rows before id mapping
  (rows with no FBgn, e.g. spike-ins, transgenes, transcript-keyed or unannotated loci, are
  not counted; split and withdrawn ids are). Merged genes follow `expression.merged_genes`.
  Every converted dataset is flagged in its Dataset description with fixed wording
  (`CONVERSION_NOTES`): "Expression levels are TPM, rescaled within each sample from the
  authors' FPKM." The unit loaded is the Dataset's `expression_unit`. Datasets converted so
  far: Fontana 2012 (FPKM). CPM datasets are not flagged: the unit itself says the values
  were scaled from counts.
- **Stage per sample** (`samples.stage_field`, `samples.stages`): where a dataset's samples
  are from different stages, the GEO characteristic's value is mapped to FBdv (a value
  missing from the map stops the build); otherwise `samples.stage` for every sample.
- **Cell types** (optional `cell_types.tsv`): the authors' type for each sample, matched
  from the title by `samples.cell_type_pattern` (or from a GEO characteristic,
  `samples.cell_type_field`, with the pattern optional; or `samples.cell_type` where only the
  protocols name it, one type for the series), mapped to one FBbt term (the common
  parent where the driver labels several types, as for a grouped cluster call in
  vfb-scRNAseq). Several terms are fine where each applies to most of the cells and
  they don't contradict one another, e.g. a type and its lineage or neurotransmitter
  class; never sibling types that each hold only part of the sample (two *composed
  primarily of* types that split the cells contradict each other). Typed from the
  driver as the authors state it, never from
  our reading of the expression. An author type not in the table stops the build.

## Davis 2020 (`davis_2020`)

GEO GSE116969 (BioProject PRJNA480794, Expression Atlas E-GEOD-116969), FBrf0244935,
CC BY 4.0. 266 GEO samples; 242 loaded. Inputs: the SOFT file and supplementary
`dataTable2.genes_x_samples_TPM.all_genes` (identical to the TPM table of the 2024
curation).

- **Method:** TAPIN-seq / INTACT: nuclei affinity-purified (anti-GFP beads) from
  homogenised frozen heads by the driver's tagged nuclear envelope protein (UNC84-GFP);
  no cell sorting. Dataset label *Bulk RNA-seq data from Davis (2020)* (method in the
  title), assay type FBcv:0009018.
- **Tissue / stage:** whole heads (GEO `tissue: head`), adult (FBdv:00005369), except
  Muscles_App (2 samples): *appendage* (FBbt:00007000; `samples.tissue_by_cell_type`).
  GEO gives head for every sample, but the paper says these libraries were made from
  appendages after the heads were removed (Figure 3 - figure supplement 1 legend; table A;
  methods "heads or wings/appendages").
- **Cell types** (`cell_types.tsv`, 2026-11-11): the authors' type is the title before
  `_d<n>` (supplementary table A `celltype`, with `celltype.details`). Combination and
  multi-type drivers (C2.C3, L1.L2, T4.T5, KC α/β c.p.s, LPTC HS.VS, LC10bc, PB_1, PAM_2/3/4/6)
  map to the common parent; broad drivers (putative ChAT-, Gad1-, VGlut-, CCAP-, Crz-,
  Dsk-, Ilp2-, NPF-, Pdf-expressing cells) to the adult neurotransmitter / peptide class.
  PB_3 (P-EN1 driver, but the authors note optic lobe cells outnumber the PB cells) ->
  *adult neuron* (2026-11-12). No type: Kdm2 (broad enhancer trap; the authors don't say
  which cells, so not even *neuron*). R1-6 -> *outer photoreceptor cell*. 240 of 242 samples
  typed.
- **Drivers:** `drivers.tsv` maps GEO's `external driver id` to a `VFBexp_` class, from
  the 2024 curation (VFB lookup by name; 14 matched by hand). GEO gives `JSS55439` for
  the Glia_Eg samples where BioSample gives `SS55439`; both are listed. A driver id not
  in the table stops the build.
- **Reporter:** GEO `intact reporter`: `10XUAS_UNC84_attP2` -> Cele\unc-84[10xUAS.sfGFP]
  (FBal0351231), `5XUAS_UNC84_attP18` -> Cele\unc-84[5xUAS.sfGFP] (FBal0351230); the 2
  LexA-driven samples' `13XLexAop2_UNC84_attP18` has no FlyBase construct, so not linked.
- **Left out** (`projects/davis_2020/samples_left_out.tsv`): 16 TAPIN controls; 8 lamina /
  optic lobe dissections (SS00796, SS55439: bulk RNA from dissected tissue, GEO protocol
`bulk` with no reporter, so not captured by the driver and not instances of its
expression pattern; left out in 2024 too).
- **R1-6:** the 4 samples were left out until the ninaE driver (P{ninaE-GAL4.U},
  FBtp0092375) had a VFBexp class: loaded through curation `new_eps` 2026-11-15, samples
  VFBseq_00003622-00003625.
- **Gene ids** (`gene_id_map.tsv`, FB2026_03): retired ids replaced by their current
  gene; 3 split ids (CG30456, Osi10, Iyd) and 1 withdrawn id (FBgn0003926) dropped; ERCC
  spike-ins skipped. Where several input ids now belong to one gene (FlyBase merges):
  rows identical in all 266 samples (CG30497 / CG45093, CG11566 / stg1: overlapping
  models given the same reads) count once; genes whose input rows differ (xmas from
  xmas-1 / xmas-2, Or67c from CR44541 / Or67c, lncRNA:CR46499 from CG12688 / CR45484)
  are dropped, since the overlap between the old models, and so the TPM of the merged
  gene, is unknown.

### Differences from the 2025 release (checked 2026-11-10)

Same 238 driver-typed samples with the same drivers, tissue, stage and dataset links.

- New `VFBseq_` IRIs (VFBseq_00003283-00003521); BioSample and GEO xrefs added on
  samples; new labels `Bulk RNA-seq data from Davis (2020)` and `Mi1_d1_rep1 (Davis
  2020)`, previously `RNAseq_2020_Davis` and `RNAseq_2020_DavisMi1_d1_rep1`.
- Added since: assay type and sample cell types (2026-11-11).
- The 4 R1-6 samples (no driver class, no expression in 2025) are now loaded with their
  driver class and expression (2026-11-15).
- Expression: 2,717,993 axioms for the 2025 samples (was 2,718,789); 2,766,228 with R1-6.
  Iyd (FBgn0286980, 206 axioms) dropped as a split (the 2024 curation mapped it by name); 3 merged genes with differing input
  rows dropped (xmas, Or67c, lncRNA:CR46499; 590 axioms); 5 genes renamed by FlyBase
  since 2025-10 moved to their new ids; all other values identical.

## Aso 2019 (`aso_2019`; ids minted, not yet released)

GEO GSE139889 (BioProject PRJNA587485), FBrf0244530, CC BY 4.0. 55 GEO samples; 50
loaded. Cells hand-picked or FACS-sorted (GEO `sorting`, per sample) from dissociated
adult female brains, by split-GAL4 (Aso 2014a) or GAL4 driving a fluorescent reporter.

- **Tissue / stage:** adult brain (FBbt:00003624; paper methods, GEO has no tissue),
  adult. Dataset label *Bulk RNA-seq data from Aso (2019)*, assay type FBcv:0009018.
- **Drivers / cell types:** `drivers.tsv` (AD / DBD and evidence per line) and
  `cell_types.tsv` (author type from the title). Lines labelling several sibling types
  map to the common parent (MBON-α′3, PAM-β1/β2, PAM-γ4<γ1γ2 + PAM-γ4).
- **Reporter:** GEO `reporter` (the paper and its supplementary files do not name the
  RNA-seq reporters): `nlstdTomato` (39 samples) -> pJFRC105 10XUAS-IVS-nls-tdTomato,
  Disc\RFP[tdTomato.10xUAS.Tag:NLS(Unk)] (FBal0368337; FlyBase synonym
  pJFRC105-10XUAS-IVS-nlstdTomato, the Janelia construct Schretter 2020 names). Not linked:
  `nlsGFP` and `unc84-GFP` (4 each; ambiguous) and `myr::GFP` (3; the titles say mCD8::GFP).
- **Left out:** the 5 APL samples (NP2631-GH146-flp: GAL4 restricted by FLP, no
  intersection class).
- **Expression:** supplementary file 1 (xlsx, RSEM transcript TPM on r6.34): transcript
  TPM summed per gene; columns matched to samples by PID (the title prefix); 99 rows with
  no FBgn (non-FlyBase sequences, GAL4 / LexA transgenes) skipped, as Davis's ERCCs, so
  gene TPMs are not renormalised.
- **Gene ids** (FB2026_03): 17,612 genes; 74 retired ids replaced, 1 withdrawn
  (snRNA:U3) dropped, no splits. Merged genes are summed (`merged_genes: sum`): RSEM
  assigns each read once across transcripts, so the sum is the merged gene's TPM. stg1's
  two old models (CG11566 / stg1) have identical TPMs in every sample, as in Davis; under
  EM that is reads split evenly between indistinguishable transcripts, not duplicated.
- Build: 51 entities (VFBseq_00003522-00003572), 381,696 expression axioms, 15,237
  genes, 2,863-11,087 genes per sample. Not in a VFB release yet (that waits for the
  Argo job replacing Jenkins), so still open to change.

## Schretter 2020 (`schretter_2020`; ids minted, not yet released)

GEO GSE158748 (BioProject PRJNA666415), FBrf0247707, eLife, CC BY 4.0. Same Janelia
pipeline as Aso 2019. 6 GEO samples; 20 loaded.

- **Tissue / stage:** adult brain (60-100 dissected per sample; GEO extract protocol), adult
  females. Dataset label *Bulk RNA-seq data from Schretter (2020)*, assay type FBcv:0009018.
- **Samples:** 5 bulk samples of 400-800 FACS-sorted cells (two aIPg lines). GSM4809508
  (`pC1d_pC1de_pC1e_RNAseq_reps`) pools 15 low-cell libraries of ~40 hand- or FACS-sorted
  cells from 4 lines; the spreadsheet gives each library a column (`<plate>_<well>_Sample_Rubin_DGE_pool01`),
  line and cell type, so each is a Sample (`samples.libraries`; curator 2026-11-12). Bulk
  samples' columns are their GEO descriptions (`expression.sample_columns`).
- **Drivers / cell types:** 6 split-GAL4 lines; AD / DBD from Janelia's combinations file,
  matching the paper's key resources table. aIPg lines label several aIPg types (parent
  FBbt:00052698); SS43274 labels pC1d and pC1e (parent *adult doublesex pC1 (female) neuron*).
- **Reporter:** "10XUAS-IVS-myr::GFP; 10XUAS-IVS-nls-tdTomato" (methods; GFP+ tdTom+ cells
  sorted): FBal0248301 (pJFRC12) and FBal0368337 (pJFRC105) on every sample.
- **Expression:** supplementary file 1 (xlsx, r6.34): gene counts only (RSEM expected counts
  for bulk, STARsolo UMI counts for low-cell), scaled to CPM over each sample's FBgn rows
  (curator 2026-11-12); ERCC spike-ins and transgene rows skipped. Gene ids as Aso (FB2026_03:
  74 retired ids replaced, snRNA:U3 dropped, 3 merges summed: RSEM and STARsolo assign each
  read / UMI once).
- Build: 21 entities (VFBseq_00003573-00003593), 124,700 expression axioms, 13,725 genes.
  `FBgn_list.txt` grows by 85 genes (16,948 -> 17,033).

## Sapiro 2019 (`sapiro_2019`; ids minted, not yet released)

GEO GSE113661 (BioProject PRJNA453551; SubSeries of GSE113663), FBrf0241444, PNAS, CC BY 4.0.
30 GEO samples; all loaded.

- **Method / tissue / stage:** INTACT (UNC84-2xGFP nuclei affinity-purified from ~300
  homogenised heads), 10 GAL4 lines x 3 replicates; adult head (FBbt:00000004), adult (2-3 day).
- **Drivers:** GEO `genotype` (`UAS-unc84-2XGFP; <name>-GAL4`). Each line from FlyBase's
  curation of the paper (one GAL4 per driver), e.g. TH-GAL4 = P{ple-GAL4.F}, fru-GAL4 =
  TI{GAL4}fru[GAL4.P1.D], elav-GAL4 = P{GawB}elav[C155], Dh44-GAL4 = P{VT039046-GAL4}.
- **NPFR:** the 3 samples were left out until P{NPFR-GAL4.T} (FBtp0131830) had a VFBexp
  class: loaded through curation `new_eps` 2026-11-15, samples VFBseq_00003626-00003628.
- **Cell types:** the authors' populations (`cell_types.tsv`): Dh44 -> *adult Dh44 neuron of
  brain* (heads), Tdc2 -> *adult octopaminergic neuron* as the authors name it, OK107 ->
  *adult Kenyon cell*, fru -> *fruitless expressing neuron*; elav (pan-neuronal reference)
  -> *adult neuron*; NPFR -> *adult neuron* too (no FBbt term for NPFR-expressing neurons).
- **Reporter:** "UAS-unc84-2XGFP" could be Henry et al. 2012's 3x, 5x or 10xUAS construct
  (FlyBase gives all three that synonym), so not linked.
- **Expression:** GEO RAW.tar, per-sample featureCounts gene counts keyed by gene name
  (`-g gene_name`) in Ensembl BDGP6.88, mapped to FBgn through that GTF (each name is one
  gene there); the `*_RNAseq_editing` files are editing levels and are skipped. Raw counts
  only, scaled to CPM. Gene ids (FB2026_03): 17,490 genes; 254 retired ids replaced, 9 split
  and 1 withdrawn dropped, 11 merges summed (featureCounts counts each read once).
- Build: 31 entities (VFBseq_00003594-00003621, 00003626-00003628), 380,402 expression
  axioms, 16,395 genes. `FBgn_list.txt` grows by 3 genes (17,526 -> 17,529).

## Konstantinides 2018 (`konstantinides_2018`; ids minted, not yet released)

GEO GSE103772 (BioProject PRJNA406954), FBrf0239558, Cell 174:622. No licence stated (the
author is happy for VFB to use the data), so the standard CC BY 4.0. 19 GEO samples
x 3 biological replicates; 54 Samples loaded. The paper's Drop-seq series (GSE103771, 52
clusters) is separate and not in VFB (a vfb-scRNAseq candidate). Not the Konstantinides
2022 scRNAseq (GSE167266) already in vfb-scRNAseq.

- **Method / tissue / stage:** GAL4 > UAS-RedStinger; "dissected brains were dissociated"
  and labelled cells FACS-sorted (STAR Methods; GEO source "Optic lobe neurons" names the
  cells): adult brain (FBbt:00003624), adult (3-6 day).
- **Samples:** one GEO sample per line, its 3 replicates as table columns (`<type>_<n>`):
  one Sample per replicate (`samples.replicate_columns`), labelled `<title>:<column>`.
- **Drivers** (`drivers.tsv`, keyed by GEO `cell type`): the paper's key resources table,
  identified with FlyBase's curation of the paper and FlyBase stocks: 10 GMR GAL4s (Dm2:
  BDSC 49204, not in FlyBase stocks, is GMR26H07-GAL4 per RRID:BDSC_49204, the paper's one
  otherwise unassigned GMR line), 4 Reiser splits (C2, C3, Lawf1, Lawf2), Dm8
  P{ort-GAL4.C2}, Tm2 P{oc-GAL4.1.6}, and Tm5ab and Tm5c (ort.C1a DBD with ET24g / OK371
  dVP16AD). The last 4 were missing from the KB, so they were loaded into kbw (curation
  `new_eps` / `new_splits`, 2026-11-16), but pdb already had them from the FlyBase
  expression import; the kbw copies were deleted the same day.
- **Reporter:** UAS-RedStinger (GEO protocol): Disc\RFP[DsRedT4.UAS.Tag:NLS(tra)]
  (FBal0156731) on every sample.
- **Left out:** the pan-neuronal control (Elav_RNASeq, 3 replicates): its driver is not in
  the key resources table and FlyBase links no elav line to the paper (2026-11-16).
- **Cell types:** as Davis for the same types; Tm5ab (Tm5a + Tm5b) -> *transmedullary
  neuron Tm5*; Tm1_T1 (R74G01, Tm1 + T1) -> *optic lobe intrinsic columnar neuron*.
- **Expression:** GEO supplementary table, HTSeq counts (union mode: each read counted at
  most once) on Ensembl 81 / BDGP6, FBgn row names; scaled to CPM. Gene ids (FB2026_03):
  17,294 current, 254 retired ids replaced, 9 split and 1 withdrawn dropped, 11 merges summed.
- Build: 55 entities (VFBseq_00003629-00003683), 577,362 expression axioms, 16,344 genes,
  6,252-12,937 genes per sample. `FBgn_list.txt` grows by 70 genes (17,529 -> 17,599).

## Shih 2019 (`shih_2019`; ids minted, not yet released)

GEO GSE119629 (BioProject PRJNA489789), FBrf0241144, G3 9:81, CC BY 4.0. 14 GEO samples (7 split-GAL4
lines x 2 biological replicates); all loaded.

- **Method / tissue / stage:** TAPIN-seq, as Davis 2020 (same lab pipeline): UNC84-2xGFP-tagged nuclei
  purified from ~400 frozen heads of mixed-sex 2-5 day adults: adult head (FBbt:00000004), adult. Not the
  same libraries as Davis 2020's KC samples (other values; Davis used the 10xUAS reporter), so new Samples.
- **Drivers:** GEO `genetic driver`; AD / DBD from Janelia's combinations file, matching the paper's
  genotypes and FlyBase's hemidrivers for the paper. Five lines are in Davis 2020 with the same classes;
  MB131B and MB370B were already in VFB.
- **Cell types:** GEO `cell type` (`samples.cell_type_field`), e.g. `Kenyon cell subtype gamma.m_d`, as
  the paper's Table 1. MB131B (γm+d: γm with minor γd) -> *adult gamma Kenyon cell*; MB370B (α′/β′ap+m) ->
  *adult alpha'/beta' Kenyon cell* (common parents); the other five lines -> their subtype, as in Davis.
- **Reporter:** "P{5XUAS-unc84::2XGFP}attP40" (methods) -> Cele\unc-84[5xUAS.sfGFP] (FBal0351230) on
  every sample.
- **Expression:** GEO supplementary table 2, kallisto gene-level TPM on Ensembl 91 / BDGP6 (ERCC, TAPIN
  reporter and rRNA removed by the authors, then renormalised), columns = GEO titles. Gene ids
  (FB2026_03): 126 retired ids replaced, 3 split dropped, 3 merges summed (kallisto assigns each read once).
- Build: 16 entities (VFBseq_00003707-00003721), 130,407 expression axioms, 12,949 genes.
  `FBgn_list.txt` grows by 1 gene (17,599 -> 17,600).

## Cypranowska 2025 (`cypranowska_2025_gse301255`, `cypranowska_2025_gse250462`; ids minted, not yet released)

FBrf0262952, PNAS 122:e2322714122, CC BY 4.0. The first larval and first VNC datasets. The paper has two
GEO series, each an RNAi experiment with its own empty-attP2 controls: GSE301255 (cac; BioProject
PRJNA1284346; 9 samples, 5 loaded) and GSE250462 (Rbp, unc-13; PRJNA1054107; 12 samples, 6 loaded).

- **Two datasets** (curator 2026-12-04): same genotype and methods, but the authors ran and analysed each
  experiment against its own controls, sequenced apart (GSE250462 deposited 2023, GSE301255 2025), and no
  library is in both (no column of one table matches any of the other). One Dataset per series, as
  elsewhere. Their control samples have identical GEO titles, so `source.label_accession` puts the series in
  every label ("Bulk RNA-seq data from Cypranowska (2025), GSE250462", "... bio rep 1 (Cypranowska 2025,
  GSE250462)"), and each description says which experiment's controls it holds.
- **Samples:** only the empty-attP2 controls (curator 2026-12-04); the knockdowns (GEO `genotype`: cac /
  Rbp / unc-13 knockdown) are left out as perturbations of the captured cells.
- **Method / tissue / stage:** OK6-GAL4 > UAS-mCherry-NLS (+ UAS-Dcr2); third instar larval ventral nerve
  cords dissected and dissociated, mCherry+ cells FACS-sorted: *larval ventral nerve cord* (FBbt:00001102),
  *third instar larval stage* (FBdv:00005339); larvae not sexed (mixed).
- **Driver:** no GEO characteristic names it, so from the title (`samples.driver_pattern`): OK6 =
  P{GawB}OK6 (FBti0023258), `VFBexp_FBti0023258`. FlyBase has no feature curation of the paper yet.
- **Cell type:** GEO `cell type: motor neuron`; the paper's type I motor neurons (Ib + Is) have no FBbt
  class (only *type Ib motor neuron*), so *embryonic/larval motor neuron* (FBbt:00007675); no request made.
- **Reporter:** UAS-mCherry-NLS, BDSC 38424 (P{UAS-mCherry.NLS}3) -> Disc\RFP[mCherry.UAS.Tag:NLS(Unk)]
  (FBal0267792). UAS-Dcr2 not linked (reporters only for now).
- **Expression:** featureCounts gene counts (dm6 + the pUAST-mCherry-NLS vector; the `mcherry` row skipped),
  scaled to CPM. GSE301255: the series `raw_counts.txt` (every gene; `flybase_id` then one column per library,
  `expression.symbol_column: false`), columns by GSM (`expression.sample_columns`): GEO's column name for
  bio rep 5 is a typo (OK6-ATTP2-206, rep 4's); its library name and per-sample file are OK6-ATTP2-208,
  which matches that column in every gene. GSE250462: the per-sample files in RAW.tar, since the series table
  drops genes with < 5 reads in two libraries (the files match it exactly for the 9,498 genes it keeps).
  Gene ids (FB2026_03, both): 130 retired ids replaced, 3 split and 1 withdrawn dropped, 5 merges summed.
- Build: GSE301255 7 entities (VFBseq_00003728-00003733; a first mint, 00003722-00003727, retired unused),
  57,588 expression axioms, 14,336 genes; GSE250462 8 entities (VFBseq_00003734-00003740), 59,557 axioms,
  13,410 genes. `FBgn_list.txt` grows by 17 genes (17,600 -> 17,617); `FlyBase_entity_list.txt` gains
  FBal0267792.

## Özel 2021 (`ozel_2021`; ids minted, not yet released)

GEO GSE142788 (BioProject PRJNA598341; SubSeries of GSE142789), FBrf0247762, Nature 589:88. No licence stated
(PMC author manuscript), so the standard CC BY 4.0. 12 GEO samples; 6 loaded. The bulk companion to the paper's
optic lobe scRNA-seq atlas (not in VFB).

- **Method / tissue / stage:** GAL4 > UAS-RedStinger, dissected brains dissociated and labelled nuclei
  FACS-sorted, as Konstantinides 2018 (same lab): adult brain (FBbt:00003624), adult (within 3 days of
  eclosion), female (methods).
- **Drivers** (GEO `cell type`): the paper's methods name "Pm2-Gal4 (Bl stock no. 50240)" = P{GMR45F12-GAL4}
  (FBtp0060457) and "T4-Gal4 (VT stock no. 37588)" = P{VT037588-GAL4} (FBtp0093367), both curated by FlyBase for
  the paper (whose expression curation puts them in Pm2 and T4).
- **Left out:** the pan-neuronal (Elav, 3) and pan-glial (Repo, 3) samples: the paper names no line for
  either and FlyBase links none to it, as Konstantinides 2018's Elav.
- **Cell types:** T4 -> *T4 neuron* (as Davis), Pm2 -> *proximal medullary amacrine neuron Pm2*.
- **Reporter:** UAS-RedStinger (FBal0156731), as Konstantinides 2018.
- **Expression:** GEO `NormalizedBulk.csv`, integer HTSeq gene counts (35-58 M per sample; raw or
  size-factor normalised, which give the same CPM), scaled to CPM; columns from the titles
  (`T4_1_RNAseq` -> `T4_1`). Keyed by gene name in Ensembl 81 / BDGP6, mapped to FBgn through that GTF
  (`expression.gene_names_gtf`, comma-separated: `expression.delimiter`). Seven names a spreadsheet mangled
  are restored (`expression.gene_name_fixes`): Sep-01/02/04/05 -> Sep1/2/4/5, Dec-01 -> dec-1, PP2A-B_ ->
  PP2A-B', beta_COP -> beta'COP (each one gene in Ensembl 81, not otherwise in the table). Gene ids
  (FB2026_03): 244 retired ids replaced, 9 split dropped, 8 merges summed (HTSeq counts each read once).
- Build: 8 entities (VFBseq_00003741-00003747), 60,611 expression axioms, 12,301 genes. `FBgn_list.txt`
  unchanged.

## Fontana 2012 (`fontana_2012`; ids minted, not yet released)

GEO GSE41510 (BioProject PRJNA177341), FBrf0219766, Dev Biol 372:131. No licence stated (Elsevier; PMC author
manuscript), so the standard CC BY 4.0. 6 GEO samples; 4 loaded. The first embryonic EPseq dataset.

- **Method / tissue / stage:** 3.7sim-GAL4 > UAS-mCD8::GFP embryos collected for 2 h, aged at 25 C,
  dissociated whole and FACS-sorted into GFP+ CNS midline cells and GFP- non-midline cells (methods); tissue
  *embryo* (FBbt:00000052); embryos not sexed (mixed). Stage per sample from GEO `time-point`
  (`samples.stage_field`): the paper gives 6-8 h AEL as stages 11-12 -> *late extended germ band stage*
  (FBdv:00004450) and 14-16 h AEL as stages 16-17 -> *late embryonic stage* (FBdv:00005333), the narrowest FBdv
  terms covering them, as vfb-scRNAseq's calderon_2022.
- **Driver** (GEO `genotype`, `w1118 ; 3.7sim-GAL4 ; UAS-mCD8.GFP`): 3.7sim-GAL4 (Xiao et al. 1996) =
  P{GAL4-sim.3.7} (FBtp0007877), whose allele FlyBase curates for the paper.
- **Left out:** the GFP- "non-midline" sample of each time point (GEO `cell type: Non-midline`): every other
  embryonic cell, not the driver's pattern.
- **Cell types:** GEO `cell type: CNS midline` -> *larval midline neuron* (FBbt:00016016; curator
  2026-12-05). The sorted cells are midline neurons and midline glia (and, at 6-8 h, their precursors);
  neurons are most of them (about 18 per segment in the late embryo, the term's definition, citing this paper).
- **Reporter:** P{UAS-mCD8-GFP.L}LL6 (methods; Lee & Luo 1999) -> Mmus\Cd8a[UAS.cLa.EGFP] (FBal0097215).
- **Expression:** GEO RAW.tar, per-sample Cufflinks 1.0.3 `genes.fpkm_tracking` (r5.39; rRNA, tRNA, snRNA,
  snoRNA, snmRNA and ribosomal protein genes masked), FPKM by FBgn (`tar.value_column: FPKM`), rescaled per
  sample to TPM (`expression.author_values: FPKM`; flagged in the Dataset description). Rows keyed by a transcript id (0.02% of a sample's FPKM) or
  by none (Cufflinks loci with no reference gene, 0.4-0.7%) are skipped and not in the totals. Not the series files `6Mid1+2` / `14Mid1+2`, which pool the replicates. Cufflinks rows
  marked LOWDATA or FAIL are loaded as given (the authors' values; FAIL includes highly expressed genes such
  as Cam and cpx, 3.5-8% of a sample's FPKM, so dropping them would distort the rest). Gene ids (Chado, FB2026_03): 715 secondary
  ids replaced, 42 split and 7 withdrawn dropped, 115 merges summed (Cufflinks assigns each fragment once).
  Checked: sim and the midline glia marker wrapper high, repo (lateral glia) near 0.
- Build: 6 entities (VFBseq_00003748-00003752), 46,573 expression axioms, 12,867 genes. New for
  vfb-scRNAseq-gene-annotations: 23 genes and the reporter FBal0097215 (a genes release is needed).

## Agrawal 2019 (`agrawal_2019`; ids minted, not yet released)

GEO GSE126186 (BioProject PRJNA521256), FBrf0241967, BMC Biol 17:30, CC BY 4.0 (PMC6456965). 78 GEO samples;
3 loaded.

- **Method / tissue / stage / sex:** 24-48 h old males housed 4 days in groups of 20 or singly; brains
  dissected, dissociated and FACS-sorted for TH-GAL4 > myr::GFP, nls-tdTomato cells (~1,500 from ~30 brains;
  GEO extract protocol). Tissue *adult brain* (FBbt:00003624), *adult stage*, male. The paper's mini-INTACT
  method is used for the ChIP-seq, not the RNA-seq.
- **Driver:** named only in the protocols (TH-GAL4), so `samples.driver`: P{ple-GAL4.F} (FBtp0114847), the
  GAL4 FlyBase curates for the paper; Sapiro 2019's TH-GAL4 class.
- **Left out** (`samples.driver_type_pattern` on the title, as the characteristics are the same for every
  sample): 72 ChIP-seq samples (H3K4me3 etc. and inputs) and the 3 single-housed RNA-seq samples (S2-S4:
  social isolation, the experimental condition, which VFB cannot record on a sample; curator 2026-12-05).
  Loaded: the group-housed G2-G4.
- **Cell types:** *adult dopaminergic neuron* (FBbt:00058206; `samples.cell_type`); TH-GAL4 misses most PAM
  neurons, so no narrower type.
- **Reporters:** pJFRC29-10XUAS-IVS-myr::GFP-p10 (attP40) -> Avic\GFP[IVS.p10.10xUAS.Tag:Myr(Src64B)]
  (FBal0270208) and pJFRC105-10XUAS-IVS-nlstdTomato (VK40) -> Disc\RFP[tdTomato.10xUAS.Tag:NLS(Unk)]
  (FBal0368337); both names are FlyBase synonyms of the constructs.
- **Expression:** GEO series file `GSE126186_RNAseq_edgeR_234_TPM.txt.gz`, edgeR TPM (STAR, Rsubread,
  r6.02) by FBgn; columns G2-G4 matched by title prefix (`expression.sample_column`). Each sample sums to 1e6.
  Gene ids (Chado, FB2026_03): 130 secondary ids replaced, 3 split and 1 withdrawn dropped, 5 merges summed.
  Checked: ple, DAT, Vmat high; repo (glia) near 0.
- Build: 4 entities (VFBseq_00003753-00003756), 32,251 expression axioms, 12,806 genes. New for
  vfb-scRNAseq-gene-annotations: 1 gene and the reporter FBal0270208.

## Pankova 2016 (`pankova_2016`; ids minted, not yet released)

GEO GSE77198 (BioProject PRJNA309690), FBrf0233600, PLoS ONE 11:e0163986, CC BY 4.0. 2 GEO samples; both
loaded.

- **Method / tissue / stage / sex:** INTACT (after Henry et al. 2012): heads of 50-60 ml of flies, nuclei
  immunoprecipitated with anti-GFP (94% of the nuclei GFP+, paper). Tissue *head* (FBbt:00000004), *adult
  stage* (age not given), mixed (not sexed).
- **Driver** (GEO `genotype`, `w-; R59E08-AD/+; R42F06-DBD/10xUAS-UNC-84::2xGFP`): GMRSS00324 (paper), the
  AD and DBD FlyBase curates for the paper (FBtp0118967, FBtp0121740); class
  `VFBexp_FBtp0121740FBtp0118967`, as Davis 2020's SS00324.
- **Cell types:** GEO source "Nuclei of T4 and T5 neurons" (`samples.cell_type`) -> *T neuron*
  (FBbt:00003726), their common parent, as Davis's T4.T5; no line labels only one (paper).
- **Reporter:** "10xUAS-unc84::2xGFP" (paper) -> Cele\unc-84[10xUAS.sfGFP] (FBal0351231), as Davis.
- **Expression:** GEO RAW.tar, per-sample RPKM (featureCounts, r6.04), no header line, quoted FBgn
  (`tar.header: false`), rescaled per sample to TPM (`expression.author_values: RPKM`; flagged in the Dataset
  description). Gene ids (Chado, FB2026_03): 229 secondary ids replaced, 8 split and 1 withdrawn dropped, 10
  merges summed. Checked: repo (glia) and ninaE (photoreceptors) low.
- Build: 3 entities (VFBseq_00003757-00003759), 32,544 expression axioms, 16,600 genes. New for
  vfb-scRNAseq-gene-annotations: 113 genes, no new FlyBase entities.

## Boiko 2017 (`boiko_2017`; ids minted, not yet released)

GEO GSE99711 (BioProject PRJNA389392), FBrf0266906, PLoS ONE 12:e0186888, CC BY 4.0 (PMC5662086). 9 GEO
samples; 4 loaded. FBrf0266906 is public from the FlyBase release after FB2026_03 (expected 2026-12-17):
publish after it.

- **Method / tissue / stage / sex:** third instar ppk-Gal4/+; UAS-RedStinger/+ larvae dissociated and class IV
  da neurons FACS-sorted, 100 per sample (paper methods; GEO). Tissue *larva* (FBbt:00001727), *third instar
  larval stage* (FBdv:00005339), mixed (not sexed).
- **Driver** (GEO `genotype`, `ppk-Gal4 > UAS-Red Stinger`): the paper cites Kuo et al. 2005 (FBrf0191447) for
  the stock, which made P{ppk-GAL4.G} (FBtp0039691); class `VFBexp_FBtp0039691`.
- **Left out** (GEO `quantity: Single larva`, `samples.driver_type_field`): the 5 whole-larva samples, every
  larval cell rather than the driver's pattern.
- **Cell types:** GEO source "class IV da sensory neurons" (`samples.cell_type`) -> *larval multidendritic
  class IV neuron* (FBbt:00007275).
- **Reporter:** "UAS-Red Stinger" = P{UAS-RedStinger} (FBtp0018199) -> Disc\RFP[DsRedT4.UAS.Tag:NLS(tra)]
  (FBal0156731).
- **Expression:** GEO RAW.tar, per-sample gene TPM (STAR 2.5.2b, Salmon 0.7.2, transcripts summed per gene;
  r6.10), header `FBgn gene <title>`; each sample sums to 1e6, loaded as given. Gene ids (Chado, FB2026_03):
  185 secondary ids replaced, 5 split and 1 withdrawn dropped, 5 merges summed. Checked: ppk 5,900-9,200 TPM,
  TrpA1 290-550 and Gr28b 130-350 (whole larvae ~0); repo 0; Mhc and Act57B far below the whole larvae.
- Build: 5 entities (VFBseq_00004568-00004572), 31,431 expression axioms, 10,708 genes. New for
  vfb-scRNAseq-gene-annotations: 17 genes, no new FlyBase entities (FBal0156731 already listed).
