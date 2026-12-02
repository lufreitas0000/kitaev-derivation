---
id: RND-EXPL-CHARGE-DENSITY-OPERATOR
title: "Microscopic Effective Charge-Density Operator and Voltage-Biased Exchange in t2g Kitaev Materials"
status: verified_inner_dev
issues: ["#2", "#5", "#6"]
conventions_tag: "conventions-v3.0"
---

# Microscopic Effective Charge-Density Operator $\delta N_i^{\mathrm{eff}}$ and Biased-Bond / Three-Site Superexchange

## 1. Mental Image and Conventions

In a $d^5$ Mott insulator with strong spin-orbit coupling, the projected bare hole occupation vanishes identically on the low-energy $j_{\mathrm{eff}} = 1/2$ manifold ($P_0 (\bar N_i - 1) P_0 = 0$). Virtual charge fluctuations to $d^4$–$d^6$ states dress every local operator in the **exact same** Schrieffer–Wolff (SW) / Bravyi–DiVincenzo–Loss (BDL) unitary gauge $U_{\mathrm{eff}} = e^{-S} P_0$:

$$
H_{\mathrm{eff}} = P_0 e^S H e^{-S} P_0, \qquad
\delta \bar N_i^{\mathrm{eff}} = P_0 e^S (\bar N_i - 1) e^{-S} P_0,
$$

where:
- **Hole representation (`kinetic_hopping.py`, `sparse_fock_oracle.py`):**
  $$H_t = -\sum_{i,j} h_i^\dagger (\mathbb{1}_2 \otimes \mathbf{T}_{ij}) h_j, \qquad H_{\mathrm{onsite}} = \sum_i \epsilon_i \bar N_i, \qquad \bar N_i = h_i^\dagger h_i.$$
- **Hole vs. electron imbalance and physical charge:** Since $N_i^{\mathrm{elec}} = 6 - \bar N_i$, the electron density imbalance is strictly $\delta N_i^{\mathrm{elec,eff}} = P_0 e^S (N_i^{\mathrm{elec}} - 5) e^{-S} P_0 = -\delta \bar N_i^{\mathrm{eff}}$, and the physical electric charge excess at site $i$ is $\rho_i = +e\,\delta \bar N_i^{\mathrm{eff}} = -e\,\delta N_i^{\mathrm{elec,eff}}$ ($e > 0$).
- **Spin normalization:** $S_i^\alpha = \sigma_i^\alpha / 2$ (`spin_12` couplings equal $4\times$ Pauli couplings).
- **Atomic Kanamori gaps (`soc_projector_charge_denom` mode):** $\Delta_0 = U + 2 J_H$ ($^1S$, dim 1), $\Delta_1 = U - 3 J_H$ ($^3P$, dim 9), $\Delta_2 = U - J_H$ ($^1D$, dim 5), with $\eta = J_H / U \in (0, 1/3)$.
- **Signed NNN hopping $t_2'$:** On a geometric NNN $z$-bond $\langle\langle jk \rangle\rangle_z$ (base of an NN $(x, y)$ wedge), $(\mathbf{T}_{\langle\langle jk\rangle\rangle_z})_{xy} = (\mathbf{T}_{\langle\langle jk\rangle\rangle_z})_{yx} = t_2'$ (with $x = yz, y = zx, z = xy$; $x, y$ cyclic). Pereira & Egger (PRL 125, 227202, 2020) use $t' = +60\text{ meV}$, whereas Freitas, Bauer, Egger & Pereira (npj Quantum Materials 9, 33, 2024, following Winter et al. PRB 93, 214431, 2016) use $t_2' = -60\text{ meV}$ for $\alpha$-RuCl$_3$. Electronic $t_2'$ is a microscopic $t_{2g}$ hopping integral, distinct from the phenomenological Majorana NNN coupling $\kappa$.

---

## 2. Biased-Bond Superexchange at $O(t^2)$ and Exact Null-DM Theorem (`KD-03`, `#2`)

