# Current Sprint — kitaev-derivation / M2.3 Wave 4 Electrically Responsive $t_{2g}$ Model & Perturbative Validity

Owning milestone: M2.3 (see [HORIZON.md](HORIZON.md))
Machine state: [PROJECT_STATE.yaml](PROJECT_STATE.yaml)
Conventions contract: `conventions-v3.0` ([`research/qsl/contracts/qsl_conventions.json`](../contracts/qsl_conventions.json))

## Scientific / Engineering Objective

Deliver Track F2 (`KD-03..06`, closing Issues `#2`, `#6`, `#7` and slice `#5a`) plus Track F1-06 (`conventions-v3.0` Layer-A synchronization) stacked cleanly on `fix/kd-08-ring-wp-and-04-soc-mode` (Draft PR `#12`):
1. **Biased-bond exchange & Null-DM selection rule (`KD-03`, `#2`):** Exact $O(t^2)$ scalar-biased superexchange $H_E = \frac{\delta}{2}(\bar N_i - \bar N_j)$ reproducing Pereira–Egger Eq. (9) and Freitas et al. Eq. (23), extending the universal bias factor $(1+\xi_1\xi_2)/((1-\xi_1^2)(1-\xi_2^2))$ to $t_4, \Gamma'$, and proving $\mathbf{D}(\delta)=\mathbf{0}$ identically for every real symmetric $\mathbf{T}_{ij}=\mathbf{T}_{ij}^{\mathsf{T}}$ (with asymmetric-hopping falsification verified `< 1e-14` against the 66-state oracle).
2. **816-state 3-site NNN $t_2'$ cluster (`KD-04`, `#5a`):** Oriented `ClusterGraph`, exact $\binom{18}{3}=816$-state sparse Fock oracle (`216 + 540 + 60`), direct NNN $O((t_2')^2)$ exchange, and unified 12-path $O(t_a t_b t_2')$ triangular $H_{\mathrm{eff}}^{(3)}$ (`< 1e-18` analytic vs. 816-state oracle).
3. **Dressed charge-density operator (`KD-05`, `#6`):** Exact $\delta\bar N_i^{\mathrm{eff}} = P_0 e^S (\bar N_i - \mathbb{1}) e^{-S} P_0$ through $O(t^3)$ in the canonical SW/BDL gauge, verifying neutrality (`< 1e-14`), gauge-connection commutator $\partial_\lambda H_{\mathrm{eff}} = \delta\bar N_i^{\mathrm{eff}} + [A_\lambda, H_{\mathrm{eff}}]$ (`< 6e-11`), exact parity with Pereira–Egger Eqs. (5–6, 10) and Freitas et al. Eqs. (31, 34–35), trigonal-$t_4$ scalar `III` shift, and clean-SHA ACID export `data/exports/charge_density_operator_v1.{dat,meta.json}`.
4. **Physical-hopping $g \in [0, 1]$ perturbative validity (`KD-06`, `#7`):** Dimensionless scale diagnostics ($t/\Delta_{\mathrm{ch}}$, $t^2/(\Delta_{\mathrm{ch}}\Delta_{\mathrm{SOC}})$, conservative BDL Lemma 3.4 radius $R_{\mathrm{BDL}} = \Delta / (16\|V\|_2)$), analytic Hubbard-dimer branch-point control, adiabatic continuation with fail-closed intruder detection (flagging the $\lambda_{\mathrm{SOC}}=0.02\text{ eV}$ counterexample with `ranks=(0,1,3,4)`, $\sigma_{\min}\approx 1.1\times 10^{-14}$), exact reproduction of $\alpha$-RuCl$_3$ / $\mathrm{Na}_2\mathrm{IrO}_3$ $g=1$ errors (`21.58%/2.04%`, `17.99%/2.17%`, RuCl$_3$ $K$ `-0.616` vs `-0.312` meV, Na$_2$IrO$_3$ $J$ sign flip, $R_2\sim g^4$, $R_4\sim g^6$), 816-state 3-site charge-density truncation separation (`79–132%` raw $O(g^4)$ open-wedge vs `27.9–34.7%` SOC-proj / `96.0%` finSOC odd-$t_2'$ $O(g^5)$ / `5.51%` biased), and clean-SHA ACID export `data/processed/benchmarks/perturbative_validity_g_scan.{dat,meta.json}`.
5. **Layer-A `conventions-v3.0` sync (`Track F1-06`):** Synchronized `KNOWLEDGE_MAP.md`, planning records, `doc/labbook/labbook_kitaev_derivation.tex`, and `doc/manuscript/manuscript_kitaev_derivation.tex` (zero LaTeX warnings, clean aux).

## Scope and Non-Goals

Exports benchmark isolated finite $t_{2g}$ Hubbard–Kanamori–SOC clusters (not trigonal-field DFT fits or infinite-lattice RG proofs). Fourth-order connected three-site exchange (`#5b`), exploratory mathematical-foundations synthesis (`#9`), and rigorous all-orders/thermodynamic locality bounds (`IDEA-006`) remain explicitly deferred.

## Exact Next Step

Complete independent `W4`/`W5` review of Draft PR `#12` (once prerequisite PR `#11` for `#8`/`#4` merges) and seek `⭐ PI` `R3` merge authorization; keep `#5b` and `#9` queued for the next cycle.
