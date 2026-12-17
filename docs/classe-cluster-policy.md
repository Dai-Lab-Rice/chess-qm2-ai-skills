# CLASSE / CHESS Cluster & Grid Engine Policy

This document is the **single source of truth** for CLASSE compute cluster etiquette, Sun Grid Engine (SGE) resource requirements, designated Python environments, and data safety across all skills in `chess-qm2-ai-skills`.

---

## 1. Node Topology & Execution Modes

| Node Class | Host / Queue Target | Role & Hardware Profile | Permitted Execution Protocol |
| :--- | :--- | :--- | :--- |
| **Login Gateway** | `lnx201.classe.cornell.edu` | Shell sessions, file editing, git, `qstat`/`qhost`, job dispatch (`qsub`). **No compute.** | `ssh <user>@lnx201.classe.cornell.edu`. Never run data reduction, DIALS, slicing, or ML here. |
| **Batch CPU Nodes (General)** | `all.q` | General CHESS batch jobs (NXRefine, 4D prep, analysis). | `qsub -q all.q -l mem_free=200G -pe sge_pe 16 <script>.sh` |
| **Batch CPU Nodes (AVX2 Pool)** | `all.q@lnx307*`<br>`all.q@lnx311*`<br>`all.q@lnx312*`<br>`all.q@lnx313*` | Heavy raw reduction (`libhkl.so` requires AVX2), Pilatus CBF streaming/stacking, DIALS indexing/integration. (`lnx307`: 56T/377G; `lnx311–313`: 96T/755G). | `qsub -q 'all.q@lnx307*,all.q@lnx311*,all.q@lnx312*,all.q@lnx313*' -l mem_free=200G -pe sge_pe 24 <script>.sh` (or `16` slots with `-tc 3` for array jobs). |
| **Interactive Analysis Nodes** | `interactive.q` | Downstream analysis (`nxs_analysis_tools`), 2D slicing, 1D linecuts, 4D XTEC prep (`to_xtec`), LaTeX compilation. | `qrsh -q interactive.q -l mem_free=350G` (add `-pe sge_pe 20` if more cores are needed). Never SSH directly to compute nodes (e.g. `lnx308`). |
| **Dedicated CUDA GPU Node** | `lnx4428.classe.cornell.edu` | XTEC-GPU clustering, PyTorch, `torchgmm`. **NVIDIA Titan RTX (24 GB VRAM), 24 cores / 48 threads, 251 GB RAM.** | Run GPU pre-flight check first (Section 2.2), then `qsub -q all.q -l mem_free=200G,cuda_free=1 -pe sge_pe 16 <script>.sh`. |

---

## 2. Grid Engine (`qsub`) Submission Requirements

### 2.1 Standard Batch Baseline
Every CLASSE batch job submitted by a CHESS skill must:
- Target `all.q` (or a narrower `all.q@host*` restriction where AVX2 or host affinity is required).
- Request at least **200 GB** free host memory (`-l mem_free=200G`).
- Request at least **16 slots on one host** (`-pe sge_pe 16`; request 24 or 32 slots when needed).
- Specify these options in the script (`#$`) or on the `qsub` command line.

```bash
# General batch job
qsub -q all.q -l mem_free=200G -pe sge_pe 16 job.sh

# AVX2-restricted batch job (legacy libhkl.so / DIALS)
qsub -q 'all.q@lnx307*,all.q@lnx311*,all.q@lnx312*,all.q@lnx313*' -l mem_free=200G -pe sge_pe 24 job.sh

# Throttled array job chained behind an earlier job
qsub -t 1-17 -tc 3 -hold_jid <job_id> array_job.sh
```

**SGE Resource Semantics on CLASSE:**
- `mem_free` is a non-consumable host eligibility check; it does not reserve memory or multiply by the slot count.
- `sge_pe` places all requested slots on a single host. Keep application worker counts (`mp.nproc`, `--nproc`, etc.) within `$NSLOTS`, and set `OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1` when the application already parallelizes via multiprocessing (e.g. DIALS).
- Check eligible queue instances with `qstat -f` and host capacity with `qhost`. If no eligible host is available, report the scheduler constraint rather than submitting blindly.

### 2.2 GPU Pre-Flight Check (`lnx4428`)
Before submitting a CUDA GPU job, **always inspect `lnx4428` queue state and GPU availability from `lnx201`**:

