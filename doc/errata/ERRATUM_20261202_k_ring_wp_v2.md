# Erratum `v2` (2026-12-02): Kitaev Plaquette Flux Axes (`k_ring_wp`) & Phenomenological Hexagon Segregation (`Issue #8` / `X-01`)

**Affected Legacy Generator Revision:** `kitaev-derivation` @ `92f5b600fd21dea6a6b331bea236d3f9acd346e4` (`92f5b600`; stamped in `# GIT_SHA` of legacy exports).  
**Exact Quarantined Revision-to-SHA256 Map** (all blobs below carry the buggy `xyzxyz` `k_ring_wp` values `+1.27710765e-5` and `+3.24752400e-5`):

| Repository | Commit SHA | Export Path | Exact File `sha256` | Header `# GIT_SHA` |
| :--- | :--- | :--- | :--- | :--- |
| `kitaev-derivation` | `92f5b600fd21dea6a6b331bea236d3f9acd346e4` (`92f5b600`) | `data/exports/extended_kitaev_material_couplings.dat` | `50a6611c6f4eae12b6c78e93ff2df96939afa6ae86df48342ad503047a85bea2` | `98d813a7...` |
| `kitaev-derivation` | `b8d2aa7652b433f2cb4c4f6b802a122d6ceb3a27` (`b8d2aa7`) & release base `main` @ `1154603159891e9eb64060ff42b514c8241c4b5f` (`1154603`) | `data/exports/extended_kitaev_material_couplings.dat` | `063db9a3ca3b61d4f1a05dcb234cc735b8293d7fba55f6ee4555ac2c6c74e457` | `92f5b600...` |
| `kitaev-mf` | `b6b7b023521df9fce22fcd7d15adf953ddc032e0` (`b6b7b02`) | `data/external/kitaev_derivation/extended_kitaev_material_couplings.dat` | `063db9a3ca3b61d4f1a05dcb234cc735b8293d7fba55f6ee4555ac2c6c74e457` | `92f5b600...` |

**Downstream Quarantine Notice:** Downstream consumers (including `kitaev-mf` @ `b6b7b02`, matching SHA-256 `063db9a3...`) MUST quarantine the legacy `k_ring_wp` column (`+1.2771e-5`, `+3.2475e-5`) and MUST NOT feed phenomenological 2-mode Kramers hexagon coefficients as microscopic multiorbital $t_{2g}$ ring-exchange couplings. (`ksl-sc-bilayer/src/ksl_sc/services/ed_cluster.py` is **unaffected** because its hexagon bond cycle starts with `(z, x, y, z, x, y)`.)  
**Superseding Exports:**
- Multiorbital $t_{2g}$ isolated-bond 2nd+4th-order couplings ONLY: `data/exports/extended_kitaev_material_couplings.dat` (`schema_version: 2`, phenomenological hexagon columns removed).
- Segregated phenomenological 2-mode Kramers hexagon winding exchange (`W_p = yzxyzx`): `data/exports/phenomenological_kramers_hexagon_ring_v2.dat` + `.meta.json`.

---

## 1. Exact Operator-Axis Defect (`fourth_order_exchange.py:407`)

In `src/kitaev_derivation/services/fourth_order_exchange.py` (`_build_hexagon_hopping`, lines 305–312), the six hexagon edges $(0,1), (1,2), (2,3), (3,4), (4,5), (5,0)$ carry Kitaev bond axes `(x, y, z, x, y, z)` (`(0, 1, 2, 0, 1, 2)`). Consequently, the two hexagon edges incident on each vertex $i \in \{0,\dots,5\}$ and the unique outward (missing) bond axis defining the commuting Kitaev plaquette flux operator $W_p$ are:

| Site $i$ | Incident Hexagon Edges | Outward (Missing) Axis for True $W_p$ | Legacy Buggy Axis (`92f5b60`) |
| :---: | :---: | :---: | :---: |
| `0` | `(5,0)=z`, `(0,1)=x` | **`y` (`1`)** | `x` (`0`) |
| `1` | `(0,1)=x`, `(1,2)=y` | **`z` (`2`)** | `y` (`1`) |
| `2` | `(1,2)=y`, `(2,3)=z` | **`x` (`0`)** | `z` (`2`) |
| `3` | `(2,3)=z`, `(3,4)=x` | **`y` (`1`)** | `x` (`0`) |
| `4` | `(3,4)=x`, `(4,5)=y` | **`z` (`2`)** | `y` (`1`) |
| `5` | `(4,5)=y`, `(5,0)=z` | **`x` (`0`)** | `z` (`2`) |

