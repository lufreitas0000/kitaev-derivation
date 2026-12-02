"""Tests for KD-06 (Issue #7): physical-hopping g in [0, 1] perturbative validity & truncation errors."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest
import sympy as sp

from kitaev_derivation.domain.cluster_graph import LITERATURE_PRESETS, build_nn_nnn_triangle
from kitaev_derivation.domain.conventions import SocMode
from kitaev_derivation.services.biased_bond_exchange import derive_biased_bond_exchange_symbolic
from kitaev_derivation.services.perturbative_validity import (
    PerturbativeDomainError,
    compute_bond_scale_diagnostics,
    compute_hubbard_dimer_analytic_control,
    factor_symbolic_bond_exchange_channels,
    scan_bond_perturbative_validity,
    scan_three_site_charge_validity,
    weighted_asymptotic_bond_series,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_exporter() -> ModuleType:
    script_path = REPO_ROOT / "scripts" / "export_perturbative_validity.py"
    spec = importlib.util.spec_from_file_location("kd_export_pv", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_hubbard_dimer_analytic_control_and_branch_point_radius() -> None:
    """Verify exact BDL alignment against analytic Hubbard dimer and distinguish R_BDL from R_exact."""
    ctrl = compute_hubbard_dimer_analytic_control(U=4.0, t=0.2, g=1.0)
    assert ctrl.bdl_vs_analytic_diff < 1e-13
    assert ctrl.j_2 == pytest.approx(0.04, abs=1e-15)
    assert ctrl.j_4 == pytest.approx(-4.0e-4, abs=1e-15)
    # Complex branch points g = +-i U / (4|t|) = +-5i fix R_exact = 5.0; BDL bound is 8x more conservative
    assert ctrl.exact_convergence_radius == pytest.approx(5.0, abs=1e-14)
    assert ctrl.bdl_sufficient_radius == pytest.approx(0.625, abs=1e-14)
    assert ctrl.bdl_sufficient_radius < ctrl.exact_convergence_radius


def test_scale_diagnostics_and_domain_warnings() -> None:
    """Verify signed/sorted scales, charge/SOC indicators, BDL radii, and degeneracy warnings."""
    d_ru = compute_bond_scale_diagnostics(
        "z",
        U=3.0,
        J_H=0.48,
        t2=0.16,
        soc_mode="finite_soc_full66",
        lam_soc=0.15,
        t1=0.05,
        t3=-0.19,
        t4=-0.02,
    )
    assert d_ru.signed_parameters["t3"] == pytest.approx(-0.19)
    assert d_ru.sorted_abs_scales[0][0] == "U"
    assert d_ru.neutral_soc_gap == pytest.approx(0.225, abs=1e-14)
    assert d_ru.bdl_sufficient_radius == pytest.approx(0.03317, rel=1e-3)
    assert d_ru.soc_indicator_t2_over_ch_soc is not None
    assert d_ru.soc_indicator_t2_over_ch_soc > 0.05
    assert any("OUTSIDE_BDL_SUFFICIENT_BOUND" in w for w in d_ru.warnings)

    # Near-Hund degeneracy warning (U - 3 J_H)/U < 0.2 and bias-near-charge-gap warning
    d_warn = compute_bond_scale_diagnostics(
        "z",
        U=3.0,
        J_H=0.85,
        t2=0.10,
        delta=0.30,
        soc_mode="soc_projector_charge_denom",
    )
    assert any("NEAR_HUND_DEGENERACY" in w for w in d_warn.warnings)
    assert any("BIAS_NEAR_CHARGE_GAP" in w for w in d_warn.warnings)
    assert any("SOC_PROJECTOR_APPROX" in w for w in d_warn.warnings)

    # Small-SOC intruder risk warning
    d_small_soc = compute_bond_scale_diagnostics(
        "z",
        U=3.0,
        J_H=0.48,
        t2=0.16,
        soc_mode="finite_soc_full66",
        lam_soc=0.02,
        t1=0.05,
        t3=-0.19,
        t4=-0.02,
    )
    assert any("SMALL_SOC_INTRUDER_RISK" in w for w in d_small_soc.warnings)


@pytest.mark.parametrize(
    (
        "soc_mode",
        "U",
        "J_H",
        "lam_soc",
        "t1",
        "t2",
        "t3",
        "t4",
        "expected_r_bdl",
        "expected_err2_pct",
        "expected_err24_pct",
    ),
    [
        (
            "soc_projector_charge_denom",
            3.0,
            0.48,
            None,
            0.05,
            0.16,
            -0.19,
            -0.02,
            0.38420,
            5.7691,
            0.38736,
        ),
        ("finite_soc_full66", 3.0, 0.48, 0.15, 0.05, 0.16, -0.19, -0.02, 0.03317, 21.5758, 2.04019),
        (
            "soc_projector_charge_denom",
            2.0,
            0.30,
            None,
            0.05,
            0.25,
            -0.20,
            -0.01,
            0.20201,
            21.2096,
            5.28787,
        ),
        ("finite_soc_full66", 2.0, 0.30, 0.40, 0.05, 0.25, -0.20, -0.01, 0.06242, 17.9931, 2.16529),
    ],
)
def test_issue7_material_bond_g1_benchmarks_and_residual_scaling(
    soc_mode: SocMode,
    U: float,
    J_H: float,
    lam_soc: float | None,
    t1: float,
    t2: float,
    t3: float,
    t4: float,
    expected_r_bdl: float,
    expected_err2_pct: float,
    expected_err24_pct: float,
) -> None:
    """Reproduce Issue #7 finite-SOC & SOC-projector RuCl3/Na2IrO3 g=1 benchmarks and R2~g^4, R4~g^6."""
    scan = scan_bond_perturbative_validity(
        "z", U, J_H, t2, soc_mode=soc_mode, lam_soc=lam_soc, t1=t1, t3=t3, t4=t4, strict=True
    )
    assert scan.all_points_valid
    assert scan.scales.bdl_sufficient_radius == pytest.approx(expected_r_bdl, rel=2e-3)

    pt1 = scan.point_at(1.0)
    assert pt1.track.polar_vs_gram_invsqrt_diff < 1e-12
    assert pt1.dn_neutrality_residual < 1e-14
    assert pt1.centered_rel_err_2 * 100.0 == pytest.approx(expected_err2_pct, rel=1e-3)
    assert pt1.centered_rel_err_24 * 100.0 == pytest.approx(expected_err24_pct, rel=1e-3)

    # Verify residual scaling R_2(g) ~ g^4 and R_4(g) ~ g^6 over (0.05, 0.1) and (0.1, 0.2)
    assert len(scan.r2_scaling_exponents) == 2
    assert len(scan.r4_scaling_exponents) == 2
    for _, _, slope2 in scan.r2_scaling_exponents:
        assert slope2 == pytest.approx(4.0, abs=0.05)
    for _, _, slope4 in scan.r4_scaling_exponents:
        assert slope4 == pytest.approx(6.0, abs=0.05)