For a scalar onsite potential difference $H_E = \frac{\delta}{2}(\bar N_i - \bar N_j)$ ($\delta = \epsilon_i - \epsilon_j$, requiring $\Delta_L - |\delta| > 0$), the two directed virtual doublon channels carry excitation gaps $\Delta_L + \delta$ (doublon at $i$) and $\Delta_L - \delta$ (doublon at $j$):

$$
H_{\mathrm{eff}}^{(2)}(\delta) = -\sum_{L=0}^2 \left[\frac{A_{i,L}}{\Delta_L + \delta} + \frac{A_{j,L}}{\Delta_L - \delta}\right],
$$

where $A_{i,L} = P_0 T_{-1,j\leftarrow i} P_{i,L}^{(2)} T_{1,i\leftarrow j} P_0$.

### Theorem (Exact Null-DM Selection Rule under Scalar Onsite Bias)
For **any** real symmetric orbital hopping matrix $\mathbf{T}_{ij} = \mathbf{T}_{ij}^{\mathsf{T}} \in \mathrm{Sym}_3(\mathbb{R})$ and site-identical $SO(3)$-isotropic Kanamori + SOC atomic interactions, **each individual directed doublon channel $A_{i,L}$ has a strictly symmetric $3 \times 3$ exchange tensor** ($M_{i,L} = M_{i,L}^{\mathsf{T}}$), hence $\mathbf{D}(\delta) = (0, 0, 0)$ identically on all $x, y, z$ bonds (both in `soc_projector_charge_denom` and in `finite_soc_full66`).

*Proof:* By the real spectral theorem, $\mathbf{T}_{ij} = O \Lambda O^{\mathsf{T}}$ for $O \in SO(3)$ and diagonal $\Lambda$. Because $H_{\mathrm{at}}$, $H_{\mathrm{SO}} = +\lambda \mathbf{S}\cdot \mathbf{l}_{\mathrm{eff}}$, $H_E$, and $P_{1/2}$ are all invariant under simultaneous $SO(3)$ rotation of spin and orbital angular momentum, rotating to the principal-axis frame diagonalizes $\mathbf{T}_{ij} \mapsto \Lambda$. In that frame, all three site-preserving $180^\circ$ rotations $C_{2x}, C_{2y}, C_{2z}$ leave $\Lambda$, $H_{\mathrm{at}}$, $H_{\mathrm{SO}}$, and $H_E$ invariant, forcing the principal-axis exchange tensor $\tilde{\mathcal{J}}$ of each directed channel to be strictly diagonal, hence symmetric. Rotating back yields $\mathcal{J} = O \tilde{\mathcal{J}} O^{\mathsf{T}} = \mathcal{J}^{\mathsf{T}}$ ($\mathbf{D} = \mathbf{0}$). $\square$

Consequently, breaking bond inversion via a scalar potential $\delta$ alone permits but does **not** generate DM exchange. Nonzero DM requires breaking this site-identical $SO(3) \to D_2$ symmetry—for example via **antisymmetric orbital hopping** $\mathbf{T}_{ij} \neq \mathbf{T}_{ij}^{\mathsf{T}}$ (verified symbolically and against the 66-state oracle in `test_biased_bond_exchange.py`) or **site-asymmetric crystal fields** whose principal axes do not commute with $\mathbf{T}_{ij}$ (consistent with Freitas et al. 2024, Appendix §4).

### Exact Closed-Form Biased Couplings (`spin_12`, general $t_1, t_2, t_3, t_4$)
Define $R_L(\delta) \equiv \frac{\Delta_L}{\Delta_L^2 - \delta^2} = \frac{1}{\Delta_L(1 - \xi_L^2)}$ with $\xi_L = \delta / \Delta_L$. Then:

