#!/usr/bin/env python3
"""
stream_hkl.py: High-Performance Zero-Stack Streaming Reciprocal Space Engine.
Directly converts raw Pilatus 6M CBF frame sweeps into 3D reciprocal space NeXus volumes
(1rot_hkli.nxs / 3rot_hkli.nxs) WITHOUT writing intermediate monolithic stack*.nxs files.

Key Features:
  - Multi-threaded raw CBF frame ingestion and in-memory masking
  - Direct integration into libhkl C histogramming kernels
  - Supports single-sweep (1-rot) and multi-sweep (3-rot) accumulation
  - Complete NeXus output compatible with slice_visualizer.py

Author: Steven Gomez-Alvarado / CHESS Data Reduction Skills
"""

import os
import sys
import glob
import time
import argparse
from concurrent.futures import ThreadPoolExecutor
from typing import List, Tuple, Optional
import numpy as np
try:
    import pyFAI
except ImportError:
    pyFAI = None

try:
    import fabio
except ImportError:
    fabio = None

try:
    from spec2nexus.spec import SpecDataFile
except ImportError:
    SpecDataFile = None

try:
    from nexusformat.nexus import NXdata, NXfield, nxload
except ImportError:
    NXdata = NXfield = nxload = None

# Ensure script directory is on sys.path for hkl.py and libhkl.so
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import hkl


def load_and_mask_frame(cbf_path: str, mask_bool: np.ndarray) -> np.ndarray:
    """Read a raw CBF frame and apply detector bad-pixel mask in-place."""
    frame = fabio.open(cbf_path).data.astype(np.float32)
    frame[mask_bool] = -2.0
    return frame


