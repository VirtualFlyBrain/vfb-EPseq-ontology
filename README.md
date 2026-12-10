![CI](https://github.com/VirtualFlyBrain/vfb-EPseq-ontology/actions/workflows/ci.yml/badge.svg)
# VFB expression-pattern RNA-seq (EPseq)

RDF/OWL metadata and expression for *Drosophila* RNA-seq of cells sorted by a driver's
expression pattern (e.g. split-GAL4 lines driving a nuclear tag), for loading into
[Virtual Fly Brain](https://virtualflybrain.org). Only driver-sorted samples are loaded
(not controls).

It works like [vfb-scRNAseq](https://github.com/VirtualFlyBrain/vfb-scRNAseq) and
installs that repo as a package for the shared parts: the LinkML schema (extended here),
OWL emission, FlyBase gene-id mapping and GEO ingest. Ids are `VFBseq_` ids from
vfb-scRNAseq's registry; GEO / BioSample / Expression Atlas accessions are xrefs.

**Ids are not final until published on the live VFB site** (virtualflybrain.org). Until
an entity is in a VFB release, anything about it may change: re-keyed, re-minted or
dropped, with its config, mappings and output files. Once it is live its id is fixed.

## Datasets

| Project | Paper | Data | Samples | Driver classes |
|---|---|---|---|---|
| `davis_2020` | Davis et al. 2020 (FBrf0244935), bulk RNA-seq (TAPIN-seq / INTACT) of adult head cell types, mostly optic lobe neurons | GEO GSE116969 / BioProject PRJNA480794 | 242 | 114 |
| `aso_2019` (not yet released) | Aso et al. 2019 (FBrf0244530), bulk RNA-seq of sorted mushroom body cell types | GEO GSE139889 / BioProject PRJNA587485 | 50 | 20 |
| `schretter_2020` (not yet released) | Schretter et al. 2020 (FBrf0247707), bulk and low-cell RNA-seq of sorted aIPg and pC1 neurons | GEO GSE158748 / BioProject PRJNA666415 | 20 | 6 |
| `sapiro_2019` (not yet released) | Sapiro et al. 2019 (FBrf0241444), INTACT RNA-seq of nuclei from 10 GAL4-labelled neuronal populations | GEO GSE113661 / BioProject PRJNA453551 | 30 | 10 |
| `konstantinides_2018` (not yet released) | Konstantinides et al. 2018 (FBrf0239558), bulk RNA-seq of FACS-sorted optic lobe neuron types | GEO GSE103772 / BioProject PRJNA406954 | 54 | 18 |
| `shih_2019` (not yet released) | Shih et al. 2019 (FBrf0241144), TAPIN-seq of the seven Kenyon cell subtypes | GEO GSE119629 / BioProject PRJNA489789 | 14 | 7 |
| `cypranowska_2025_gse301255` (not yet released) | Cypranowska et al. 2025 (FBrf0262952), FACS-sorted larval type I motor neurons: controls of the cac RNAi experiment | GEO GSE301255 / BioProject PRJNA1284346 | 5 | 1 |
| `cypranowska_2025_gse250462` (not yet released) | Cypranowska et al. 2025 (FBrf0262952), as above: controls of the Rbp and unc-13 RNAi experiment | GEO GSE250462 / BioProject PRJNA1054107 | 6 | 1 |
| `ozel_2021` (not yet released) | Özel et al. 2021 (FBrf0247762), bulk RNA-seq of FACS-sorted T4 and Pm2 optic lobe neurons | GEO GSE142788 / BioProject PRJNA598341 | 6 | 2 |
| `fontana_2012` (not yet released) | Fontana & Crews 2012 (FBrf0219766), FACS-sorted embryonic CNS midline cells at 6-8 h and 14-16 h | GEO GSE41510 / BioProject PRJNA177341 | 4 | 1 |
| `agrawal_2019` (not yet released) | Agrawal et al. 2019 (FBrf0241967), FACS-sorted dopaminergic neurons (TH-GAL4) from brains of group-housed adult males | GEO GSE126186 / BioProject PRJNA521256 | 3 | 1 |
| `pankova_2016` (not yet released) | Pankova & Borst 2016 (FBrf0233600), INTACT RNA-seq of T4 and T5 neuron nuclei from adult heads | GEO GSE77198 / BioProject PRJNA309690 | 2 | 1 |
| `boiko_2017` (not yet released) | Boiko et al. 2017 (FBrf0266906), FACS-sorted larval class IV da (nociceptive) sensory neurons | GEO GSE99711 / BioProject PRJNA389392 | 4 | 1 |

## Outputs

Named by project (`<author>_<year>`), as in vfb-scRNAseq:

- `metadata/vfb_EPseq_metadata_<project>.owl`: the Dataset and Samples. Each Sample is typed by its
  driver's expression pattern class (`VFBexp_...`), with tissue, stage, dataset and xrefs.
- `expression/vfb_EPseq_expression_<project>_<n>.owl.gz`: per-sample gene expression (TPM or CPM,
  as the Dataset's `expression_unit`, as `expression_level`, `hide_in_terminfo` true), up to 100 samples per file.
- `expression/FBgn_list_<project>.txt`: the genes in a project's expression output;
  `expression/FBgn_list.txt`: their union, every project's genes (for
  vfb-scRNAseq-gene-annotations).

VFB publishes these with the vfb-k8s `epseq-publish` Argo workflow (docs/DESIGN.md
*Publishing*).

## Building

Needs `uv`, ROBOT on `PATH`, and for gene ids `psql` (FlyBase Chado).

```sh
uv sync --extra dev
uv run python scripts/fetch_inputs.py    --project davis_2020   # GEO SOFT + TPM table -> .cache/
uv run python scripts/check_sources_online.py --project davis_2020   # config source/title vs FlyBase, PubMed, GEO (also weekly)
uv run python scripts/write_keys.py      --project davis_2020   # entities needing ids -> id_keys.tsv
#   mint new ids in vfb-scRNAseq (see scripts/write_keys.py), commit ids.tsv here
uv run python scripts/update_gene_ids.py --project davis_2020   # -> gene_id_map.tsv (Chado)
ROBOT_JAVA_ARGS=-Xmx12g uv run python scripts/build.py --project davis_2020   # also refreshes provenance.json
uv run pytest
```

See [docs/DESIGN.md](docs/DESIGN.md) for the curation decisions.

## Contact

Please use this repository's [issue tracker](https://github.com/VirtualFlyBrain/vfb-EPseq-ontology/issues).
