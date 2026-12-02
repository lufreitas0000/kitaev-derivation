"""Core types, adiabatic subspace tracker, analytic Hubbard control, and factored symbolic channels.

Supporting module for `perturbative_validity.py` (KD-06, Issue #7). All public symbols are
re-exported from `kitaev_derivation.services.perturbative_validity`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np
import sympy as sp
from numpy.typing import NDArray
from sympy import Expr, Symbol

from kitaev_derivation.domain.conventions import SocMode
from kitaev_derivation.services.biased_bond_exchange import (
    _extract_pauli_and_tensor_from_4x4_sym,
    compute_biased_bond_channel_matrices_symbolic,
)
from kitaev_derivation.services.charge_density import CarrierKind
from kitaev_derivation.services.kinetic_hopping import directional_hopping_matrix

ComplexArray = NDArray[np.complex128]
FloatArray = NDArray[np.float64]
DomainStatus = Literal["valid", "gap_closed", "singular_overlap", "level_crossing_or_intruder"]

DEFAULT_G_GRID: tuple[float, ...] = (0.0, 0.025, 0.05, 0.1, 0.2, 0.35, 0.5, 0.75, 1.0)
TRACKED_3Q_PAULIS: tuple[str, ...] = ("III", "xxI", "yyI", "zzI", "xyI", "xIx", "yIy", "zIz")


class PerturbativeDomainError(ValueError):
    """Raised in strict fail-closed mode when the adiabatic retained subspace breaks down."""


@dataclass(frozen=True)
class ScaleDiagnostics:
    """Dimensionless scale indicators, exact gaps, BDL sufficient radius, and domain warnings."""

    soc_mode: SocMode
    lam_soc: float | None
    signed_parameters: dict[str, float]
    sorted_abs_scales: tuple[tuple[str, float], ...]
    min_charge_gap: float
    directed_charge_gaps: tuple[float, ...]
    neutral_soc_gap: float | None
    min_excitation_gap: float
    t_max: float
    v_norm: float
    v_pq_norm: float
    v_qq_norm: float
    charge_indicator_t_over_delta: float
    charge_indicator_vpq_over_delta: float
    soc_indicator_t2_over_ch_soc: float | None
    soc_indicator_vpq2_over_ch_soc: float | None
    bdl_sufficient_radius: float
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class SubspaceTrackDiagnostics:
    """Adiabatic subspace-tracking diagnostics at a single coupling scale g."""

    g: float
    spectral_gap: float
    sigma_min_p0: float
    sigma_min_step: float
    projector_distance: float
    max_overlap_ranks: tuple[int, ...]
    max_overlap_agrees_with_lowest: bool
    max_overlap_eval_mismatch: float
    polar_vs_gram_invsqrt_diff: float
    subspace_valid: bool
    domain_status: DomainStatus
    failure_reason: str | None


@dataclass(frozen=True)
class CouplingErrorSummary:
    """Absolute and relative truncation errors for a single spin-1/2 (or Pauli) bond coupling."""

    name: str
    val_2: float
    val_24: float
    val_exact: float
    abs_err_2: float
    rel_err_2: float
    abs_err_24: float
    rel_err_24: float
    sign_changed_2_to_exact: bool
    sign_changed_2_to_24: bool


@dataclass(frozen=True)
class BondValidityPoint:
    """Same-gauge H_2, H_2+H_4, exact BDL H_eff, and dressed charge density diagnostics at g."""

    g: float
    track: SubspaceTrackDiagnostics
    heff_bdl_shift: ComplexArray
    centered_norm_exact: float
    centered_err_2: float
    centered_rel_err_2: float
    centered_err_24: float
    centered_rel_err_24: float
    uncentered_err_2: float
    uncentered_err_24: float
    centered_spectrum_err_2: float
    centered_spectrum_err_24: float
    couplings: dict[str, CouplingErrorSummary]
    scalar_id_exact: float
    scalar_id_2: float
    scalar_id_24: float
    dn_i_bdl_4x4: ComplexArray
    dn_i_err_2: float
    dn_i_rel_err_2: float
    dn_neutrality_residual: float


@dataclass(frozen=True)
class BondValidityScanResult:
    """Complete adiabatic g in [0, 1] perturbative validity scan on an isolated two-site bond."""

    bond: str
    convention: str
    delta: float
    scales: ScaleDiagnostics
    points: tuple[BondValidityPoint, ...]
    all_points_valid: bool
    first_invalid_g: float | None
    r2_scaling_exponents: tuple[tuple[float, float, float], ...]
    r4_scaling_exponents: tuple[tuple[float, float, float], ...]
    dn2_scaling_exponents: tuple[tuple[float, float, float], ...]
    heff_2: ComplexArray
    heff_4: ComplexArray
    dn_i_2: ComplexArray

    def point_at(self, g_target: float, *, tol: float = 1e-12) -> BondValidityPoint:
        """Return the recorded scan point matching g_target within tol."""
        for pt in self.points:
            if abs(pt.g - g_target) <= tol:
                return pt
        raise KeyError(f"No scan point found near g={g_target}.")


@dataclass(frozen=True)
class ThreeSiteChargeValidityPoint:
    """Same-gauge 816-state 3-site H_eff and dressed charge density truncation errors at g."""

    g: float
    track: SubspaceTrackDiagnostics
    heff_centered_norm_exact: float
    heff_centered_err_2: float
    heff_centered_rel_err_2: float
    heff_centered_err_23: float
    heff_centered_rel_err_23: float
    dn_apex_norm_exact: float
    dn_apex_err_2: float
    dn_apex_err_23: float
    dn_apex_rel_err_23: float
    dn_max_site_err_23: float
    dn_neutrality_residual: float
    dn_apex_odd_norm: float | None
    dn_apex_odd_err_3: float | None
    dn_apex_odd_rel_err_3: float | None
    apex_pauli_exact: dict[str, float]
    apex_pauli_pert_23: dict[str, float]


@dataclass(frozen=True)
class ThreeSiteChargeValidityScanResult:
    """Complete adiabatic g in [0, 1] 816-state truncation scan for 3-site charge density."""

    sites: tuple[str, str, str]
    apex_site: str
    carrier: CarrierKind
    scales: ScaleDiagnostics
    points: tuple[ThreeSiteChargeValidityPoint, ...]
    all_points_valid: bool
    first_invalid_g: float | None
    dn23_scaling_exponents: tuple[tuple[float, float, float], ...]
    dn_odd_scaling_exponents: tuple[tuple[float, float, float], ...]
    wedge_t2p0_apex_norm_g1: float | None

    def point_at(self, g_target: float, *, tol: float = 1e-12) -> ThreeSiteChargeValidityPoint:
        """Return the recorded scan point matching g_target within tol."""
        for pt in self.points:
            if abs(pt.g - g_target) <= tol:
                return pt
        raise KeyError(f"No scan point found near g={g_target}.")


@dataclass(frozen=True)
class HubbardDimerControlResult:
    """Exact analytic 2-site Hubbard-dimer control separating real-axis gap from complex branch cuts."""

    U: float
    t: float
    g: float
    j_exact_analytic: float
    j_exact_bdl: float
    j_2: float
    j_4: float
    bdl_vs_analytic_diff: float
    exact_convergence_radius: float
    bdl_sufficient_radius: float


def center_hermitian(mat: ComplexArray) -> ComplexArray:
    """Return trace-subtracted Hermitian operator M - (Tr(M)/d) I_d."""
    d = mat.shape[0]
    tr = complex(np.trace(mat)) / float(d)
    centered = mat - tr * np.eye(d, dtype=np.complex128)
    return np.asarray(0.5 * (centered + centered.conj().T), dtype=np.complex128)


def spec_norm(mat: ComplexArray) -> float:
    """Return operator 2-norm (largest singular value) of a small matrix."""
    return float(np.linalg.norm(mat, ord=2))


def rel_ratio(err: float, ref: float) -> float:
    if not (math.isfinite(err) and math.isfinite(ref)):
        return float("nan")
    if abs(ref) <= 1e-15:
        return 0.0 if abs(err) <= 1e-15 else float("inf")
    return float(abs(err) / abs(ref))


def validate_g_grid(g_grid: tuple[float, ...]) -> tuple[float, ...]:
    if len(g_grid) == 0:
        raise ValueError("g_grid must be non-empty.")
    for val in g_grid:
        if not math.isfinite(val) or val < 0.0:
            raise ValueError(f"g_grid values must be finite and >= 0, got {val!r}.")
    if any(g_grid[i] >= g_grid[i + 1] for i in range(len(g_grid) - 1)):
        raise ValueError(f"g_grid must be strictly increasing, got {g_grid!r}.")
    return g_grid


def log_log_exponents(
    samples: list[tuple[float, float]],
    windows: tuple[tuple[float, float], ...] = ((0.05, 0.1), (0.1, 0.2)),
) -> tuple[tuple[float, float, float], ...]:
    """Compute local log-log scaling slopes ln(R(g_b)/R(g_a)) / ln(g_b/g_a) on valid positive pairs."""
    lookup: dict[float, float] = dict(samples)

    def _find(target: float) -> float | None:
        for g, val in lookup.items():
            if abs(g - target) <= 1e-12:
                return val
        return None

    out: list[tuple[float, float, float]] = []
    for ga, gb in windows:
        ra, rb = _find(ga), _find(gb)
        if (
            ra is not None
            and rb is not None
            and math.isfinite(ra)
            and math.isfinite(rb)
            and ra > 1e-15
            and rb > 1e-15
        ):
            out.append((ga, gb, float(math.log(rb / ra) / math.log(gb / ga))))
    return tuple(out)


def assemble_scale_warnings(
    *,
    U: float,
    J_H: float,
    soc_mode: SocMode,
    lam_soc: float | None,
    max_abs_bias: float,
    min_charge_gap: float,
    neutral_soc_gap: float | None,
    soc_ind: float | None,
    r_bdl: float,
) -> tuple[str, ...]:
    """Emit explicit domain, degeneracy, approximation-mode, and BDL-radius warnings."""
    warnings: list[str] = []
    u_minus_3jh = U - 3.0 * J_H
    if u_minus_3jh <= 0.0:
        warnings.append(f"DOMAIN_VIOLATION: U - 3 J_H = {u_minus_3jh:.6g} <= 0 (Hund collapse).")
    elif U > 0.0 and u_minus_3jh / U < 0.2:
        warnings.append(
            f"NEAR_HUND_DEGENERACY: (U - 3 J_H)/U = {u_minus_3jh / U:.4f} < 0.2; "
            "L=1 charge gap is small relative to U."
        )
    if max_abs_bias > 0.0:
        base_min = min(U + 2.0 * J_H, U - 3.0 * J_H, U - J_H)
        if base_min > 0.0 and max_abs_bias / base_min >= 0.5:
            warnings.append(
                f"BIAS_NEAR_CHARGE_GAP: max|delta|/Delta_min = {max_abs_bias / base_min:.4f} >= 0.5 "
                f"(directed min_charge_gap = {min_charge_gap:.6g})."
            )
    if soc_mode == "finite_soc_full66" and lam_soc is not None and neutral_soc_gap is not None:
        if lam_soc / max(min_charge_gap, 1e-15) < 0.05 or (soc_ind is not None and soc_ind > 0.1):
            warnings.append(
                f"SMALL_SOC_INTRUDER_RISK: lam_soc={lam_soc:.6g} (Delta_SOC={neutral_soc_gap:.6g}, "
                f"t^2/(Delta_ch*Delta_SOC)={soc_ind:.4f}); neutral j_eff=3/2 states may intrude."
            )
    else:
        warnings.append(
            "SOC_PROJECTOR_APPROX: 34/608-state soc_projector_charge_denom omits SOC in charge "
            "denominators and omits O(t^4/(Delta_ch^2 Delta_SOC)) neutral j_eff=3/2 paths."
        )
    if r_bdl < 1.0:
        warnings.append(
            f"OUTSIDE_BDL_SUFFICIENT_BOUND: R_BDL = Delta/(16 ||V||_2) = {r_bdl:.5f} < 1.0 "
            "(g=1 lies outside the conservative BDL Lemma 3.4 guarantee; neither proves divergence "
            "nor certifies convergence)."
        )
    return tuple(warnings)


def build_scale_diagnostics(
    *,
    U: float,
    J_H: float,
    soc_mode: SocMode,
    lam_soc: float | None,
    signed_parameters: dict[str, float],
    directed_charge_gaps: tuple[float, ...],
    min_charge_gap: float,
    neutral_soc_gap: float | None,
    min_excitation_gap: float,
    t_max: float,
    v_act: ComplexArray,
    vpq: ComplexArray,
    vqq: ComplexArray,
    max_abs_bias: float,
) -> ScaleDiagnostics:
    """Assemble standardized ScaleDiagnostics from exact active-space operators and gaps."""
    v_norm, vpq_norm, vqq_norm = spec_norm(v_act), spec_norm(vpq), spec_norm(vqq)
    r_bdl = min_excitation_gap / (16.0 * v_norm) if v_norm > 0.0 else float("inf")
    soc_ind = (
        (t_max**2) / (min_charge_gap * neutral_soc_gap) if neutral_soc_gap is not None else None
    )
    vpq_soc_ind = (
        (vpq_norm**2) / (min_charge_gap * neutral_soc_gap) if neutral_soc_gap is not None else None
    )
    sorted_abs = tuple(
        sorted(((k, abs(v)) for k, v in signed_parameters.items()), key=lambda x: -x[1])
    )
    return ScaleDiagnostics(
        soc_mode=soc_mode,
        lam_soc=lam_soc,
        signed_parameters=signed_parameters,
        sorted_abs_scales=sorted_abs,
        min_charge_gap=min_charge_gap,
        directed_charge_gaps=directed_charge_gaps,
        neutral_soc_gap=neutral_soc_gap,
        min_excitation_gap=min_excitation_gap,
        t_max=t_max,
        v_norm=v_norm,
        v_pq_norm=vpq_norm,
        v_qq_norm=vqq_norm,
        charge_indicator_t_over_delta=t_max / min_charge_gap,
        charge_indicator_vpq_over_delta=vpq_norm / min_charge_gap,
        soc_indicator_t2_over_ch_soc=soc_ind,
        soc_indicator_vpq2_over_ch_soc=vpq_soc_ind,
        bdl_sufficient_radius=r_bdl,
        warnings=assemble_scale_warnings(
            U=U,
            J_H=J_H,
            soc_mode=soc_mode,
            lam_soc=lam_soc,
            max_abs_bias=max_abs_bias,
            min_charge_gap=min_charge_gap,
            neutral_soc_gap=neutral_soc_gap,
            soc_ind=soc_ind,
            r_bdl=r_bdl,
        ),
    )


def track_subspace_at_g(
    hq: ComplexArray,
    vpp: ComplexArray,
    vpq: ComplexArray,
    vqq: ComplexArray,
    d: int,
    g: float,
    v_prev: ComplexArray,
    *,
    gap_tol: float = 1e-10,
    overlap_tol: float = 1e-3,
    step_overlap_tol: float = 0.5,
) -> tuple[SubspaceTrackDiagnostics, ComplexArray, ComplexArray, ComplexArray]:
    """Diagonalize H_act(g), verify lowest-d adiabatic continuity, and compute canonical BDL rotation."""
    n_q = hq.shape[0]
    h_act = np.zeros((d + n_q, d + n_q), dtype=np.complex128)
    h_act[:d, :d] = g * vpp
    h_act[:d, d:] = g * vpq
    h_act[d:, :d] = g * vpq.conj().T
    h_act[d:, d:] = hq + g * vqq
    h_act = 0.5 * (h_act + h_act.conj().T)

    evals, evecs = np.linalg.eigh(h_act)
    sub_vecs = np.asarray(evecs[:, :d], dtype=np.complex128)
    spectral_gap = float(evals[d] - evals[d - 1])

    m0 = sub_vecs[:d, :]
    w_mat, s_p0, vh_mat = np.linalg.svd(m0)
    sigma_min_p0 = float(s_p0[-1])
    proj_dist = float(math.sqrt(max(0.0, 1.0 - min(1.0, sigma_min_p0) ** 2)))
    s_step = np.linalg.svd(v_prev.conj().T @ sub_vecs, compute_uv=False)
    sigma_min_step = float(s_step[-1])

    proj_weights = np.sum(np.abs(evecs[:d, :]) ** 2, axis=0)
    ov_ranks = tuple(sorted(int(idx) for idx in np.argsort(proj_weights)[-d:]))
    agrees = ov_ranks == tuple(range(d))
    ov_eval_mismatch = float(np.max(np.abs(np.sort(evals[list(ov_ranks)]) - evals[:d])))

    domain_status: DomainStatus = "valid"
    failure_reason: str | None = None
    if spectral_gap <= gap_tol:
        domain_status = "gap_closed"
        failure_reason = f"Spectral gap E_{d}-E_{d - 1}={spectral_gap:.3e} <= {gap_tol:.1e}."
    elif sigma_min_p0 <= overlap_tol:
        domain_status = "singular_overlap"
        failure_reason = (
            f"Bare-P0 overlap singular value sigma_min={sigma_min_p0:.3e} <= {overlap_tol:.1e}; "
            f"max-overlap ranks={ov_ranks}, eval_mismatch={ov_eval_mismatch:.3e}."
        )
    elif not agrees or sigma_min_step < step_overlap_tol:
        domain_status = "level_crossing_or_intruder"
        failure_reason = (
            f"Adiabatic branch discontinuity: max_overlap_ranks={ov_ranks} "
            f"(eval_mismatch={ov_eval_mismatch:.3e}), sigma_min_step={sigma_min_step:.4f}."
        )

    if sigma_min_p0 > 1e-12:
        u_align = w_mat @ vh_mat
        u_act = np.asarray(sub_vecs @ u_align.conj().T, dtype=np.complex128)
        # Independent positive-Gram inverse square root cross-check: V_low (M0^dag M0)^{-1/2} M0^dag
        gram = m0.conj().T @ m0
        g_evals, g_evecs = np.linalg.eigh(0.5 * (gram + gram.conj().T))
        g_inv_sqrt = g_evecs @ np.diag(1.0 / np.sqrt(g_evals)) @ g_evecs.conj().T
        u_gram = sub_vecs @ g_inv_sqrt @ m0.conj().T
        polar_diff = float(np.max(np.abs(u_act - u_gram)))

        u_p, u_q = u_act[:d, :], u_act[d:, :]
        heff_shift = (
            g
            * (
                u_p.conj().T @ vpp @ u_p
                + u_p.conj().T @ vpq @ u_q
                + u_q.conj().T @ vpq.conj().T @ u_p
            )
            + u_q.conj().T @ (hq + g * vqq) @ u_q
        )
        heff_shift = np.asarray(0.5 * (heff_shift + heff_shift.conj().T), dtype=np.complex128)
    else:
        u_act = sub_vecs
        polar_diff = float("nan")
        heff_shift = np.full((d, d), np.nan + 0.0j, dtype=np.complex128)

    diag = SubspaceTrackDiagnostics(
        g=float(g),
        spectral_gap=spectral_gap,
        sigma_min_p0=sigma_min_p0,
        sigma_min_step=sigma_min_step,
        projector_distance=proj_dist,
        max_overlap_ranks=ov_ranks,
        max_overlap_agrees_with_lowest=agrees,
        max_overlap_eval_mismatch=ov_eval_mismatch,
        polar_vs_gram_invsqrt_diff=polar_diff,
        subspace_valid=(domain_status == "valid"),
        domain_status=domain_status,
        failure_reason=failure_reason,
    )
    return diag, heff_shift, u_act, sub_vecs


def compute_hubbard_dimer_analytic_control(
    U: float, t: float, g: float = 1.0
) -> HubbardDimerControlResult:
    """Analytic 2-site 1-orbital Hubbard dimer control for BDL alignment & complex branch points.

    In the 5-state active space (3 uncoupled triplets + 1 singlet in P_0, plus 1 symmetric doublon
    state in Q at energy U coupled by -2 g t to the singlet), the exact singlet-triplet splitting is
    J_exact(g) = (sqrt(U^2 + 16 g^2 t^2) - U) / 2 = 4 g^2 t^2 / U - 16 g^4 t^4 / U^3 + ...
    Although the real-axis gap sqrt(U^2 + 16 g^2 t^2) >= U NEVER closes for any real g, complex
    square-root branch points at g = +-i U / (4 |t|) fix R_exact = U / (4 |t|), compared against
    the conservative BDL Lemma 3.4 sufficient radius R_BDL = U / (16 ||V||_2) = U / (32 |t|).
    """
    if U <= 0.0 or not math.isfinite(U) or not math.isfinite(t) or not math.isfinite(g):
        raise ValueError(f"Expected finite U > 0 and finite (t, g), got U={U}, t={t}, g={g}.")
    hq = np.array([[U]], dtype=np.complex128)
    vpp = np.zeros((4, 4), dtype=np.complex128)
    vpq = np.array([[0.0], [0.0], [0.0], [-2.0 * t]], dtype=np.complex128)
    vqq = np.zeros((1, 1), dtype=np.complex128)
    v_prev = np.zeros((5, 4), dtype=np.complex128)
    v_prev[:4, :4] = np.eye(4, dtype=np.complex128)
    diag, heff_bdl, _, _ = track_subspace_at_g(hq, vpp, vpq, vqq, 4, g, v_prev)
    if not diag.subspace_valid or diag.polar_vs_gram_invsqrt_diff > 1e-12:
        raise RuntimeError(f"Hubbard dimer BDL control unexpectedly failed: {diag!r}")
    evals_bdl = np.linalg.eigvalsh(heff_bdl)
    j_bdl = float(evals_bdl[1] - evals_bdl[0])
    j_exact = 0.5 * (math.sqrt(U * U + 16.0 * (g * t) ** 2) - U)
    j2 = 4.0 * (g * t) ** 2 / U
    j4 = -16.0 * (g * t) ** 4 / (U**3)
    v_norm = 2.0 * abs(t)
    r_exact = U / (4.0 * abs(t)) if abs(t) > 0.0 else float("inf")
    r_bdl = U / (16.0 * v_norm) if v_norm > 0.0 else float("inf")
    return HubbardDimerControlResult(
        U=U,
        t=t,
        g=g,
        j_exact_analytic=j_exact,
        j_exact_bdl=j_bdl,
        j_2=j2,
        j_4=j4,
        bdl_vs_analytic_diff=abs(j_bdl - j_exact),
        exact_convergence_radius=r_exact,
        bdl_sufficient_radius=r_bdl,
    )


def factor_symbolic_bond_exchange_channels(
    bond: str = "z",
    *,
    convention: str = "spin_12",
) -> tuple[dict[str, dict[str, Expr]], dict[str, Expr]]:
    """Factor O(t^2) symbolic bond exchange cleanly into hopping monomials x atomic resolvents."""
    U, J_H, delta, t1, t2, t3, t4 = sp.symbols("U J_H delta t1 t2 t3 t4", real=True)
    t_mat = directional_hopping_matrix(bond, t2=t2, t1=t1, t3=t3, t4=t4)
    a_i, a_j = compute_biased_bond_channel_matrices_symbolic(t_mat)
    deltas = {"P_[L=0]": U + 2 * J_H, "P_[L=1]": U - 3 * J_H, "P_[L=2]": U - J_H}
    resolvents = {k: sp.cancel(dl / (dl**2 - delta**2)) for k, dl in deltas.items()}
    monomials: dict[str, dict[str, Expr]] = {}
    for l_key in ("P_[L=0]", "P_[L=1]", "P_[L=2]"):
        mat_l = -(a_i[l_key] + a_j[l_key])
        extracted = _extract_pauli_and_tensor_from_4x4_sym(mat_l, bond=bond, convention=convention)
        monomials[l_key] = {
            k: sp.expand(extracted[k]) for k in ("scalar_id", "J", "K", "Gamma", "Gamma_prime")
        }
    return monomials, resolvents


def weighted_asymptotic_bond_series(
    bond: str,
    weights: dict[str, tuple[Expr | float, int]],
    *,
    max_order: int = 4,
    convention: str = "spin_12",
) -> dict[str, Expr]:
    """Expand factored O(t^2) bond couplings under justified asymptotic scaling t_a = c_a eps^{p_a}."""
    U, J_H, delta, t1, t2, t3, t4, eps = sp.symbols("U J_H delta t1 t2 t3 t4 eps", real=True)
    sym_map = {"t1": t1, "t2": t2, "t3": t3, "t4": t4}
    subs_w: dict[Symbol, Expr] = {
        sym: (sp.sympify(weights[name][0]) * (eps ** weights[name][1]))
        if name in weights
        else sp.Integer(0)
        for name, sym in sym_map.items()
    }
    monomials, resolvents = factor_symbolic_bond_exchange_channels(bond=bond, convention=convention)
    out: dict[str, Expr] = {}
    for key in ("scalar_id", "J", "K", "Gamma", "Gamma_prime"):
        expr: Expr = sp.Integer(0)
        for l_key, r_l in resolvents.items():
            poly_eps = sp.expand(monomials[l_key][key].subs(subs_w))
            truncated = sp.series(poly_eps, eps, 0, max_order + 1).removeO()
            expr += sp.expand(truncated) * r_l
        out[key] = sp.collect(sp.expand(expr), eps)
    return out
