"""Cross-checks symbolic SymPy (J, K, Gamma, Gamma') against independent 66-state Fock-space oracle."""

from __future__ import annotations

import numpy as np
import pytest
import sympy as sp

from kitaev_derivation.services.exchange_extraction import derive_bond_exchange_symbolic
from kitaev_derivation.services.sparse_fock_oracle import (
    _build_hopping_66,
    _build_kanamori_66,
    _build_site_bilinear,
    _kramers_basis_66,
    _single_site_operators,
    compute_fock_schrieffer_wolff_exchange,
    compute_fock_soc_finite_exchange,
)


def test_symbolic_cas_matches_66_state_sparse_oracle_to_machine_precision() -> None:
    """Verify exact equivalence (< 1e-13) between symbolic SymPy CAS and 66-state Fock projection."""
    U, J_H, t1, t2, t3, t4 = sp.symbols("U J_H t1 t2 t3 t4", real=True)
    sym_cache = {
        bond: derive_bond_exchange_symbolic(bond, U, J_H, t2, t1=t1, t3=t3, t4=t4)
        for bond in ("x", "y", "z")
    }

    rng = np.random.default_rng(20261119)
    for _ in range(5):
        u_v = float(rng.uniform(3.5, 6.0))
        jh_v = float(rng.uniform(0.25, 0.8))
        t1_v = float(rng.uniform(-0.2, 0.2))
        t2_v = float(rng.uniform(0.15, 0.4))
        t3_v = float(rng.uniform(-0.25, 0.25))
        t4_v = float(rng.uniform(-0.08, 0.08))
        subs = {U: u_v, J_H: jh_v, t1: t1_v, t2: t2_v, t3: t3_v, t4: t4_v}

        for bond in ("x", "y", "z"):
            oracle = compute_fock_schrieffer_wolff_exchange(
                bond, u_v, jh_v, t2_v, t1=t1_v, t3=t3_v, t4=t4_v
            )
            sym_vals = {
                k: float(sym_cache[bond][k].evalf(subs=subs))
                for k in ("J", "K", "Gamma", "Gamma_prime")
            }
            assert abs(sym_vals["J"] - oracle.J) < 1e-13
            assert abs(sym_vals["K"] - oracle.K) < 1e-13
            assert abs(sym_vals["Gamma"] - oracle.Gamma) < 1e-13
            assert abs(sym_vals["Gamma_prime"] - oracle.Gamma_prime) < 1e-13


def test_finite_soc_intermediate_state_approaches_soc_projector_mode() -> None:
    """Check finite_soc_full66 vs explicit soc_projector_charge_denom and reject ambiguous/non-finite lam_soc."""
    with pytest.raises(ValueError, match="soc_projector_charge_denom"):
        compute_fock_soc_finite_exchange(
            "z", U=4.0, J_H=0.6, t2=0.25, lam_soc=0.0, t1=0.05, t3=-0.15, t4=0.02
        )
    for bad_lam in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="finite"):
            compute_fock_soc_finite_exchange(
                "z",
                U=4.0,
                J_H=0.6,
                t2=0.25,
                soc_mode="finite_soc_full66",
                lam_soc=bad_lam,
                t1=0.05,
                t3=-0.15,
                t4=0.02,
            )

    res_proj = compute_fock_soc_finite_exchange(
        "z",
        U=4.0,
        J_H=0.6,
        t2=0.25,
        soc_mode="soc_projector_charge_denom",
        t1=0.05,
        t3=-0.15,
        t4=0.02,
    )
    res_analytic = compute_fock_schrieffer_wolff_exchange(
        "z", U=4.0, J_H=0.6, t2=0.25, t1=0.05, t3=-0.15, t4=0.02
    )
    assert res_proj.soc_mode == "soc_projector_charge_denom"
    assert res_proj.lam_soc is None
    assert abs(res_proj.K - res_analytic.K) < 1e-13
    assert abs(res_proj.J - res_analytic.J) < 1e-13

    # For finite lambda_SOC << U - 3J_H, the d5->d4 excitation gap shifts by O(lambda_SOC):
    # verify linear-in-lambda scaling (lam=0.03 gives <3.5% shift; lam=0.15 gives ~14% shift).
    res_small = compute_fock_soc_finite_exchange(
        "z",
        U=4.0,
        J_H=0.6,
        t2=0.25,
        soc_mode="finite_soc_full66",
        lam_soc=0.03,
        t1=0.05,
        t3=-0.15,
        t4=0.02,
    )
    res_fin = compute_fock_soc_finite_exchange(
        "z",
        U=4.0,
        J_H=0.6,
        t2=0.25,
        soc_mode="finite_soc_full66",
        lam_soc=0.15,
        t1=0.05,
        t3=-0.15,
        t4=0.02,
    )
    assert res_small.soc_mode == "finite_soc_full66"
    assert res_fin.soc_mode == "finite_soc_full66"
    rel_small = abs(res_small.K - res_analytic.K) / abs(res_analytic.K)
    rel_fin = abs(res_fin.K - res_analytic.K) / abs(res_analytic.K)
    assert 1e-4 < rel_small < 0.035
    assert 0.05 < rel_fin < 0.25


