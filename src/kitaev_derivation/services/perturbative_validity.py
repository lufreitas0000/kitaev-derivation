"""Physical-hopping g in [0, 1] perturbative validity, scale diagnostics, and adiabatic BDL scans.

Implements KD-06 (Issue #7): separates small-g Taylor coefficient verification from finite-hopping
truncation accuracy and rigorous convergence guarantees (Bravyi, DiVincenzo & Loss, Ann. Phys.
326, 2793-2826, 2011, Lemma 3.4).

Core capabilities:
  1. Dimensionless scale diagnostics (`compute_bond_scale_diagnostics`, 3-site cluster scales):
     charge indicator t/Delta_ch, SOC indicator t^2/(Delta_ch Delta_SOC), conservative degenerate-P0
     BDL sufficient radius R_BDL = Delta / (16 ||V||_2), and explicit domain/degeneracy warnings.
  2. Adiabatic continuation scans of H(g) = H_0 + g V through g = 1 (`scan_bond_perturbative_validity`,
     `scan_three_site_charge_validity`) checking 4th/5th (or 8th/9th) spectral gap, bare-P0 overlap
     singular value sigma_min(P_0 P(g)), step-to-step overlap, and fail-closed intruder detection.
  3. Same-gauge canonical BDL comparison against H_2(g), H_2(g) + H_4(g), and dressed charge
     density delta bar_N_i^(2/3)(g) on both 66-state bonds and 816-state NN-NNN triangles.
"""

from __future__ import annotations

import math

import numpy as np
import sympy as sp
from sympy import Symbol

from kitaev_derivation.domain.cluster_graph import ClusterGraph, OrientedLink
from kitaev_derivation.domain.conventions import SocMode, validate_soc_mode
from kitaev_derivation.services.biased_bond_exchange import (
    _extract_full_tensor_num,
    build_biased_bond_fock_operators,
)
from kitaev_derivation.services.charge_density import (
    CarrierKind,
    _carrier_sign,
    compute_three_site_charge_density_816,
)
from kitaev_derivation.services.three_site_oracle import (
    _P_BASIS_816,
    _Q_CHARGE_MASK_816,
    _three_site_active_partition,
    build_three_site_hopping_816,
    compute_three_site_effective_hamiltonian_816,
    decompose_3qubit_pauli_operator,
    get_three_site_number_operators_816,
)
from kitaev_derivation.services.validity_core import (
    DEFAULT_G_GRID,
    TRACKED_3Q_PAULIS,
    BondValidityPoint,
    BondValidityScanResult,
    ComplexArray,
    CouplingErrorSummary,
    DomainStatus,
    HubbardDimerControlResult,
    PerturbativeDomainError,
    ScaleDiagnostics,
    SubspaceTrackDiagnostics,
    ThreeSiteChargeValidityPoint,
    ThreeSiteChargeValidityScanResult,
    build_scale_diagnostics,
    center_hermitian,
    compute_hubbard_dimer_analytic_control,
    factor_symbolic_bond_exchange_channels,
    log_log_exponents,
    rel_ratio,
    spec_norm,
    track_subspace_at_g,
    validate_g_grid,
    weighted_asymptotic_bond_series,
)

__all__ = [
    "DEFAULT_G_GRID",
    "BondValidityPoint",
    "BondValidityScanResult",
    "CouplingErrorSummary",
    "DomainStatus",
    "HubbardDimerControlResult",
    "PerturbativeDomainError",
    "ScaleDiagnostics",
    "SubspaceTrackDiagnostics",
    "ThreeSiteChargeValidityPoint",
    "ThreeSiteChargeValidityScanResult",
    "compute_bond_scale_diagnostics",
    "compute_hubbard_dimer_analytic_control",
    "factor_symbolic_bond_exchange_channels",
    "scan_bond_perturbative_validity",
    "scan_three_site_charge_validity",
    "weighted_asymptotic_bond_series",
]


