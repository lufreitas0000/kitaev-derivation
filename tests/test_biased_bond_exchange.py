"""Tests for KD-03 (Issue #2): voltage/scalar-biased bond superexchange and DM selection rule."""

from __future__ import annotations

import numpy as np
import pytest
import sympy as sp

from kitaev_derivation.services.biased_bond_exchange import (
    compute_biased_bond_channel_matrices_symbolic,
    compute_biased_bond_effective_hamiltonian,
    compute_fock_biased_bond_bdl,
    compute_fock_biased_bond_exchange,
    derive_biased_bond_exchange_symbolic,
    derive_general_hopping_bond_exchange_symbolic,
    validate_biased_charge_gaps,
)
from kitaev_derivation.services.exchange_extraction import (
    derive_bond_exchange_symbolic,
    extract_exchange_tensors,
    project_to_pseudospin,
)


def test_biased_bond_matches_car_ast_and_zero_bias_api() -> None:
    """Verify exact symbolic parity with CAR-AST Schrieffer-Wolff and zero-bias API at delta=0."""
    U, J_H, delta, t1, t2, t3, t4 = sp.symbols("U J_H delta t1 t2 t3 t4", real=True)

    # Full CAR-AST path on z-bond with general (t1, t2, t3, t4, delta)
    h_ast = compute_biased_bond_effective_hamiltonian("z", U, J_H, t2, delta, t1=t1, t3=t3, t4=t4)
    ex_ast = extract_exchange_tensors(project_to_pseudospin(h_ast), bond="z", convention="spin_12")
    ex_sym = derive_biased_bond_exchange_symbolic(
        "z", U, J_H, t2, delta, t1=t1, t3=t3, t4=t4, convention="spin_12"
    )
    for key in ("J", "K", "Gamma", "Gamma_prime", "D_x", "D_y", "D_z", "J_xx", "J_yy", "J_zz"):
        assert sp.cancel(ex_ast[key] - ex_sym[key]) == 0

    # Zero-bias limit reproduces existing unbiased API across x, y, z
    for bond in ("x", "y", "z"):
        base = derive_bond_exchange_symbolic(
            bond, U, J_H, t2, t1=t1, t3=t3, t4=t4, convention="spin_12"
        )
        biased_0 = derive_biased_bond_exchange_symbolic(
            bond, U, J_H, t2, 0, t1=t1, t3=t3, t4=t4, convention="spin_12"
        )
        for key in ("J", "K", "Gamma", "Gamma_prime", "D_x", "D_y", "D_z"):
            assert sp.cancel(biased_0[key] - base[key]) == 0
        for dkey in ("dJ", "dK", "dGamma", "dGamma_prime", "d_scalar_id"):
            assert sp.cancel(biased_0[dkey]) == 0