def test_issue7_rucl3_k_cancellation_and_na2iro3_j_sign_flip() -> None:
    """Verify near-cancelling RuCl3 K shift (-0.616 vs -0.312 meV) and Na2IrO3 J sign flip."""
    ru = scan_bond_perturbative_validity(
        "z",
        3.0,
        0.48,
        0.16,
        soc_mode="finite_soc_full66",
        lam_soc=0.15,
        t1=0.05,
        t3=-0.19,
        t4=-0.02,
    )
    k_ru = ru.point_at(1.0).couplings["K"]
    assert k_ru.val_2 * 1e3 == pytest.approx(-1.588127, abs=2e-4)
    assert k_ru.val_24 * 1e3 == pytest.approx(-0.616339, abs=2e-4)
    assert k_ru.val_exact * 1e3 == pytest.approx(-0.312413, abs=2e-4)
    # Whole-matrix error is ~2.04% yet individual K relative error is ~97.28%!
    assert k_ru.rel_err_24 > 0.95
    assert k_ru.abs_err_24 * 1e3 == pytest.approx(0.303926, abs=2e-4)

    na = scan_bond_perturbative_validity(
        "z",
        2.0,
        0.30,
        0.25,
        soc_mode="finite_soc_full66",
        lam_soc=0.40,
        t1=0.05,
        t3=-0.20,
        t4=-0.01,
    )
    j_na = na.point_at(1.0).couplings["J"]
    assert j_na.val_2 * 1e3 == pytest.approx(+0.139730, abs=2e-4)
    assert j_na.val_24 * 1e3 == pytest.approx(-1.647187, abs=2e-4)
    assert j_na.val_exact * 1e3 == pytest.approx(-1.493824, abs=2e-4)
    assert j_na.sign_changed_2_to_exact
    assert j_na.sign_changed_2_to_24


