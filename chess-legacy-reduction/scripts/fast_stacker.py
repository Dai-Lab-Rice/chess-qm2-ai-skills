#!/usr/bin/env python
"""
fast_stacker.py: Parameterizable Frame Stacker for CHESS ID4B/QM2.
Wraps proven logic of stack_em_all.py with support for:
  - Partial wedges (--max-frames <N>)
  - Strided frame subsampling (--stride <S>)
  - Custom output filenames (--outfile <name>)
  - Direct programmatic Python API and CLI

Author: Steven Gomez-Alvarado / CHESS Data Reduction Skills
"""

import os
import sys
import argparse
import time
import inspect
import numpy as np
import pyFAI
import fabio
from nexusformat.nexus import NXroot, NXentry, NXfield, NXdata
from spec2nexus.spec import SpecDataFile


def stack_frames(
    specfile: str,
    calibfile: str,
    maskfile: str,
    sample_name: str,
    scan_num: int,
    temperature: float,
    raw_dir: str,
    outpath: str,
    outfile: str = "stack1.nxs",
    max_frames: int = None,
    stride: int = 1,
    start_frame: int = 0,
) -> str:
    """
    Stack raw CBF detector frames into a NeXus HDF5 stack file.

    Parameters
    ----------
    specfile : str
        Path to the SPEC scan file.
    calibfile : str
        pyFAI geometry calibration file (.poni).
    maskfile : str
        Detector bad-pixel mask file (.edf).
    sample_name : str
        Sample identifier/compound name.
    scan_num : int
        SPEC scan number.
    temperature : float
        Nominal sample temperature in Kelvin.
    raw_dir : str
        Directory containing the raw CBF frames.
    outpath : str
        Directory where the output NeXus stack will be saved.
    outfile : str
        Name of the NeXus stack file (default: 'stack1.nxs').
    max_frames : int, optional
        Maximum number of frames to stack (for partial wedges).
    stride : int
        Step between consecutive frames (default: 1).
    start_frame : int
        Starting frame index (0-indexed, default: 0).

    Returns
    -------
    str
        Full path to the saved NeXus stack file.
    """
    t0 = time.perf_counter()

    if not os.path.isdir(outpath):
        os.makedirs(outpath, exist_ok=True)

    out_file_path = os.path.join(outpath, outfile)
    print(f"Stacking target: {out_file_path}", flush=True)

    # 1. Load pyFAI calibration and mask
    print(f"Loading geometry calibration: {calibfile}", flush=True)
    ai = pyFAI.load(calibfile)
    print(f"Loading bad-pixel mask: {maskfile}", flush=True)
    imgmask = fabio.open(maskfile)
    mask_bool = imgmask.data > 0.5

    # 2. Read SPEC file data
    print(f"Reading SPEC scan #{scan_num} from {specfile}", flush=True)
    spexus = SpecDataFile(specfile)
    scanexus = spexus.getScan(scan_num)

    phi_all = np.asarray(scanexus.data["phi"])
    chi = float(scanexus.positioner.get("chi", 0.0))
    mu = float(scanexus.positioner.get("mu", 0.0))
    eta = float(scanexus.positioner.get("th", 0.0))
    print(f"Angles: chi={chi}, eta={eta}, mu={mu}", flush=True)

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
    energy = 12.3984 / wl
    print(f"Wavelength = {wl:.5f} A, Energy = {energy:.4f} keV", flush=True)

    # Ion chamber normalization
    if "ic2" in scanexus.data:
        icnorm_all = np.asarray(scanexus.data["ic2"]) / 1.25e4
    else:
        icnorm_all = np.ones_like(phi_all)

    # 3. Geometry arrays from pyFAI
    pol = ai.twoThetaArray() * np.cos(ai.chiArray() + (np.pi * 0.5))
    az = -ai.twoThetaArray() * np.sin(ai.chiArray() + (np.pi * 0.5))
    psi = ai.chiArray()
    qmag = ai.qArray()
    solidangle = ai.solidAngleArray()

    # 4. Discover CBF frames
    cbf_dir = raw_dir if raw_dir.endswith(os.path.sep) else raw_dir + os.path.sep
    imgfiles_all = sorted([f for f in os.listdir(cbf_dir) if f.endswith(".cbf")])
    if not imgfiles_all:
        raise FileNotFoundError(f"No .cbf files found in scan directory: {cbf_dir}")

    total_available = min(len(phi_all), len(imgfiles_all))
    start = max(0, start_frame)
    if max_frames is not None and max_frames > 0:
        end = min(total_available, start + max_frames)
    else:
        end = total_available
    step = max(1, stride)

    selected_indices = list(range(start, end, step))
    n_frames = len(selected_indices)
    if n_frames == 0:
        raise ValueError(
            f"No frames selected with start={start}, end={end}, stride={step} (available: {total_available})"
        )

    phi_selected = phi_all[selected_indices]
    icnorm_selected = icnorm_all[selected_indices]
    imgfiles_selected = [imgfiles_all[i] for i in selected_indices]

    print(
        f"Selected {n_frames} frames from {total_available} total "
        f"[range: {start}:{end}:{step}, phi: {phi_selected[0]:.2f}° -> {phi_selected[-1]:.2f}°]",
        flush=True,
    )

    # 5. Read first frame to get shape
    first_frame_path = os.path.join(cbf_dir, imgfiles_selected[0])
    imgcurr = fabio.open(first_frame_path)
    imgshape = imgcurr.data.shape

    # Pre-allocate stack (avoid 30 GB allocations for partial wedges)
    imgstack = np.empty((imgshape[0], imgshape[1], n_frames), dtype=np.float32)

    # 6. Load and mask frames
    print("Loading raw frames into stack...", flush=True)
    t_load_start = time.perf_counter()
    for i, fname in enumerate(imgfiles_selected):
        frame_path = os.path.join(cbf_dir, fname)
        frame_data = fabio.open(frame_path).data.astype(np.float32)
        frame_data[mask_bool] = -2.0
        imgstack[:, :, i] = frame_data
        if (i + 1) % 200 == 0 or i == n_frames - 1:
            print(f"  [{i + 1}/{n_frames}] {fname} -> stack", flush=True)

    t_load = time.perf_counter() - t_load_start
    print(f"Raw frame I/O and masking completed in {t_load:.1f} s", flush=True)

    # 7. Build NeXus structure
    phi_field = NXfield(phi_selected, name="phi")
    xpixel = NXfield(range(0, imgshape[0]), name="x")
    ypixel = NXfield(range(0, imgshape[1]), name="y")
    pol_field = NXfield(pol, name="pol")
    az_field = NXfield(az, name="az")
    qmag_field = NXfield(qmag, name="qmag")
    psi_field = NXfield(psi, name="psi")
    icnorm_field = NXfield(icnorm_selected, name="icnorm")
    solidangle_field = NXfield(solidangle, name="solidangle")

    W = NXroot()

    W.psic = NXentry()
    W.psic.eta = eta
    W.psic.mu = mu
    W.psic.chi = chi

    W.spec = NXentry()
    W.spec.scannum = NXfield(scanexus.scanNum, name="spec_scan_number")
    W.spec.scancom = NXfield(scanexus.scanCmd, name="spec_command")
    W.spec.filename = NXfield(os.path.join(raw_dir, specfile), name="spec_file")

    W.meta = NXentry()
    W.meta.calibrationfile = NXfield(calibfile, name="calibrationFile")
    W.meta.maskfile = NXfield(maskfile, name="maskFile")
    W.meta.imagespath = NXfield(raw_dir, name="detectorImagesPath")
    sourcepy = os.path.abspath(__file__)
    W.meta.sourceCode = NXfield(sourcepy, name="pythonSource")
    W.meta.max_frames = NXfield(max_frames if max_frames is not None else -1, name="max_frames")
    W.meta.stride = NXfield(stride, name="stride")
    W.meta.start_frame = NXfield(start_frame, name="start_frame")

    W.sample = NXentry()
    W.sample.compound = NXfield(specfile, name="compound")
    W.sample.id = NXfield(sample_name, name="sampleid")
    W.sample.temperature = NXfield(float(temperature), name="temperature")

    W.geo = NXentry()
    W.geo.pol = pol_field
    W.geo.az = az_field
    W.geo.psi = psi_field
    W.geo.qmag = qmag_field
    W.geo.wl = NXfield(wl, name="wavelength")

    W.energy = NXentry()
    W.energy.energy = NXfield(energy, name="energy")

    W.norm = NXentry()
    W.norm.icnorm = icnorm_field
    W.norm.solidangle = solidangle_field

    counts = NXfield(imgstack, name="counts", long_name="counts")
    W.data = NXdata(counts, (xpixel, ypixel, phi_field))

    # 8. Compute integrated pseudo-powder pattern
    print("Computing 1D integrated pseudo-powder pattern...", flush=True)
    stacked = W.data.sum(2)
    powderized = ai.integrate1d(
        stacked.counts, 8000, unit="q_A^-1", mask=imgmask.data, azimuth_range=(-155, -25)
    )
    powQ = NXfield(powderized[0], name="Q_powder")
    powI = NXfield(powderized[1], name="I_powder")
    W.powder = NXdata(powI, (powQ))

    # 9. Save NeXus file
    print(f"Writing NeXus stack to {out_file_path} ...", flush=True)
    W.save(out_file_path, mode="w")
    total_time = time.perf_counter() - t0
    file_size_mb = os.path.getsize(out_file_path) / (1024 * 1024)
    print(
        f"Successfully created stack: {out_file_path} "
        f"({file_size_mb:.1f} MB, {n_frames} frames in {total_time:.1f} s)",
        flush=True,
    )

    return out_file_path


