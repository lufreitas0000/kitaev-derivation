"""Tests for KD-04 (Issue #5a): oriented 3-site NNN t2' cluster & 816-state Fock oracle."""

from __future__ import annotations

import numpy as np
import pytest
import sympy as sp

from kitaev_derivation.domain.cluster_graph import (
    LITERATURE_PRESETS,
    ClusterGraph,
    OrientedLink,
    build_nn_nnn_triangle,
    build_pure_nnn_triangle,
    complementary_bond,
    nnn_hopping_matrix,
)
from kitaev_derivation.services.biased_bond_exchange import compute_fock_biased_bond_exchange
from kitaev_derivation.services.three_site_oracle import (
    _BASIS_816,
    _NEUTRAL_MASK_816,
    _P_BASIS_816,
    _SINGLE_DOUBLON_MASK_816,
    _TRIPLE_MASK_816,
    build_three_site_hopping_816,
    build_three_site_kanamori_816,
    compute_fock_direct_nnn_exchange,
    compute_three_site_bdl_816,
    compute_three_site_effective_hamiltonian_816,
    compute_three_site_kanamori_spectrum,
    compute_three_site_path_tensors_numeric,
    compute_three_site_path_tensors_symbolic,
    decompose_3qubit_pauli_operator,
    derive_direct_nnn_exchange_symbolic,
    derive_three_site_third_order_hamiltonian_symbolic,
    get_three_site_number_operators_816,
)


def test_cluster_graph_nnn_conventions_and_presets() -> None:
    """Verify NNN t2' orbital matrices, Hermitian links, relabeling, and PE2020 vs Freitas2024 signs."""
    tp = sp.Symbol("t2p", real=True)
    tz = nnn_hopping_matrix("z", tp)
    tx = nnn_hopping_matrix("x", tp)
    ty = nnn_hopping_matrix("y", tp)
    assert tz == sp.Matrix([[0, tp, 0], [tp, 0, 0], [0, 0, 0]])
    assert tx == sp.Matrix([[0, 0, 0], [0, 0, tp], [0, tp, 0]])
    assert ty == sp.Matrix([[0, 0, tp], [0, 0, 0], [tp, 0, 0]])
    assert complementary_bond("x", "y") == "z"
    assert complementary_bond("y", "z") == "x"
    assert complementary_bond("z", "x") == "y"

    # Explicit sign reconciliation between Pereira-Egger (2020) and Freitas et al. (2024)
    assert LITERATURE_PRESETS["pereira_egger_2020"]["t2_prime"] > 0.0
    assert LITERATURE_PRESETS["freitas_2024_fig4"]["t2_prime"] < 0.0

    # Oriented triangle graph: Freitas Fig. 10(b) top triangle ((j,l)=x, (k,l)=y, (j,k)=NNN z)
    tri = build_nn_nnn_triangle(nnn_bond="z", orientation=1, t2=0.16, t2_prime=-0.06)
    assert tri.sites == ("j", "k", "l")
    assert len(tri.links) == 3
    assert len(tri.all_directed_links()) == 6
    assert tri.hopping_matrix_between("j", "k") == nnn_hopping_matrix("z", -0.06)
    assert tri.hopping_matrix_between("k", "j") == tri.hopping_matrix_between("j", "k").H
    assert len(tri.proper_bond_subclusters()) == 3

    # Relabeling and uniform potential shift
    rel = tri.relabel({"j": "a", "k": "b", "l": "c"})
    assert rel.sites == ("a", "b", "c")
    assert rel.hopping_matrix_between("a", "b") == tri.hopping_matrix_between("j", "k")
    shifted = tri.shifted_potentials(0.5)
    assert all(val == sp.Float(0.5) for val in shifted.potential_map().values())

    # Reject self-loops and duplicate undirected edges
    with pytest.raises(ValueError, match="Self-loop"):
        OrientedLink("j", "j", "z", False, tz)
    with pytest.raises(ValueError, match="Duplicate undirected edge"):
        ClusterGraph(
            ("j", "k"),
            (OrientedLink("j", "k", "z", True, tz), OrientedLink("k", "j", "z", True, tz)),
        )


