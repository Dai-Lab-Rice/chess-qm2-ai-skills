---
name: chess-nxrefine
description: Prepare, submit, diagnose, and inspect NXRefine scan-processing jobs and reduced NeXus outputs for CHESS ID4B/QM2 on CLASSE Grid Engine.
---

# CHESS ID4B NXRefine Workflow & Batch Diagnostics (`chess-nxrefine`)

> For any CLASSE batch submission, follow the canonical [CLASSE Cluster & Grid Engine Policy](../docs/classe-cluster-policy.md) (`-q all.q -l mem_free=200G -pe sge_pe 16` minimum; zero compute on `lnx201`; always show scripts before `qsub`).

This skill covers NXRefine directory conventions, Sun Grid Engine (SGE) resource requirements, scheduler diagnostics, and lightweight HDF5 metadata extraction for CHESS ID4B/QM2 datasets.

---

## 1. Pre-Flight SSH & Cluster Etiquette

- **SSH Check**: Verify non-interactive access with `ssh -o BatchMode=yes -o ConnectTimeout=15 <username>@lnx201.classe.cornell.edu 'echo CHESS_SSH_OK'`. If unattended login fails, follow [docs/ssh-first-use.md](../docs/ssh-first-use.md).
- **Zero Compute on `lnx201`**: Never run `nxfind`, `nxrefine`, `nxtransform`, or `h5py` volume processing on `lnx201`. Submit batch jobs via `qsub` or allocate an interactive session via `qrsh -q interactive.q -l mem_free=350G` (add `-pe sge_pe 20` if more cores are needed).
- **Mandatory Show-Before-Submit Gate**: Always present the complete submission script or `qsub` command (queue, `mem_free`, `sge_pe`, log path, arguments) to the user for confirmation before submitting.
- **Strict Data Safety**: **NEVER delete or overwrite `.nxs` files** (`transform.nxs`, `*_<T>.nxs`).

---

## 2. Directory Layout & Axis Conventions

Standard NXRefine output paths on CLASSE:
```text
/nfs/chess/id4baux/{cycle}/{experiment}/nxrefine/{sample_name}/{sample_id}/
├── {sample_id}_{temp}.nxs          # Top-level wrapper linking to <temp>/transform.nxs
└── {temp}/
    ├── transform.nxs               # 3D reciprocal volume (verify size > 0 bytes)
    └── f1_transform.pars           # Orientation / transform parameters
```

- **Two-Level Sample Hierarchy**: Always inspect the specific `{sample_name}/{sample_id}/` leaf; a material directory may exist under both `nxrefine/` and `processed_old_way/` simultaneously.
- **Coordinate Axes**: NXRefine volumes (`use_nxlink=True`) are ordered as **`['Ql', 'Qk', 'Qh']`** (Axis 0 = $L$, Axis 1 = $K$, Axis 2 = $H$). `Scissors` linecuts must use $(L, K, H)$ tuple order.

---

## 3. SGE Batch Submission & Scheduler Diagnostics

For parent and pre-parent NXRefine jobs, explicitly specify the shared CLASSE resource baseline on the command line whenever a beamline wrapper leaves resource selection to the submitter:

```bash
qsub -q all.q -l mem_free=200G -pe sge_pe 16 <nxrefine_job_script>.sh
```

> [!WARNING]
> **Avoid Undersized `mem_free` Requests**:
> An unrestricted `all.q` request with 4 slots and `mem_free=8G` previously placed an ID4B `nxfind` job on a 12-slot node with 11.4 GB total RAM, after which the node stopped reporting to Grid Engine. Always request at least `mem_free=200G` and `-pe sge_pe 16` on `all.q`.

### Diagnosing Stalled or Alarmed Queue Instances
- Inspect assigned queue instances with `qstat -f` and host resources with `qhost`.
- When a queue instance shows **`au`** (alarm/unreachable) and the host stops reporting load, scheduler job counters may be stale. **Always inspect the job log and output files (`transform.nxs` size > 0 bytes)** before treating a job as finished or retrying against the same writable wrapper.

---

## 4. Lightweight Unit-Cell Extraction & Scan Provenance

- **Scalar Unit-Cell & Orientation Metadata**: Refined lattice parameters are stored as scalar HDF5 fields inside each NXRefine wrapper (`*_<T>.nxs`):
  - Lattice parameters: `/entry/sample/unitcell_a`, `unitcell_b`, `unitcell_c`, `unitcell_alpha`, `unitcell_beta`, `unitcell_gamma`
  - $3 \times 3$ orientation matrix: `/f1/instrument/detector/orientation_matrix`
  - Reading these scalar fields directly with `h5py` (using `/nfs/chess/sw/anaconda3_sgomezalvarado_nightly/bin/python`) takes negligible memory and avoids loading or transferring 3D reciprocal volumes when plotting $a(T)$ or $c(T)$ or seeding DIALS indexing.
- **Do Not Assume Scan Intent From Temperature Directory Names**: Adjacent temperature folders (e.g., `T` vs. `T+1`) can correspond to different exposure times, rotation counts, or re-measured runs after a flagged bad scan. Always check SPEC scan headers (`#S`, `#T`, `#P0`) and beamtime logs before assuming all temperature folders share the same measurement protocol.