def main():
    parser = argparse.ArgumentParser(
        description="Parameterizable fast frame stacker for CHESS ID4B/QM2"
    )
    parser.add_argument("--specfile", required=True, help="Path to SPEC scan file")
    parser.add_argument("--calibfile", required=True, help="pyFAI calibration file (.poni)")
    parser.add_argument("--maskfile", required=True, help="Detector mask file (.edf)")
    parser.add_argument("--sample-name", required=True, help="Sample compound name")
    parser.add_argument("--scan-num", type=int, required=True, help="SPEC scan number")
    parser.add_argument("--temperature", type=float, required=True, help="Nominal temperature (K)")
    parser.add_argument("--raw-dir", required=True, help="Raw CBF directory")
    parser.add_argument("--outpath", required=True, help="Output destination folder")
    parser.add_argument("--outfile", default="stack1.nxs", help="Output file name (default: stack1.nxs)")
    parser.add_argument("--max-frames", type=int, default=None, help="Max frames to stack (e.g. 600)")
    parser.add_argument("--stride", type=int, default=1, help="Stride step between frames (default: 1)")
    parser.add_argument("--start-frame", type=int, default=0, help="Starting frame index (default: 0)")

    args = parser.parse_args()

    stack_frames(
        specfile=args.specfile,
        calibfile=args.calibfile,
        maskfile=args.maskfile,
        sample_name=args.sample_name,
        scan_num=args.scan_num,
        temperature=args.temperature,
        raw_dir=args.raw_dir,
        outpath=args.outpath,
        outfile=args.outfile,
        max_frames=args.max_frames,
        stride=args.stride,
        start_frame=args.start_frame,
    )


if __name__ == "__main__":
    main()