$$
J(\delta) = \frac{4}{27}\left[(2t_1+t_3)^2 R_0(\delta) + \left(6 t_1(t_1+2t_3) - 9 t_4^2\right) R_1(\delta) + \left(2(t_1-t_3)^2 + 9 t_4^2\right) R_2(\delta)\right],
$$
$$
K(\delta) = \frac{4}{9}\left[(t_1-t_3)^2 - 3 t_2^2 + 3 t_4^2\right]\bigl(R_1(\delta) - R_2(\delta)\bigr) = K(0)\,\frac{1 + \xi_1 \xi_2}{(1 - \xi_1^2)(1 - \xi_2^2)},
$$
$$
\Gamma(\delta) = \frac{4}{9}\left[2 t_2(t_1 - t_3) + 3 t_4^2\right]\bigl(R_1(\delta) - R_2(\delta)\bigr) = \Gamma(0)\,\frac{1 + \xi_1 \xi_2}{(1 - \xi_1^2)(1 - \xi_2^2)},
$$
$$
\Gamma'(\delta) = -\frac{4}{9}\,t_4(t_1 - 3 t_2 - t_3)\bigl(R_1(\delta) - R_2(\delta)\bigr) = \Gamma'(0)\,\frac{1 + \xi_1 \xi_2}{(1 - \xi_1^2)(1 - \xi_2^2)},
$$

and $\mathbf{D}(\delta) = \mathbf{0}$. At $t_4 = 0$ (dividing by 4 for Pauli normalization), this reproduces Freitas et al. (2024) Methods Eq. (23) identically; at $t_1 = t_3 = t_4 = 0$, it reproduces Pereira & Egger (2020) Eq. (9) and the pure-$t_2$ target $K(\delta) = -\frac{4t_2^2}{3}[\frac{\Delta_1}{\Delta_1^2-\delta^2} - \frac{\Delta_2}{\Delta_2^2-\delta^2}]$. All three anisotropic couplings $K, \Gamma, \Gamma'$ share the exact same universal bias enhancement factor even for $t_4 \neq 0$.

---

## 3. Dressed Charge Density at $O(t^2)$ and Gauge-Connection Identity (`KD-05`)

From $S_1^{(+)} P_0 = R_Q V_{QP}$ and $P_0 (\bar N_i - 1) P_0 = 0$:

$$
\delta \bar N_i^{\mathrm{eff},(2)}(\delta) = P_0 S_1^{(-)} (\bar N_i - 1) S_1^{(+)} P_0 = +\sum_{L=0}^2 \left[\frac{A_{i,L}}{(\Delta_L + \delta)^2} - \frac{A_{j,L}}{(\Delta_L - \delta)^2}\right] = -\delta \bar N_j^{\mathrm{eff},(2)}(\delta).
$$

For real symmetric $\mathbf{T}_{ij} = \mathbf{T}_{ij}^{\mathsf{T}}$, $A_{j,L} = A_{i,L}$, so every multiplet channel carries weight:

$$
W_L^{(2)}(\delta) = \frac{1}{(\Delta_L + \delta)^2} - \frac{1}{(\Delta_L - \delta)^2} = -\frac{4 \Delta_L \delta}{(\Delta_L^2 - \delta^2)^2} = \frac{\partial}{\partial\delta}\bigl(-2 R_L(\delta)\bigr).
$$

Thus:
1. **Zero-bias cancellation:** $\delta \bar N_i^{\mathrm{eff},(2)}(0) = 0$ identically on centrosymmetric bonds.
2. **Pure-$t_2$ match to Pereira & Egger (2020) Eq. (10) & SM Eq. (33):**
   $$\delta \bar N_i^{\mathrm{eff},(2)}(\delta) = -\frac{4 t_2^2 \delta}{U^3}\bigl[f_0(\xi_0, \eta) + f_s(\xi_0, \eta)\, S_i^\gamma S_j^\gamma\bigr], \qquad \xi_0 = \frac{\delta}{(1-3\eta)U},$$
   with $f_0 \to 2/3$ and $f_s \to 4\eta$ as $\xi_0, \eta \to 0$ (verified symbolically with zero residual).
