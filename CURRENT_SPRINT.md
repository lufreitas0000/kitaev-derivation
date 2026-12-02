# Current Sprint — kitaev-derivation / M2.2 Foundational Audit (`#8` & `#4` Resolved)

Owning milestone: M2.2 (see [HORIZON.md](HORIZON.md))
Machine state: [PROJECT_STATE.yaml](PROJECT_STATE.yaml)

## Scientific / Engineering Objective

Close Stage 0 foundational audits `KD-01` ([Issue #8](https://github.com/lufreitas0000/kitaev-derivation/issues/8)) and `KD-02` ([Issue #4](https://github.com/lufreitas0000/kitaev-derivation/issues/4)) on Wave 3 `M2.2`:
1. **Hexagon $W_p$ axis fix & export segregation (`#8`):** Corrected outward plaquette axes in `fourth_order_exchange.py` from `(x,y,z,x,y,z)` to `(y,z,x,y,z,x)` ($\|[W_p, B_e]\|_F = 0$ on all 6 bonds), added full $4^6 = 4096$-string Pauli decomposition with Parseval residual $\le 3.39\times 10^{-21}$, segregated phenomenological 924-state Kramers hexagon rows out of multiorbital $t_{2g}$ `data/exports/extended_kitaev_material_couplings.dat` into `data/exports/phenomenological_kramers_hexagon_ring_v2.dat` + `.meta.json`, issued [`doc/errata/ERRATUM_20261202_k_ring_wp_v2.md`](doc/errata/ERRATUM_20261202_k_ring_wp_v2.md) (with downstream quarantine notice for `kitaev-mf` @ `b6b7b02`), and created root [`KNOWLEDGE_MAP.md`](KNOWLEDGE_MAP.md).
2. **Explicit SOC approximation modes & Hilbert-space checks (`#4`):** Replaced the misleading `lam_soc=0.0` / `infSOC` sentinel with explicit `soc_mode: Literal["soc_projector_charge_denom", "finite_soc_full66"]` across `src/`, `scripts/`, `tests/`, and docs (raising `ValueError` if `lam_soc=0.0` is passed without `soc_mode="soc_projector_charge_denom"`), and verified exact two-site decompositions $66 = 15 + 36 + 15$, $36 = 4 + 16 + 16$, $P_0 V_{\mathrm{hop}} P_0 = 0$, and $B^\dagger(I_2 \otimes T_\gamma)B = \frac{2t_1+t_3}{3} I_2$.

## Scope and Non-Goals

Exports represent idealized Hubbard–Kanamori–SOC reference models (not trigonal-field DFT fits). Small-$\varepsilon$ Taylor coefficient parity does not certify perturbative convergence at physical hopping $g=1$ (tracked in [Issue #7](https://github.com/lufreitas0000/kitaev-derivation/issues/7)). Follow-up formal proofs extending `FiniteQMB.Models.KitaevKanamoriSW` remain tracked in `research/qmb/finite-QMB` (`main` @ `7098b031`).

## Exact Next Step

Complete independent cross-vendor `W5-Release` review and `⭐ PI` merge authorization for the `#8`/`#4` PR, ensure downstream `kitaev-mf` quarantines legacy `92f5b60` `k_ring_wp` (`b6b7b02`), then advance to physical-hopping convergence diagnostics ([Issue #7](https://github.com/lufreitas0000/kitaev-derivation/issues/7)) and Wave 4 deliverables (`#2`, `#5`, `#6`).
