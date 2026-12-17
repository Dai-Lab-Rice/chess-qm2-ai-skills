#!/bin/bash
#$ -N dials_index_array
#$ -q 'all.q@lnx307*,all.q@lnx311*,all.q@lnx312*,all.q@lnx313*'
#$ -l mem_free=200G
#$ -pe sge_pe 16
#$ -tc 3
#$ -j y

# Usage:
#   qsub -t 1-N [-hold_jid <prev_job>] -wd "$RUN_DIR" -o "$RUN_DIR" \
#     dials-index-array-template.sh "$RUN_DIR" "$BASE" "$RAW_BASE" "$RECIPES_DIR" "$PONI_FILE" "$MASK_FILE"
#
# Expected $RUN_DIR/scans.tsv columns (tab-separated, no header row):
#   material <TAB> sample <TAB> temp <TAB> scan <TAB> raw_path
# Optional environment overrides:
#   EXPECTED_FRAMES=3651  (set to 0 to skip exact frame-count check)

set -eo pipefail

run="$1"
base="$2"
raw_base="$3"
recipes="$4"
poni_file="$5"
mask_file="${6:-}"
expected_frames="${EXPECTED_FRAMES:-3651}"

row=$(sed -n "${SGE_TASK_ID}p" "$run/scans.tsv")
if [[ -z "$row" ]]; then
    echo "ERROR: Empty scans.tsv row for SGE_TASK_ID=${SGE_TASK_ID}" >&2
    exit 1
fi
IFS=$'\t' read -r material sample temp scan raw_path <<< "$row"
if [[ "$material" == "material" && "$raw_path" == "raw_path" ]]; then
    echo "Skipping header row at SGE_TASK_ID=${SGE_TASK_ID}"
    exit 0
fi

work="$run/$material/$sample/$temp/$scan"
mkdir -p "$work"
cd "$work"
exec > task.log 2>&1

export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
py=/nfs/chess/sw/anaconda3_sgomezalvarado_nightly/bin/python

"$py" "$recipes/prepare_dials_inputs.py" "$base" "$raw_base" "$material" "$sample" "$temp" "$scan"
axis=$(cat axis.txt)

if [[ -n "$mask_file" ]]; then
    "$py" -u "$recipes/prepare_dials_calibration.py" "$poni_file" "$work" --mask-file "$mask_file"
else
    "$py" -u "$recipes/prepare_dials_calibration.py" "$poni_file" "$work"
fi

source /nfs/chess/sw/dials_sgomezalvarado/dials_env.sh
frames=("$raw_base/$raw_path/"*.cbf)
if [[ "$expected_frames" -gt 0 ]]; then
    test "${#frames[@]}" -eq "$expected_frames"
fi

dials.import "${frames[@]}" "geometry.goniometer.axes=$axis"
dials.generate_mask imported.expt output.mask=base.mask
dials.python "$recipes/apply_dials_calibration.py"

dials.find_spots calibrated.expt mask=pixels.mask \
    spotfinder.filter.d_min=0.75 \
    spotfinder.threshold.dispersion.global_threshold=5000 \
    mp.nproc="$NSLOTS"

if [[ -s cell.txt ]]; then
    if ! dials.index calibrated.expt strong.refl "indexing.known_symmetry.unit_cell=$(cat cell.txt)" output.log=seeded.log; then
        echo "Seeded indexing failed, retrying without the reference cell"
        dials.index calibrated.expt strong.refl output.log=unconstrained.log
    fi
else
    dials.index calibrated.expt strong.refl output.log=unconstrained.log
fi

test -s indexed.expt && test -s indexed.refl
dials.show indexed.expt indexed.refl > indexed_summary.txt
touch indexing_complete