def test_small_soc_intruder_counterexample_fails_closed() -> None:
    """Issue #7 regression: lam_soc=0.02 eV intruder breaks polar map and fails closed (never silent)."""
    scan = scan_bond_perturbative_validity(
        "z",
        U=3.0,
        J_H=0.48,
        t2=0.16,
        soc_mode="finite_soc_full66",
        lam_soc=0.02,
        t1=0.05,
        t3=-0.19,
        t4=-0.02,
        strict=False,
    )
    assert not scan.all_points_valid
    assert scan.first_invalid_g is not None and scan.first_invalid_g <= 0.75

    pt1 = scan.point_at(1.0)
    assert not pt1.track.subspace_valid
    assert pt1.track.domain_status == "singular_overlap"
    assert pt1.track.max_overlap_ranks == (0, 1, 3, 4)
    assert not pt1.track.max_overlap_agrees_with_lowest
    assert pt1.track.sigma_min_p0 < 1e-12
    assert pt1.track.spectral_gap * 1e3 == pytest.approx(2.20764, abs=5e-3)
    assert pt1.track.max_overlap_eval_mismatch * 1e3 == pytest.approx(17.2904, abs=5e-3)

    # Strict mode must raise PerturbativeDomainError instead of returning a bogus effective matrix
    with pytest.raises(PerturbativeDomainError, match="Retained subspace broke down"):
        scan_bond_perturbative_validity(
            "z",
            U=3.0,
            J_H=0.48,
            t2=0.16,
            soc_mode="finite_soc_full66",
            lam_soc=0.02,
            t1=0.05,
            t3=-0.19,
            t4=-0.02,
            strict=True,
        )


def test_biased_bond_and_816state_three_site_charge_density_truncation() -> None:
    """Verify biased-bond O(g^4) and 816-state 3-site O(g^4) open-wedge vs O(g^5) odd-t2' truncation."""
    # 1. Biased bond O(t^2) dressed charge density residual scales as O(g^4)
    bscan = scan_bond_perturbative_validity(
        "z",
        U=2.6,
        J_H=0.30,
        t2=0.160,
        delta=0.30,
        soc_mode="soc_projector_charge_denom",
        t1=0.013,
        t3=-0.033,
        t4=-0.020,
        strict=True,
    )
    assert bscan.all_points_valid
    assert len(bscan.dn2_scaling_exponents) == 2
    for _, _, slope_dn in bscan.dn2_scaling_exponents:
        assert slope_dn == pytest.approx(4.0, abs=0.05)
    pt1_b = bscan.point_at(1.0)
    assert pt1_b.dn_neutrality_residual < 1e-14
    assert 0.0 < pt1_b.dn_i_rel_err_2 < 0.10

    # 2. 816-state 3-site NN-NNN triangle (Freitas et al. 2024 Fig. 4, SOC-projector mode)
    p = LITERATURE_PRESETS["freitas_2024_fig4"]
    tri = build_nn_nnn_triangle(
        nnn_bond="z",
        orientation=1,
        t1=p["t1"],
        t2=p["t2"],
        t3=p["t3"],
        t4=p["t4"],
        t2_prime=p["t2_prime"],
    )
    tscan = scan_three_site_charge_validity(
        tri, p["U"], p["J_H"], soc_mode="soc_projector_charge_denom", strict=True
    )
    assert tscan.all_points_valid
    pt1_t = tscan.point_at(1.0)
    assert pt1_t.dn_neutrality_residual < 1e-14
    assert pt1_t.track.polar_vs_gram_invsqrt_diff < 1e-12
    assert tscan.wedge_t2p0_apex_norm_g1 is not None and tscan.wedge_t2p0_apex_norm_g1 > 1e-4
    # Unfiltered isolated triangle has O(g^4) open-wedge error (~79%); odd-in-t2' isolates O(g^5) (~27.9%)
    assert pt1_t.dn_apex_rel_err_23 == pytest.approx(0.7901, rel=1e-2)
    assert pt1_t.dn_apex_odd_rel_err_3 is not None
    assert pt1_t.dn_apex_odd_rel_err_3 == pytest.approx(0.2793, rel=1e-2)
    for _, _, s4 in tscan.dn23_scaling_exponents:
        assert s4 == pytest.approx(4.0, abs=0.05)
    for _, _, s5 in tscan.dn_odd_scaling_exponents:
        assert s5 == pytest.approx(5.0, abs=0.05)


