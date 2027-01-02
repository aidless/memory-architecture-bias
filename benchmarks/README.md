# Offline reproduction benchmark — provenance accounting

`bench_reproduce.py` checks that the reported per-cell Gamma tables are
recomputable from the archived logs in `../evidence/`, with no model call and no
network. Run it with `python benchmarks/bench_reproduce.py` (exit 0 = all
recomputation checks passed).

This file exists because `../README.md:120` and `bench_reproduce.py:77` both point
here for the "honest accounting" of `evidence/evidence_manifest.json`. The
manifest was frozen at an earlier revision; some evidence files were normalized or
recomputed after that freeze, so the benchmark reports the real split instead of
pretending the manifest is clean.

## Measured split (2026-12-04, this tree)

```
$ python3 benchmarks/bench_reproduce.py
  [NOTE] evidence_manifest SHA-256: 36 files checked, 22 diverge from the frozen manifest
  ...
RESULT: PASS  (0.2s)
```

Of the 22 divergences:

| class | count | evidence |
|---|---|---|
| pure line-ending change (frozen hash equals the current bytes with `\n` → `\r\n`) | 17 | recomputable by re-applying CRLF, see snippet below |
| content-level change in `evidence/scripts/*.py` | 5 | now 4–14 B smaller than frozen; `judge_authority_20260806.py:8,61` carries `<WORKSPACE>` / `<ARCHIVE_ROOT>` placeholders, i.e. sanitized local paths |
| content-level change in `runbook_p5_grid_completion_20260806.md` | 0 vs the manifest | manifest already matches the current raw bytes; the *earlier* `prereg_freeze_hashes.json` snapshot is 21 B larger even after CRLF normalization, so the runbook changed between the prereg freeze and the manifest freeze |

The five content-level scripts are `analyze_p5_run_drift_20260809.py`,
`analyze_p5_third_model_20260809.py`, `analyze_round4_20260808.py`,
`judge_authority_20260806.py`, `run_p5_external_task_20260809.py`. Git history for
`evidence/` is a single import commit, so the pre-sanitization bytes cannot be
recovered from the repository; the size deltas and visible placeholders are the
available evidence, not a byte-for-byte diff.

`prereg_freeze_hashes.json` covers six files. Five of them reproduce the frozen
hash exactly after CRLF normalization (`OSF_registration_P5_bc.md`,
`PREREG_03_P3_seed_expansion_heldout.md`, `PREREG_05_P5_construct_grid.md`,
`model_decision_20260806.md`, `recomputed_cell_means_FIXED.json`); the runbook is
the exception described above.

## Why this is not a pass/fail gate

The benchmark's job is to prove that the reported tables are recomputable from the
shipped logs. A recomputation that postdates the freeze is still a valid
recomputation; failing the whole benchmark on manifest drift would hide the actual
reproduction result. The drift is therefore reported as a `[NOTE]` and the
recomputation checks decide the exit code.

A future re-freeze should replace `evidence_manifest.json` with hashes of the
current tree (and record the normalization rule) so the note returns to zero; that
is an author decision because it changes what "frozen" means for this snapshot.

## Reproduce the split

Run from the repository root:

```bash
python3 - <<'PY'
import hashlib, json, os
m = json.load(open("evidence/evidence_manifest.json"))["files"]
crlf = other = 0
for rel, meta in m.items():
    p = os.path.join("evidence", rel)
    if not os.path.exists(p):
        continue
    b = open(p, "rb").read()
    want = str(meta["sha256"]).upper()
    if hashlib.sha256(b).hexdigest().upper() == want:
        continue
    if hashlib.sha256(b.replace(b"\n", b"\r\n")).hexdigest().upper() == want:
        crlf += 1
    else:
        other += 1
print(f"pure-CRLF={crlf} content-level={other}")
PY
```

Expected on this tree: `pure-CRLF=17 content-level=5`.