3. **Hellmann–Feynman vs. Gauge-Connection Commutator:** Differentiating $H_{\mathrm{eff}}(\lambda) = U_{\mathrm{eff}}^\dagger(\lambda) H(\lambda) U_{\mathrm{eff}}(\lambda)$ yields:
   $$\frac{\partial H_{\mathrm{eff}}}{\partial \lambda} = U_{\mathrm{eff}}^\dagger \frac{\partial H}{\partial \lambda} U_{\mathrm{eff}} + \bigl[A_\lambda, H_{\mathrm{eff}}\bigr], \qquad A_\lambda \equiv (\partial_\lambda U_{\mathrm{eff}}^\dagger) U_{\mathrm{eff}} = -A_\lambda^\dagger.$$
   Because $A_\lambda^{\mathrm{BDL}}$ vanishes at $O(t^2)$ when $[R_Q, \partial_\lambda R_Q] = 0$, the commutator $[A_\lambda, H_{\mathrm{eff}}]$ vanishes identically at $O(t^2)$ and $O(t^3)$, yielding exact operator equalities $\partial_\delta H_{\mathrm{eff}}^{(2)} = \delta \bar N_i^{\mathrm{eff},(2)}$ and $\partial_{\epsilon_i} H_{\mathrm{eff}}^{(3)} = \delta \bar N_i^{\mathrm{eff},(3)}$. At finite hopping (e.g., $O(t^5)$ in canonical 3-site BDL, or $O(t^2)$ under any parameter-dependent unitary gauge rotation $W(\delta)$), $[A_\lambda, H_{\mathrm{eff}}] \neq 0$ (measured $\approx 8.49\times 10^{-6}$ on a biased 3-site BDL triangle), so naive $\partial_\lambda H_{\mathrm{eff}} \neq \delta \bar N_i^{\mathrm{eff}}$, whereas subtracting $[A_\lambda, H_{\mathrm{eff}}]$ closes the identity to $< 10^{-9}$ and energy eigenvalues satisfy Hellmann–Feynman $\partial_\lambda E_n = \langle \psi_n | \delta \bar N_i^{\mathrm{eff}} | \psi_n \rangle$ identically.

---

## 4. Three-Site NNN Cluster, 816-State Oracle, and Unified 12-Path $O(t_a t_b t_2')$ Engine (`KD-04`, `KD-05`)

On an isolated 3-site cluster $(j, k, l)$ with 18 spin-orbital modes, the fixed-3-hole Fock space has dimension $\binom{18}{3} = 816$:
- **Neutral `(1,1,1)`:** $6^3 = 216$ states (containing the $2^3 = 8$-dimensional $j_{\mathrm{eff}} = 1/2$ ground space $P_0$).
- **Single doublon-holon `(2,1,0)` (6 permutations):** $540$ states with exact Kanamori gaps $U - 3 J_H$ (324), $U - J_H$ (180), $U + 2 J_H$ (36).
- **Triple occupancy `(3,0,0)` (3 permutations):** $60$ states with exact $d^3$ gaps $3U - 9 J_H$ (12, $^4S$), $3U - 6 J_H$ (30, $^2D$), $3U - 4 J_H$ (18, $^2P$). *(Retained for future 4th-order connected `#5b`, explicitly deferred per Plan Q5.)*