def test_two_site_t2g_hilbert_space_decomposition_66_and_36() -> None:
    """Issue #4: Verify exact 66 = 15 + 36 + 15 charge partition, 36 = 4 + 16 + 16 SOC split, and PVP = 0."""
    _, n0, n1 = _build_kanamori_66(3.0, 0.48)
    n0d = np.real(np.diag(n0.toarray()))
    n1d = np.real(np.diag(n1.toarray()))

    mask_20 = np.isclose(n0d, 2.0) & np.isclose(n1d, 0.0)
    mask_11 = np.isclose(n0d, 1.0) & np.isclose(n1d, 1.0)
    mask_02 = np.isclose(n0d, 0.0) & np.isclose(n1d, 2.0)
    assert int(np.sum(mask_20)) == 15
    assert int(np.sum(mask_11)) == 36
    assert int(np.sum(mask_02)) == 15
    assert int(np.sum(mask_20) + np.sum(mask_11) + np.sum(mask_02)) == 66

    # Neutral 36-state sector splits under H_SOC = +(S0.l0 + S1.l1) into 4 (-2) + 16 (-1/2) + 16 (+1)
    _, _, _, h_so_unit6 = _single_site_operators()
    h_so_66 = (_build_site_bilinear(h_so_unit6, 0) + _build_site_bilinear(h_so_unit6, 1)).toarray()
    h_so_neutral = h_so_66[np.ix_(mask_11, mask_11)]
    evals, evecs = np.linalg.eigh(0.5 * (h_so_neutral + h_so_neutral.conj().T))
    uniq_vals, counts = np.unique(np.round(evals, 10), return_counts=True)
    assert list(zip(uniq_vals.tolist(), counts.tolist(), strict=True)) == [
        (-2.0, 4),
        (-0.5, 16),
        (1.0, 16),
    ]

    # Exact 4D ground eigenspace of H_SOC in neutral 36 matches _kramers_basis_66() projector
    p_basis = _kramers_basis_66()
    p_neutral = p_basis[mask_11, :]
    gs_vecs = evecs[:, :4]
    proj_diff = np.linalg.norm(p_neutral @ p_neutral.conj().T - gs_vecs @ gs_vecs.conj().T)
    assert float(proj_diff) < 1e-13

    # Hopping has zero matrix elements inside P0 (PVP = 0), while PVQVP is nonzero even for pure t2
    ht_pure_t2 = _build_hopping_66("z", t1=0.0, t2=0.25, t3=0.0, t4=0.0)
    assert float(np.linalg.norm(p_basis.conj().T @ ht_pure_t2 @ p_basis)) < 1e-15
    q_chg = mask_20 | mask_02
    assert (
        float(
            np.linalg.norm(p_basis.conj().T @ ht_pure_t2[:, q_chg] @ ht_pure_t2[q_chg, :] @ p_basis)
        )
        > 1e-3
    )