def test_pure_t2_and_freitas2024_eq23_exact_benchmarks() -> None:
    """Verify Issue #2 pure-t2 formula, Pereira-Egger Eq. (9), and Freitas et al. (2024) Eq. (23)."""
    U, J_H, delta, t1, t2, t3, t4 = sp.symbols("U J_H delta t1 t2 t3 t4", real=True)
    d0, d1, d2 = U + 2 * J_H, U - 3 * J_H, U - J_H
    xi0, xi1, xi2 = delta / d0, delta / d1, delta / d2
    universal_enh = (1 + xi1 * xi2) / ((1 - xi1**2) * (1 - xi2**2))

    # 1. Pure-t2 benchmark (Issue #2 & Pereira-Egger PRL 125, 227202 Eq. 9)
    pure = derive_biased_bond_exchange_symbolic("z", U, J_H, t2, delta, convention="spin_12")
    expected_k_pure = (
        -sp.Rational(4, 3) * t2**2 * (d1 / (d1**2 - delta**2) - d2 / (d2**2 - delta**2))
    )
    assert sp.cancel(pure["J"]) == 0
    assert sp.cancel(pure["Gamma"]) == 0
    assert sp.cancel(pure["Gamma_prime"]) == 0
    assert sp.cancel(pure["D_x"]) == 0
    assert sp.cancel(pure["D_y"]) == 0
    assert sp.cancel(pure["D_z"]) == 0
    assert sp.cancel(pure["K"] - expected_k_pure) == 0
    assert sp.cancel(pure["K"].subs(J_H, 0)) == 0
    # Pereira-Egger form: K(delta) / K(0) == (1 + xi_1 xi_2) / ((1 - xi_1^2)(1 - xi_2^2))
    assert sp.cancel(pure["K"] / pure["K"].subs(delta, 0) - universal_enh) == 0

    # 2. Freitas et al. npj Quantum Materials 9, 33 (2024) Methods Eq. (23) in Pauli convention (t4=0)
    pauli_t4_0 = derive_biased_bond_exchange_symbolic(
        "z", U, J_H, t2, delta, t1=t1, t3=t3, t4=0, convention="pauli"
    )
    expected_j_eq23 = sp.Rational(1, 27) * (
        (2 * t1 + t3) ** 2 / ((1 - xi0**2) * d0)
        + 6 * t1 * (t1 + 2 * t3) / ((1 - xi1**2) * d1)
        + 2 * (t1 - t3) ** 2 / ((1 - xi2**2) * d2)
    )
    assert sp.cancel(pauli_t4_0["J"] - expected_j_eq23) == 0
    assert sp.cancel(pauli_t4_0["K"] / pauli_t4_0["K"].subs(delta, 0) - universal_enh) == 0
    assert sp.cancel(pauli_t4_0["Gamma"] / pauli_t4_0["Gamma"].subs(delta, 0) - universal_enh) == 0
    assert sp.cancel(pauli_t4_0["Gamma_prime"]) == 0

    # 3. Generalization to t4 != 0: K, Gamma, and Gamma' ALL share the exact same bias enhancement!
    gen = derive_biased_bond_exchange_symbolic(
        "z", U, J_H, t2, delta, t1=t1, t3=t3, t4=t4, convention="spin_12"
    )
    for key in ("K", "Gamma", "Gamma_prime"):
        assert sp.cancel(gen[key] / gen[key].subs(delta, 0) - universal_enh) == 0


