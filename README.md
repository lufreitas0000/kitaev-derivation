# kitaev-derivation

Exact symbolic Schrieffer-Wolff projector Computer Algebra System (SymPy) and independent 66-state two-hole Fock-space oracle (`scipy.sparse`) deriving microscopic $(J, K, \Gamma, \Gamma')$ effective spin Hamiltonians for $d^5$ edge-shared octahedral Kitaev materials.

Migrated cleanly from legacy Julia `KitaevDerivation.jl` (`archive/KitaevDerivation.jl/`, including checkpoint `0aed437`) into unified `uv`-managed pure Python + strict typing (`mypy --strict`, `ruff`), with formal CAR/projector theorems routed to Lean 4 in [`research/qmb/finite-QMB`](../../qmb/finite-QMB/README.md) (see [`doc/lean_handoff_finite_qmb.md`](doc/lean_handoff_finite_qmb.md)).

## Goal

Develop an algebraically exact (within the stated model and approximation) symbolic Schrieffer-Wolff projector CAS in Python (`SymPy`) verified to machine precision (`< 1e-13`) against an independent 66-state two-hole Fock-space numerical oracle (`scipy.sparse`) across $x, y, z$ bonds and $(U,J_H,t_1,t_2,t_3,t_4)$ in the SOC-projector approximation, with numerical finite-SOC checks distinguished from symbolic results, with ACID benchmark tables and self-contained Lab Book / Manuscript / Blueprint deliverables.

## Scope

- **Owns:** Symbolic CAR normal-ordering, exact $d^4$ Hubbard-Kanamori multiplet projectors ($P_{[L=0,1,2]}$), $t_{2g}$ $T\text{–}P$ SOC Kramers doublet projection, second-order symbolic and fourth-order numerical isolated-bond Schrieffer-Wolff reductions, independent 66-state Fock oracle, separately modeled phenomenological Kramers hexagon winding exchange, and provenance-tagged parameter exports for `kitaev-mf` / `ksl-sc-bilayer`.
- **Strictly Out of Scope:** Lattice-scale Bogoliubov-de Gennes mean-field loops (`kitaev-mf`), multi-site spin ED / 2-RDM SDP (`kitaev-numerics`), spectral walks (`kitaev-walk-geometry`), and formal Lean 4 proofs (`research/qmb/finite-QMB`).

## Definition of Done (DoD)

- `make verify` exits `0` (`ruff check`, `ruff format --check`, `mypy --strict src tests scripts`, and full `pytest` suite including randomized 66-state oracle parity `< 1e-13`).
- Benchmark table `data/processed/benchmarks/exchange_vs_fock_oracle.dat` + `.meta.json` generated deterministically with ACID `#` provenance headers.
- `doc/labbook/labbook_kitaev_derivation.pdf`, `doc/manuscript/manuscript_kitaev_derivation.pdf`, and `build/blueprint/index.html` compile with zero LaTeX errors or undefined references/citations.
- `scripts/uow.py check --repo kitaev-derivation`, `governance/pg10.py check`, and `scripts/fiscalize_state.py --repo kitaev-derivation` pass with zero warnings.

## Scientific scope and next steps

The starting model is three-orbital low-spin $d^5$ ($t_{2g}$ only). For fixed $N = L$ holes on $L$ isolated sites, six spin-orbitals per site yield full dimension $\binom{6L}{L}$, neutral one-hole-per-site sector $6^L$, and retained Kramers-product space $2^L$; on an isolated two-hole bond ($L=2$) this gives $\binom{12}{2}=66=15+36+15$ states with $36=4+16+16$ neutral SOC levels. Hopping conserves isolated-cluster total hole number while changing local occupations (and full-lattice boundary hopping breaks subcluster charge conservation); superexchange requires integrating out virtual excitations, not pre-projecting hopping ($B^\dagger (I_2 \otimes T_\gamma) B = \frac{2t_1+t_3}{3} I_2$). Full five-orbital $d$-shell/$e_g$ modeling is outside the active scope.

M2.1 and M2.2 are completed within their tested scope, with Issues `#4` and `#8` resolved (`soc_mode` explicitly separates `soc_projector_charge_denom` — valid for leading exchange when $t^2/U \ll \frac{3}{2}\lambda_{\mathrm{SOC}} \ll U - 3J_H$, omitting $O(t^4/(\Delta_{\mathrm{charge}}^2 \Delta_{\mathrm{SOC}}))$ fourth-order neutral $j_{\mathrm{eff}}=3/2$ paths — from `finite_soc_full66` via keyword-only `soc_mode`/`lam_soc` arguments that reject ambiguous `lam_soc=0.0` and non-finite values; phenomenological 924-state Kramers hexagon outputs use corrected commuting outward axes $W_p=\mathrm{yzxyzx}$ and are segregated in `data/exports/phenomenological_kramers_hexagon_ring_v2.dat` per [`doc/errata/ERRATUM_20261202_k_ring_wp_v2.md`](doc/errata/ERRATUM_20261202_k_ring_wp_v2.md)). Small-$\varepsilon$ fourth-order coefficient cross-checks do not certify accuracy at physical hopping $g=1$ (tracked in `#7`). See [`KNOWLEDGE_MAP.md`](KNOWLEDGE_MAP.md) for the complete `conventions-v3.0` overview and epistemic status table.

Near-term goals (planned, not implemented):
- Scale-aware convergence diagnostics at physical hopping (`#7`).
- Local electrostatic potentials: bias-dependent exchange and all DM components, including possible symmetry-protected zeros (`#2`).
- Direct orbital NNN hopping $t_2'$ and three-site connected processes (`#5`).
- Effective charge density including biased-bond and triangular terms, reproducing Pereira–Egger (2020) and Freitas et al. (2024) (`#6`).

See [HORIZON.md](HORIZON.md) for the ordered todo list and issue links; [BACKLOG.md](BACKLOG.md) for explicit symbolic finite SOC, trigonal distortions, all-orders bounds and complete microscopic multicluster extensions. Current sprint and completed milestone evidence remain in [PROJECT_STATE.yaml](PROJECT_STATE.yaml).
