# synthetic-data/

Generated datasets are written to `synthetic-data/output/` (ignored by git) by:

    python scripts/generate_datasets.py --all --seed 1 --duration 60
    python scripts/generate_datasets.py --all --verify      # proves byte-for-byte reproducibility

Every file is synthetic laboratory data and is labelled so in its manifest. See documentation/SYNTHETIC_DATA_SPECIFICATION.md.