def test_exact_null_dm_selection_rule_and_asymmetric_hopping_falsification() -> None:
    """Prove D(delta)=0 for arbitrary symmetric T_{ij} + scalar bias, and D!=0 for asymmetric T."""
    U, J_H, delta, t1, t2, t3, t4 = sp.symbols("U J_H delta t1 t2 t3 t4", real=True)

    # 1. All 3 honeycomb bonds with full (t1, t2, t3, t4) and arbitrary delta have D = 0,
    #    C3 equivalence of (J, K, Gamma, Gamma'), and exact evenness J(-delta) = J(delta)^T.
    results = {
        b: derive_biased_bond_exchange_symbolic(
            b, U, J_H, t2, delta, t1=t1, t3=t3, t4=t4, convention="spin_12"
        )
        for b in ("x", "y", "z")
    }
    for res in results.values():
        assert sp.cancel(res["D_x"]) == 0
        assert sp.cancel(res["D_y"]) == 0
        assert sp.cancel(res["D_z"]) == 0
        for a1 in ("x", "y", "z"):
            for a2 in ("x", "y", "z"):
                # Bond reversal: J_{a1,a2}(-delta) == J_{a2,a1}(+delta)
                assert sp.cancel(res[f"J_{a1}{a2}"].subs(delta, -delta) - res[f"J_{a2}{a1}"]) == 0
                # Symmetric tensor: J_{a1,a2}(delta) == J_{a2,a1}(delta)
                assert sp.cancel(res[f"J_{a1}{a2}"] - res[f"J_{a2}{a1}"]) == 0
        # Leading bias shift is O(delta^2) (first derivative at delta=0 vanishes)
        for key in ("J", "K", "Gamma", "Gamma_prime"):
            assert sp.cancel(sp.diff(res[key], delta).subs(delta, 0)) == 0
            assert sp.cancel(res[key] - results["z"][key]) == 0

    # 2. Stronger theorem: arbitrary 6-parameter real symmetric T_{ij} gives D = 0 even on a
    #    single directed doublon channel (proven via SO(3) diagonalization + site-preserving D_2).
    txx, tyy, tzz, txy, txz, tyz = sp.symbols("txx tyy tzz txy txz tyz", real=True)
    t_sym_gen = sp.Matrix([[txx, txy, txz], [txy, tyy, tyz], [txz, tyz, tzz]])
    a_i, _ = compute_biased_bond_channel_matrices_symbolic(t_sym_gen)
    res_sym_gen = derive_general_hopping_bond_exchange_symbolic(t_sym_gen, U, J_H, delta)
    assert sp.cancel(res_sym_gen["D_x"]) == 0
    assert sp.cancel(res_sym_gen["D_y"]) == 0
    assert sp.cancel(res_sym_gen["D_z"]) == 0
    # Verify individual directed channel A_{i,L} itself has symmetric spin tensor
    for mat4 in a_i.values():
        # SWAP |a,b> = |b,a>: M == SWAP M SWAP <=> M_{ab} == M_{ba}
        perm = (0, 2, 1, 3)
        for r in range(4):
            for c in range(4):
                assert sp.expand(mat4[r, c] - mat4[perm[r], perm[c]]) == 0

    # 3. Nonzero-DM control: asymmetric orbital hopping T_{ij} != T_{ij}^T generates nonzero D!
    a1, a2, a3 = sp.symbols("a1 a2 a3", real=True)
    t_asym = sp.Matrix([[t1, t2 + a3, t4 + a1], [t2 - a3, t1, t4 + a2], [t4 - a1, t4 - a2, t3]])
    res_asym = derive_general_hopping_bond_exchange_symbolic(t_asym, U, J_H, delta)
    assert sp.cancel(res_asym["D_x"]) != 0
    assert sp.cancel(res_asym["D_y"]) != 0
    assert sp.cancel(res_asym["D_z"]) != 0
    # Cross-check asymmetric hopping DM against independent 66-state Fock oracle
    subs_asym = {
        U: 3.0,
        J_H: 0.45,
        delta: 0.35,
        t1: 0.05,
        t2: 0.16,
        t3: -0.19,
        t4: -0.02,
        a1: 0.03,
        a2: -0.02,
        a3: 0.04,
    }
    t_asym_num = np.array(t_asym.evalf(subs=subs_asym).tolist(), dtype=np.complex128)
    fock_asym = compute_fock_biased_bond_exchange(
        "z", 3.0, 0.45, 0.0, 0.35, hopping_matrix=t_asym_num, convention="spin_12"
    )
    for dkey, fval in (
        ("D_x", fock_asym.D_x),
        ("D_y", fock_asym.D_y),
        ("D_z", fock_asym.D_z),
    ):
        sval = float(res_asym[dkey].evalf(subs=subs_asym))
        assert abs(sval) > 1e-5
        assert abs(sval - fval) < 1e-14


