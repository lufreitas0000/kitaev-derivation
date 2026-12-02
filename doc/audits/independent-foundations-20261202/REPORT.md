# Independent ring-exchange correction audit — 2026-12-02

The proposed correction reproduces the independently constructed winding operator and corrects the plaquette-axis error at the reviewed candidate. It also appropriately separates a phenomenological two-mode Kramers model from microscopic material couplings. This is a bounded verification of the ring-exchange correction, not acceptance of the entire pull request, its spin-orbit-coupling changes, physical-hopping truncation accuracy, or a release.

## Authority, scope and candidate

The owner authorized temporary audit branches and GitHub recommendations, then requested continuous independent work. The prior turn published reproducible findings and was progress. This continuation found an existing correction candidate and audited it rather than duplicating the original issue.

- Producer candidate: `1db307092d45232a9af513d74aa453049e0ce841`, PR [kitaev-derivation#11](https://github.com/lufreitas0000/kitaev-derivation/pull/11), correction issue [#8](https://github.com/lufreitas0000/kitaev-derivation/issues/8).
- Producer main at inspection: `1154603159891e9eb64060ff42b514c8241c4b5f`; correction remains unmerged.
- Consumer candidate inspected: `kitaev-mf` theory branch at `32e555e8a4723a0dbc1386fc16316a1ce1a4117f`.
- Audit branch: `audit/independent-foundations-20261202` in an independent worktree based on the producer correction candidate. No production files or another owner's worktree were modified.
- Attribution: OpenAI Codex in this independent conversation. No independently established author-lineage record or formal cross-vendor release certification is claimed.

## What was independently verified

`ring_oracle.py` constructs all 924 six-fermion bit-occupation states without using the production Fock-basis or hopping routines. It orders the 64 singly occupied states directly by six-qubit spin code, constructs the hopping signs by intervening occupation-bit parity, and evaluates the flux-odd sixth-order resolvent chain for orbital Peierls flux zero and pi. It then imports the production service only to compare the completed candidate result after an explicit basis permutation.

A second independent signed-permutation implementation computes all 4096 Pauli coefficients. It does not use the candidate's tensor-transform decomposition or Kronecker-string builder. The resolvent formula is a shared mathematical input, not an independent proof of the complete sixth-order Schrieffer–Wolff expansion. The producer's Richardson direct-rotation comparison remains a separate numerical cross-check with finite-step error.

| Phenomenological input `(U_eff,t_iso,t_K)` | Corrected `c(YZXYZX)` | Legacy-string `c(XYZXYZ)` | Plaquette fraction of squared Frobenius norm | Independent/candidate max entry error |
| --- | ---: | ---: | ---: | ---: |
| `(2.0,0.10,0.16)` | `-3.3569235000000005e-6` | `+1.2771076500000001e-5` | `0.00012299200019038912` = `0.0122992%` | `2.172375311827843e-19` |
| `(2.5,0.15,0.20)` | `-2.3612400000000023e-6` | `+3.2475240000000007e-5` | `0.000019357498456556976` = `0.00193575%` | `8.6752304905701e-19` |

For the perimeter bond cycle `XYZXYZ`, the outward missing axes are `YZXYZX`. The corrected string commutes with every bond, squares to identity, and has `Tr(Wp^2)=64`. The legacy string anticommutes with every bond; each commutator Frobenius norm is exactly 16 in the explicit Pauli representation. Both mixed-hopping cases have 2080 coefficients above the diagnostic numerical zero cutoff `1e-14`. The full decomposition satisfies Parseval within floating arithmetic. Numerical thresholds in this audit compare alternate implementations at roundoff scale; they are not changes to human-owned physical criteria.

The corrected plaquette coefficient is a very small component of the full winding operator. This verifies the erratum's main interpretive correction: neither replacing the full interaction by Wp nor treating the chosen reduced-model input as a microscopic material derivation is justified by these coefficient calculations.

## Export provenance and the outstanding consumer handoff

The candidate's corrected phenomenological export has SHA-256 `8eb0a8508d4c34b44881bda43770f1b5055f191d02e29009b37fed1521cfc3a5`; the segregated material export has SHA-256 `1d0605c91c984a249607f7c4f798cea92cfd7964604ca7801b80020038768ed8`. The metadata records clean generator revision `790e864f3c98cf3be264b65ac544b7144e9246d2`. The only differences from that generator revision to the reviewed candidate are the six generated data/metadata files, so its code provenance is consistent with generation before the data commit.

The active `kitaev-mf/data/external/kitaev_derivation/extended_kitaev_material_couplings.dat` still has the exact superseded blob SHA-256 `063db9a3ca3b61d4f1a05dcb234cc735b8293d7fba55f6ee4555ac2c6c74e457`. It contains the legacy ring coefficients and is advertised in `data/external/README.md` as an active Hubbard–Kanamori–SOC plus hexagon handoff. No ring-specific quarantine notice was found in the consumer's inspected tracked documentation/data metadata, and a scoped source/script search found no explicit numerical use of `k_ring_wp`. Therefore this audit establishes an active stale scientific data handoff, not contamination of an existing phase diagram.

The consumer's existing `scripts/sync_external_data.py --verify` reports four active datasets verified and four historical datasets quarantined. This is consistent with its documented role: provenance and byte-integrity checks. A scientifically superseded blob can pass those checks. Recommendation: the consumer owner should explicitly quarantine or qualify the legacy ring column, preserve valid bond data and historical provenance, and coordinate separate schema-v2 material and phenomenological imports after producer acceptance. Do not silently substitute the small corrected plaquette coefficient for the full winding operator.

## Verification, literature and limits

The independent oracle ran in the workspace namespace sandbox under a uv-created Python 3.12 environment with NumPy 2.5.5 and one BLAS/OpenMP thread. Its output is preserved in `ring_evidence.json`; no stochastic sampling or physical confidence interval is involved. The targeted candidate tests are recorded separately in `targeted_pytest.txt`; consult the final result rather than inferring a pass from the existence of the file.

Primary foundations were checked against Kitaev, *Anyons in an exactly solved model and beyond*, https://arxiv.org/abs/cond-mat/0506438, and Bravyi, DiVincenzo and Loss, *Schrieffer–Wolff transformation for quantum many-body systems*, https://arxiv.org/abs/1105.0675. These sources provide the operator/perturbative framework; the numerical correction values above are reproduced here rather than attributed to those papers. NotebookLM was not queried (`nlm_queried: false`); no Lean certificate or human analytical approval is claimed.

The compression observatory reports 15,587 Python tokens and 24.0% clone redundancy for the candidate source directory. This is informational and supplies no scientific correctness verdict. KEEP the single complete Pauli decomposition and explicit reduced-model scope. Preserve the valid coefficient oracle; do not promote a small projection coefficient to a complete effective Hamiltonian.

The communication correction is scientifically material: the right mental image is a complete winding operator with a small Wp component, alongside a separately derived isolated-bond material model. The candidate erratum and knowledge map make that separation explicit. The knowledge map's phrase “Issue #8 resolved” should be read as correction implemented on this candidate; the GitHub issue is still open and the release gate is not cleared by this advisory audit.

## Ownership and disposition

The axes, complete Pauli decomposition and the two mixed-hopping correction values are independently reproduced on the pinned candidate. The existing producer issue should receive this scoped verification receipt. The consumer requires its own actionable handoff issue. The broader SOC-mode changes, finite-step extrapolation convergence, full microscopic hexagon derivation, physical-hopping truncation and formal release gates remain outside this pass. No merge, approval review, district unpause or threshold change was performed. PI action: none for these recommendations; merge and physical-model choices remain owner-controlled.

Final targeted verification: the candidate's `tests/test_fourth_order_exchange.py` and `tests/test_generate_benchmarks.py` completed in the namespace sandbox with **12 passed in 76.42 seconds**. No broader test-suite pass is claimed. Production `src/`, `tests/`, `scripts/` and `data/` remain byte-identical to the reviewed correction candidate on this audit branch.

## Published handoff and continuation

- Producer scoped correction receipt: [kitaev-derivation#8, independent re-audit comment](https://github.com/lufreitas0000/kitaev-derivation/issues/8#issuecomment-7351538505).
- Outstanding consumer handoff: [kitaev-mf#39](https://github.com/lufreitas0000/kitaev-mf/issues/39).

Both publications were read back and their unique audit markers verified. The producer pull request still pointed to the reviewed candidate when published. The next bounded pass will examine existing issue #7: perturbative coefficient fidelity near zero hopping versus actual low-energy accuracy at physical hopping. This audit remains active and does not certify completion of the full foundations program.

## Continued physical-hopping audit

The [physical-hopping report](TRUNCATION_REPORT.md), `truncation_oracle.py` / `truncation_evidence.json`, and `selector_probe.py` / `selector_evidence.json` now provide partial evidence for existing issue #7. The finite-SOC reference errors are reproduced (second order 21.6% / 18.0%, fourth order 2.04% / 2.17%), while the cancellation-sensitive RuCl3 K retains a 97.28% individual relative error at fourth order. A separate positive small-SOC example selects excited energy ranks and has a numerically singular overlap with the original quartet; it requires explicit low-energy-domain handling rather than a blind index-sort change.

The [issue #7 evidence comment](https://github.com/lufreitas0000/kitaev-derivation/issues/7#issuecomment-7351796054) gives actionable recommendations and links pinned artifacts. This adds evidence without closing the broader symbolic, continuous-branch or lattice-validity tasks. Production science remains unchanged. The next foundations pass can check the independent numerical repository's energy/SDP and physical-spin benchmark contracts, then return to correction responses as they arrive. The advisory goal remains active.
