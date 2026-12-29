"""Small synthetic queue for testing the CLI and the container. The trees are fixtures, not learned claims."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _basis_budget as budget
import _basis_policy as policy
import basis_selection as base


def example(bodies):
    if bodies == 2:
        return dict(problem=dict(mu=1., level=0, inverse=-1., linear=0., square=0.),
                    r_min=.2, r_max=3., settings=dict(max_basis=12),
                    tolerance=dict(energy=1e-9, rms_radius=1e-9))
    pair = dict(square=.5, linear=0., inverse=0.)
    return dict(problem=dict(masses=[1., 2., 3.], potentials=dict.fromkeys(["12", "13", "23"], pair)),
                r_min=.1, r_max=4., settings=dict(max_basis=30, seed=7),
                tolerance=dict(energy=1.e-9, distance=1.e-9), spatially_symmetric=False)


def create(folder, bodies):
    directory = folder / "inputs"
    directory.mkdir(parents=True)
    raw = example(bodies)
    case = base._case(bodies, raw)
    first = dict(format=policy.MODEL, choices=list(policy.CHOICES), bodies=bodies, fixed="keep", examples=2,
                 cost_weight=0., regimes=[policy._regime(case)], trees=[[1., 0., 0., 0., 0.]])
    model = dict(format=budget.FORMAT, initial=first, method="learned", min_rate=0., examples=2,
                 trees=[([.2] * len(case["tolerance"]) + [.15])])
    for name, doc in [(folder / "model.json", model), (directory / "01.json", raw),
                      (directory / "02.json", {"input": {**raw, "r_min": .3}})]:
        with name.open("x", encoding="utf-8") as stream:
            json.dump(doc, stream)
    return model


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--bodies", type=int, choices=(2, 3), required=True)
    args = p.parse_args()
    create(args.folder, args.bodies)