def _bond_pq_blocks(
    bond: str,
    U: float,
    J_H: float,
    t2: float,
    delta: float,
    *,
    soc_mode: SocMode,
    lam_soc: float | None,
    t1: float,
    t3: float,
    t4: float,
) -> tuple[
    ComplexArray,
    ComplexArray,
    ComplexArray,
    ComplexArray,
    ComplexArray,
    ComplexArray,
    ComplexArray,
    ComplexArray,
    float,
    float | None,
]:
    """Build exact orthonormal (P_0, Q_act) Hamiltonian and number-operator blocks on 66 states."""
    validated_lam = validate_soc_mode(soc_mode, lam_soc)
    h0, ht, n0, n1, p_basis, active_basis = build_biased_bond_fock_operators(
        bond,
        U,
        J_H,
        t2,
        delta,
        soc_mode=soc_mode,
        lam_soc=validated_lam,
        t1=t1,
        t3=t3,
        t4=t4,
    )
    e0 = float(np.real(np.trace(p_basis.conj().T @ h0 @ p_basis) / 4.0))
    h0_shift = h0 - e0 * np.eye(66, dtype=np.complex128)
    n0_diag = np.real(np.diag(n0))
    n1_diag = np.real(np.diag(n1))
    q_chg_mask = np.isclose(n0_diag, 2.0) | np.isclose(n1_diag, 2.0)
    hq_chg = h0_shift[np.ix_(q_chg_mask, q_chg_mask)]
    min_charge_gap = float(np.min(np.linalg.eigvalsh(0.5 * (hq_chg + hq_chg.conj().T))))

    if soc_mode == "soc_projector_charge_denom":
        q_basis = active_basis[:, 4:]
        neutral_soc_gap: float | None = None
    else:
        comp = np.eye(66, dtype=np.complex128) - p_basis @ p_basis.conj().T
        w_q, v_q = np.linalg.eigh(0.5 * (comp + comp.conj().T))
        q_basis = np.asarray(v_q[:, w_q > 0.5], dtype=np.complex128)
        d5_mask = np.isclose(n0_diag, 1.0) & np.isclose(n1_diag, 1.0)
        h_neut = h0_shift[np.ix_(d5_mask, d5_mask)]
        neutral_soc_gap = float(np.linalg.eigvalsh(0.5 * (h_neut + h_neut.conj().T))[4])

    hq = q_basis.conj().T @ h0_shift @ q_basis
    hq = np.asarray(0.5 * (hq + hq.conj().T), dtype=np.complex128)
    if float(np.min(np.linalg.eigvalsh(hq))) <= 0.0:
        raise ValueError(
            f"Positive excitation-gap domain violated: min_gap={np.min(np.linalg.eigvalsh(hq)):.6g}."
        )
    vpp = np.asarray(p_basis.conj().T @ ht @ p_basis, dtype=np.complex128)
    vpq = np.asarray(p_basis.conj().T @ ht @ q_basis, dtype=np.complex128)
    vqq = np.asarray(q_basis.conj().T @ ht @ q_basis, dtype=np.complex128)
    return p_basis, q_basis, hq, vpp, vpq, vqq, n0, n1, min_charge_gap, neutral_soc_gap


def compute_bond_scale_diagnostics(
    bond: str,
    U: float,
    J_H: float,
    t2: float,
    delta: float = 0.0,
    *,
    soc_mode: SocMode = "finite_soc_full66",
    lam_soc: float | None = None,
    t1: float = 0.0,
    t3: float = 0.0,
    t4: float = 0.0,
) -> ScaleDiagnostics:
    """Compute signed/sorted energy scales, exact gaps, dimensionless ratios, and BDL radius."""
    validated_lam = validate_soc_mode(soc_mode, lam_soc)
    _, _, hq, vpp, vpq, vqq, _, _, min_ch, neut_soc = _bond_pq_blocks(
        bond, U, J_H, t2, delta, soc_mode=soc_mode, lam_soc=validated_lam, t1=t1, t3=t3, t4=t4
    )
    n_q = hq.shape[0]
    v_act = np.zeros((4 + n_q, 4 + n_q), dtype=np.complex128)
    v_act[:4, :4], v_act[:4, 4:], v_act[4:, :4], v_act[4:, 4:] = vpp, vpq, vpq.conj().T, vqq
    v_act = np.asarray(0.5 * (v_act + v_act.conj().T), dtype=np.complex128)
    signed: dict[str, float] = {
        "U": float(U),
        "J_H": float(J_H),
        "t1": float(t1),
        "t2": float(t2),
        "t3": float(t3),
        "t4": float(t4),
        "delta": float(delta),
    }
    if validated_lam is not None:
        signed["lam_soc"] = float(validated_lam)
    directed_gaps = tuple(
        sorted(
            float(g_val)
            for base in (U - 3.0 * J_H, U - J_H, U + 2.0 * J_H)
            for g_val in (base - delta, base + delta)
        )
    )
    return build_scale_diagnostics(
        U=U,
        J_H=J_H,
        soc_mode=soc_mode,
        lam_soc=validated_lam,
        signed_parameters=signed,
        directed_charge_gaps=directed_gaps,
        min_charge_gap=min_ch,
        neutral_soc_gap=neut_soc,
        min_excitation_gap=float(np.min(np.linalg.eigvalsh(hq))),
        t_max=max(abs(t1), abs(t2), abs(t3), abs(t4)),
        v_act=v_act,
        vpq=vpq,
        vqq=vqq,
        max_abs_bias=abs(delta),
    )


