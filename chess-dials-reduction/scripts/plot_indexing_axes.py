#!/usr/bin/env python3
"""Plot measured DIALS indexing spots in three projections and central sections."""

import argparse
import json
from pathlib import Path

import matplotlib
import msgpack
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import fontManager


def read_reflections(path):
    name, version, table = msgpack.unpackb(
        path.read_bytes(), raw=False, strict_map_key=False
    )
    if (name, version) != ("dials::af::reflection_table", 2):
        raise ValueError("Expected a DIALS version 2 MessagePack reflection table")

    def column(name, kind, dtype, width):
        if name not in table["data"]:
            raise ValueError(f"Missing {name!r} column. Use the output of dials.index.")
        stored_kind, (size, buffer) = table["data"][name]
        if stored_kind != kind or size != table["nrows"]:
            raise ValueError(f"Unexpected DIALS encoding for column {name!r}")
        return np.frombuffer(buffer, dtype=dtype).reshape(size, width)

    points = column("rlp", "vec3<double>", "<f8", 3)
    ids = column("id", "int", "<i4", 1)[:, 0].copy()
    indices = column("miller_index", "cctbx::miller::index<>", "<i4", 3)
    ids[(ids < 0) | ~np.any(indices, axis=1)] = -1
    if not len(points) or not np.all(np.isfinite(points)):
        raise ValueError("Expected a nonempty table of finite reciprocal-lattice points")
    return points, indices, ids, table.get("identifiers", {})


def crystal_bases(experiment, points, indices, ids, identifiers):
    experiments = experiment["experiment"]
    if len({e.get("imageset") for e in experiments}) != 1:
        raise ValueError("Use a matched experiment/reflection pair for a single imageset")

    by_identifier = {e["identifier"]: e for e in experiments if e.get("identifier")}
    bases = {}
    for reflection_id in np.unique(ids[ids >= 0]):
        identifier = identifiers.get(int(reflection_id))
        if identifier:
            entry = by_identifier.get(identifier)
            if entry is None:
                raise ValueError(f"Reflection ID {reflection_id} has no matching experiment identifier")
        elif reflection_id < len(experiments):
            entry = experiments[reflection_id]
        else:
            raise ValueError(f"No experiment for reflection ID {reflection_id}")
        crystal_index = entry.get("crystal")
        if crystal_index is None:
            raise ValueError(f"Reflection ID {reflection_id} has no crystal model")
        crystal = experiment["crystal"][crystal_index]
        real = np.array([crystal[f"real_space_{axis}"] for axis in "abc"])
        assigned = ids == reflection_id
        mismatch = points[assigned] @ real.T - indices[assigned]
        if np.median(np.linalg.norm(mismatch, axis=1)) > 0.25:
            raise ValueError(
                f"Observed points for reflection ID {reflection_id} do not match "
                "their crystal basis. Check that the inputs are from the same indexing run."
            )
        bases[int(reflection_id)] = real
    if not bases:
        raise ValueError("The reflection table has no indexed spots")
    return bases


def unit(vector):
    return vector / np.linalg.norm(vector)


def plot(points, ids, real, groups, title, half_width, output):
    fractional = points @ real.T
    reciprocal = np.linalg.inv(real).T
    if any(font.name == "Arial" for font in fontManager.ttflist):
        plt.rcParams.update({"font.family": "Arial"})

    fig, axes = plt.subplots(2, 3, figsize=(10, 7.5), layout="constrained")
    fig.suptitle(title, fontsize=15)
    limit = 1.03 * np.linalg.norm(points, axis=1).max()

    for col, (direction, horizontal, plane) in enumerate(
        [("100", 1, "0KL"), ("010", 0, "H0L"), ("001", 0, "HK0")]
    ):
        normal = unit(real[col])
        x_axis = unit(reciprocal[horizontal])
        y_axis = unit(np.cross(normal, x_axis))
        xy = points @ np.array([x_axis, y_axis]).T
        section = np.abs(fractional[:, col]) <= half_width
        for row, selection in enumerate((np.ones(len(points), bool), section)):
            ax = axes[row, col]
            for reflection_id, label, color in groups:
                chosen = selection & (ids == reflection_id)
                ax.scatter(
                    *xy[chosen].T, s=6, color=color, alpha=0.7,
                    linewidths=0, label=f"{label} ({chosen.sum():,})",
                )
            ax.set_title(f"Along [{direction}]" if row == 0 else f"{plane} central section")
            ax.set(aspect="equal", xlim=(-limit, limit), ylim=(-limit, limit))
            ax.minorticks_on()
            ax.tick_params(which="both", direction="in", top=True, right=True, labelsize=8)
            ax.legend(loc="lower right", fontsize=7, framealpha=1,
                      facecolor="white", edgecolor="black", fancybox=False)
            if row == 1:
                ax.set_xlabel(r"Horizontal component ($\mathrm{\AA}^{-1}$)")
            if col == 0:
                ax.set_ylabel(r"Vertical component ($\mathrm{\AA}^{-1}$)")

        print(f"{plane}: {section.sum()} observed spots, {(section & (ids >= 0)).sum()} indexed")

    fig.savefig(output, dpi=150)
    plt.close(fig)
    print(f"{output}: {(ids >= 0).sum()}/{len(ids)} observed spots indexed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", type=Path)
    parser.add_argument("reflections", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--title", help="Figure title (defaults to the experiment filename stem)")
    parser.add_argument("--half-width", type=float, default=0.15,
                        help="Central section half-width in reciprocal lattice units (default: 0.15)")
    parser.add_argument("--experiment-id", type=int,
                        help="Reflection ID defining the axes (required with multiple indexed IDs)")
    parser.add_argument("--basis", type=int, nargs=9,
                        help="Three rows of direct-basis coefficients relative to the selected crystal")
    args = parser.parse_args()
    if not 0 < args.half_width < 0.5:
        parser.error("--half-width must be between 0 and 0.5")
    if args.output.suffix.lower() != ".png":
        parser.error("output filename must end in .png")

    try:
        experiment = json.loads(args.experiment.read_text())
        points, indices, ids, identifiers = read_reflections(args.reflections)
        bases = crystal_bases(experiment, points, indices, ids, identifiers)
    except (KeyError, IndexError, OSError, ValueError) as error:
        parser.error(str(error))

    selected = args.experiment_id
    if selected is None and len(bases) == 1:
        selected = next(iter(bases))
    if selected not in bases:
        parser.error(f"Choose --experiment-id from the indexed reflection IDs {sorted(bases)}")

    real = bases[selected]
    if args.basis is not None:
        basis = np.array(args.basis).reshape(3, 3)
        if abs(np.linalg.det(basis)) < 0.5:
            parser.error("--basis must define three independent directions")
        real = basis @ real

    groups = [(-1, "Unassigned", "#ce661a")]
    palette = ["#1764a0", "#2a8855", "#824ca6", "#a83a61", "#5e7776"]
    for i, reflection_id in enumerate(sorted(bases)):
        label = "Indexed" if len(bases) == 1 else f"Indexed (ID {reflection_id})"
        groups.append((reflection_id, label, palette[i % len(palette)]))
    title = args.title or args.experiment.stem
    if len(bases) > 1:
        title += f" (axes from ID {selected})"
    plot(points, ids, real, groups, title, args.half_width, args.output)


if __name__ == "__main__":
    main()
