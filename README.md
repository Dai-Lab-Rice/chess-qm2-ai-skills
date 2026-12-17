# CHESS QM2 AI Skills Suite (`chess-qm2-ai-skills`)

A modular collection of domain-specific scientific computing and synchrotron skills for **Google Antigravity** and the **Gemini CLI**. Tailored specifically for X-ray diffraction, reciprocal space volume reconstruction, and temperature-series scattering analysis at the **Cornell High Energy Synchrotron Source (CHESS)** ID4B / QM2 beamline.

---

## Skill Catalog

| Skill | Directory | Description & Capabilities |
| :--- | :--- | :--- |
| **`chess-legacy-reduction`** | [`chess-legacy-reduction/`](./chess-legacy-reduction/) | **Autonomous Beamline Reduction Pipeline**: Automates stacking raw Pilatus 6M CBF detector frames, headless orientation matrix (ORM) solving via `scipy.optimize.basinhopping`, 3D reciprocal space HKL conversion (`1rot` and `3rot`), cross-sectional plane visualization ($(HK0)$, $(H0L)$, $(0KL)$), human-in-the-loop verification gates, and Grid Engine (`qsub`) batch scheduling across AVX2-capable CLASSE nodes. Includes a turnkey Python CLI suite in `scripts/`. |
| **`chess-nxrefine`** | [`chess-nxrefine/`](./chess-nxrefine/) | **CHESS ID4B NXRefine Workflow & Batch Diagnostics**: NXRefine directory conventions, scalar unit-cell/orientation metadata extraction (`/entry/sample/unitcell_*`), scan provenance checks, Grid Engine submission requirements, and `qstat -f`/`qhost` diagnostics. |
| **`chess-dials-reduction`** | [`chess-dials-reduction/`](./chess-dials-reduction/) | **DIALS Single-Crystal Reduction & Refinement Preparation**: Integrates raw Pilatus 6M CBF frame sweeps using DIALS at CHESS ID4B/QM2. Features joint multi-sweep import, generalized pyFAI `calc_pos_zyx` frame/wavelength calibration, SPEC-driven spindle axis extraction, index-only SGE array mode (`scans.tsv` + `-tc` throttling), Bravais lattice scoring, and dual SHELX export (`unmerged.ins`/`.hkl` for Jana2020 and `merged.ins`/`.hkl` for Olex2/SHELXL). Includes a two-stage CLI orchestrator and SGE batch templates. |
| **`chess-globus-transfer`** | [`chess-globus-transfer/`](./chess-globus-transfer/) | **Globus Discovery & Data Transfer**: General workflow using the `globus` CLI to discover CLASSE and user-managed endpoints, inspect remote/local directory trees (`globus ls`), audit recent or active tasks (`globus task list`), and transfer CHESS datasets cleanly without storing personal endpoint IDs or secrets. |
| **`reciprocal-space-analysis`** | [`reciprocal-space-analysis/`](./reciprocal-space-analysis/) | **3D Reciprocal Space & NeXus Master Guide**: Architectural principles, coordinate frames (Legacy $[H, K, L]$ vs NXRefine $[Ql, Qk, Qh]$), lazy hyperslab slicing, and cluster execution etiquette (`qrsh`). Delegates specialized tasks to modular sister skills. |
| **`reciprocal-space-plotting`** | [`reciprocal-space-plotting/`](./reciprocal-space-plotting/) | **2D Reciprocal Slices & Publication Figures**: Fast recipe-driven generation of 2D slices ($HK, HL, KL$), 3-panel orthogonal summary plots, physical aspect ratio ($b^*/a^*, c^*/a^*$) corrections, logarithmic colormaps, and crystallographic skew grid lines. Includes CLI scripts in `scripts/`. |
| **`reciprocal-space-animation`** | [`reciprocal-space-animation/`](./reciprocal-space-animation/) | **Volume & Thermal Animations**: Generates high-quality dynamic animations (GIF, MP4) for scrolling axis scans ($L$-scans, $H$-scans) and temperature-series evolution across phase transitions, with memory leak prevention. Includes CLI scripts in `scripts/`. |
| **`reciprocal-space-linecuts`** | [`reciprocal-space-linecuts/`](./reciprocal-space-linecuts/) | **1D Reciprocal Linecuts with Scissors**: Extracts 1D intensity profiles along arbitrary reciprocal axes, performs transverse window integration, background subtraction, and linecut visualization. Includes CLI scripts in `scripts/`. |
| **`temperature-series-analysis`** | [`temperature-series-analysis/`](./temperature-series-analysis/) | **CHESS Temperature-Dependent Analysis**: Leverages `nxs_analysis_tools.chess.TempDependence` and `TempDict` for automated temperature discovery, batch operations across full $T$-series (batch Scissors), waterfall linecut plots, $(Q, T)$ heatmaps, multi-$T$ peak fitting, and order parameter curves. Includes CLI scripts in `scripts/`. |
| **`xtec-gpu-analysis`** | [`xtec-gpu-analysis/`](./xtec-gpu-analysis/) | **GPU Temperature Clustering (XTEC-GPU)**: High-throughput clustering of temperature-series scattering datasets using PyTorch and `torchgmm`. Features automated 4D NeXus compilation from 3D volumes (NXRefine and legacy CHESS) via `TempDependence.to_xtec()`, enforces cluster node etiquette (interactive CPU nodes via `qrsh` vs Grid Engine GPU queue `qsub -q all.q -l mem_free=200G,cuda_free=1 -pe sge_pe 16`), autonomous model selection ($k^* = \operatorname{argmin}_k \text{BIC}$), mandatory streamed preprocessing (`--streamed-preprocess`) for large volumes (>24 GB), discrete Q-map visualization, and automated Markdown reporting. Includes turnkey input generation CLI in `scripts/`. |

