"""Prepare DIALS detector frame geometry and trusted mask from pyFAI calibration.

Run with the designated CHESS Python interpreter (e.g. anaconda3_sgomezalvarado_nightly)
on an allocated worker node.
"""
import argparse
import json
from pathlib import Path

import fabio
import numpy as np
import pyFAI


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert a pyFAI .poni and .edf mask into DIALS calibration.json and trusted.npy."
    )
    parser.add_argument("poni_file", help="Path to pyFAI .poni calibration file")
    parser.add_argument("output_dir", help="Working directory to write calibration.json and trusted.npy")
    parser.add_argument("--mask-file", default=None, help="Optional path to beamline .edf mask file")
    parser.add_argument(
        "--wavelength",
        type=float,
        default=None,
        help="Optional wavelength override in Angstroms (used if .poni omits Wavelength)",
    )
    args = parser.parse_args()

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)

    geometry = pyFAI.load(args.poni_file)
    z, y, x = geometry.calc_pos_zyx(d1=np.array([0.0, 0.0, 1.0]), d2=np.array([0.0, 1.0, 0.0]))
    points = np.column_stack((x, -y, -z)) * 1000.0
    fast = points[1] - points[0]
    slow = points[2] - points[0]
    origin = points[0] - (fast + slow) / 2.0

    wavelength_angstrom = args.wavelength
    if wavelength_angstrom is None:
        raw_wl = getattr(geometry, "wavelength", None)
        if raw_wl is not None:
            wavelength_angstrom = float(raw_wl) * 1e10

    payload = {
        "origin": origin.tolist(),
        "fast": (fast / np.linalg.norm(fast)).tolist(),
        "slow": (slow / np.linalg.norm(slow)).tolist(),
        "wavelength": wavelength_angstrom,
    }
    (output / "calibration.json").write_text(json.dumps(payload, indent=2) + "\n")

    if args.mask_file:
        trusted = fabio.open(args.mask_file).data == 0
        np.save(output / "trusted.npy", trusted)


if __name__ == "__main__":
    main()
