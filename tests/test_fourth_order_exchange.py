"""Tests for Wave 3 M2.2 fourth-order BDL/Takahashi exchange and 6-site hexagon ring exchange."""

from __future__ import annotations

import numpy as np
import pytest

from kitaev_derivation.services.fourth_order_exchange import (
    HEXAGON_BOND_AXES,
    HEXAGON_WP_OUTWARD_AXES,
    build_hexagon_plaquette_operators,
    compute_fourth_order_fock_exchange,
    compute_hexagon_ring_exchange,
    decompose_6qubit_pauli_operator,
)


def test_fourth_order_exchange_matches_richardson_bdl_both_soc_modes() -> None:
    # 1. Explicit SOC-projector / charge-denominator mode (34-state active space; omits neutral j=3/2 states)
    res_proj = compute_fourth_order_fock_exchange(
        "z",
        U=3.0,
        J_H=0.48,
        t2=0.16,
        soc_mode="soc_projector_charge_denom",
        t1=0.05,
        t3=-0.19,
        t4=-0.02,
    )
    assert res_proj.soc_mode == "soc_projector_charge_denom"
    assert res_proj.lam_soc is None
    assert res_proj.richardson_bdl_max_diff < 5e-10
    assert res_proj.chain_norm < 1e-13
    assert res_proj.renorm_norm > 0.0

    # 2. Finite lambda_SOC full 66-state mode: includes 32 neutral j_eff=3/2 intermediates (O(t^4 / U^2 lam) chain)
    res_fin = compute_fourth_order_fock_exchange(
        "z",
        U=3.0,
        J_H=0.48,
        t2=0.16,
        soc_mode="finite_soc_full66",
        lam_soc=0.25,
        t1=0.05,
        t3=-0.19,
        t4=-0.02,
    )
    assert res_fin.soc_mode == "finite_soc_full66"
    assert res_fin.lam_soc == pytest.approx(0.25)
    assert res_fin.richardson_bdl_max_diff < 5e-10
    assert res_fin.chain_norm > 1e-6


def test_fourth_order_rejects_ambiguous_zero_lambda_sentinel() -> None:
    """Issue #4 / W5-04: Reject lam_soc=0.0 without explicit soc_mode and reject NaN/inf lam_soc."""
    with pytest.raises(ValueError, match="soc_projector_charge_denom"):
        compute_fourth_order_fock_exchange("z", U=3.0, J_H=0.48, t2=0.16, lam_soc=0.0)
    with pytest.raises(ValueError, match="strictly positive"):
        compute_fourth_order_fock_exchange(
            "z", U=3.0, J_H=0.48, t2=0.16, soc_mode="finite_soc_full66", lam_soc=-0.1
        )
    with pytest.raises(ValueError, match="omits SOC"):
        compute_fourth_order_fock_exchange(
            "z",
            U=3.0,
            J_H=0.48,
            t2=0.16,
            soc_mode="soc_projector_charge_denom",
            lam_soc=0.15,
        )
    for bad_lam in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="finite"):
            compute_fourth_order_fock_exchange(
                "z", U=3.0, J_H=0.48, t2=0.16, soc_mode="finite_soc_full66", lam_soc=bad_lam
            )
        with pytest.raises(ValueError, match="finite"):
            compute_fourth_order_fock_exchange(
                "z",
                U=3.0,
                J_H=0.48,
                t2=0.16,
                soc_mode="soc_projector_charge_denom",
                lam_soc=bad_lam,
            )


def test_fourth_order_exact_analytical_hubbard_limit() -> None:
    # Check exact O(t1^2/U) and O(t1^4/U^3) scaling ratios in SOC-projector / charge-denominator mode
    u_val, t1_val = 4.0, 0.2
    res_a = compute_fourth_order_fock_exchange(
        "z", U=u_val, J_H=0.0, t2=0.0, soc_mode="soc_projector_charge_denom", t1=t1_val
    )
    res_b = compute_fourth_order_fock_exchange(
        "z", U=u_val, J_H=0.0, t2=0.0, soc_mode="soc_projector_charge_denom", t1=0.5 * t1_val
    )
    assert abs(res_a.J2 / res_b.J2 - 4.0) < 1e-12
    assert abs(res_a.J4 / res_b.J4 - 16.0) < 1e-12
    assert res_a.richardson_bdl_max_diff < 5e-10