def test_direct_nnn_exchange_symbolic_and_66state_fock() -> None:
    """Verify O((t2')^2) direct NNN exchange matches pure-Kitaev formula and 66-state Fock oracle."""
    U, J_H, tp, delta = sp.symbols("U J_H t2p delta", real=True)
    d1, d2 = U - 3 * J_H, U - J_H
    expected_k = -sp.Rational(4, 3) * tp**2 * (d1 / (d1**2 - delta**2) - d2 / (d2**2 - delta**2))

    for bond in ("x", "y", "z"):
        sym = derive_direct_nnn_exchange_symbolic(bond, U, J_H, tp, delta, convention="spin_12")
        assert sp.cancel(sym["J"]) == 0
        assert sp.cancel(sym["Gamma"]) == 0
        assert sp.cancel(sym["Gamma_prime"]) == 0
        assert sp.cancel(sym["D_x"]) == 0
        assert sp.cancel(sym["D_y"]) == 0
        assert sp.cancel(sym["D_z"]) == 0
        assert sp.cancel(sym["K"] - expected_k) == 0
        assert sp.cancel(sym["K"].subs(tp, 0)) == 0

        # Cross-check against 66-state Fock oracle for both signs of t2' and nonzero bias
        for tp_v, d_v in ((0.06, 0.0), (-0.06, 0.35), (0.08, -0.25)):
            fock = compute_fock_direct_nnn_exchange(
                bond, 2.6, 0.3, tp_v, delta=d_v, convention="spin_12"
            )
            subs = {U: 2.6, J_H: 0.3, tp: tp_v, delta: d_v}
            assert abs(float(sym["K"].evalf(subs=subs)) - fock.K) < 1e-14
            assert abs(fock.J) < 1e-14
            assert abs(fock.Gamma) < 1e-14
            assert abs(fock.Gamma_prime) < 1e-14
            assert abs(fock.D_x) < 1e-14 and abs(fock.D_y) < 1e-14 and abs(fock.D_z) < 1e-14


def test_816_state_hilbert_space_kanamori_multiplets_and_conservation() -> None:
    """Verify exact 816-state partition, CAR Hermiticity, N_tot=3 conservation, and d4/d3 spectra."""
    assert len(_BASIS_816) == 816
    assert int(np.sum(_NEUTRAL_MASK_816)) == 216
    assert int(np.sum(_SINGLE_DOUBLON_MASK_816)) == 540
    assert int(np.sum(_TRIPLE_MASK_816)) == 60
    assert _P_BASIS_816.shape == (816, 8)
    assert float(np.max(np.abs(_P_BASIS_816.conj().T @ _P_BASIS_816 - np.eye(8)))) < 1e-14

    # Exact particle-number conservation: N_0 + N_1 + N_2 == 3 I_816 and [H_t, N_tot] == 0
    n0, n1, n2 = get_three_site_number_operators_816()
    n_tot = (n0 + n1 + n2).toarray()
    assert float(np.max(np.abs(n_tot - 3.0 * np.eye(816)))) < 1e-14

    U, J_H = 3.0, 0.4
    v_kan = build_three_site_kanamori_816(U, J_H, (0.12, -0.07, 0.05))
    tri = build_nn_nnn_triangle(
        nnn_bond="z", orientation=1, t1=0.05, t2=0.16, t3=-0.19, t4=-0.02, t2_prime=-0.06
    )
    ht = build_three_site_hopping_816(tri)
    assert float(np.max(np.abs(v_kan - v_kan.conj().T))) < 1e-14
    assert float(np.max(np.abs(ht - ht.conj().T))) < 1e-14
    assert float(np.max(np.abs(ht @ n_tot - n_tot @ ht))) < 1e-14

    # Exact atomic Kanamori spectrum for BOTH d4-d5-d6 (540 states) and d3-d6-d6 (60 states)
    e0, d4_gaps, d3_gaps = compute_three_site_kanamori_spectrum(U, J_H)
    assert abs(e0 - (-7.5 * J_H)) < 1e-13
    assert d4_gaps == [
        (round(U - 3.0 * J_H, 10), 324),
        (round(U - J_H, 10), 180),
        (round(U + 2.0 * J_H, 10), 36),
    ]
    assert d3_gaps == [
        (round(3.0 * U - 9.0 * J_H, 10), 12),
        (round(3.0 * U - 6.0 * J_H, 10), 30),
        (round(3.0 * U - 4.0 * J_H, 10), 18),
    ]