def test_biased_bond_matches_66state_fock_and_small_g_bdl() -> None:
    """Cross-check all 9 tensor entries + scalar shift against 66-state Fock and small-g BDL."""
    U, J_H, delta, t1, t2, t3, t4 = sp.symbols("U J_H delta t1 t2 t3 t4", real=True)
    sym_by_bond = {
        b: derive_biased_bond_exchange_symbolic(
            b, U, J_H, t2, delta, t1=t1, t3=t3, t4=t4, convention="spin_12"
        )
        for b in ("x", "y", "z")
    }

    rng = np.random.default_rng(20261202)
    # Include positive, negative, and zero bias across all 3 orientations
    test_points: list[tuple[str, float, float, float, float, float, float, float]] = [
        ("z", 3.0, 0.48, 0.0, 0.05, 0.16, -0.19, -0.02),
        ("z", 3.0, 0.48, 0.55, 0.05, 0.16, -0.19, -0.02),
        ("z", 3.0, 0.48, -0.55, 0.05, 0.16, -0.19, -0.02),
        ("x", 2.6, 0.30, 0.42, 0.013, 0.160, -0.033, 0.015),
        ("y", 4.0, 0.60, -0.71, -0.04, 0.25, 0.11, -0.03),
    ]
    for bond in ("x", "y", "z"):
        u_v = float(rng.uniform(2.5, 4.5))
        jh_v = float(rng.uniform(0.1, 0.25 * u_v))
        max_d = 0.6 * (u_v - 3.0 * jh_v)
        d_v = float(rng.uniform(-max_d, max_d))
        test_points.append(
            (
                bond,
                u_v,
                jh_v,
                d_v,
                float(rng.uniform(-0.1, 0.1)),
                float(rng.uniform(0.05, 0.25)),
                float(rng.uniform(-0.2, 0.2)),
                float(rng.uniform(-0.05, 0.05)),
            )
        )

    axes = ("x", "y", "z")
    for bond, u_v, jh_v, d_v, t1_v, t2_v, t3_v, t4_v in test_points:
        subs = {U: u_v, J_H: jh_v, delta: d_v, t1: t1_v, t2: t2_v, t3: t3_v, t4: t4_v}
        fock = compute_fock_biased_bond_exchange(
            bond, u_v, jh_v, t2_v, d_v, t1=t1_v, t3=t3_v, t4=t4_v, convention="spin_12"
        )
        sym = sym_by_bond[bond]
        assert abs(float(sym["scalar_id"].evalf(subs=subs)) - fock.scalar_id) < 1e-13
        for ia, a in enumerate(axes):
            for ib, b in enumerate(axes):
                s_val = float(sym[f"J_{a}{b}"].evalf(subs=subs))
                assert abs(s_val - fock.J_matrix[ia, ib]) < 1e-13
        assert abs(fock.D_x) < 1e-14
        assert abs(fock.D_y) < 1e-14
        assert abs(fock.D_z) < 1e-14

    # Non-perturbative BDL direct-rotation check at small g (4-point Richardson eliminates O(g^4,g^6))
    u_b, jh_b, d_b = 3.0, 0.48, 0.45
    t1_b, t2_b, t3_b, t4_b = 0.05, 0.16, -0.19, -0.02
    fock_pert = compute_fock_biased_bond_exchange(
        "z", u_b, jh_b, t2_b, d_b, t1=t1_b, t3=t3_b, t4=t4_b
    )
    gs = (0.12, 0.09, 0.06, 0.04)
    xs = [g**2 for g in gs]
    fs = [
        compute_fock_biased_bond_bdl(
            "z", u_b, jh_b, t2_b, d_b, g_scale=g, t1=t1_b, t3=t3_b, t4=t4_b
        ).heff_shift_4x4
        / (g**2)
        for g in gs
    ]
    d2_rich = np.zeros((4, 4), dtype=np.complex128)
    for j in range(len(gs)):
        weight = 1.0
        for m in range(len(gs)):
            if m != j:
                weight *= -xs[m] / (xs[j] - xs[m])
        d2_rich += weight * fs[j]
    assert float(np.max(np.abs(d2_rich - fock_pert.heff_4x4))) < 1e-13

    # Finite-SOC 66-state oracle also preserves D(delta) == 0 for symmetric hopping
    fock_soc = compute_fock_biased_bond_exchange(
        "z",
        u_b,
        jh_b,
        t2_b,
        d_b,
        soc_mode="finite_soc_full66",
        lam_soc=0.20,
        t1=t1_b,
        t3=t3_b,
        t4=t4_b,
    )
    assert abs(fock_soc.D_x) < 1e-14
    assert abs(fock_soc.D_y) < 1e-14
    assert abs(fock_soc.D_z) < 1e-14


def test_biased_charge_gap_domain_guards() -> None:
    """Reject non-positive biased charge gaps Delta_L - |delta| <= 0 and non-finite inputs."""
    # For U=3.0, J_H=0.5 -> Delta_1 = 1.5; delta = +-1.5 hits resonance!
    with pytest.raises(ValueError, match="Positive biased charge-gap domain violated"):
        validate_biased_charge_gaps(3.0, 0.5, 1.5)
    with pytest.raises(ValueError, match="Positive biased charge-gap domain violated"):
        validate_biased_charge_gaps(3.0, 0.5, -1.6)
    with pytest.raises(ValueError, match="finite"):
        validate_biased_charge_gaps(3.0, 0.5, float("nan"))
    with pytest.raises(ValueError, match="Positive biased charge-gap domain violated"):
        compute_fock_biased_bond_exchange("z", 3.0, 0.5, 0.16, delta=1.55)