def test_fourth_order_exchange_c3_bond_covariance() -> None:
    res_x = compute_fourth_order_fock_exchange(
        "x",
        U=3.5,
        J_H=0.5,
        t2=0.20,
        soc_mode="finite_soc_full66",
        lam_soc=0.3,
        t1=0.04,
        t3=-0.14,
        t4=-0.015,
    )
    res_y = compute_fourth_order_fock_exchange(
        "y",
        U=3.5,
        J_H=0.5,
        t2=0.20,
        soc_mode="finite_soc_full66",
        lam_soc=0.3,
        t1=0.04,
        t3=-0.14,
        t4=-0.015,
    )
    res_z = compute_fourth_order_fock_exchange(
        "z",
        U=3.5,
        J_H=0.5,
        t2=0.20,
        soc_mode="finite_soc_full66",
        lam_soc=0.3,
        t1=0.04,
        t3=-0.14,
        t4=-0.015,
    )
    for field in ("J4", "K4", "Gamma4", "Gamma_prime4", "J_total", "K_total"):
        vx = getattr(res_x, field)
        vy = getattr(res_y, field)
        vz = getattr(res_z, field)
        assert abs(vx - vz) < 1e-12
        assert abs(vy - vz) < 1e-12


def test_six_site_hexagon_ring_exchange_matches_bdl_peierls_oracle() -> None:
    res = compute_hexagon_ring_exchange(u_eff=3.0, t_iso=0.18, t_kitaev=0.09)
    # At default probe scale bdl_scale=0.08, the ~1e-7..5.19e-7 residual is dominated by finite-step
    # Richardson extrapolation error (halving bdl_scale 0.08 -> 0.04 reduces the RuCl3-scale residual
    # from 5.19e-7 to 9.83e-9), not a float64 conditioning floor.
    assert res.resolvent_vs_bdl_max_diff < 2e-7
    assert res.ring_frobenius_norm > 0.0
    assert np.isfinite(res.k_ring_wp)
    assert res.wp_axes == "yzxyzx"
    assert res.parseval_residual <= 1e-20
    # Scaling check: doubling hopping amplitude scales 6th-order ring norm by 2^6 = 64
    res_half = compute_hexagon_ring_exchange(u_eff=3.0, t_iso=0.09, t_kitaev=0.045)
    assert res.ring_frobenius_norm / res_half.ring_frobenius_norm == pytest.approx(64.0, rel=1e-12)


def test_hexagon_wp_commutes_with_all_six_kitaev_bonds_and_normalization() -> None:
    """Issue #8: Outward axes (y,z,x,y,z,x) commute with all 6 Kitaev bonds; legacy (x,y,z,x,y,z) anticommutes."""
    wp_true, bond_ops = build_hexagon_plaquette_operators(wp_axes=HEXAGON_WP_OUTWARD_AXES)
    wp_wrong, _ = build_hexagon_plaquette_operators(wp_axes=HEXAGON_BOND_AXES)

    assert len(bond_ops) == 6
    assert abs(np.trace(wp_true @ wp_true) - 64.0) < 1e-14
    assert float(np.linalg.norm(wp_true @ wp_true - np.eye(64))) < 1e-14

    for bond_op in bond_ops:
        assert float(np.linalg.norm(wp_true @ bond_op - bond_op @ wp_true)) < 1e-14
        # Legacy buggy xyzxyz strictly anticommutes with every bond: ||[W_wrong, B_e]||_F = ||2 W_wrong B_e||_F = 2 * sqrt(64) = 16
        assert float(np.linalg.norm(wp_wrong @ bond_op - bond_op @ wp_wrong)) == pytest.approx(
            16.0, abs=1e-12
        )
        assert float(np.linalg.norm(wp_wrong @ bond_op + bond_op @ wp_wrong)) < 1e-14


