"""Extract DIALS spindle vector from SPEC and optional seed cell from NXRefine.

Note on temperature-neighborhood cell seeding (--near-offsets):
    Searching nearby temperatures (e.g. 0,-1,1) assumes lattice parameters vary
    smoothly across that step. If a structural phase transition occurs between T and
    the nearby reference temperature, the seeded cell may be wrong or fail indexing.
    Seeded provenance is always recorded in input_provenance.json, and callers should
    fall back to unconstrained indexing whenever seeded indexing fails.
"""
import argparse
import json
import math
from pathlib import Path

import h5py
import numpy as np


def extract_spindle_axis(spec_path: Path, scan_number: int) -> tuple[list[float], dict]:
    matched = False
    scan_meta: dict = {}
    theta = chi = None
    with spec_path.open(errors="replace") as stream:
        for line in stream:
            fields = line.split()
            if line.startswith("#S "):
                if matched:
                    break
                if int(fields[1]) == scan_number:
                    matched = True
                    scan_meta = {"command": " ".join(fields[2:]), "fields": fields[2:]}
            elif matched and line.startswith("#P0 "):
                _, theta, chi = map(float, fields[1:4])
                break
    if not matched or theta is None or chi is None:
        raise ValueError(f"SPEC scan #{scan_number} or #P0 motor positions missing in {spec_path}")

    theta_rad, tilt_rad = math.radians(theta), math.radians(chi - 90.0)
    axis = [
        -math.sin(theta_rad) * math.cos(tilt_rad),
        -math.cos(theta_rad) * math.cos(tilt_rad),
        math.sin(tilt_rad),
    ]
    return axis, scan_meta


def find_seed_cell(
    nxrefine_dir: Path, temperature: int, near_offsets: list[int]
) -> dict | None:
    for offset in near_offsets:
        near = temperature + offset
        if not (nxrefine_dir / str(near) / "transform.nxs").is_file():
            continue
        for wrapper in sorted(nxrefine_dir.glob(f"*_{near}.nxs")):
            try:
                with h5py.File(wrapper, "r") as handle:
                    group = handle["/entry/sample"]
                    cell = [
                        float(group[f"unitcell_{k}"][()])
                        for k in ("a", "b", "c", "alpha", "beta", "gamma")
                    ]
                    matrix = np.asarray(handle["/f1/instrument/detector/orientation_matrix"][()])
                    if not (
                        all(math.isfinite(v) and v > 0 for v in cell)
                        and matrix.shape == (3, 3)
                        and np.all(np.isfinite(matrix))
                        and abs(np.linalg.det(matrix)) > 1e-10
                    ):
                        continue
                    return {
                        "reference": str(wrapper),
                        "reference_temperature_K": near,
                        "temperature_offset_K": offset,
                        "cell": cell,
                        "cell_path": "/entry/sample",
                    }
            except (OSError, KeyError, TypeError, ValueError) as error:
                print(f"Could not use {wrapper}: {error}")
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare axis.txt, optional cell.txt, and provenance.")
    parser.add_argument("base", help="Processed experiment base (e.g. /nfs/chess/id4baux/{cycle}/{exp})")
    parser.add_argument("raw", help="Raw experiment base (e.g. /nfs/chess/id4b/{cycle}/{exp})")
    parser.add_argument("material")
    parser.add_argument("sample")
    parser.add_argument("temperature", type=int)
    parser.add_argument("scan", help="Scan folder name (e.g. h-FeS_015)")
    parser.add_argument(
        "--near-offsets",
        default="0,-1,1",
        help="Comma-separated K offsets around T to check for NXRefine seed cell (empty to disable seeding)",
    )
    args = parser.parse_args()

    spec_name, number_str = args.scan.rsplit("_", 1)
    axis, scan_meta = extract_spindle_axis(Path(args.raw) / spec_name, int(number_str))
    Path("axis.txt").write_text(",".join(map(str, axis)))

    provenance: dict = {
        "scan": args.scan,
        "temperature_K": args.temperature,
        "spindle_axis": axis,
        "spec_scan": scan_meta,
        "reference": None,
    }

    offsets = [int(x) for x in args.near_offsets.split(",") if x.strip()]
    if offsets:
        nxrefine_dir = Path(args.base) / "nxrefine" / args.material / args.sample
        seed = find_seed_cell(nxrefine_dir, args.temperature, offsets)
        if seed:
            provenance.update(seed)
            Path("cell.txt").write_text(",".join(map(str, seed["cell"])))

    Path("input_provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")


if __name__ == "__main__":
    main()
