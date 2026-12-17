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


def _find_motor_indices(header_tokens: list[str]) -> tuple[int, int] | None:
    """Return 0-based (theta_idx, chi_idx) within #P0 values from a #O0 header line."""
    lower = [tok.lower() for tok in header_tokens]
    th_idx = next((i for i, name in enumerate(lower) if name in ("th", "theta")), None)
    chi_idx = next((i for i, name in enumerate(lower) if name == "chi"), None)
    if th_idx is not None and chi_idx is not None:
        return th_idx, chi_idx
    return None


def extract_spindle_axis(spec_path: Path, scan_number: int) -> tuple[list[float], dict]:
    matched = False
    scan_meta: dict = {}
    theta = chi = None
    motor_indices: tuple[int, int] = (1, 2)  # Default CHESS ID4B #O0 order: tth th chi phi ...
    with spec_path.open(errors="replace") as stream:
        for line in stream:
            fields = line.split()
            if line.startswith("#O0 "):
                parsed = _find_motor_indices(fields[1:])
                if parsed is not None:
                    motor_indices = parsed
            elif line.startswith("#S "):
                if matched:
                    break
                if int(fields[1]) == scan_number:
                    matched = True
                    scan_meta = {"command": " ".join(fields[2:]), "fields": fields[2:]}
            elif matched and line.startswith("#P0 "):
                values = fields[1:]
                th_idx, chi_idx = motor_indices
                if max(th_idx, chi_idx) < len(values):
                    theta = float(values[th_idx])
                    chi = float(values[chi_idx])
                break
    if not matched or theta is None or chi is None:
        raise ValueError(f"SPEC scan #{scan_number} or #P0 motor positions missing in {spec_path}")

    # Empirically verified against multi-sweep K2Co2TeO6 DIALS scaled.expt:
    # nominal (th=0, chi=90) -> [0, -1, 0];
    # (th=+3, chi=88) -> [+0.0349, -0.9980, -0.0523];
    # (th=-3, chi=97) -> [-0.1219, -0.9912, +0.0519].
    theta_rad, tilt_rad = math.radians(theta), math.radians(chi - 90.0)
    axis = [
        -math.sin(tilt_rad),
        -math.cos(theta_rad) * math.cos(tilt_rad),
        -math.sin(theta_rad) * math.cos(tilt_rad),
    ]
    return axis, scan_meta


def _format_temp_candidates(temperature_str: str, near_offsets: list[int]) -> list[tuple[str, int]]:
    """Build (dir_name, offset_K) candidates supporting integer, float, and 'p'-notation temps."""
    candidates: list[tuple[str, int]] = []
    seen: set[str] = set()
    normalized = temperature_str.replace("p", ".")
    try:
        t_num = float(normalized)
        is_int = t_num.is_integer() and "." not in normalized
    except ValueError:
        t_num = None
        is_int = False

    for offset in near_offsets:
        if offset == 0:
            label = temperature_str
        elif t_num is not None:
            near_val = t_num + offset
            label = str(int(round(near_val))) if is_int else f"{near_val:g}"
        else:
            continue
        if label not in seen:
            seen.add(label)
            candidates.append((label, offset))
    return candidates


def find_seed_cell(
    nxrefine_dir: Path, temperature_str: str, near_offsets: list[int]
) -> dict | None:
    for near, offset in _format_temp_candidates(temperature_str, near_offsets):
        if not (nxrefine_dir / near / "transform.nxs").is_file():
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
    parser.add_argument("temperature", type=str, help="Temperature label (e.g. 300, 15.5, or 15p5)")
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
