"""Tests for KD-05 (Issue #6): dressed effective charge-density operator delta N_i^eff."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import sympy as sp

from kitaev_derivation.domain.cluster_graph import (
    LITERATURE_PRESETS,
    build_nn_nnn_triangle,
    build_pure_nnn_triangle,
)
from kitaev_derivation.services.biased_bond_exchange import (
    build_biased_bond_fock_operators,
    compute_fock_biased_bond_bdl,
    derive_biased_bond_exchange_symbolic,
)
from kitaev_derivation.services.charge_density import (
    compute_fock_biased_bond_charge_density_66,
    compute_three_site_charge_density_816,
    compute_three_site_charge_density_bdl_816,
    compute_triangle_charge_density_12path_numeric,
    derive_biased_bond_charge_density_symbolic,
    derive_triangle_charge_density_symbolic,
    freitas_2024_charge_formulas,
    pereira_egger_2020_charge_formulas,
    verify_bond_hellmann_feynman_and_connection,
    verify_triangle_hellmann_feynman_and_connection,
)
from kitaev_derivation.services.three_site_oracle import (
    compute_three_site_path_tensors_symbolic,
    derive_three_site_third_order_hamiltonian_symbolic,
)


def test_biased_bond_o2_charge_density_pe2020_and_66state_bdl() -> None:
    """Verify O(t^2) biased-bond density: zero-bias cancellation, PE2020 Eq.(10)/SM(33), dH/ddelta, 66-state BDL."""
    U, J_H, delta, t1, t2, t3, t4 = sp.symbols("U J_H delta t1 t2 t3 t4", real=True)

    # 1. Exact zero-bias cancellation & exact derivative identity dH_eff^(2)/ddelta == delta bar_N_i^(2)
    for bond in ("x", "y", "z"):
        dn_sym = derive_biased_bond_charge_density_symbolic(
            bond, U, J_H, t2, delta, t1=t1, t3=t3, t4=t4, convention="spin_12", carrier="hole"
        )
        heff_sym = derive_biased_bond_exchange_symbolic(
            bond,
            U,
            J_H,
            t2,
            delta,
            t1=t1,
            t3=t3,
            t4=t4,
            convention="spin_12",
            include_zero_bias_diffs=False,
        )
        for key in ("scalar_id", "J", "K", "Gamma", "Gamma_prime", "D_x", "D_y", "D_z"):
            assert sp.cancel(dn_sym[key].subs(delta, 0)) == 0
            assert sp.cancel(dn_sym[key] - sp.diff(heff_sym[key], delta)) == 0
            # Odd under bias reversal delta -> -delta
            assert sp.cancel(dn_sym[key].subs(delta, -delta) + dn_sym[key]) == 0
            # Vanishes at t = 0
            assert sp.cancel(dn_sym[key].subs({t1: 0, t2: 0, t3: 0, t4: 0})) == 0

    # 2. Exact match to Pereira & Egger (PRL 125, 227202, 2020) Eq. (10) & SM Eq. (33) (f_0, f_s)
    dn_pure = derive_biased_bond_charge_density_symbolic(
        "z", U, J_H, t2, delta, convention="spin_12", carrier="hole"
    )
    pe = pereira_egger_2020_charge_formulas(U, J_H, t2, sp.Integer(0), delta=delta)
    assert sp.cancel(dn_pure["scalar_id"] - (-4 * t2**2 * delta / U**3 * pe["f0"])) == 0
    assert sp.cancel(dn_pure["J_zz"] - (-4 * t2**2 * delta / U**3 * pe["fs"])) == 0
    assert sp.cancel(dn_pure["J_xx"]) == 0
    assert sp.cancel(dn_pure["J_yy"]) == 0
    # Small-bias, small-eta limits: f_0 -> 2/3, f_s / eta -> 4
    assert sp.simplify(pe["f0"].subs(delta, 0).subs(J_H, 0) - sp.Rational(2, 3)) == 0
    assert sp.simplify(sp.limit((pe["fs"].subs(delta, 0)) / (J_H / U), J_H, 0) - 4) == 0

    # 3. Carrier sign convention (electron == -hole) and 66-state Fock + BDL direct rotation
    u_v, jh_v, d_v = 3.0, 0.48, 0.45
    t1_v, t2_v, t3_v, t4_v = 0.05, 0.16, -0.19, -0.02
    fock_h = compute_fock_biased_bond_charge_density_66(
        "z", u_v, jh_v, t2_v, d_v, t1=t1_v, t3=t3_v, t4=t4_v, convention="spin_12", carrier="hole"
    )
    fock_e = compute_fock_biased_bond_charge_density_66(
        "z",
        u_v,
        jh_v,
        t2_v,
        d_v,
        t1=t1_v,
        t3=t3_v,
        t4=t4_v,
        convention="spin_12",
        carrier="electron",
    )
    assert fock_h.neutrality_residual < 1e-14
    assert fock_h.hermiticity_residual < 1e-14
    assert float(np.max(np.abs(fock_h.dn_i_4x4 + fock_e.dn_i_4x4))) < 1e-14

    subs_v = {U: u_v, J_H: jh_v, delta: d_v, t1: t1_v, t2: t2_v, t3: t3_v, t4: t4_v}
    dn_z_sym = derive_biased_bond_charge_density_symbolic(
        "z", U, J_H, t2, delta, t1=t1, t3=t3, t4=t4, convention="spin_12", carrier="hole"
    )
    assert abs(float(dn_z_sym["scalar_id"].evalf(subs=subs_v)) - fock_h.scalar_id) < 1e-13
    for ia, a in enumerate(("x", "y", "z")):
        for ib, b in enumerate(("x", "y", "z")):
            assert (
                abs(float(dn_z_sym[f"J_{a}{b}"].evalf(subs=subs_v)) - fock_h.J_matrix[ia, ib])
                < 1e-13
            )

    # Independent 66-state non-perturbative BDL U_eff^dagger (n_0 - 1) U_eff at small g (4-pt Richardson)
    _, _, n0, _, _, _ = build_biased_bond_fock_operators(
        "z", u_v, jh_v, t2_v, d_v, t1=t1_v, t3=t3_v, t4=t4_v
    )
    o0 = n0 - np.eye(66, dtype=np.complex128)
    gs = (0.12, 0.09, 0.06, 0.04)
    xs = [g**2 for g in gs]
    fs = []
    for g in gs:
        bdl = compute_fock_biased_bond_bdl(
            "z", u_v, jh_v, t2_v, d_v, g_scale=g, t1=t1_v, t3=t3_v, t4=t4_v
        )
        fs.append((bdl.u_eff_66x4.conj().T @ o0 @ bdl.u_eff_66x4) / (g**2))
    rich = np.zeros((4, 4), dtype=np.complex128)
    for j in range(len(gs)):
        w = 1.0
        for m in range(len(gs)):
            if m != j:
                w *= -xs[m] / (xs[j] - xs[m])
        rich += w * fs[j]
    assert float(np.max(np.abs(rich - fock_h.dn_i_4x4))) < 1e-13


def test_hellmann_feynman_and_gauge_connection_commutator_bond_and_triangle() -> None:
    """Verify Hellmann-Feynman on energies and necessity of [A_eps, H_eff] for operator derivatives."""
    # 1. 66-state bond: under delta-dependent unitary gauge rotation W(delta) = exp(i delta G),
    #    naive dH_eff'/ddelta != delta N_i', while adding [A_delta', H_eff'] restores exact equality!
    g_gen = np.array(
        [
            [0.3, 0.5 + 0.2j, -0.1, 0.4j],
            [0.5 - 0.2j, -0.2, 0.6, -0.3],
            [-0.1, 0.6, 0.1, 0.25 - 0.15j],
            [-0.4j, -0.3, 0.25 + 0.15j, -0.2],
        ],
        dtype=np.complex128,
    )
    hf_rot = verify_bond_hellmann_feynman_and_connection(
        "z", 3.0, 0.48, 0.16, 0.45, t1=0.05, t3=-0.19, t4=-0.02, gauge_generator=g_gen
    )
    assert hf_rot.max_eigenvalue_hf_residual < 1e-9
    assert hf_rot.max_commutator_norm > 1e-3
    assert hf_rot.max_naive_operator_diff > 1e-3  # Naive derivative fails without connection!
    assert hf_rot.max_corrected_operator_residual < 1e-9

    # 2. 816-state 3-site biased triangle EVEN IN CANONICAL BDL GAUGE (no artificial rotation!):
    #    [A_eps^BDL, H_eff^BDL] is strictly nonzero at finite hopping (O(t^5)), while
    #    dH_eff_shift/deps_l == delta N_l^BDL + [A_eps^BDL, H_eff^BDL] and Hellmann-Feynman hold!
    tri = build_nn_nnn_triangle(
        nnn_bond="z",
        orientation=1,
        t1=0.10,
        t2=0.35,
        t3=-0.20,
        t4=-0.05,
        t2_prime=-0.15,
        site_potentials={"j": 0.25, "k": -0.15, "l": 0.10},
    )
    hf_tri = verify_triangle_hellmann_feynman_and_connection(tri, "l", 2.6, 0.35, g_scale=1.0)
    assert hf_tri.max_eigenvalue_hf_residual < 1e-9
    assert hf_tri.max_commutator_norm > 1e-6
    assert (
        hf_tri.max_naive_operator_diff > 1e-6
    )  # Canonical BDL gauge connection is genuinely nonzero!
    assert hf_tri.max_corrected_operator_residual < 1e-9


def test_pereira_egger_2020_and_freitas_2024_exact_symbolic_reproduction() -> None:
    """Reproduce Pereira-Egger (2020) Eqs. 5-6 and Freitas et al. (2024) Methods Eqs. 31, 34, 35."""
    U, J_H, t1, t2, t3, tp = sp.symbols("U J_H t1 t2 t3 t2p", real=True)

    # 1. Pure (t2, t2') limit on top triangle ((j,l)=NN x, (k,l)=NN y, (j,k)=NNN z)
    tri_pure = build_nn_nnn_triangle(nnn_bond="z", orientation=1, t2=t2, t2_prime=tp)
    t_pure = compute_three_site_path_tensors_symbolic(tri_pure)
    _, p_elec = derive_triangle_charge_density_symbolic(
        tri_pure, "l", U, J_H, carrier="electron", path_tensors=t_pure
    )
    _, p_hole = derive_triangle_charge_density_symbolic(
        tri_pure, "l", U, J_H, carrier="hole", path_tensors=t_pure
    )
    pe = pereira_egger_2020_charge_formulas(U, J_H, t2, tp)
    a1, a2, a3 = pe["A1"], pe["A2"], pe["A3"]

    # Exactly 9 nonzero Pauli terms (all diagonal two-spin; zero scalar III, zero 1/3-spin)
    expected_pe_pauli = {
        "xIx": a1 / 4,
        "Iyy": a1 / 4,
        "yIy": a2 / 4,
        "Ixx": a2 / 4,
        "zIz": a3 / 4,
        "Izz": a3 / 4,
        "zzI": -2 * a1 / 4,
        "xxI": -(a2 + a3) / 4,
        "yyI": -(a2 + a3) / 4,
    }
    assert set(p_elec.keys()) == set(expected_pe_pauli.keys())
    for label, target in expected_pe_pauli.items():
        assert sp.cancel(p_elec[label] - target) == 0
        assert sp.cancel(p_hole[label] + target) == 0
        # J_H -> 0 Jackeli-Khaliullin interference kills every pure-t2 charge coefficient
        assert sp.cancel(target.subs(J_H, 0)) == 0
        assert sp.cancel(target.subs(tp, 0)) == 0

    # Verify Pereira & Egger Eq. (7) numerical benchmark A_1 ~= 1.86e-4
    pe_p = LITERATURE_PRESETS["pereira_egger_2020"]
    a1_val = float(
        a1.evalf(subs={U: pe_p["U"], J_H: pe_p["J_H"], t2: pe_p["t2"], tp: pe_p["t2_prime"]})
    )
    assert abs(a1_val - 1.856e-4) < 1e-6

    # 2. General (t1, t2, t3, t2') at t4 = 0: exact match to Freitas et al. (2024) Methods Eqs. 34-35!
    tri_gen = build_nn_nnn_triangle(
        nnn_bond="z", orientation=1, t1=t1, t2=t2, t3=t3, t4=0, t2_prime=tp
    )
    t_gen = compute_three_site_path_tensors_symbolic(tri_gen)
    _, p_gen_elec = derive_triangle_charge_density_symbolic(
        tri_gen, "l", U, J_H, carrier="electron", path_tensors=t_gen
    )
    _, p_gen_hole = derive_triangle_charge_density_symbolic(
        tri_gen, "l", U, J_H, carrier="hole", path_tensors=t_gen
    )
    # Zero scalar III when t4 = 0, and all 27 two-spin Pauli terms are present (TR-even)
    assert "III" not in p_gen_hole
    assert len(p_gen_hole) == 27
    for label in p_gen_hole:
        assert sum(1 for ch in label if ch != "I") == 2

    fr = freitas_2024_charge_formulas(U, J_H, t1, t2, t3, tp)
    # Exact reconciliation: Freitas printed Eqs. (34)-(35) == +(1/2) C^{elec}_{unordered} == -(1/2) C^{hole}_{unordered}
    # Note: Eq. (34) is the pure-t2 limit (t1=t3=0) of C^{110} = C^{220}; Eq. (35) is full general C^{120}!
    assert sp.cancel(p_gen_elec["xxI"].subs({t1: 0, t3: 0}) / 2 - fr["C_110_eq34"]) == 0
    assert sp.cancel(p_gen_elec["yyI"].subs({t1: 0, t3: 0}) / 2 - fr["C_110_eq34"]) == 0
    assert sp.cancel(p_gen_elec["xyI"] / 2 - fr["C_120_eq35"]) == 0
    assert sp.cancel(-p_gen_hole["xyI"] / 2 - fr["C_120_eq35"]) == 0

    # Sign reconciliation between PE2020 (t2'=+60 meV) and Freitas Fig. 4 (t2'=-60 meV)
    fr_p = LITERATURE_PRESETS["freitas_2024_fig4"]
    subs_pos = {
        U: fr_p["U"],
        J_H: fr_p["J_H"],
        t1: fr_p["t1"],
        t2: fr_p["t2"],
        t3: fr_p["t3"],
        tp: +0.06,
    }
    subs_neg = {**subs_pos, tp: -0.06}
    assert (
        abs(
            float(p_gen_hole["xIx"].evalf(subs=subs_pos))
            + float(p_gen_hole["xIx"].evalf(subs=subs_neg))
        )
        < 1e-18
    )


def test_charge_density_neutrality_symmetries_t4_bias_cubic_and_816state_bdl() -> None:
    """Verify neutrality, covariance, shift invariance, t4 scalar III, cubic O((t2')^3), and 816-state BDL."""
    fr_p = LITERATURE_PRESETS["freitas_2024_fig4"]
    u_v, jh_v = fr_p["U"], fr_p["J_H"]
    pots = {"j": 0.11, "k": -0.07, "l": 0.04}
    tri = build_nn_nnn_triangle(
        nnn_bond="z",
        orientation=1,
        t1=fr_p["t1"],
        t2=fr_p["t2"],
        t3=fr_p["t3"],
        t4=-0.020,
        t2_prime=fr_p["t2_prime"],
        site_potentials=pots,
    )

    # 1. Independent 816-state oracle: neutrality, Hermiticity, Parseval, and 12-path exact parity
    res816 = compute_three_site_charge_density_816(tri, u_v, jh_v, carrier="hole")
    assert res816.neutrality_residual_o2 < 1e-14
    assert res816.neutrality_residual_o3 < 1e-14
    assert res816.hermiticity_residual_o2 < 1e-14
    assert res816.hermiticity_residual_o3 < 1e-14
    for s_idx, site in enumerate(tri.sites):
        assert res816.pauli2_by_site[s_idx].parseval_residual < 1e-18
        assert res816.pauli3_by_site[s_idx].parseval_residual < 1e-18
        dn3_12p, _ = compute_triangle_charge_density_12path_numeric(tri, site, u_v, jh_v)
        assert float(np.max(np.abs(dn3_12p - res816.dn3_by_site[s_idx]))) < 1e-14

    # 2. Trigonal t4 != 0 generates nonzero unbiased scalar III (with exact neutrality sum_i III_i == 0)
    tri_unb_t4 = build_nn_nnn_triangle(
        nnn_bond="z",
        orientation=1,
        t1=fr_p["t1"],
        t2=fr_p["t2"],
        t3=fr_p["t3"],
        t4=-0.020,
        t2_prime=fr_p["t2_prime"],
    )
    res_t4 = compute_three_site_charge_density_816(tri_unb_t4, u_v, jh_v, carrier="hole")
    iii_vals = [res_t4.pauli3_by_site[i].scalar_identity_coeff for i in range(3)]
    assert abs(iii_vals[2]) > 1e-7
    assert abs(sum(iii_vals)) < 1e-15

    # 3. Uniform site-potential shift invariance
    res_shift = compute_three_site_charge_density_816(tri.shifted_potentials(0.37), u_v, jh_v)
    for s_idx in range(3):
        assert (
            float(np.max(np.abs(res_shift.dn2_by_site[s_idx] - res816.dn2_by_site[s_idx]))) < 1e-14
        )
        assert (
            float(np.max(np.abs(res_shift.dn3_by_site[s_idx] - res816.dn3_by_site[s_idx]))) < 1e-14
        )

    # 4. Exact symbolic derivative identity d(H_eff^(3))/d(eps_l) == delta bar_N_l^(3) on biased triangle
    eps_l = sp.Symbol("eps_l", real=True)
    tri_eb = build_nn_nnn_triangle(
        nnn_bond="z",
        orientation=1,
        t2=sp.Rational(4, 25),
        t2_prime=sp.Rational(-3, 50),
        site_potentials={"j": sp.Rational(1, 10), "k": sp.Rational(-1, 20), "l": eps_l},
    )
    t_eb = compute_three_site_path_tensors_symbolic(tri_eb)
    h3_eb, _ = derive_three_site_third_order_hamiltonian_symbolic(
        tri_eb, sp.Rational(13, 5), sp.Rational(3, 10), path_tensors=t_eb
    )
    dn3_eb, _ = derive_triangle_charge_density_symbolic(
        tri_eb, "l", sp.Rational(13, 5), sp.Rational(3, 10), carrier="hole", path_tensors=t_eb
    )
    diff_deriv = (h3_eb.applyfunc(lambda expr: sp.diff(expr, eps_l)) - dn3_eb).applyfunc(sp.cancel)
    assert diff_deriv == sp.zeros(8, 8)

    # 5. Rotation/permutation covariance: cyclic bond permutation (x,y,z) -> (y,z,x) (Freitas Fig. 10(b) bottom triangle!)
    tri_x = build_nn_nnn_triangle(
        nnn_bond="x",
        orientation=1,
        sites=("k", "l", "j"),  # apex = j, (k,j)=NN y, (l,j)=NN z, (k,l)=NNN x
        t1=fr_p["t1"],
        t2=fr_p["t2"],
        t3=fr_p["t3"],
        t4=-0.020,
        t2_prime=fr_p["t2_prime"],
    )
    res_x = compute_three_site_charge_density_816(tri_x, u_v, jh_v, carrier="hole")
    # Cyclic spin-axis map (x->y, y->z, z->x) maps top triangle apex-l coefficients to bottom triangle apex-j!
    cyc = {"I": "I", "x": "y", "y": "z", "z": "x"}
    for label, val in res_t4.pauli3_by_site[2].nonzero_terms.items():
        mapped = "".join(cyc[ch] for ch in label)
        assert abs(res_x.pauli3_by_site[2].coeff(mapped) - val) < 1e-14

    # 6. Linear-in-t2' vs full cubic O((t2')^3) separation on pure-NNN triangle
    tri_nnn3 = build_pure_nnn_triangle(t2_prime=fr_p["t2_prime"])
    res_nnn3 = compute_three_site_charge_density_816(tri_nnn3, u_v, jh_v, carrier="hole")
    assert res_nnn3.neutrality_residual_o3 < 1e-14
    # Scaling t2' -> 2 * t2' scales NN-NNN by 2^1=2, but pure-NNN by 2^3=8!
    tri_nnn3_2x = build_pure_nnn_triangle(t2_prime=2.0 * fr_p["t2_prime"])
    res_nnn3_2x = compute_three_site_charge_density_816(tri_nnn3_2x, u_v, jh_v, carrier="hole")
    assert float(np.max(np.abs(res_nnn3_2x.dn3_by_site[0] - 8.0 * res_nnn3.dn3_by_site[0]))) < 1e-14

    # 7. Independent 816-state non-perturbative BDL direct rotation: small-g parity + physical g=1 error
    def _odd_dn3_bdl(g: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        bp = compute_three_site_charge_density_bdl_816(tri, u_v, jh_v, g_scale=g).dn_bdl_by_site
        bm = compute_three_site_charge_density_bdl_816(tri, u_v, jh_v, g_scale=-g).dn_bdl_by_site
        return tuple(
            np.asarray(0.5 * (bp[i] - bm[i]) / (g**3), dtype=np.complex128) for i in range(3)
        )  # type: ignore[return-value]

    o1 = _odd_dn3_bdl(0.04)
    o2 = _odd_dn3_bdl(0.02)
    for s_idx in range(3):
        rich_s = (4.0 * o2[s_idx] - o1[s_idx]) / 3.0
        assert float(np.max(np.abs(rich_s - res816.dn3_by_site[s_idx]))) < 1e-12

    # Non-perturbative BDL at physical hopping g=1.0: exact neutrality + finite-hopping truncation check
    bdl_phys = compute_three_site_charge_density_bdl_816(tri_unb_t4, u_v, jh_v, g_scale=1.0)
    assert bdl_phys.neutrality_residual < 1e-14
    assert bdl_phys.hermiticity_residual < 1e-14
    # On unbiased triangle at g=1.0, total sum of eigenstate expectations across 3 sites == 0
    for eig_k in range(8):
        s_exp = sum(bdl_phys.eigenstate_expectations_by_site[s][eig_k] for s in range(3))
        assert abs(s_exp) < 1e-14
    # Estimate finite-hopping O(t^4) truncation error on physical alpha-RuCl3 parameters
    trunc_err = float(np.max(np.abs(bdl_phys.dn_bdl_by_site[2] - res_t4.dn3_by_site[2])))
    assert trunc_err < 1e-3  # Perturbative series well-controlled at physical RuCl3 hoppings


def test_charge_density_acid_export_pipeline(tmp_path: Path) -> None:
    """Verify scripts/export_charge_density.py passes all Rule 08 gates and writes valid ACID artifacts."""
    import importlib.util

    script_path = Path(__file__).resolve().parents[1] / "scripts" / "export_charge_density.py"
    spec = importlib.util.spec_from_file_location("kd_export_charge_density", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    digests = mod.generate_charge_density_export(output_root=tmp_path)
    rel_key = "data/exports/charge_density_operator_v1.dat"
    assert rel_key in digests
    dat_path = tmp_path / rel_key
    meta_path = dat_path.with_suffix(".meta.json")
    assert dat_path.exists() and meta_path.exists()

    actual_sha = hashlib.sha256(dat_path.read_bytes()).hexdigest()
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["sha256"] == actual_sha == digests[rel_key]
    assert meta["conventions_tag"] == mod.CONVENTIONS_TAG
    assert meta["invariants_verified"]["max_neutrality_residual"] <= 1e-14
    assert meta["invariants_verified"]["max_parseval_residual"] <= 1e-18
    assert meta["invariants_verified"]["max_analytic_vs_fock_parity"] <= 1e-14
    assert meta["invariants_verified"]["max_literature_benchmark_residual"] <= 1e-14
    text = dat_path.read_text(encoding="utf-8")
    assert f"# conventions_tag: {mod.CONVENTIONS_TAG}" in text
    assert "pereira_egger_2020_pure_t2_pos_tp" in text
    assert "freitas_2024_fig4_t4_0_neg_tp" in text
