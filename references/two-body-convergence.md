# Two-body convergence study

Use this for the S-wave ground state or a radial excitation of two particles in

`V(r) = inverse/r + linear*r + square*r²`, with `hbar = 1` and reduced mass `mu`.

It expands the state in Gaussians, varies the number and widths of the basis functions, and judges the energy and the rms radius separately. It needs only the Python standard library, no account and no network. It does not cover other potentials, spin, higher partial waves, relativistic kinematics or three bodies. For three bodies see [three-body-convergence.md](three-body-convergence.md).

## Run

Use the interpreter from [runtime.md](runtime.md). The study folder must be new or empty and outside this installation. Never invent the mass, couplings or tolerances for a user's physical question. The numbers below are illustrative and fit no measured system.

```sh
python scripts/research.py init PROJECT --question "Have the energy and radius of this bound state converged?"
python scripts/convergence.py run PROJECT --mu 0.7 --inverse=-0.5 --linear 0.2 --r-min 0.5 --r-max 5 --energy-tol 1e-4 --radius-tol 1e-3 --energy-unit GeV --length-unit GeV^-1
python scripts/convergence.py verify PROJECT
```

- **Units.** Coefficients must be consistent with `hbar = 1`. If energies and masses are in GeV, lengths are in GeV⁻¹ (1 GeV⁻¹ ≈ 0.1973 fm), `linear` is in GeV² and `inverse` has no unit. The unit options are labels and convert nothing.
- **Negative coefficients.** Write `--inverse=-0.5` with an equals sign. Python 3.11 rejects `--inverse -5e-1`.
- **Tolerances.** Absolute, in the same units. Choose them from the decision the numbers must support, before looking at the result.
- **Starting widths.** Put `--r-min` well below and `--r-max` above the expected size of the state. The rule widens or narrows the range when that lowers the energy bound, so a rough guess is enough. A range hundreds of times too wide costs about twice as much and more often ends without a verdict.
- **Level.** `--level 0` is the ground state, 1 the first radial excitation.
- **Basis limit.** `--max-basis` is 24 by default and at most 40.

## Read the result

`convergence.json` keeps every calculation, the reason for each verdict and the saved inputs. Report the two verdicts separately and never summarize them as one.

| Verdict | Meaning | Next step |
| --- | --- | --- |
| `converged` | Two comparisons with other basis sizes and wider ranges on both sides leave the estimated error within tolerance | Run `verify`, then compare with an independent method if the decision needs it |
| `not_converged` | Some check changed the value by more than the tolerance | Follow `next_step` in a new study folder |
| `inconclusive` | The evidence is missing or too weak | Follow `next_step` in a new study folder |

An existing `convergence.json` is never overwritten. Keep unsuccessful studies, and do not loosen a tolerance only to obtain `converged`.

The upper end of the energy error rests on the variational principle, apart from estimated rounding. The lower end and both ends for the radius are estimates, not guarantees. `verify` repeats the same calculation with the same code. It shows repeatability, not physical correctness, and it refuses a file written by another version of the two scripts.

Benchmark results against closed forms and a finite-difference grid are in the README under "2체 양자계의 거짓 수렴 검증". They cover four families of potentials and three levels, and do not give a success rate for other problems. No false convergence among the scored cases is not a guarantee.