def test_factored_symbolic_monomials_and_weighted_asymptotics() -> None:
    """Verify factored symbolic channels reproduce exact biased-bond exchange & weighted series."""
    U, J_H, delta, t1, t2, t3, t4, eps = sp.symbols("U J_H delta t1 t2 t3 t4 eps", real=True)
    monomials, resolvents = factor_symbolic_bond_exchange_channels("z", convention="spin_12")
    ref = derive_biased_bond_exchange_symbolic(
        "z",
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
    for key in ("scalar_id", "J", "K", "Gamma", "Gamma_prime"):
        rebuilt = sum(monomials[l_k][key] * r_l for l_k, r_l in resolvents.items())
        assert sp.cancel(rebuilt - ref[key]) == 0
        # Hopping monomials must be strictly independent of U, J_H, delta
        for l_k in resolvents:
            assert monomials[l_k][key].free_symbols.isdisjoint({U, J_H, delta})

    # Weighted asymptotic power counting: t2 ~ eps^1, t1,t3 ~ eps^2, t4 ~ eps^3
    series = weighted_asymptotic_bond_series(
        "z",
        {
            "t2": (sp.Symbol("c2"), 1),
            "t1": (sp.Symbol("c1"), 2),
            "t3": (sp.Symbol("c3"), 2),
            "t4": (sp.Symbol("c4"), 3),
        },
        max_order=4,
    )
    # Leading K is O(eps^2), leading Gamma is O(eps^3), leading Gamma' is O(eps^4)
    assert sp.Poly(series["K"], eps).degree() == 4
    assert sp.expand(series["Gamma"].subs(eps, 0)) == 0
    assert sp.cancel(sp.diff(series["Gamma"], eps, 2).subs(eps, 0)) == 0
    assert sp.cancel(sp.diff(series["Gamma"], eps, 3).subs(eps, 0)) != 0
    assert sp.cancel(sp.diff(series["Gamma_prime"], eps, 3).subs(eps, 0)) == 0
    assert sp.cancel(sp.diff(series["Gamma_prime"], eps, 4).subs(eps, 0)) != 0


def test_exporter_rule08_atomic_gate_and_clean_sidecar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify exporter Rule 08 headers, SHA-256 sidecar parity, and fail-closed abort before write."""
    exp = _load_exporter()
    monkeypatch.setattr(exp, "BOND_SCAN_CASES", exp.BOND_SCAN_CASES[:1])
    monkeypatch.setattr(exp, "TRIANGLE_SCAN_CASES", exp.TRIANGLE_SCAN_CASES[:1])

    digests = exp.generate_perturbative_validity_export(
        output_root=tmp_path, g_grid=(0.0, 0.05, 0.1, 0.2, 1.0)
    )
    assert len(digests) == 1
    rel_str, sha_hex = next(iter(digests.items()))
    dat_path = tmp_path / rel_str
    assert hashlib.sha256(dat_path.read_bytes()).hexdigest() == sha_hex
    meta = json.loads(dat_path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["sha256"] == sha_hex
    assert meta["conventions_tag"] == "conventions-v3.0"
    assert meta["invariants_verified"]["small_soc_intruder_flagged_fail_closed"] is True
    assert meta["small_soc_counterexample"]["g1_max_overlap_ranks"] == [0, 1, 3, 4]

    # Fail-closed abort: injecting the small-SOC intruder into BOND_SCAN_CASES must leave existing file untouched
    prior_bytes = dat_path.read_bytes()
    monkeypatch.setattr(
        exp,
        "BOND_SCAN_CASES",
        (
            (
                "injected_intruder",
                "finite_soc_full66",
                3.0,
                0.48,
                0.02,
                0.05,
                0.16,
                -0.19,
                -0.02,
                0.0,
            ),
        ),
    )
    with pytest.raises(ValueError, match="Rule 08 invariant failed"):
        exp.generate_perturbative_validity_export(
            output_root=tmp_path, g_grid=(0.0, 0.05, 0.1, 0.2, 1.0)
        )
    assert dat_path.read_bytes() == prior_bytes