def test_three_site_second_order_subcluster_additivity_and_shift_invariance() -> None:
    """Verify H_eff^(2) equals exact sum of 3 proper bond subclusters and uniform shift invariance."""
    U, J_H = 2.8, 0.35
    pots = {"j": 0.19, "k": -0.11, "l": 0.08}
    t1, t2, t3, t4, tp = 0.04, 0.16, -0.15, -0.02, -0.06
    tri = build_nn_nnn_triangle(
        nnn_bond="z",
        orientation=1,
        t1=t1,
        t2=t2,
        t3=t3,
        t4=t4,
        t2_prime=tp,
        site_potentials=pots,
    )
    res_tri = compute_three_site_effective_hamiltonian_816(tri, U, J_H)
    assert res_tri.pauli_2.parseval_residual < 1e-15
    assert res_tri.pauli_3.parseval_residual < 1e-15

    # Uniform site-potential shift leaves H_eff^(2) and H_eff^(3) identically invariant
    res_shift = compute_three_site_effective_hamiltonian_816(tri.shifted_potentials(0.43), U, J_H)
    assert float(np.max(np.abs(res_shift.heff_2 - res_tri.heff_2))) < 1e-14
    assert float(np.max(np.abs(res_shift.heff_3 - res_tri.heff_3))) < 1e-14

    # Embed the 3 proper 2-site bond Hamiltonians from the independent 66-state oracle into 8x8
    i2 = np.eye(2, dtype=np.complex128)
    # (j, k) = sites (0, 1) -> kron(H_jk, I_2)
    b_jk = compute_fock_direct_nnn_exchange("z", U, J_H, tp, delta=pots["j"] - pots["k"])
    h_jk_8 = np.kron(b_jk.heff_4x4, i2)
    # (k, l) = sites (1, 2) -> kron(I_2, H_kl)
    b_kl = compute_fock_biased_bond_exchange(
        "y", U, J_H, t2, delta=pots["k"] - pots["l"], t1=t1, t3=t3, t4=t4
    )
    h_kl_8 = np.kron(i2, b_kl.heff_4x4)
    # (j, l) = sites (0, 2) -> reshape & swap middle qubit
    b_jl = compute_fock_biased_bond_exchange(
        "x", U, J_H, t2, delta=pots["j"] - pots["l"], t1=t1, t3=t3, t4=t4
    )
    h_jl_8 = (
        np.kron(b_jl.heff_4x4, i2)
        .reshape(2, 2, 2, 2, 2, 2)
        .transpose(0, 2, 1, 3, 5, 4)
        .reshape(8, 8)
    )
    assert float(np.max(np.abs(res_tri.heff_2 - (h_jk_8 + h_kl_8 + h_jl_8)))) < 1e-14