Direct commutation checks against all six Kitaev bond operators $B_e = \sigma_e^{\gamma_e} \sigma_{e+1}^{\gamma_e}$ ($e=0,\dots,5$) prove:
- **Corrected operator** $W_p^{\mathrm{true}} = \sigma_0^y \sigma_1^z \sigma_2^x \sigma_3^y \sigma_4^z \sigma_5^x$ (`(1, 2, 0, 1, 2, 0)`): $\|[W_p^{\mathrm{true}}, B_e]\|_F = 0$ on all 6 bonds, $(W_p^{\mathrm{true}})^2 = I_{64}$, $\operatorname{Tr}((W_p^{\mathrm{true}})^2) = 64$.
- **Legacy buggy operator** $W_p^{\mathrm{wrong}} = \sigma_0^x \sigma_1^y \sigma_2^z \sigma_3^x \sigma_4^y \sigma_5^z$ (`(0, 1, 2, 0, 1, 2)`): **strictly anticommutes** with all 6 Kitaev bonds ($\{W_p^{\mathrm{wrong}}, B_e\} = 0$, $\|[W_p^{\mathrm{wrong}}, B_e]\|_F = 16.0$ on every bond).

---

## 2. Full $4^6 = 4096$-String Pauli Decomposition & Parseval Completeness

Expanding the $64\times 64$ Hermitian Peierls winding operator $H_{\mathrm{ring}}^{(6)} = \frac{1}{2}(H_{\mathrm{loop}}^{(6)}(\Phi=0) - H_{\mathrm{loop}}^{(6)}(\Phi=\pi))$ across the complete 6-qubit Pauli basis $H_{\mathrm{ring}}^{(6)} = \sum_{P \in \{I,X,Y,Z\}^{\otimes 6}} c_P P$ ($c_P = \operatorname{Tr}(P H_{\mathrm{ring}}^{(6)}) / 64$) yields:

| Phenomenological Row `(u_eff, t_iso, t_kitaev)` | Legacy Buggy `c(XYZXYZ)` (`92f5b60`) | Corrected `c(YZXYZX)` (`v2`) | Sign / Scale Ratio | $W_p$ Weight $64 c_{W_p}^2 / \|H\|_F^2$ | Nonzero Strings | Weight-6 Fraction | Scalar `c(IIIIII)` | Parseval Error |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `phenom_RuCl3_scale_kramers_hex` `(2.0, 0.10, 0.16)` | `+1.27710765e-5` (`0.1780%`) | **`-3.35692350e-6`** | Opposite sign, **$3.804\times$ smaller** | **`0.01230%`** | `2080 / 4096` | `97.9673%` | `-1.599e-7` | `8.47e-22` |
| `phenom_Na2IrO3_scale_kramers_hex` `(2.5, 0.15, 0.20)` | `+3.24752400e-5` (`0.3662%`) | **`-2.36124000e-6`** | Opposite sign, **$13.753\times$ smaller** | **`0.00194%`** | `2080 / 4096` | `97.9693%` | `-1.124e-7` | `3.39e-21` |
| `phenom_pure_t_iso_control` `(2.0, 0.10, 0.00)` | `-4.92187500e-7` (`0.5348%`) | `-4.92187500e-7` | Identical (spin-isotropic shift symmetry) | `0.53478%` | `544 / 4096` | `97.8645%` | `-2.344e-8` | `0.00e+00` |
| `phenom_pure_t_kitaev_control` `(2.0, 0.00, 0.16)` | `-8.25753600e-6` (`0.5348%`) | `-8.25753600e-6` | Identical (local spin-rotation gauge to scalar ring) | `0.53478%` | `544 / 4096` | `97.8645%` | `-3.932e-7` | `2.12e-22` |

