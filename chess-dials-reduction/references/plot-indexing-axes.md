# Six-panel views of DIALS indexing spots

Use [plot_indexing_axes.py](../scripts/plot_indexing_axes.py) with the matched
`indexed.expt` and `indexed.refl` from a single DIALS imageset. The helper runs
locally in Python with NumPy, Matplotlib, and MessagePack. It reads the observed
`rlp`, `miller_index`, and `id` columns from DIALS version 2 MessagePack reflection
tables. Only the two indexing files are needed for plotting.

```bash
python scripts/plot_indexing_axes.py indexed.expt indexed.refl indexing_axes.png \
    --title "Sample and sweep"
```

The top row projects all measured spots along direct-cell directions
[100], [010], and [001]. The bottom row uses the same views with only the spots
within ±0.15 reciprocal lattice units of the 0KL, H0L, and HK0 planes,
respectively. Change the section thickness with `--half-width`. All panels use
the same physical axis scale. Counts refer to observed rows in the supplied
table and can differ from the indexing log after filtering.

For a joint-indexed sweep, use `--experiment-id` to select the reflection ID
whose crystal axes define the projections. The figure colors each indexed ID
separately and shows unassigned spots in orange. The script lists the
available IDs if one is required. A subset indexing run shows only its input
spots, and orange reflects what remained unassigned in that run.

Use `--basis` to display a different cell setting. Give nine integers in
row-major order, each row defining one new direct-cell vector in the selected
crystal basis. For example, swapping a and b and reversing c gives
`--basis 0 1 0 1 0 0 0 0 -1`. This changes the plot axes and central sections.

Look for periodicity and streaks in both the indexed and unassigned sets.
Structured unassigned spots warrant investigation. A projection alone cannot
identify an extra lattice or establish its space group.