```bash
qstat -f -q '*@lnx4428*'
qhost -h lnx4428 -F mem_free,cuda_free,cuda_total
```

> [!WARNING]
> **Why GPU Batch Jobs Can Stay Queued (`qw`) Indefinitely:**
> On CLASSE, `all.q@lnx4428` is sometimes disabled (`d` state) while only `interactive.q@lnx4428` remains enabled, or `hl:cuda_free` can report `<= 0` (including negative values when GPU processes run outside SGE accounting).
> - If `all.q@lnx4428` is enabled and `cuda_free >= 1`, submit:
>   ```bash
>   qsub -q all.q -l mem_free=200G,cuda_free=1 -pe sge_pe 16 gpu-job.sh
>   ```
> - If `all.q@lnx4428` is disabled (`d`) or `cuda_free < 1`, **do not leave a job queued silently**—report the exact `qstat`/`qhost` state to the user (an interactive `qrsh -q interactive.q@lnx4428` session or waiting for GPU availability may be required).

### 2.3 Interactive (`qrsh`) vs. Automated / Agentic Sessions
- **Interactive Human Sessions**:
  ```bash
  ssh <username>@lnx201.classe.cornell.edu
  qrsh -q interactive.q -l mem_free=350G          # Add -pe sge_pe 20 if more cores are needed
  ```
- **Automated / Agentic Sessions**: Unattended `qrsh` over SSH stalls on Kerberos password prompts (`Password for <user>@CLASSE.CORNELL.EDU:`). Automated workflows must submit SGE batch wrappers via `qsub` and monitor logs with `tail -f`.

### 2.4 Mandatory "Show-Before-Submit" Verification Gate
Prior to executing `qsub <job_script>.sh`, the assistant **must** display the complete script text to the user—highlighting queue/host targets, `mem_free`, `sge_pe`/`cuda_free`, Python interpreter path, log path, and CLI arguments—and obtain explicit confirmation before submitting.

---

## 3. Designated Remote Python Environments (Strictly Immutable)

All shared environments under `/nfs/chess/sw/` are **strictly read-only**. Never run `pip install`, `conda install`, or modify environment files. If a required package is missing, halt and report the discrepancy to the user.

| Constant / Role | Path | Use Case |
| :--- | :--- | :--- |
| `NIGHTLY_PYTHON` / `VIS_PYTHON` | `/nfs/chess/sw/anaconda3_sgomezalvarado_nightly/bin/python` | `nxs_analysis_tools`, `h5py`, `pyFAI`, `fabio`, slicing, `to_xtec`, DIALS input/calibration prep. **Do not use bare system `python3` on CLASSE.** |
| `PYTHON_EXEC` (Legacy) | `/nfs/chess/sw/anaconda3_jpcr/bin/python` | Legacy raw CBF stacking, ORM basinhopping, `stream_hkl.py` / `libhkl.so` conversions. |
| `DIALS_ENV` (`dials.python`) | `source /nfs/chess/sw/dials_sgomezalvarado/dials_env.sh` | All `dials.*` CLI tools and `dials.python` (`dxtbx`, `scitbx`). |
| `GPU_PYTHON` / `XTEC_BIN` | `/nfs/chess/sw/qm2_XTEC312/bin/python` & `.../xtec-gpu` | XTEC-GPU clustering (`PyTorch` / `torchgmm`) on `lnx4428`. Never use deprecated `qm2_XTEC` (Python 3.9). |

---

## 4. Data Safety & SSH Access

- **NEVER Delete Any `.nxs` Files**: Under no circumstances delete, remove (`rm`, `os.remove`), or overwrite `.nxs` files (`transform.nxs`, `*hkli*.nxs`, `stack*.nxs`, `xtec_data*.nxs`, `ormatrix_*.nxs`). Always use non-destructive integer suffixing (`_1.nxs`, `_2.nxs`) for re-runs.
- **First-Use Non-Interactive SSH Pre-Flight**: Before the first remote task, verify unattended access with:
  ```bash
  ssh -o BatchMode=yes -o ConnectTimeout=15 <username>@lnx201.classe.cornell.edu 'echo CHESS_SSH_OK'
  ```
  If unattended access fails, consult the canonical [SSH First-Time Setup & Non-Interactive Access Guide](./ssh-first-use.md).