def scan_bond_perturbative_validity(
    bond: str,
    U: float,
    J_H: float,
    t2: float,
    delta: float = 0.0,
    *,
    soc_mode: SocMode = "finite_soc_full66",
    lam_soc: float | None = None,
    t1: float = 0.0,
    t3: float = 0.0,
    t4: float = 0.0,
    convention: str = "spin_12",
    g_grid: tuple[float, ...] = DEFAULT_G_GRID,
    substeps_per_interval: int = 4,
    overlap_tol: float = 1e-3,
    strict: bool = False,
) -> BondValidityScanResult:
    """Adiabatically scan H(g) = H_0 + g V across g_grid and benchmark H_2, H_2+H_4, and delta N_i."""
    grid = validate_g_grid(g_grid)
    validated_lam = validate_soc_mode(soc_mode, lam_soc)
    scales = compute_bond_scale_diagnostics(
        bond, U, J_H, t2, delta, soc_mode=soc_mode, lam_soc=validated_lam, t1=t1, t3=t3, t4=t4
    )
    p_basis, q_basis, hq, vpp, vpq, vqq, n0, n1, _, _ = _bond_pq_blocks(
        bond, U, J_H, t2, delta, soc_mode=soc_mode, lam_soc=validated_lam, t1=t1, t3=t3, t4=t4
    )
    vqp, r_q = vpq.conj().T, np.linalg.inv(hq)
    r_q2 = r_q @ r_q

    heff_2 = np.asarray(-vpq @ r_q @ vqp, dtype=np.complex128)
    heff_2 = 0.5 * (heff_2 + heff_2.conj().T)
    w_op, m_op = vpq @ r_q2 @ vqp, vpq @ r_q @ vqp
    heff_4 = np.asarray(
        -vpq @ r_q @ vqq @ r_q @ vqq @ r_q @ vqp + 0.5 * (w_op @ m_op + m_op @ w_op),
        dtype=np.complex128,
    )
    heff_4 = 0.5 * (heff_4 + heff_4.conj().T)

    eye66 = np.eye(66, dtype=np.complex128)
    o0_full, o1_full = n0 - eye66, n1 - eye66
    dn_i_2 = np.asarray(
        vpq @ r_q @ (q_basis.conj().T @ o0_full @ q_basis) @ r_q @ vqp, dtype=np.complex128
    )
    dn_i_2 = 0.5 * (dn_i_2 + dn_i_2.conj().T)

    pq_basis = np.hstack([p_basis, q_basis])
    v_prev = np.zeros((4 + hq.shape[0], 4), dtype=np.complex128)
    v_prev[:4, :4] = np.eye(4, dtype=np.complex128)
    g_prev = 0.0

    points: list[BondValidityPoint] = []
    r2_samples: list[tuple[float, float]] = []
    r4_samples: list[tuple[float, float]] = []
    dn_samples: list[tuple[float, float]] = []
    first_invalid: float | None = None

    for g_val in grid:
        n_sub = max(1, substeps_per_interval) if g_val > g_prev else 1
        diag_final: SubspaceTrackDiagnostics | None = None
        heff_bdl = np.zeros((4, 4), dtype=np.complex128)
        u_act = np.zeros((4 + hq.shape[0], 4), dtype=np.complex128)
        sub_crossed = False
        for step_idx in range(1, n_sub + 1):
            g_cur = g_prev + (g_val - g_prev) * (step_idx / n_sub)
            diag_step, heff_step, u_step, sub_vecs = track_subspace_at_g(
                hq, vpp, vpq, vqq, 4, g_cur, v_prev, overlap_tol=overlap_tol
            )
            if not diag_step.subspace_valid:
                sub_crossed = True
            v_prev, diag_final, heff_bdl, u_act = sub_vecs, diag_step, heff_step, u_step
        assert diag_final is not None
        if sub_crossed and diag_final.subspace_valid:
            diag_final = SubspaceTrackDiagnostics(
                g=diag_final.g,
                spectral_gap=diag_final.spectral_gap,
                sigma_min_p0=diag_final.sigma_min_p0,
                sigma_min_step=diag_final.sigma_min_step,
                projector_distance=diag_final.projector_distance,
                max_overlap_ranks=diag_final.max_overlap_ranks,
                max_overlap_agrees_with_lowest=diag_final.max_overlap_agrees_with_lowest,
                max_overlap_eval_mismatch=diag_final.max_overlap_eval_mismatch,
                polar_vs_gram_invsqrt_diff=diag_final.polar_vs_gram_invsqrt_diff,
                subspace_valid=False,
                domain_status="level_crossing_or_intruder",
                failure_reason=f"Intermediate crossing detected on ({g_prev:.4g}, {g_val:.4g}].",
            )
        g_prev = g_val

        if not diag_final.subspace_valid:
            if first_invalid is None:
                first_invalid = g_val
            if strict:
                raise PerturbativeDomainError(
                    f"Retained subspace broke down at g={g_val:.4g} ({diag_final.domain_status}): "
                    f"{diag_final.failure_reason}"
                )

        h2_g = (g_val**2) * heff_2
        h24_g = h2_g + (g_val**4) * heff_4
        dn2_g = (g_val**2) * dn_i_2
        c2, c24 = center_hermitian(h2_g), center_hermitian(h24_g)
        j2, k2, g2_c, gp2, _, _, _, sc2, _ = _extract_full_tensor_num(h2_g, bond, convention)
        j24, k24, g24_c, gp24, _, _, _, sc24, _ = _extract_full_tensor_num(h24_g, bond, convention)

        if np.all(np.isfinite(heff_bdl)):
            c_ex = center_hermitian(heff_bdl)
            c_norm = spec_norm(c_ex)
            err2, err24 = spec_norm(c_ex - c2), spec_norm(c_ex - c24)
            u_err2, u_err24 = spec_norm(heff_bdl - h2_g), spec_norm(heff_bdl - h24_g)
            ev_ex = np.linalg.eigvalsh(c_ex)
            spec_err2 = float(np.max(np.abs(ev_ex - np.linalg.eigvalsh(c2))))
            spec_err24 = float(np.max(np.abs(ev_ex - np.linalg.eigvalsh(c24))))
            jex, kex, gex, gpex, _, _, _, scex, _ = _extract_full_tensor_num(
                heff_bdl, bond, convention
            )
            u_full = pq_basis @ u_act
            dn_i_bdl = np.asarray(u_full.conj().T @ o0_full @ u_full, dtype=np.complex128)
            dn_j_bdl = np.asarray(u_full.conj().T @ o1_full @ u_full, dtype=np.complex128)
            dn_i_bdl = 0.5 * (dn_i_bdl + dn_i_bdl.conj().T)
            dn_j_bdl = 0.5 * (dn_j_bdl + dn_j_bdl.conj().T)
            dn_err2 = spec_norm(dn_i_bdl - dn2_g)
            dn_rel2 = rel_ratio(dn_err2, spec_norm(dn_i_bdl))
            dn_neut = float(np.max(np.abs(dn_i_bdl + dn_j_bdl)))
        else:
            c_norm = err2 = err24 = u_err2 = u_err24 = spec_err2 = spec_err24 = float("nan")
            jex = kex = gex = gpex = scex = float("nan")
            dn_i_bdl = np.full((4, 4), np.nan + 0.0j, dtype=np.complex128)
            dn_err2 = dn_rel2 = dn_neut = float("nan")

        couplings: dict[str, CouplingErrorSummary] = {}
        for cname, v2, v24, vex in (
            ("J", j2, j24, jex),
            ("K", k2, k24, kex),
            ("Gamma", g2_c, g24_c, gex),
            ("Gamma_prime", gp2, gp24, gpex),
        ):
            ae2 = abs(vex - v2) if math.isfinite(vex) else float("nan")
            ae24 = abs(vex - v24) if math.isfinite(vex) else float("nan")
            couplings[cname] = CouplingErrorSummary(
                name=cname,
                val_2=v2,
                val_24=v24,
                val_exact=vex,
                abs_err_2=ae2,
                rel_err_2=rel_ratio(ae2, vex),
                abs_err_24=ae24,
                rel_err_24=rel_ratio(ae24, vex),
                sign_changed_2_to_exact=(math.isfinite(vex) and v2 * vex < 0.0),
                sign_changed_2_to_24=(v2 * v24 < 0.0),
            )

        if diag_final.subspace_valid and g_val > 0.0:
            r2_samples.append((g_val, err2))
            r4_samples.append((g_val, err24))
            if abs(delta) > 0.0:
                dn_samples.append((g_val, dn_err2))

        points.append(
            BondValidityPoint(
                g=g_val,
                track=diag_final,
                heff_bdl_shift=heff_bdl,
                centered_norm_exact=c_norm,
                centered_err_2=err2,
                centered_rel_err_2=rel_ratio(err2, c_norm),
                centered_err_24=err24,
                centered_rel_err_24=rel_ratio(err24, c_norm),
                uncentered_err_2=u_err2,
                uncentered_err_24=u_err24,
                centered_spectrum_err_2=spec_err2,
                centered_spectrum_err_24=spec_err24,
                couplings=couplings,
                scalar_id_exact=scex,
                scalar_id_2=sc2,
                scalar_id_24=sc24,
                dn_i_bdl_4x4=dn_i_bdl,
                dn_i_err_2=dn_err2,
                dn_i_rel_err_2=dn_rel2,
                dn_neutrality_residual=dn_neut,
            )
        )

    return BondValidityScanResult(
        bond=bond,
        convention=convention,
        delta=float(delta),
        scales=scales,
        points=tuple(points),
        all_points_valid=(first_invalid is None),
        first_invalid_g=first_invalid,
        r2_scaling_exponents=log_log_exponents(r2_samples),
        r4_scaling_exponents=log_log_exponents(r4_samples),
        dn2_scaling_exponents=log_log_exponents(dn_samples) if abs(delta) > 0.0 else (),
        heff_2=heff_2,
        heff_4=heff_4,
        dn_i_2=dn_i_2,
    )