def stream_hkl_reduction(
    specfile: str,
    scan_nums: List[int],
    raw_dirs: List[str],
    calibfile: str,
    maskfile: str,
    ormfile: str,
    outpath: str,
    outfile: str = "1rot_hkli.nxs",
    hmin: Optional[float] = None,
    hmax: Optional[float] = None,
    hstep: float = 0.01,
    kmin: Optional[float] = None,
    kmax: Optional[float] = None,
    kstep: float = 0.01,
    lmin: Optional[float] = None,
    lmax: Optional[float] = None,
    lstep: float = 0.02,
    hlim: float = 3.0,
    klim: float = 3.0,
    llim: float = 4.0,
    num_workers: int = 16,
    batch_size: int = 32,
    max_frames: Optional[int] = None,
    stride: int = 1,
) -> str:
    """
    Direct zero-stack streaming reciprocal space reduction.
    """
    t_start = time.perf_counter()
    os.makedirs(outpath, exist_ok=True)
    target_file = os.path.join(outpath, outfile)

    _hmin = float(hmin) if hmin is not None else -float(hlim)
    _hmax = float(hmax) if hmax is not None else float(hlim)
    _kmin = float(kmin) if kmin is not None else -float(klim)
    _kmax = float(kmax) if kmax is not None else float(klim)
    _lmin = float(lmin) if lmin is not None else -float(llim)
    _lmax = float(lmax) if lmax is not None else float(llim)

    print("==========================================================================")
    print("=== CHESS QM2 Zero-Stack Streaming Reciprocal Space Engine ===")
    print(f"Target Output:       {target_file}")
    print(f"Number of Scans:     {len(scan_nums)}: {scan_nums}")
    print(f"Grid Limits:         H=[{_hmin}, {_hmax}, step={hstep}]")
    print(f"                     K=[{_kmin}, {_kmax}, step={kstep}]")
    print(f"                     L=[{_lmin}, {_lmax}, step={lstep}]")
    print(f"Stride:              {stride}")
    print(f"Parallel I/O Threads: {num_workers}")
    print("==========================================================================")

    # 1. Load pyFAI geometry calibration and bad-pixel mask
    print(f"Loading pyFAI calibration: {calibfile}", flush=True)
    ai = pyFAI.load(calibfile)
    print(f"Loading detector mask:     {maskfile}", flush=True)
    imgmask = fabio.open(maskfile)
    mask_bool = imgmask.data > 0.5
    solidangle = ai.solidAngleArray()

    # 2. Load orientation matrix
    print(f"Loading orientation matrix: {ormfile}", flush=True)
    ormat = nxload(ormfile)
    U = ormat.ormatrix.U.nxdata.T  # Transpose to match SPEC Huber convention in anglerock.py
    dpsi = float(ormat.dspi.dpsi.nxdata) if hasattr(ormat, "dspi") and hasattr(ormat.dspi, "dpsi") else 0.0

    # 3. Calculate polar / azimuthal coordinates
    mypol = ai.twoThetaArray() * np.cos(ai.chiArray() + (np.pi * 0.5))
    myaz = -ai.twoThetaArray() * np.sin(ai.chiArray() + (np.pi * 0.5))
    mytth = np.sqrt((myaz * myaz) + (mypol * mypol))
    mypsi = ai.chiArray()
    pol2 = mytth * np.cos(mypsi + (np.pi * 0.5) + dpsi)
    az2 = -mytth * np.sin(mypsi + (np.pi * 0.5) + dpsi)

    # 4. Set up 3D reciprocal space histogram grids
    # Use + hstep*0.5 to ensure the upper boundary is included (matching np.linspace / nxrefine)
    H = np.arange(_hmin, _hmax + hstep * 0.5, hstep, dtype=np.float64)
    K = np.arange(_kmin, _kmax + kstep * 0.5, kstep, dtype=np.float64)
    L = np.arange(_lmin, _lmax + lstep * 0.5, lstep, dtype=np.float64)
    n_bins = len(H) * len(K) * len(L)
    print(f"Allocating 3D reciprocal space grid: {len(H)} x {len(K)} x {len(L)} = {n_bins:,} voxels ({n_bins * 4 / (1024**2):.1f} MB)", flush=True)

    data = np.zeros(n_bins, dtype=np.float32)
    norm = np.zeros(n_bins, dtype=np.float32)

    total_frames_processed = 0

    # 5. Process each rotation scan
    for scan_idx, (scan_num, raw_dir) in enumerate(zip(scan_nums, raw_dirs)):
        print(f"\n--- [Sweep {scan_idx + 1}/{len(scan_nums)}] Streaming Scan #{scan_num} from {raw_dir} ---", flush=True)
        spexus = SpecDataFile(specfile)
        scanexus = spexus.getScan(scan_num)

        # Spindle and cradle angles
        eta = float(scanexus.positioner.get("th", 0.0))
        mu = float(scanexus.positioner.get("mu", 0.0))
        chi = float(scanexus.positioner.get("chi", 90.0))
        phi_all = np.asarray(scanexus.data["phi"])

        # Wavelength
        wl = None
        if scanexus.diffractometer.wavelength:
            wl = float(scanexus.diffractometer.wavelength)
        else:
            with open(specfile, "r") as f:
                for line in f:
                    if line.startswith("#G4"):
                        parts = line.split()
                        if len(parts) >= 5:
                            wl = float(parts[4])
                        break
        if wl is None:
            wl = ai.wavelength * 1e10
        print(f"Cradle Angles: eta={eta:.3f}°, chi={chi:.3f}°, mu={mu:.3f}°, Wavelength={wl:.5f} Å", flush=True)

        # Normalization (ion chamber)
        if "ic2" in scanexus.data:
            icnorm_all = np.asarray(scanexus.data["ic2"]) / 1.25e4
        else:
            icnorm_all = np.ones_like(phi_all)

        # Discover CBF files
        raw_dir_clean = raw_dir if raw_dir.endswith(os.path.sep) else raw_dir + os.path.sep
        imgfiles_all = sorted([os.path.join(raw_dir_clean, f) for f in os.listdir(raw_dir_clean) if f.endswith(".cbf")])
        if not imgfiles_all:
            raise FileNotFoundError(f"No .cbf frames found in {raw_dir_clean}")

        total_avail = min(len(phi_all), len(imgfiles_all))
        end_idx = total_avail if max_frames is None else min(total_avail, max_frames)
        selected_indices = list(range(0, end_idx, max(1, stride)))
        n_selected = len(selected_indices)
        print(f"Streaming {n_selected} frames (out of {total_avail} available)...", flush=True)

        # Streaming batch processing
        t_sweep_start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            for b_start in range(0, n_selected, batch_size):
                b_end = min(b_start + batch_size, n_selected)
                batch_indices = selected_indices[b_start:b_end]

                batch_files = [imgfiles_all[idx] for idx in batch_indices]
                batch_phis = [phi_all[idx] for idx in batch_indices]
                batch_icnorms = [icnorm_all[idx] for idx in batch_indices]

                # Load and mask raw frames concurrently
                loaded_frames = list(executor.map(lambda p: load_and_mask_frame(p, mask_bool), batch_files))

                # Accumulate directly into reciprocal space histogram
                for frame_data, phi_val, ic_val in zip(loaded_frames, batch_phis, batch_icnorms):
                    if ic_val > 0.0:
                        framenorm = 1.0 / (ic_val * solidangle)
                        total_frames_processed += 1
                        IN = hkl.Calc_HKL(pol2, az2, eta, mu, chi, phi_val, wl, U)
                        hkl.HIST(IN, (frame_data * framenorm).ravel(), 1.0, H, K, L, data, norm, None)

                if (b_end % 200 == 0) or (b_end == n_selected):
                    elapsed = time.perf_counter() - t_sweep_start
                    fps = b_end / elapsed if elapsed > 0 else 0
                    print(f"  Processed [{b_end}/{n_selected}] frames ({fps:.1f} frames/sec)", flush=True)

        print(f"Sweep #{scan_num} streamed in {time.perf_counter() - t_sweep_start:.1f} s", flush=True)

    # 6. Normalize and format final 3D reciprocal volume
    print("\nNormalizing reciprocal space histogram...", flush=True)
    dataout = data.clip(0.0) / norm.clip(0.9)
    del data, norm

    dataout_3d = dataout.reshape(len(H), len(K), len(L)).astype(np.float32)
    H_f = H.astype(np.float32)
    K_f = K.astype(np.float32)
    L_f = L.astype(np.float32)

    H_field = NXfield(H_f, name="H", long_name="H")
    K_field = NXfield(K_f, name="K", long_name="K")
    L_field = NXfield(L_f, name="L", long_name="L")
    counts_field = NXfield(dataout_3d, name="counts", long_name="counts")

    G = NXdata(counts_field, (H_field, K_field, L_field))

    # Save final NeXus volume
    print(f"Saving finalized NeXus reciprocal volume to {target_file} ...", flush=True)
    if os.path.exists(target_file):
        os.remove(target_file)
    G.save(target_file)

    t_total = time.perf_counter() - t_start
    size_mb = os.path.getsize(target_file) / (1024 * 1024)
    print("==========================================================================")
    print(f"Zero-Stack Streaming HKL Complete in {t_total:.1f} seconds ({t_total/60:.2f} min)!")
    print(f"Processed:   {total_frames_processed} frames across {len(scan_nums)} sweep(s)")
    print(f"Saved:       {target_file} ({size_mb:.1f} MB)")
    print("==========================================================================")
    return target_file