def test_symbolic_third_order_triangle_hamiltonian_both_orientations_and_bdl_oracle() -> None:
    """Verify exact symbolic O(t_a t_b t2') H_eff^(3) against 816-state resolvent and BDL oracles."""
    U, J_H, t1, t2, t3, t4, tp = sp.symbols("U J_H t1 t2 t3 t4 t2p", real=True)

    # 1. Pure (t2, t2') symbolic H_eff^(3): TR-even (zero 1-spin and 3-spin), strictly nonzero 2-spin + III
    tri_pure_p = build_nn_nnn_triangle(nnn_bond="z", orientation=1, t2=t2, t2_prime=tp)
    h3_pure_mat, p3_pure = derive_three_site_third_order_hamiltonian_symbolic(tri_pure_p, U, J_H)
    assert h3_pure_mat.shape == (8, 8)
    assert "III" in p3_pure
    # Every surviving Pauli string has even weight (0 or 2) by time-reversal symmetry for real hopping
    for label in p3_pure:
        wt = sum(1 for ch in label if ch != "I")
        assert wt in (0, 2), f"Unexpected odd-weight TR-breaking Pauli term {label} in H_eff^(3)!"
    # Pure (t2, t2') H_eff^(3) is strictly nonzero even at J_H = 0? Check J_H=0 limit explicitly:
    assert sp.cancel(p3_pure["III"].subs(J_H, 0)) != 0
    assert (
        sp.cancel(p3_pure["xIx"].subs(J_H, 0)) == 0
    )  # Jackeli-Khaliullin interference for spin terms!
    assert (
        sp.cancel(p3_pure["zzI"] - p3_pure["xIx"]) == 0
    )  # C3 symmetry of pure-t2 triangle spin terms!
    assert sp.cancel(p3_pure["Iyy"] - p3_pure["xIx"]) == 0

    # 2. Both orientations (+1 cyclic vs -1 anticyclic) with full (t1, t2, t3, t4, t2')
    subs_gen = {
        U: 3.0,
        J_H: 0.45,
        t1: 0.05,
        t2: 0.16,
        t3: -0.19,
        t4: -0.02,
        tp: -0.06,
    }
    for orient in (1, -1):
        tri_sym = build_nn_nnn_triangle(
            nnn_bond="z", orientation=orient, t1=t1, t2=t2, t3=t3, t4=t4, t2_prime=tp
        )
        t_sym = compute_three_site_path_tensors_symbolic(tri_sym)
        h3_sym, p3_sym = derive_three_site_third_order_hamiltonian_symbolic(
            tri_sym, U, J_H, path_tensors=t_sym
        )
        # Confirm TR-evenness for full (t1, t2, t3, t4, t2')
        for label in p3_sym:
            wt = sum(1 for ch in label if ch != "I")
            assert wt in (0, 2)

        # Confirm triangle loop DOES break isolated-bond null-DM rule: xyI != yxI when t1,t3 != 0
        assert sp.cancel(p3_sym["xyI"] - p3_sym["yxI"]) != 0

        # Cross-check symbolic vs numeric 12-path vs independent 816-state Fock oracle
        res_816 = compute_three_site_effective_hamiltonian_816(
            tri_sym, float(subs_gen[U]), float(subs_gen[J_H]), subs=subs_gen
        )
        h3_eval = np.array(h3_sym.evalf(subs=subs_gen).tolist(), dtype=np.complex128)
        assert float(np.max(np.abs(h3_eval - res_816.heff_3))) < 1e-14

        # Cross-check numeric path tensors directly too
        t_num = compute_three_site_path_tensors_numeric(tri_sym, subs=subs_gen)
        assert len(t_num.mech_a) == 54 and len(t_num.mech_b) == 18

    # 3. Non-perturbative 816-state BDL direct-rotation check of H_eff^(3) via (+g - -g)/(2 g^3) + Richardson
    tri_num = build_nn_nnn_triangle(
        nnn_bond="z",
        orientation=1,
        t1=0.05,
        t2=0.16,
        t3=-0.19,
        t4=-0.02,
        t2_prime=-0.06,
        site_potentials={"j": 0.14, "k": -0.09, "l": 0.05},
    )
    res_816_b = compute_three_site_effective_hamiltonian_816(tri_num, 3.0, 0.45)

    def _odd_h3_bdl(g: float) -> np.ndarray:
        bp = compute_three_site_bdl_816(tri_num, 3.0, 0.45, g_scale=g).heff_shift_8x8
        bm = compute_three_site_bdl_816(tri_num, 3.0, 0.45, g_scale=-g).heff_shift_8x8
        return np.asarray(0.5 * (bp - bm) / (g**3), dtype=np.complex128)

    r1, r2 = _odd_h3_bdl(0.04), _odd_h3_bdl(0.02)
    h3_bdl_rich = (4.0 * r2 - r1) / 3.0
    assert float(np.max(np.abs(h3_bdl_rich - res_816_b.heff_3))) < 1e-12

    # 4. Also check biased symbolic H_eff^(3) matches 816-state oracle identically
    h3_b_sym, _ = derive_three_site_third_order_hamiltonian_symbolic(
        tri_num, sp.Rational(3), sp.Rational(9, 20)
    )
    h3_b_eval = np.array(h3_b_sym.evalf().tolist(), dtype=np.complex128)
    assert float(np.max(np.abs(h3_b_eval - res_816_b.heff_3))) < 1e-14

    # 5. All-NNN triangle cubic O((t2')^3) channel sanity check + finite_soc_full66 mode on 816 states
    tri_nnn3 = build_pure_nnn_triangle(t2_prime=-0.06)
    res_nnn3 = compute_three_site_effective_hamiltonian_816(tri_nnn3, 2.6, 0.3)
    assert res_nnn3.pauli_3.parseval_residual < 1e-15
    assert abs(res_nnn3.pauli_3.scalar_identity_coeff) > 1e-7

    res_soc = compute_three_site_effective_hamiltonian_816(
        tri_num, 3.0, 0.45, soc_mode="finite_soc_full66", lam_soc=0.20
    )
    assert res_soc.pauli_3.parseval_residual < 1e-15
    assert decompose_3qubit_pauli_operator(res_soc.heff_3).parseval_residual < 1e-15
    with pytest.raises(ValueError, match="requires strictly positive"):
        compute_three_site_effective_hamiltonian_816(
            tri_num, 3.0, 0.45, soc_mode="finite_soc_full66", lam_soc=0.0
        )
