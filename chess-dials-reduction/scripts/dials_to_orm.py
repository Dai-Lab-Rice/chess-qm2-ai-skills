#!/usr/bin/env python3
"""
dials_to_orm.py: Prototype coordinate bridge converting a DIALS crystal model
(indexed.expt or bravais_setting_*.expt) into a CHESS Huber-cradle orientation
matrix (ormatrix_auto.nxs and ormatrix_auto.nxs.npy) compatible with the legacy
HKL conversion pipeline (Pil6M_HKLConv_3D_2022_1rot.py / 3rot.py).

Author: Steven Gomez-Alvarado / CHESS Data Reduction Skills
"""

import argparse
import json
import math
import os
import sys
import numpy as np

# NeXus import (with headless fallback)
try:
    from nexusformat.nexus import NXroot, NXentry, NXfield
except ImportError:
    NXroot = None


def parse_dials_experiment(expt_path: str):
    """
    Extract real-space crystal vectors and unit cell parameters from a DIALS experiment JSON file.
    """
    if not os.path.isfile(expt_path):
        raise FileNotFoundError(f"DIALS experiment file not found: {expt_path}")

    with open(expt_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # In DIALS experiment JSON schema, crystal may be under "crystal" list or within "experiment"
    crystals = data.get("crystal", [])
    if not crystals and "experiment" in data:
        expts = data.get("experiment", [])
        if expts and "crystal" in expts[0]:
            crystals = [expts[0]["crystal"]]

    if not crystals:
        raise ValueError(f"No crystal definitions found in {expt_path}")

    c_dict = crystals[0]
    # Extract real space vectors in mm or Angstroms (DIALS stores in Angstroms)
    a_real = np.array(c_dict.get("real_space_a", []), dtype=float)
    b_real = np.array(c_dict.get("real_space_b", []), dtype=float)
    c_real = np.array(c_dict.get("real_space_c", []), dtype=float)

    if len(a_real) != 3 or len(b_real) != 3 or len(c_real) != 3:
        raise ValueError("Crystal dictionary missing complete real_space_a, b, c vectors.")

    # Calculate lengths
    a_len = float(np.linalg.norm(a_real))
    b_len = float(np.linalg.norm(b_real))
    c_len = float(np.linalg.norm(c_real))

    # Calculate angles in degrees
    alpha = float(math.degrees(math.acos(np.dot(b_real, c_real) / (b_len * c_len))))
    beta = float(math.degrees(math.acos(np.dot(a_real, c_real) / (a_len * c_len))))
    gamma = float(math.degrees(math.acos(np.dot(a_real, b_real) / (a_len * b_len))))

    unit_cell = (a_len, b_len, c_len, alpha, beta, gamma)
    space_group = c_dict.get("space_group_hall_symbol", "")

    return a_real, b_real, c_real, unit_cell, space_group


def real_to_reciprocal_vectors(a, b, c):
    """
    Calculate reciprocal lattice basis vectors (in Å⁻¹):
    a* = 2pi (b x c) / V
    b* = 2pi (c x a) / V
    c* = 2pi (a x b) / V
    where V = a . (b x c)
    """
    vol = np.dot(a, np.cross(b, c))
    if abs(vol) < 1e-9:
        raise ValueError("Degenerate cell volume (a . (b x c) == 0)")

    a_star = 2.0 * np.pi * np.cross(b, c) / vol
    b_star = 2.0 * np.pi * np.cross(c, a) / vol
    c_star = 2.0 * np.pi * np.cross(a, b) / vol

    return a_star, b_star, c_star, vol


def dials_to_huber_ub(a_real, b_real, c_real, unit_cell):
    """
    Transform DIALS reciprocal basis vectors into the Huber 4-circle cradle UB matrix.
    
    DIALS Laboratory Frame (imgCIF):
      +X: horizontal right (pointing towards ring exterior / detector inboard)
      +Y: vertical up
      +Z: along beam toward source (beam travels along -Z toward detector)
      Rotation axis (nominal): [0, -1, 0] (downward)
      
    Huber Cradle Frame (CHESS QM2 / libhkl.so):
      +X: along beam away from source
      +Y: horizontal inboard
      +Z: vertical up
      Euler angle order: ZXZ (phi, chi, eta)
      
    Coordinate transformation matrix R_cradle maps DIALS lab frame to CHESS Huber frame.
    """
    a_star, b_star, c_star, vol = real_to_reciprocal_vectors(a_real, b_real, c_real)

    # In DIALS, A_matrix rows are a*, b*, c*:
    A_dials = np.vstack([a_star, b_star, c_star])

    # Coordinate transformation from DIALS lab to Huber laboratory frame:
    # Huber X = DIALS Z
    # Huber Y = -DIALS X
    # Huber Z = DIALS Y
    R_dials_to_huber = np.array([
        [0.0, 0.0, 1.0],
        [-1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0],
    ])

    # In Busing-Levy / CHESS Huber convention, columns of UB are a*, b*, c*:
    # Each column vector v_huber = R_dials_to_huber @ v_dials
    # With A_dials having vectors as rows, UB_huber = (A_dials @ R_dials_to_huber.T).T
    UB_huber = np.matmul(R_dials_to_huber, A_dials.T)

    return UB_huber


def save_orm(output_dir: str, UB_mat: np.ndarray, unit_cell: tuple):
    """
    Save the orientation matrix in both NeXus (.nxs) and NumPy (.npy) formats.
    """
    os.makedirs(output_dir, exist_ok=True)
    orm_target = os.path.join(output_dir, "ormatrix_auto.nxs")

    # 1. Save NumPy array version
    np.save(orm_target, UB_mat)
    print(f"Saved NumPy orientation array: {orm_target}.npy")

    # 2. Save NeXus format
    if NXroot is not None:
        uca, ucb, ucc, ucal, ucbe, ucga = unit_cell
        ormnex = NXroot()
        ormnex.unitcell = NXentry()
        ormnex.unitcell.a = NXfield(uca, name="a")
        ormnex.unitcell.b = NXfield(ucb, name="b")
        ormnex.unitcell.c = NXfield(ucc, name="c")
        ormnex.unitcell.alpha = NXfield(ucal, name="alpha")
        ormnex.unitcell.beta = NXfield(ucbe, name="beta")
        ormnex.unitcell.gamma = NXfield(ucga, name="gamma")

        ormnex.ormatrix = NXentry()
        ormnex.ormatrix.U = NXfield(UB_mat, name="Orientation_Matrix")
        ormnex.dspi = NXentry()
        ormnex.dspi.dpsi = NXfield(0.0, name="detector psi offset")
        ormnex.save(orm_target, mode="w")
        print(f"Saved NeXus orientation file:  {orm_target}")
    else:
        print("Note: nexusformat not installed locally; only .npy file was saved.")


def main():
    parser = argparse.ArgumentParser(
        description="Convert DIALS experiment model to CHESS Huber cradle orientation matrix."
    )
    parser.add_argument("--expt", required=True, help="Path to DIALS experiment JSON (e.g. indexed.expt)")
    parser.add_argument("--outdir", required=True, help="Output directory to save ormatrix_auto.nxs")
    parser.add_argument("--cb-op", default="a,b,c", help="Optional change of basis operator applied to indexing")

    args = parser.parse_args()

    a_real, b_real, c_real, unit_cell, spg = parse_dials_experiment(args.expt)
    a, b, c, alpha, beta, gamma = unit_cell

    print("=== DIALS Crystal Model Extracted ===")
    print(f"Real-space a : {a_real} (|a| = {a:.4f} Å)")
    print(f"Real-space b : {b_real} (|b| = {b:.4f} Å)")
    print(f"Real-space c : {c_real} (|c| = {c:.4f} Å)")
    print(f"Angles       : alpha={alpha:.2f}°, beta={beta:.2f}°, gamma={gamma:.2f}°")
    if spg:
        print(f"Space Group  : {spg}")

    # Compute Huber cradle UB matrix
    UB_huber = dials_to_huber_ub(a_real, b_real, c_real, unit_cell)

    print("\n=== Computed Huber Cradle UB Matrix (3x3) ===")
    print(np.array2string(UB_huber, precision=6, suppress_small=True))

    save_orm(args.outdir, UB_huber, unit_cell)
    print("\nConversion complete! Output ready for validation with Pil6M_HKLConv_3D_2022_1rot.py.")


if __name__ == "__main__":
    main()