---

## Grid Engine submission requirements

All CLASSE cluster rules, Grid Engine (`qsub` / `qrsh`) baselines, GPU pre-flight checks (`lnx4428`), designated read-only Python interpreters, and data safety policies are maintained in one canonical document: **[`docs/classe-cluster-policy.md`](./docs/classe-cluster-policy.md)**.

Quick baseline:
- **Batch CPU (`qsub`)**: `-q all.q -l mem_free=200G -pe sge_pe 16` minimum (add AVX2 host restriction `all.q@lnx307*,all.q@lnx311*,all.q@lnx312*,all.q@lnx313*` for `libhkl.so` / DIALS, and `-pe sge_pe 24` or `32` as needed).
- **Batch GPU (`qsub`)**: Run `qstat -f -q '*@lnx4428*'` and `qhost -h lnx4428 -F mem_free,cuda_free,cuda_total` first; when `all.q@lnx4428` is enabled and `cuda_free >= 1`, submit `-q all.q -l mem_free=200G,cuda_free=1 -pe sge_pe 16`.
- **Interactive (`qrsh`)**: `qrsh -q interactive.q -l mem_free=350G` (add `-pe sge_pe 20` when more cores are needed).

---

## Installation & Setup

These skills install directly into your user-level Antigravity/Gemini configuration directory. Because Antigravity discovers skills located strictly one directory level below `skills/` (`skills/<skill_name>/SKILL.md`), symlink each individual skill folder:

```bash
# Ensure the destination skills directory exists
mkdir -p ~/.gemini/config/skills

# Symlink each skill folder into ~/.gemini/config/skills/
for skill in /path/to/chess-qm2-ai-skills/*/; do
  if [ -f "$skill/SKILL.md" ]; then
    ln -s "$skill" ~/.gemini/config/skills/$(basename "$skill")
  fi
done
```

Once installed, Antigravity automatically discovers and progressively mounts each skill whenever relevant tasks (data reduction, reciprocal space slicing, or XTEC clustering) are triggered.

---

## SSH Remote Access & Authentication Setup (First-Time Use)

To allow automated assistant tools (Antigravity, Codex, Gemini CLI) and remote analysis pipelines to run non-interactively without stalling on password or Duo 2FA prompts, verify unattended SSH access to `lnx201.classe.cornell.edu`:

```bash
ssh -o BatchMode=yes -o ConnectTimeout=15 <username>@lnx201.classe.cornell.edu 'echo CHESS_SSH_OK'
```