def main():
    parser = argparse.ArgumentParser(
        description="Zero-Stack Streaming Reciprocal Space Engine for CHESS ID4B/QM2"
    )
    parser.add_argument("--specfile", required=True, help="Path to SPEC scan file")
    parser.add_argument("--scan-nums", nargs="+", type=int, required=True, help="SPEC scan number(s) (e.g. 8 or 5 6 7)")
    parser.add_argument("--raw-dirs", nargs="+", required=True, help="Raw CBF director(ies) matching scan-nums")
    parser.add_argument("--calibfile", required=True, help="pyFAI calibration file (.poni)")
    parser.add_argument("--maskfile", required=True, help="Bad-pixel detector mask (.edf)")
    parser.add_argument("--ormfile", required=True, help="Orientation matrix file (ormatrix_auto.nxs)")
    parser.add_argument("--outpath", required=True, help="Output directory")
    parser.add_argument("--outfile", default="1rot_hkli.nxs", help="Output file name (default: 1rot_hkli.nxs)")
    parser.add_argument("--hmin", type=float, default=None, help="Min H limit")
    parser.add_argument("--hmax", type=float, default=None, help="Max H limit")
    parser.add_argument("--kmin", type=float, default=None, help="Min K limit")
    parser.add_argument("--kmax", type=float, default=None, help="Max K limit")
    parser.add_argument("--lmin", type=float, default=None, help="Min L limit")
    parser.add_argument("--lmax", type=float, default=None, help="Max L limit")
    parser.add_argument("--hlim", type=float, default=3.0, help="Symmetric H limit +/- (default: 3.0)")
    parser.add_argument("--hstep", type=float, default=0.01, help="H step (default: 0.01)")
    parser.add_argument("--klim", type=float, default=3.0, help="Symmetric K limit +/- (default: 3.0)")
    parser.add_argument("--kstep", type=float, default=0.01, help="K step (default: 0.01)")
    parser.add_argument("--llim", type=float, default=4.0, help="Symmetric L limit +/- (default: 4.0)")
    parser.add_argument("--lstep", type=float, default=0.02, help="L step (default: 0.02)")
    parser.add_argument("--workers", type=int, default=16, help="Parallel CBF reader threads (default: 16)")
    parser.add_argument("--batch-size", type=int, default=32, help="Batch frame size (default: 32)")
    parser.add_argument("--max-frames", type=int, default=None, help="Max frames to process per sweep")
    parser.add_argument("--stride", type=int, default=1, help="Step between frames (default: 1)")

    args = parser.parse_args()

    if len(args.scan_nums) != len(args.raw_dirs):
        raise ValueError(f"Mismatch: Got {len(args.scan_nums)} scan_nums but {len(args.raw_dirs)} raw_dirs")

    stream_hkl_reduction(
        specfile=args.specfile,
        scan_nums=args.scan_nums,
        raw_dirs=args.raw_dirs,
        calibfile=args.calibfile,
        maskfile=args.maskfile,
        ormfile=args.ormfile,
        outpath=args.outpath,
        outfile=args.outfile,
        hmin=args.hmin,
        hmax=args.hmax,
        hstep=args.hstep,
        kmin=args.kmin,
        kmax=args.kmax,
        kstep=args.kstep,
        lmin=args.lmin,
        lmax=args.lmax,
        lstep=args.lstep,
        hlim=args.hlim,
        klim=args.klim,
        llim=args.llim,
        num_workers=args.workers,
        batch_size=args.batch_size,
        max_frames=args.max_frames,
        stride=args.stride,
    )


if __name__ == "__main__":
    main()