@pytest.mark.parametrize(
    ("u_eff", "t_iso", "t_kitaev", "expected_yzxyzx", "legacy_xyzxyz", "expected_wp_frac"),
    [
        (2.0, 0.10, 0.16, -3.3569235e-6, +1.27710765e-5, 1.230e-4),
        (2.5, 0.15, 0.20, -2.36124e-6, +3.247524e-5, 1.936e-5),
    ],
)
def test_hexagon_ring_4096_pauli_decomposition_and_both_nonzero_regression(
    u_eff: float,
    t_iso: float,
    t_kitaev: float,
    expected_yzxyzx: float,
    legacy_xyzxyz: float,
    expected_wp_frac: float,
) -> None:
    """Issue #8: Full 4^6=4096 Pauli decomposition, Parseval <= 1e-20, and both-nonzero (t_iso, t_kitaev) check."""
    res = compute_hexagon_ring_exchange(u_eff=u_eff, t_iso=t_iso, t_kitaev=t_kitaev)
    decomp = decompose_6qubit_pauli_operator(res.heff_ring, res.bits_map)

    assert decomp.coeffs.shape == (4, 4, 4, 4, 4, 4)
    assert decomp.parseval_residual <= 1e-20
    assert res.parseval_residual <= 1e-20
    assert res.nonzero_pauli_count == 2080
    assert res.weight6_frobenius_fraction > 0.979

    c_true = decomp.coeff("YZXYZX")
    c_wrong = decomp.coeff("XYZXYZ")
    assert abs(res.k_ring_wp - c_true) < 1e-18
    assert abs(c_true - expected_yzxyzx) < 1e-12
    assert abs(c_wrong - legacy_xyzxyz) < 1e-12
    # Opposite sign and strictly smaller magnitude than the legacy anticommuting xyzxyz projection
    assert c_true * c_wrong < 0.0
    assert abs(c_wrong) > 3.5 * abs(c_true)
    assert res.wp_frobenius_fraction == pytest.approx(expected_wp_frac, rel=1e-2)
    # W_p is a tiny fraction (< 0.02%) of the full 2080-term winding operator
    assert res.wp_residual_frobenius_norm > 0.999 * res.ring_frobenius_norm


def test_hexagon_ring_pure_limit_cyclic_degeneracy_vs_mixed_asymmetry() -> None:
    """Explain why pure t_iso=0 or pure t_kitaev=0 hid the xyzxyz/yzxyzx bug via cyclic symmetry."""
    res_iso = compute_hexagon_ring_exchange(u_eff=2.0, t_iso=0.10, t_kitaev=0.0)
    d_iso = decompose_6qubit_pauli_operator(res_iso.heff_ring, res_iso.bits_map)
    assert abs(d_iso.coeff("YZXYZX") - d_iso.coeff("XYZXYZ")) < 1e-18
    assert d_iso.parseval_residual <= 1e-20

    res_k = compute_hexagon_ring_exchange(u_eff=2.0, t_iso=0.0, t_kitaev=0.16)
    d_k = decompose_6qubit_pauli_operator(res_k.heff_ring, res_k.bits_map)
    assert abs(d_k.coeff("YZXYZX") - d_k.coeff("XYZXYZ")) < 1e-18
    assert d_k.parseval_residual <= 1e-20

    res_mix = compute_hexagon_ring_exchange(u_eff=2.0, t_iso=0.10, t_kitaev=0.16)
    d_mix = decompose_6qubit_pauli_operator(res_mix.heff_ring, res_mix.bits_map)
    assert d_mix.coeff("YZXYZX") < 0.0 < d_mix.coeff("XYZXYZ")
