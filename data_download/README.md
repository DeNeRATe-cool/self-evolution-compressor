# Data Download Scripts

This folder keeps benchmark data download and task preparation utilities outside
the active self-evolution harness.

The active compressor-generator loop should not read or edit this folder. Use
these scripts manually when preparing or refreshing benchmark task data,
especially when changing the size of the active `tasks/dev` set.

Active experiment workspaces should contain only:

- `tasks/smoke`: quick harness sanity tasks.
- `tasks/dev`: the only formal self-evolution and comparison split.

The scripts shuffle the source deterministically with `--seed`, then slice the
same order:

- `smoke` = first `--smoke-size` samples.
- `dev` = next `--dev-size` samples, starting after `smoke`.
- `full` = the entire shuffled source, for manual export outside the active
  self-evolution workspace.

Default debug-sized split:

```bash
python data_download/prepare_hotpotqa.py --source hf --split smoke --output tasks/smoke --smoke-size 5 --dev-size 40 --clean
python data_download/prepare_hotpotqa.py --source hf --split dev --output tasks/dev --smoke-size 5 --dev-size 40 --clean
```

Larger self-evolution split:

```bash
python data_download/prepare_hotpotqa.py --source hf --split smoke --output tasks/smoke --smoke-size 5 --dev-size 1000 --clean
python data_download/prepare_hotpotqa.py --source hf --split dev --output tasks/dev --smoke-size 5 --dev-size 1000 --clean
```

Use the same `--smoke-size`, `--dev-size`, and `--seed` for both commands so
the two splits remain deterministic and non-overlapping.

For SpreadsheetBench, use `prepare_spreadsheetbench.py` with a local Harbor task
directory as `--source`; the split-size flags and slicing method are identical.
