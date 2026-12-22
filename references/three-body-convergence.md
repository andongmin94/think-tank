# Three-body convergence study

Use this for the ground state with total L = 0 of three nonrelativistic particles, with `hbar = 1` and for each pair

`V(r) = inverse/r + linear*r + square*r²`

It expands the state in correlated Gaussians, varies their number, widths and random seed, and judges the energy and the three rms distances separately. The center of mass is removed exactly. It needs only the Python standard library, no account and no network. It does not cover spin-dependent forces, excited states, relativistic kinematics or more than three particles.

## Run

Use the interpreter from [runtime.md](runtime.md). The study folder must be new or empty and outside this installation. Never invent masses, couplings or tolerances for a user's physical question. The example is helium with an infinitely heavy nucleus in atomic units. Particles 1 and 2 are the electrons.

```sh
python scripts/research.py init PROJECT --question "Have the energy and distances of this ground state converged?"
python scripts/three_body_convergence.py run PROJECT --m1 1 --m2 1 --m3 inf --inverse12=1 --inverse13=-2 --inverse23=-2 --r-min 0.05 --r-max 10 --energy-tol 4e-3 --distance-tol 1e-2 --energy-unit Eh --length-unit a0
python scripts/three_body_convergence.py verify PROJECT
```

- **Potentials.** `--inverse12`, `--linear13`, `--square23` and so on name the term and the pair. Omitted coefficients are 0. Write negative values with an equals sign.
- **Masses.** One mass may be `inf`.
- **Units.** Coefficients must be consistent with `hbar = 1`. The unit options are labels and convert nothing.
- **Tolerances.** Absolute. `--distance-tol` applies to each distance. Choose them from the decision the numbers must support, before looking at the result.
- **Starting widths.** Put `--r-min` well below and `--r-max` well above the expected distances. The rule can widen the range but never narrows it. If `--r-max` is less than about twice `--r-min`, the functions overlap almost completely and the results become sensitive to rounding.
- **Basis limit.** `--max-basis` is 120 by default, which usually takes seconds, and at most 200.
- **Seed.** `--seed` is 1 by default and saved. The rule itself compares with the next seed.

## Identical particles

Particles with equal masses and equal potentials are treated as identical, and the spatial state is taken as symmetric under their exchange.

- **Two identical particles.** The assumption is printed and saved in `symmetry`. For spin-1/2 particles it means the spin singlet. Tell the user.
- **Three identical particles.** The command refuses, because three identical spin-1/2 fermions have no such state. Add `--spatially-symmetric` only if the user confirms that a fully symmetric spatial state is right, for example for three identical spinless bosons. The choice is saved.

## Read the result

`three-body-convergence.json` keeps every calculation, the reason for each verdict, the seed and the saved inputs. Report the four verdicts separately.

| Verdict | Meaning | Next step |
| --- | --- | --- |
| `converged` | Two comparisons with other basis sizes, wider ranges on both sides and another seed leave the estimated error within tolerance | Run `verify`, then compare with an independent method if the decision needs it |
| `not_converged` | Some check changed the value by more than the tolerance | Follow `next_step` in a new study folder |
| `inconclusive` | The evidence is missing or too weak | Follow `next_step` in a new study folder |

An existing file is never overwritten. Keep unsuccessful studies, and do not loosen a tolerance only to obtain `converged`.

The upper end of the energy error rests on the variational principle, apart from estimated rounding. The lower end and both ends for the distances are estimates, not guarantees.

## Unbound particles

If a particle can leave, the exact distance to it is infinite and the energy approaches that of what remains, or 0. Distances to that particle then keep growing with the widths and stay `not_converged`. The energy, and the distance of a pair that stays bound, can correctly be `converged`. A converged energy therefore does not show that all three particles are bound. Compare it with the lowest two-body energy of each pair, for example from [two-body-convergence.md](two-body-convergence.md).

In 144 tests on six unbound problems, none of the 336 infinite distances was judged converged. This is not a guarantee. A particle so weakly bound or repelled that it needs widths far beyond the tested range can look settled.

## Verify in another environment

`verify` recalculates from the saved conditions and seed. It shows repeatability, not physical correctness, and refuses a file written by another version of the two scripts.

| Answer | Exit code | Meaning |
| --- | --- | --- |
| `"comparison": "exact"` | 0 | Every value is identical |
| `"comparison": "within_rounding"` | 0 | Another Python or operating system, and only rounding differs |
| `"unconfirmed"` | 3 | In another environment, rounding led to another basis or decision. The file is neither confirmed nor refuted. Verify it in the saved environment |
| `"error"` | 2 | The contents do not match, or the file cannot be read |

In the same environment every value must be identical. Otherwise two correct calculations may differ by the rounding estimates of both, plus 1e-12 of an energy or 1e-6 of a distance. The latter covers the eigenvalue iteration: it stops at a relative energy change of 1e-13, which leaves an error of about the square root, 3e-7, in the state. Rounding estimates may differ by 1%. Everything else, including verdicts and inputs, must match exactly. An edit smaller than these limits is visible only in the original environment.

Each calculation saves a short digest, `selection`, of the candidates it chose. With mathematical functions disturbed in the last digit, all 90 development cases chose the same basis, but all 36 cases with `--r-max` below twice `--r-min` did not. Python 3.11 and 3.15 on the same computer chose the same basis in all 126 cases.

Benchmark results are in the README under "3체 바닥상태의 거짓 수렴 검증". They do not give a success rate for other problems.
