# Physical-hopping validity audit — partial evidence for issue #7

The existing fourth-order coefficients reproduce the expected small-hopping behavior and improve the finite-cluster matrix approximation at physical hopping. They do not uniformly determine individual couplings accurately. A separate small-SOC counterexample shows that the maximum-overlap selector can return excited states without flagging loss of the intended low-energy subspace.

## Scope and provenance

Reviewed production candidate: `1db307092d45232a9af513d74aa453049e0ce841`, the current head of [PR #11](https://github.com/lufreitas0000/kitaev-derivation/pull/11) when this pass began. Inputs are the four cases committed in `data/exports/extended_kitaev_material_couplings.meta.json`. This is owner-authorized independent advisory work on `audit/independent-foundations-20261202`, with production source unchanged. The preceding turn reproduced a correction and published its consumer handoff, so it constituted progress.

Attribution: OpenAI Codex in this independent conversation. This is numerical finite-model evidence, not a formal proof, a new immutable hypothesis registration, or a release approval. The analysis is conditional on the candidate's H0, hopping and Kramers-basis construction; it independently checks spectral selection, direct-rotation alignment and coupling extraction rather than independently deriving the full multiorbital Hamiltonian.

## Independent reference and controls

`truncation_oracle.py` constructs H(g)=H0+g V for nine g values: 0, .025, .05, .1, .2, .35, .5, .75 and 1. The reference uses the four lowest **energy-ordered** eigenstates. It aligns them to the unperturbed Kramers basis via the positive inverse square root of their overlap Gram matrix, independently of the production maximum-overlap selector and its SVD implementation. The induced isometry is checked for orthonormality and reproduction of the reference effective matrix. Couplings are extracted independently by Pauli traces, in spin-1/2 units and eV.

Controls check H0 P0=E0 P0, P0 V P0=0, positive sampled fourth-to-fifth gaps, parent-overlap singular values, successive sampled-subspace overlap, and agreement of the production selector with the energy-selected reference on these four reference cases. Matrix errors are spectral norms after subtracting the scalar trace. Eigenvalue errors, coupling errors and bare versus dressed ground-state fidelities are recorded separately. No acceptance threshold for physical accuracy has been chosen or relaxed.

## Physical hopping g=1

| Reference model | Retained model dimension | Second-order centered matrix error | Second+fourth-order error | Minimum parent-overlap singular value at g=1 |
| --- | ---: | ---: | ---: | ---: |
| RuCl3, SOC projector / charge denominators | 34 | 5.7691% | 0.38736% | 0.98847 |
| RuCl3, full finite SOC lambda=.15 eV | 66 | 21.5758% | 2.04019% | 0.98327 |
| Na2IrO3, SOC projector / charge denominators | 34 | 21.2096% | 5.28787% | 0.96305 |
| Na2IrO3, full finite SOC lambda=.40 eV | 66 | 17.9931% | 2.16529% | 0.97732 |

These compare each approximation with the exact reference **within the same declared model**. The 34-state projector model and full 66-state model are not interchangeable microscopic descriptions. In particular, the 34-state model omits neutral excited-SOC paths.

The two full finite-SOC cases reproduce the previously uncommitted estimates in issue #7. The fourth/fifth energy gaps at g=1 are 0.1680895 eV (RuCl3) and 0.4422201 eV (Na2IrO3); the reference quartet stays isolated at all sampled g values. Positive sampled gaps and overlaps are numerical checks, not a proof of a gap on every point of the continuous interval or of complex-plane analyticity.

### Cancellation-sensitive couplings

| Quantity, spin-1/2 units in meV | Second order | Second+fourth order | Exact finite-cluster reference |
| --- | ---: | ---: | ---: |
| RuCl3 finite-SOC K | -1.588127 | -0.616339 | -0.312413 |
| Na2IrO3 finite-SOC J | +0.139730 | -1.647187 | -1.493824 |

For the RuCl3 Kitaev coupling, the fourth-order absolute error is 0.303926 meV and its relative error is 97.2834%, despite only 2.04019% relative error in the complete centered matrix. The large positive fourth-order correction cancels much of the second-order K, so omitted terms matter disproportionately for the remainder. For Na2IrO3 the Heisenberg J changes sign between second order and the exact reference; fourth order corrects that sign and leaves a 10.2665% individual J error.

All four tested effective ground-state fidelities after exact dressing are numerically unity, while bare-state fidelities are approximately .97708, .96681, .92746 and .95515 respectively. This is another limited diagnostic: agreement of the ground vector in these cases does not certify excitation energies, small couplings or observables without the appropriate operator dressing. The exact parent-quartet weight of the full finite-SOC ground state is .96681 for RuCl3 and .95515 for Na2IrO3. These are defined finite-cluster projector expectations, not measured material properties.

### Small-g behavior and a conservative convergence bound

Fourth-order remainder power diagnostics from g=.05 to .1 and .1 to .2 lie between 5.988 and 6.001 across the four cases, consistent with an O(g^6) next term in the local even-hopping expansion. These are diagnostic ratios over specified intervals, not a fitted all-orders convergence claim or thermodynamic scaling law.

For an exactly degenerate unperturbed retained quartet, Bravyi–DiVincenzo–Loss Lemma 3.4 gives the sufficient radius rho=Delta/(16 ||V||). Evaluated on the finite matrices, the radii are about .38420, .03317, .20201 and .06242 respectively. Thus g=1 is outside this sufficient guarantee for every tested case. That does **not** prove divergence at g=1; the bound is conservative. The finite-SOC Q gaps are .225 and .600 eV, while the charge gaps are 1.69247 and 1.34433 eV: using only a charge-scale t/U indicator misses the lower neutral-SOC scale.

Primary reference: [Bravyi, DiVincenzo and Loss, arXiv:1105.0675v1, section 3.4](https://arxiv.org/html/1105.0675v1#S3.SS4). The bound is a sourced mathematical statement; the four numerical evaluations and errors above are this audit's own calculations. No rigorous interval enclosure of floating-point gap/norm estimates is claimed.

## Adversarial state-selection case

`selector_probe.py` holds U=3 eV, J_H=.48 eV, (t1,t2,t3,t4)=(.05,.16,-.19,-.02) eV and g=1 fixed, and varies only positive finite lambda_SOC. At lambda=.15 and .05 eV, the maximum-overlap selector picks the four lowest energies. At lambda=.02 eV it returns ranks **0,1,3,4** instead of **0,1,2,3** (zero-based). The maximum sorted spectral mismatch is **0.0172904 eV**. At lambda=.005 and .001 eV it selects still higher ranks, as recorded in `selector_evidence.json`.

At lambda=.02 eV, the lowest quartet has a fourth/fifth gap of .00220764 eV at the endpoint, but its minimum overlap singular value with P0 is only about **1.22e-14**. The skipped third energy eigenstate has P0 weight about 7e-28. NumPy and SciPy independently agree on the lowest-four projector to Frobenius difference 7.55e-14. This is evidence of an intruding state and numerical loss of the original quartet's graph representation, not a harmless choice of eigenvector phase.

Replacing the selector blindly with the four lowest energies would not fix the underlying low-energy-spin description: the overlap polar map itself is singular at numerical precision. Recommended behavior is to declare and track the target subspace, test its separation and overlap conditioning, and refuse or explicitly label the model as outside its low-energy domain when these conditions fail. Do not certify a physical quartet from maximum overlap or an endpoint gap alone. This adversarial example lies outside the two finite-SOC reference values and does not invalidate those matched reference comparisons.

## Reproduction, limits and recommended disposition

Both scripts run in the workspace namespace sandbox with Python 3.12, NumPy 2.5.5, SciPy 1.18.1 and a single BLAS/OpenMP thread. JSON evidence is written atomically by the audit runner. Assertions check reference isometries, independent coupling extraction, the healthy-reference selector equivalence, cross-eigensolver subspace agreement and the explicit adversarial counterexample. These are numerical verification tolerances at roundoff/resolution scales, not physical support/refute thresholds.

No production code, test, data export, scientific threshold or existing developer worktree was changed. No confidence intervals are appropriate for these deterministic diagonalizations; no stochastic uncertainty or all-orders error bar is claimed. The complete state/operator response program, symbolic monomial structure, nonzero potentials/NNN hopping, continuous branch tracking, complex singularities, lattice linked-cluster accuracy and rigorous all-orders bounds remain open under issue #7.

This pass supplies reproducible **partial** evidence to the existing issue, not a duplicate issue or blanket closure. The owning development team should retain separate per-coupling errors, state the exact low-energy domain, add the small-SOC counterexample as a regression for a fail-closed selector, and return a pinned implementation receipt for independent re-audit. The source compression and reduced-model communication limits remain as recorded in REPORT.md. PI action: none for publication of this evidence; acceptable physical errors and future model/domain choices remain owner-controlled.

An additional analytic non-LLM anchor checks the direct-rotation and coupling conventions in the scalar-hopping, J_H=0 Hubbard dimer. The exact singlet block is `[[0,-2t],[-2t,U]]`, while the triplet has energy zero. Therefore `J_exact=(sqrt(U^2+16t^2)-U)/2`, `J2=4t^2/U`, and `J4=-16t^4/U^3`. At U=4 eV and t=.2 eV, the independently aligned finite-cluster J and both production coefficients match these formulas within `1e-12` eV. This controls signs, units and the alignment in a solvable limit; it does not replace the finite-SOC comparison or validate a material model.

Published partial evidence and recommendations on the existing [issue #7](https://github.com/lufreitas0000/kitaev-derivation/issues/7#issuecomment-7351796054), with the comment read back and its unique marker verified. The issue remains open; no duplicate issue or acceptance of its full checklist was created.