**Key Structural Findings:**
1. **Why unit tests missed the bug (`W5-07`):**
   - At pure $t_{\mathrm{kitaev}} = 0$ (`pure_t_iso`), the hopping $T_e = t_{\mathrm{iso}} I_2$ is spin-isotropic and strictly translation-invariant around the 6-site ring, so a one-site shift combined with global spin-axis permutation equates $c(\mathrm{XYZXYZ}) = c(\mathrm{YZXYZX})$.
   - At pure $t_{\mathrm{iso}} = 0$ (`pure_t_kitaev`), a bare one-site shift is **not** a symmetry of the raw winding operator (it shifts $H_{\mathrm{ring}}^{(6)}$ by Frobenius norm `1.25224e-3`). Instead, the local single-site $\mathrm{SU}(2)$ gauge rotation $U = \bigotimes_{i=0}^5 U_i$ defined by $U_0 = I_2$, $U_{b+1} = (-i\sigma^{\gamma_b}) U_b$ satisfies $U_b^\dagger (i t_K \sigma^{\gamma_b}) U_{b+1} = +t_K I_2$ on all six bonds — including the closing bond $U_5^\dagger (i\sigma^z) U_0 = +I_2$ — mapping the pure-$t_K$ ring unitarily onto uniform scalar hopping while leaving both `YZXYZX` and `XYZXYZ` invariant ($U^\dagger W_p U = +W_p$, $U^\dagger W_p^{\mathrm{wrong}} U = +W_p^{\mathrm{wrong}}$). Translation and global spin-rotation symmetry in that rotated basis then enforce $c(\mathrm{YZXYZX}) = c(\mathrm{XYZXYZ})$ identically.
   - When **both** $t_{\mathrm{iso}} \neq 0$ and $t_{\mathrm{kitaev}} \neq 0$, the same local rotation maps $t_{\mathrm{iso}} I_2 + i t_K \sigma^{\gamma_b} \mapsto t_K I_2 - i t_{\mathrm{iso}} \sigma^{\gamma_b}$, so no local spin rotation eliminates bond dependence; the degeneracy breaks and exposes the opposite-sign `XYZXYZ` vs `YZXYZX` error (alongside direct 6-bond commutation checks).
2. **$H_{\mathrm{ring}}^{(6)}$ is NOT proportional to $W_p$:** Even with the corrected `YZXYZX` operator, $W_p$ carries only **$0.0123\%$** (`RuCl3` scale) or **$0.0019\%$** (`Na2IrO3` scale) of $\|H_{\mathrm{ring}}^{(6)}\|_F^2$. The operator contains 2,080 nonzero Pauli strings (`~97.97%` weight-6), with competing strings such as `XZZYXY` (`-2.1299e-5`, $6.34\times$ larger than $|c_{W_p}|$) and `ZYXXZY` (`-3.8649e-5`, $16.37\times$ larger than $|c_{W_p}|$) dominating $\|H_{\mathrm{ring}}^{(6)} - k_{\mathrm{ring}} W_p\|_F > 0.9999 \|H_{\mathrm{ring}}^{(6)}\|_F$.
3. **Peierls $\Phi=0 - \Phi=\pi$ selection semantics:** Subtracting $\Phi=\pi$ from $\Phi=0$ isolates sixth-order terms with **odd winding number** around the 6-site ring (cancelling all 2-bond, 4-bond, and flux-even non-winding sixth-order processes). It probes **orbital Peierls flux parity**, which is physically distinct from the spin-model $\mathbb{Z}_2$ flux $W_p$ and excludes flux-even sixth-order contributions.

---

## 3. Phenomenological Scope vs. Microscopic Multiorbital $t_{2g}$ Space

The legacy export `extended_kitaev_material_couplings.dat` (`92f5b60`) placed multiorbital $t_{2g}$ 66-state isolated-bond couplings alongside hand-picked parameters `(hex_u_eff, hex_t_iso, hex_t_k)` for a **phenomenological 2-mode Kramers Hubbard hexagon** ($\binom{12}{6} = 924$ states, assumed hopping $T_\gamma = t_{\mathrm{iso}} I_2 + i t_K \sigma^\gamma$). That reduced model is **not** derived from the multiorbital $t_{2g}$ Hubbard–Kanamori–SOC Hamiltonian:
- Direct one-particle Kramers projection of the real symmetric $t_{2g}$ bond hopping $T_\gamma(t_1, t_2, t_3, t_4)$ is purely scalar, $B^\dagger (I_2 \otimes T_\gamma) B = \frac{2 t_1 + t_3}{3} I_2$, and does **not** generate an $i t_K \sigma^\gamma$ term.
- A genuine microscopic 6-site multiorbital $t_{2g}$ linked-cluster hexagon calculation lives in a $\binom{36}{6} = 1{,}947{,}792$-state Fock space and remains deferred in `BACKLOG.md` (`IDEA-007`).

All phenomenological hexagon data are now strictly segregated into `data/exports/phenomenological_kramers_hexagon_ring_v2.dat` + `.meta.json`.