def _scale_cluster_nnn_links(cluster: ClusterGraph, factor: float) -> ClusterGraph:
    """Return a copy of `cluster` with all `is_nnn=True` hopping matrices multiplied by `factor`."""
    new_links = tuple(
        OrientedLink(
            to_site=lk.to_site,
            from_site=lk.from_site,
            bond_type=lk.bond_type,
            is_nnn=lk.is_nnn,
            hopping_matrix=(
                sp.sympify(factor) * lk.hopping_matrix if lk.is_nnn else lk.hopping_matrix
            ),
        )
        for lk in cluster.links
    )
    return ClusterGraph(
        sites=cluster.sites, links=new_links, site_potentials=cluster.site_potentials
    )


def _three_site_bdl_density_at_g(
    hq: ComplexArray,
    vpp: ComplexArray,
    vpq: ComplexArray,
    vqq: ComplexArray,
    pq_basis: ComplexArray,
    o_full_by_site: tuple[ComplexArray, ComplexArray, ComplexArray],
    g: float,
    v_prev: ComplexArray,
    *,
    overlap_tol: float = 1e-3,
) -> tuple[
    SubspaceTrackDiagnostics,
    ComplexArray,
    tuple[ComplexArray, ComplexArray, ComplexArray],
    ComplexArray,
]:
    diag, heff_shift, u_act, sub_vecs = track_subspace_at_g(
        hq, vpp, vpq, vqq, 8, g, v_prev, overlap_tol=overlap_tol
    )
    if np.all(np.isfinite(heff_shift)):
        u_full = pq_basis @ u_act
        dns = [
            np.asarray(
                0.5 * ((m := u_full.conj().T @ o_full_by_site[s] @ u_full) + m.conj().T),
                dtype=np.complex128,
            )
            for s in range(3)
        ]
        return diag, heff_shift, (dns[0], dns[1], dns[2]), sub_vecs
    nan8 = np.full((8, 8), np.nan + 0.0j, dtype=np.complex128)
    return diag, heff_shift, (nan8, nan8, nan8), sub_vecs


