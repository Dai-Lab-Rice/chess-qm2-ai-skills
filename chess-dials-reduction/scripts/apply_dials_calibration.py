"""Apply pyFAI calibration.json and trusted.npy mask to imported.expt and base.mask.

Run with `dials.python` after `dials.import` and `dials.generate_mask`.
"""
import json
import pickle
from pathlib import Path

import numpy as np
from dxtbx.model.experiment_list import ExperimentListFactory
from scitbx.array_family import flex


def main() -> None:
    calibration = json.loads(Path("calibration.json").read_text())
    experiments = ExperimentListFactory.from_json_file("imported.expt", check_format=False)
    for experiment in experiments:
        assert len(experiment.detector) == 1
        panel = experiment.detector[0]
        panel.set_frame(calibration["fast"], calibration["slow"], calibration["origin"])
        if calibration.get("wavelength") is not None:
            experiment.beam.set_wavelength(calibration["wavelength"])
    experiments.as_file("calibrated.expt")

    with open("base.mask", "rb") as stream:
        base = pickle.load(stream)
    merged = base[0].as_numpy_array().copy()

    trusted_path = Path("trusted.npy")
    if trusted_path.is_file():
        trusted = np.load(trusted_path)
        assert trusted.shape == merged.shape
        merged &= trusted

    assert merged.any() and not merged.all()
    with open("pixels.mask", "wb") as stream:
        pickle.dump((flex.bool(merged),), stream)

    print("Calibration:", calibration, "trusted pixels:", int(merged.sum()), flush=True)


if __name__ == "__main__":
    main()