If unattended authentication fails, follow the complete cross-platform setup guide (Windows PowerShell Base64 key installation, macOS Keychain, Linux `ssh-agent`, `ControlMaster`, and Kerberos) in **[`docs/ssh-first-use.md`](./docs/ssh-first-use.md)**.

---

## Cluster & Beamline Operational Summary

See **[`docs/classe-cluster-policy.md`](./docs/classe-cluster-policy.md)** for the full node topology, SGE/interactive (`qrsh`) protocols, designated read-only Python environments, mandatory "Show-Before-Submit" verification gate, and strict `.nxs` data safety policy.

Key CHESS beamline conventions:
- **Two-Level Sample Hierarchy**: Samples live under `/nfs/chess/id4baux/{cycle}/{experiment}/{pipeline}/{sample_name}/{sample_id}/`. Always inspect the specific `{sample_name}/{sample_id}/` leaf:
  - **NXRefine** (`nxrefine/`): `*_<temp>.nxs` wrappers linking to `<temp>/transform.nxs`; axes `['Ql', 'Qk', 'Qh']` (`Scissors` order `(L, K, H)`).
  - **Legacy CHESS** (`processed_old_way/`): `<temp>/*hkli*.nxs`; axes `['H', 'K', 'L']` (`Scissors` order `(H, K, L)`).
- **Strict Data Safety**: **NEVER delete or overwrite `.nxs` files**; always use non-destructive integer suffixes (`_1.nxs`, `_2.nxs`).
- **Energy & Lattice Scaling**: Tailor Miller index bounds $(H, K, L)$ to incident beam energy and real-space lattice constants to avoid oversized zero-padded volumes.

---

## Repository Structure

```text
chess-qm2-ai-skills/
├── .gitignore
├── GEMINI.md
├── LICENSE
├── README.md
├── config.example.yaml
├── docs/
│   ├── classe-cluster-policy.md
│   ├── ssh-first-use.md
│   └── workflow-operations-guide.md
├── example_job_scripts/
│   ├── README.md
│   ├── legacy-reduction-FeTe2-5A-281-fastpath.sh
│   ├── legacy-reduction-FeTe2-5A-batch.sh
│   ├── xtec-prep-batch.sh
│   ├── xtec-gpu-clustering.sh
│   └── xtec-bic-sweep.sh
├── chess-legacy-reduction/
│   ├── SKILL.md
│   └── scripts/
│       ├── stream_hkl.py
│       ├── orchestrate_reduction.py
│       ├── orm_solver.py
│       ├── slice_visualizer.py
│       ├── pipeline_tracker.py
│       └── ...
├── chess-nxrefine/
│   └── SKILL.md
├── chess-dials-reduction/
│   ├── SKILL.md
│   ├── example_job_scripts/
│   │   ├── dials-stage1-template.sh
│   │   ├── dials-stage2-template.sh
│   │   └── dials-index-array-template.sh
│   ├── references/
│   │   ├── dials_notes.txt
│   │   └── jana_olex_import_guide.md
│   └── scripts/
│       ├── prepare_dials_inputs.py
│       ├── prepare_dials_calibration.py
│       ├── apply_dials_calibration.py
│       ├── orchestrate_dials.py
│       ├── bravais_matcher.py
│       ├── dials_to_orm.py
│       └── mask_to_dials.py
├── chess-globus-transfer/
│   └── SKILL.md
├── reciprocal-space-analysis/
│   ├── SKILL.md
│   └── references/
│       └── cluster_execution.md
├── reciprocal-space-plotting/
│   ├── SKILL.md
│   └── scripts/
├── reciprocal-space-animation/
│   ├── SKILL.md
│   └── scripts/
├── reciprocal-space-linecuts/
│   ├── SKILL.md
│   └── scripts/
├── temperature-series-analysis/
│   ├── SKILL.md
│   └── scripts/
└── xtec-gpu-analysis/
    ├── SKILL.md
    ├── scripts/
    │   └── generate_xtec_input.py
    └── references/
        ├── cluster_topology.md
        └── xtec_workflow.md
```

---

## License

MIT License. Copyright (c) 2026 Steven J. Gomez Alvarado.