def scan_three_site_charge_validity(
    cluster: ClusterGraph,
    U: float,
    J_H: float,
    *,
    apex_site: str | None = None,
    subs: dict[Symbol, float] | None = None,
    soc_mode: SocMode = "soc_projector_charge_denom",
    lam_soc: float | None = None,
    carrier: CarrierKind = "hole",
    g_grid: tuple[float, ...] = DEFAULT_G_GRID,
    compute_odd_t2p_parity: bool = True,
    overlap_tol: float = 1e-3,
    strict: bool = False,
) -> ThreeSiteChargeValidityScanResult:
    """Adiabatically scan 816-state 3-site H_eff and dressed charge density delta bar_N_i^eff."""
    if cluster.num_sites != 3:
        raise ValueError(f"Expected 3-site ClusterGraph, got {cluster.num_sites} sites.")
    grid = validate_g_grid(g_grid)
    validated_lam = validate_soc_mode(soc_mode, lam_soc)
    sgn = float(_carrier_sign(carrier))
    apex = apex_site if apex_site is not None else cluster.sites[2]
    apex_idx = cluster.site_index(apex)

    pots = cluster.numeric_potentials(subs=subs)
    assert len(pots) == 3
    h0_816, q_basis, hq, e0 = _three_site_active_partition(
        U, J_H, (pots[0], pots[1], pots[2]), soc_mode=soc_mode, lam_soc=validated_lam
    )
    h0_chg = h0_816[np.ix_(_Q_CHARGE_MASK_816, _Q_CHARGE_MASK_816)] - e0 * np.eye(
        int(np.sum(_Q_CHARGE_MASK_816)), dtype=np.complex128
    )
    min_ch = float(np.min(np.linalg.eigvalsh(0.5 * (h0_chg + h0_chg.conj().T))))

    ht = build_three_site_hopping_816(cluster, subs=subs)
    vpp = np.asarray(_P_BASIS_816.conj().T @ ht @ _P_BASIS_816, dtype=np.complex128)
    vpq = np.asarray(_P_BASIS_816.conj().T @ ht @ q_basis, dtype=np.complex128)
    vqq = np.asarray(q_basis.conj().T @ ht @ q_basis, dtype=np.complex128)
    pq_basis = np.hstack([_P_BASIS_816, q_basis])
    v_act = pq_basis.conj().T @ ht @ pq_basis
    v_act = np.asarray(0.5 * (v_act + v_act.conj().T), dtype=np.complex128)

    max_pot_diff = max(abs(pots[a] - pots[b]) for a in range(3) for b in range(3))
    directed_gaps = tuple(
        sorted(
            float(base + pots[a] - pots[b])
            for base in (U - 3.0 * J_H, U - J_H, U + 2.0 * J_H)
            for a in range(3)
            for b in range(3)
            if a != b
        )
    )
    t_max = max(
        float(np.max(np.abs(cluster.numeric_hopping_matrix(lk.to_site, lk.from_site, subs=subs))))
        for lk in cluster.links
    )
    signed = {"U": U, "J_H": J_H, "t_max": t_max, "max_pot_diff": max_pot_diff}
    if validated_lam is not None:
        signed["lam_soc"] = validated_lam
    scales = build_scale_diagnostics(
        U=U,
        J_H=J_H,
        soc_mode=soc_mode,
        lam_soc=validated_lam,
        signed_parameters=signed,
        directed_charge_gaps=directed_gaps,
        min_charge_gap=min_ch,
        neutral_soc_gap=(1.5 * validated_lam) if validated_lam is not None else None,
        min_excitation_gap=float(np.min(np.linalg.eigvalsh(hq))),
        t_max=t_max,
        v_act=v_act,
        vpq=vpq,
        vqq=vqq,
        max_abs_bias=max_pot_diff,
    )

    h_pert = compute_three_site_effective_hamiltonian_816(
        cluster, U, J_H, subs=subs, soc_mode=soc_mode, lam_soc=validated_lam
    )
    dn_pert = compute_three_site_charge_density_816(
        cluster, U, J_H, subs=subs, soc_mode=soc_mode, lam_soc=validated_lam, carrier=carrier
    )

    n_ops = get_three_site_number_operators_816()
    eye816 = np.eye(816, dtype=np.complex128)
    o_full_by_site = (
        np.asarray(sgn * (n_ops[0].toarray() - eye816), dtype=np.complex128),
        np.asarray(sgn * (n_ops[1].toarray() - eye816), dtype=np.complex128),
        np.asarray(sgn * (n_ops[2].toarray() - eye816), dtype=np.complex128),
    )

    do_odd = compute_odd_t2p_parity and any(lk.is_nnn for lk in cluster.links)
    if do_odd:
        ht_neg = build_three_site_hopping_816(_scale_cluster_nnn_links(cluster, -1.0), subs=subs)
        vpp_neg = np.asarray(_P_BASIS_816.conj().T @ ht_neg @ _P_BASIS_816, dtype=np.complex128)
        vpq_neg = np.asarray(_P_BASIS_816.conj().T @ ht_neg @ q_basis, dtype=np.complex128)
        vqq_neg = np.asarray(q_basis.conj().T @ ht_neg @ q_basis, dtype=np.complex128)
    else:
        vpp_neg = vpq_neg = vqq_neg = np.zeros((0, 0), dtype=np.complex128)

    v_prev = np.zeros((8 + hq.shape[0], 8), dtype=np.complex128)
    v_prev[:8, :8] = np.eye(8, dtype=np.complex128)
    v_prev_neg = v_prev.copy()

    points: list[ThreeSiteChargeValidityPoint] = []
    dn23_samples: list[tuple[float, float]] = []
    dn_odd_samples: list[tuple[float, float]] = []
    first_invalid: float | None = None

    for g_val in grid:
        diag, h_bdl, dns_bdl, v_prev = _three_site_bdl_density_at_g(
            hq, vpp, vpq, vqq, pq_basis, o_full_by_site, g_val, v_prev, overlap_tol=overlap_tol
        )
        if not diag.subspace_valid:
            if first_invalid is None:
                first_invalid = g_val
            if strict:
                raise PerturbativeDomainError(
                    f"3-site retained subspace broke down at g={g_val:.4g}: {diag.failure_reason}"
                )

        h2_g = (g_val**2) * h_pert.heff_2
        h23_g = h2_g + (g_val**3) * h_pert.heff_3
        dn2_apex = (g_val**2) * dn_pert.dn2_by_site[apex_idx]
        dn23_all = tuple(
            (g_val**2) * dn_pert.dn2_by_site[s] + (g_val**3) * dn_pert.dn3_by_site[s]
            for s in range(3)
        )
        dn23_apex = dn23_all[apex_idx]
        pauli_p23 = decompose_3qubit_pauli_operator(dn23_apex)

        if np.all(np.isfinite(h_bdl)):
            ch_ex = center_hermitian(h_bdl)
            ch_norm = spec_norm(ch_ex)
            h_e2 = spec_norm(ch_ex - center_hermitian(h2_g))
            h_e23 = spec_norm(ch_ex - center_hermitian(h23_g))
            dn_ex_apex = dns_bdl[apex_idx]
            dn_norm = spec_norm(dn_ex_apex)
            dn_e2 = spec_norm(dn_ex_apex - dn2_apex)
            dn_e23 = spec_norm(dn_ex_apex - dn23_apex)
            dn_max_s = max(spec_norm(dns_bdl[s] - dn23_all[s]) for s in range(3))
            dn_neut = float(np.max(np.abs(dns_bdl[0] + dns_bdl[1] + dns_bdl[2])))
            pauli_ex = decompose_3qubit_pauli_operator(dn_ex_apex)
            p_ex_dict = {lbl: pauli_ex.coeff(lbl) for lbl in TRACKED_3Q_PAULIS}
        else:
            ch_norm = h_e2 = h_e23 = dn_norm = dn_e2 = dn_e23 = dn_max_s = dn_neut = float("nan")
            p_ex_dict = {lbl: float("nan") for lbl in TRACKED_3Q_PAULIS}

        odd_norm: float | None = None
        odd_err3: float | None = None
        odd_rel3: float | None = None
        if do_odd:
            _, _, dns_neg, v_prev_neg = _three_site_bdl_density_at_g(
                hq,
                vpp_neg,
                vpq_neg,
                vqq_neg,
                pq_basis,
                o_full_by_site,
                g_val,
                v_prev_neg,
                overlap_tol=overlap_tol,
            )
            if np.all(np.isfinite(dns_bdl[apex_idx])) and np.all(np.isfinite(dns_neg[apex_idx])):
                dn_odd = 0.5 * (dns_bdl[apex_idx] - dns_neg[apex_idx])
                odd_norm = spec_norm(dn_odd)
                odd_err3 = spec_norm(dn_odd - (g_val**3) * dn_pert.dn3_by_site[apex_idx])
                odd_rel3 = rel_ratio(odd_err3, odd_norm)
                if diag.subspace_valid and g_val > 0.0:
                    dn_odd_samples.append((g_val, odd_err3))

        if diag.subspace_valid and g_val > 0.0:
            dn23_samples.append((g_val, dn_e23))

        points.append(
            ThreeSiteChargeValidityPoint(
                g=g_val,
                track=diag,
                heff_centered_norm_exact=ch_norm,
                heff_centered_err_2=h_e2,
                heff_centered_rel_err_2=rel_ratio(h_e2, ch_norm),
                heff_centered_err_23=h_e23,
                heff_centered_rel_err_23=rel_ratio(h_e23, ch_norm),
                dn_apex_norm_exact=dn_norm,
                dn_apex_err_2=dn_e2,
                dn_apex_err_23=dn_e23,
                dn_apex_rel_err_23=rel_ratio(dn_e23, dn_norm),
                dn_max_site_err_23=dn_max_s,
                dn_neutrality_residual=dn_neut,
                dn_apex_odd_norm=odd_norm,
                dn_apex_odd_err_3=odd_err3,
                dn_apex_odd_rel_err_3=odd_rel3,
                apex_pauli_exact=p_ex_dict,
                apex_pauli_pert_23={lbl: pauli_p23.coeff(lbl) for lbl in TRACKED_3Q_PAULIS},
            )
        )

    wedge_norm_g1: float | None = None
    if do_odd and any(abs(g_val - 1.0) <= 1e-12 for g_val in grid):
        ht_0 = build_three_site_hopping_816(_scale_cluster_nnn_links(cluster, 0.0), subs=subs)
        v0_init = np.zeros((8 + hq.shape[0], 8), dtype=np.complex128)
        v0_init[:8, :8] = np.eye(8, dtype=np.complex128)
        _, _, dns_0, _ = _three_site_bdl_density_at_g(
            hq,
            np.asarray(_P_BASIS_816.conj().T @ ht_0 @ _P_BASIS_816, dtype=np.complex128),
            np.asarray(_P_BASIS_816.conj().T @ ht_0 @ q_basis, dtype=np.complex128),
            np.asarray(q_basis.conj().T @ ht_0 @ q_basis, dtype=np.complex128),
            pq_basis,
            o_full_by_site,
            1.0,
            v0_init,
            overlap_tol=overlap_tol,
        )
        if np.all(np.isfinite(dns_0[apex_idx])):
            wedge_norm_g1 = spec_norm(dns_0[apex_idx])

    return ThreeSiteChargeValidityScanResult(
        sites=(cluster.sites[0], cluster.sites[1], cluster.sites[2]),
        apex_site=apex,
        carrier=carrier,
        scales=scales,
        points=tuple(points),
        all_points_valid=(first_invalid is None),
        first_invalid_g=first_invalid,
        dn23_scaling_exponents=log_log_exponents(dn23_samples),
        dn_odd_scaling_exponents=log_log_exponents(dn_odd_samples),
        wedge_t2p0_apex_norm_g1=wedge_norm_g1,
    )