At third order in hopping ($V_{PQ} R_Q V_{QQ} R_Q V_{QP}$), only single-doublon `(2,1,0)` intermediates enter via **12 oriented 3-hop loops** (6 permutations $(a, b, c)$ of $(0, 1, 2)$ $\times$ 2 mechanisms):
- **Mechanism A (doublon moves $b \to c$, holon fixed at $a$):** intermediate states $Q_1 = (n_a=0, n_b=2_L, n_c=1)$ and $Q_2 = (n_a=0, n_b=1, n_c=2_{L'})$ with gaps $\Delta_1 = \Delta_L + \epsilon_b - \epsilon_a$, $\Delta_2 = \Delta_{L'} + \epsilon_c - \epsilon_a$, net sign $(-1)^3(+1) = -1$.
- **Mechanism B (holon moves $b \to a$, doublon fixed at $c$):** intermediate states $Q_1 = (n_a=1, n_b=0, n_c=2_L)$ and $Q_2 = (n_a=0, n_b=1, n_c=2_L)$ with gaps $\Delta_1 = \Delta_L + \epsilon_c - \epsilon_b$, $\Delta_2 = \Delta_L + \epsilon_c - \epsilon_a$, net sign $(-1)^3(-1) = +1$.

Both $H_{\mathrm{eff}}^{(3)}$ and $\delta \bar N_i^{\mathrm{eff},(3)}$ use the **exact same 12 geometric Kramers tensors**, weighted respectively by:

$$
w_H = +\frac{1}{\Delta_2 \Delta_1}, \qquad
w_{N_i} = -\left(\frac{o_i(Q_2)}{\Delta_2^2 \Delta_1} + \frac{o_i(Q_1)}{\Delta_2 \Delta_1^2}\right) = \frac{\partial w_H}{\partial \epsilon_i},
$$

where $o_i(Q) \in \{-1, 0, +1\}$ is the site-$i$ hole excess in intermediate state $Q$. Because $\sum_{i=0}^2 o_i(Q) = 0$ on every intermediate state, **exact operator neutrality $\sum_{i=0}^2 \delta \bar N_i^{\mathrm{eff},(3)} = 0$ holds term-by-term identically**. Since 2-site bond subclusters have zero odd-order walks, $\delta \bar N_i^{\mathrm{eff},(3)}$ is strictly connected (subcluster-subtracted), while $\delta \bar N_i^{\mathrm{eff},(2)}$ equals the exact sum of the two incident 2-site biased bonds.

### Key Scientific Findings at $O(t_a t_b t_2')$
1. **Nonzero 3rd-order triangular $H_{\mathrm{eff}}^{(3)}$:** Unlike the particle-hole symmetric 1-band Hubbard model, $d^5$ Hubbard–Kanamori lacks $d^4 \leftrightarrow d^6$ particle-hole symmetry, so $H_{\mathrm{eff}}^{(3)}$ is strictly nonzero (TR-even: scalar `III` + two-spin terms, zero 1-spin and 3-spin terms). When $t_1, t_3, t_4 \neq 0$, the 3-hop triangle loop breaks the isolated-bond $D_2$ symmetry and induces nonzero antisymmetric (DM) two-spin couplings on individual triangle edges (which reverse under chiral orientation flip `orientation=+1 -> -1`).
2. **Exact Reproduction & Reconciliation of Pereira–Egger (2020) Eqs. (5)–(6):** On the canonical top triangle ($(j,l)=\text{NN } x$, $(k,l)=\text{NN } y$, $(j,k)=\text{NNN } z$) in the pure $(t_2, t_2')$ limit, the **electron** imbalance $\delta N_l^{\mathrm{elec},(3)} = -\delta \bar N_l^{\mathrm{eff},(3)}$ reproduces all 9 terms of Pereira–Egger Eqs. (5)–(6) identically (zero residual symbolically; $< 3\times 10^{-19}$ numerically vs. 816-state oracle), with exact $J_H \to 0$ vanishing and $A_1 \simeq 1.856 \times 10^{-4}$ at $U=2.4, J_H=0.4, t_2=0.16, t_2'=0.06\text{ eV}$. *(Pereira–Egger SM Eq. (38) carries an overall minus sign relative to $\bar N_l - 1$ under $H_t = -h^\dagger T h$, matching electron imbalance under $H_{\mathrm{elec}} = +d^\dagger T d$.)*
3. **Exact Reproduction & Reconciliation of Freitas et al. (2024) Methods Eqs. (31), (34), (35):** For general $(t_1, t_2, t_3, t_2')$ at $t_4 = 0$, all 27 TR-even two-spin Pauli terms are active and the scalar identity `III` vanishes identically. Both published closed-form expressions match our symbolic derivation identically up to the exact constant factor $-\frac{1}{2}$ (relative to unordered-triangle hole $\delta \bar N_l^{(3)}$; $+\frac{1}{2}$ relative to unordered-triangle electron $\delta N_l^{\mathrm{elec},(3)}$, corresponding to ordered-pair $\sum_{j \neq k}$ normalization where each triangle is summed twice):
   $$\mathcal{C}_{jkl}^{110,\text{Eq.(34)}} = +\frac{1}{2}\,\mathcal{C}_{jkl}^{\mathrm{elec},110}\Big|_{t_1=t_3=0} = -\frac{1}{2}\,\mathcal{C}_{jkl}^{\mathrm{hole},110}\Big|_{t_1=t_3=0}, \qquad \mathcal{C}_{jkl}^{120,\text{Eq.(35)}} = +\frac{1}{2}\,\mathcal{C}_{jkl}^{\mathrm{elec},120} = -\frac{1}{2}\,\mathcal{C}_{jkl}^{\mathrm{hole},120}.$$
4. **Trigonal $t_4 \neq 0$ generates a spin-independent scalar density shift `III`:** Turning on $t_4 \neq 0$ produces a strictly nonzero scalar `III` shift on an isolated triangle (`-1.1497e-6` at apex $l$, `+5.7484e-7` at base sites $j, k$ for $t_4 = -20\text{ meV}$, summing to zero), which cancels on a uniform honeycomb lattice ($3(-2c) + 6(+c) = 0$) but survives near vacancies, edges, and bond defects.
5. **Linear-in-$t_2'$ vs. full cubic $O((t_2')^3)$:** On an NN–NN–NNN triangle, every 3-hop closed loop is strictly $O(t_a t_b t_2')$ (linear in $t_2'$). Cubic $O((t_2')^3)$ contributions arise exclusively on all-NNN sublattice triangles (`build_pure_nnn_triangle`), tested independently via $8\times$ scaling under $t_2' \to 2 t_2'$.

---

## 5. Non-LLM Oracle Verification Summary

| Verification Axis | Oracle / Method | Observed Residual |
|---|---|---|
| Biased bond $O(t^2)$ exchange & density | SymPy vs. 66-state Fock (`soc_projector_charge_denom`) | $< 10^{-14}$ |
| Biased bond $O(t^2)$ exchange & density | 66-state pert. vs. 66-state BDL (4-pt Richardson) | $\approx 1.3\times 10^{-16}$ |
| 3-site $H_{\mathrm{eff}}^{(3)}$ & $\delta \bar N_i^{(3)}$ (general $t_1..t_4, t_2', \epsilon_i$) | 12-path analytic vs. 816-state Fock oracle | $< 10^{-18}$ |
| 3-site $H_{\mathrm{eff}}^{(3)}$ & $\delta \bar N_i^{(3)}$ | 816-state pert. vs. 816-state BDL (odd Richardson) | $< 10^{-12}$ |
| Exact operator neutrality $\sum_i \delta \bar N_i^{\mathrm{eff}} = 0$ | $O(t^2)$, $O(t^3)$, and physical $g=1$ BDL | $< 10^{-14}$ |
| Pereira–Egger (2020) Eqs. (5–6, 10) & Freitas et al. (2024) Eqs. (34–35) | Exact SymPy rational cancellation | $0$ (exact) |
| 3-site BDL gauge-connection identity $\partial_{\epsilon_l} H_{\mathrm{eff}}^{\mathrm{shift}} = \delta \bar N_l + [A_{\epsilon_l}, H_{\mathrm{eff}}]$ | Non-perturbative 816-state BDL ($[A, H] \approx 8.49\times 10^{-6}$) | $\approx 5.7\times 10^{-11}$ |
| Export provenance & invariants | `data/exports/charge_density_operator_v1.{dat,meta.json}` | Pass (`conventions-v3.0`) |
