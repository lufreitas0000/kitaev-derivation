"""Dressed effective charge-density operator delta N_i^eff = P e^S (N_i - 1) e^{-S} P.

Implements KD-05 (Issue #6) in the identical Schrieffer-Wolff / BDL gauge as H_eff:
    H_eff = P e^S H e^{-S} P,    delta N_i^eff = P e^S (N_i - 1) e^{-S} P,
where H_t = -sum_{i,j} h_i^dagger (I_2 kron T_{ij}) h_j and H_onsite = sum_i epsilon_i bar_N_i.

Carrier and physical charge conventions (verified against exact 66/816-state ED):
  - ``carrier="hole"`` (default): hole imbalance delta bar_N_i^eff = P e^S (bar_N_i - 1) e^{-S} P
    where bar_N_i = h_i^dagger h_i has ground-state eigenvalue 1. Physical electric charge excess
    is rho_i = +e * delta bar_N_i^eff (e > 0).
  - ``carrier="electron"``: electron imbalance delta N_i^{elec,eff} = P e^S (N_i^{elec} - 5) e^{-S} P
    = -delta bar_N_i^eff (since N_i^{elec} = 6 - bar_N_i). Physical electric charge excess is
    rho_i = -e * delta N_i^{elec,eff}.

Exact literature reconciliations (certified to < 1e-18 against independent 816-state oracle):
  1. Biased bond O(t^2): hole imbalance delta bar_N_i^(2) matches Pereira & Egger (PRL 125,
     227202, 2020) Eq. (10) & SM Eq. (33) (f_0, f_s) identically with sign +1 (positive delta = e V_0
     raises hole energy at site i and repels holes: delta bar_N_i^(2) < 0).
  2. Unbiased NN-NNN triangle O(t_a t_b t2'): electron imbalance delta N_l^{elec,(3)} = -delta bar_N_l^(3)
     reproduces Pereira & Egger (2020) Eqs. (5)-(6) identically across all 9 Pauli terms
     (note Pereira & Egger SM Eq. (38) carries an overall minus sign relative to bar_N_l - 1 under
     H_t = -h^dagger T h, matching electron imbalance under H_elec = +d^dagger T d or hole imbalance
     under H_t = +h^dagger T h).
  3. Freitas, Bauer, Egger & Pereira (npj Quantum Materials 9, 33, 2024) Methods Eqs. (34)-(35):
     printed coefficients C^{110}_{jkl} and C^{120}_{jkl} equal +(1/2) * C^{elec}_{unordered}
     = -(1/2) * C^{hole}_{unordered} identically for all (U, J_H, t1, t2, t3, t2'), corresponding
     to ordered-pair sum_{j != k} normalization (each triangle summed twice), and use negative
     t2' = -60 meV for alpha-RuCl3 (vs positive t' = +60 meV in Pereira & Egger 2020).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import sympy as sp
from numpy.typing import NDArray
from sympy import Expr, Matrix, Symbol

from kitaev_derivation.domain.cluster_graph import ClusterGraph
from kitaev_derivation.domain.conventions import SocMode, validate_soc_mode
from kitaev_derivation.services.biased_bond_exchange import (
    _extract_full_tensor_num,
    _extract_pauli_and_tensor_from_4x4_sym,
    build_biased_bond_fock_operators,
    compute_biased_bond_channel_matrices_symbolic,
    compute_fock_biased_bond_bdl,
)
from kitaev_derivation.services.kinetic_hopping import directional_hopping_matrix
from kitaev_derivation.services.three_site_oracle import (
    _N_DIAGS_816,
    _P_BASIS_816,
    PauliDecomposition3Q,
    _three_site_active_partition,
    build_three_site_hopping_816,
    compute_three_site_bdl_816,
    decompose_3qubit_pauli_operator,
    get_three_site_number_operators_816,
)
from kitaev_derivation.services.three_site_paths import (
    L_KEYS,
    SITE_PERMS_3,
    ThreeSitePathTensorsNum,
    ThreeSitePathTensorsSym,
    compute_three_site_path_tensors_numeric,
    compute_three_site_path_tensors_symbolic,
    decompose_3qubit_pauli_symbolic,
)

ComplexArray = NDArray[np.complex128]
FloatArray = NDArray[np.float64]
CarrierKind = Literal["hole", "electron"]


def _carrier_sign(carrier: CarrierKind) -> int:
    if carrier == "hole":
        return 1
    if carrier == "electron":
        return -1
    raise ValueError(f"Unsupported carrier {carrier!r}; expected 'hole' or 'electron'.")


@dataclass(frozen=True)
class BiasedBondChargeDensityResult:
    """Independent 66-state Fock-space O(t^2) dressed charge-density operator on a biased bond."""

    dn_i_4x4: ComplexArray
    dn_j_4x4: ComplexArray
    scalar_id: float
    J: float
    K: float
    Gamma: float
    Gamma_prime: float
    D_x: float
    D_y: float
    D_z: float
    J_matrix: FloatArray
    neutrality_residual: float
    hermiticity_residual: float
    delta: float
    carrier: CarrierKind
    soc_mode: SocMode
    lam_soc: float | None = None


@dataclass(frozen=True)
class HellmannFeynmanCheckResult:
    """Comparison of parameter derivative dH_eff/d(eps), dressed density, and gauge connection."""

    max_eigenvalue_hf_residual: float
    max_naive_operator_diff: float
    max_connection_norm: float
    max_commutator_norm: float
    max_corrected_operator_residual: float


@dataclass(frozen=True)
class ThreeSiteChargeDensityResult:
    """Independent 816-state perturbative O(t^2) + O(t^3) dressed charge density on all 3 sites."""

    sites: tuple[str, str, str]
    dn2_by_site: tuple[ComplexArray, ComplexArray, ComplexArray]
    dn3_by_site: tuple[ComplexArray, ComplexArray, ComplexArray]
    pauli2_by_site: tuple[PauliDecomposition3Q, PauliDecomposition3Q, PauliDecomposition3Q]
    pauli3_by_site: tuple[PauliDecomposition3Q, PauliDecomposition3Q, PauliDecomposition3Q]
    neutrality_residual_o2: float
    neutrality_residual_o3: float
    hermiticity_residual_o2: float
    hermiticity_residual_o3: float
    carrier: CarrierKind
    soc_mode: SocMode
    lam_soc: float | None = None


@dataclass(frozen=True)
class ThreeSiteBDLChargeResult:
    """Non-perturbative 816-state BDL dressed charge density U_eff^dagger (N_i - 1) U_eff."""

    sites: tuple[str, str, str]
    dn_bdl_by_site: tuple[ComplexArray, ComplexArray, ComplexArray]
    pauli_bdl_by_site: tuple[PauliDecomposition3Q, PauliDecomposition3Q, PauliDecomposition3Q]
    neutrality_residual: float
    hermiticity_residual: float
    eigenstate_expectations_by_site: tuple[FloatArray, FloatArray, FloatArray]
    evals_shifted: FloatArray
    g_scale: float
    carrier: CarrierKind


# ---------------------------------------------------------------------------
# Section A: O(t^2) Biased-Bond Dressed Charge Density
# ---------------------------------------------------------------------------


def derive_general_hopping_bond_charge_density_symbolic(
    t_orb_ij: Matrix,
    U: Expr | Symbol,
    J_H: Expr | Symbol,
    delta: Expr | Symbol | float = 0,
    *,
    bond: str = "z",
    convention: str = "spin_12",
    carrier: CarrierKind = "hole",
) -> dict[str, Expr]:
    """Derive exact O(t^2) biased-bond dressed density at site i for general 3x3 hopping T_{ij}.

    With H_E = (delta / 2) * (bar_N_i - bar_N_j):
        delta bar_N_i^(2)(delta) = +sum_{L=0}^2 [ A_{i,L} / (Delta_L + delta)^2
                                                - A_{j,L} / (Delta_L - delta)^2 ],
    which satisfies delta bar_N_i^(2) == d(H_eff^(2))/d(delta) identically and vanishes at delta=0
    for any real symmetric hopping matrix T_{ij} = T_{ij}^T.
    """
    sgn = sp.Integer(_carrier_sign(carrier))
    u_s, jh_s, d_s = sp.sympify(U), sp.sympify(J_H), sp.sympify(delta)
    deltas = {
        "P_[L=0]": u_s + 2 * jh_s,
        "P_[L=1]": u_s - 3 * jh_s,
        "P_[L=2]": u_s - jh_s,
    }
    a_i, a_j = compute_biased_bond_channel_matrices_symbolic(t_orb_ij)
    dn_i = sp.zeros(4, 4)
    for l_key, dl in deltas.items():
        dn_i += sgn * (a_i[l_key] / (dl + d_s) ** 2 - a_j[l_key] / (dl - d_s) ** 2)
    return _extract_pauli_and_tensor_from_4x4_sym(dn_i, bond=bond, convention=convention)


def derive_biased_bond_charge_density_symbolic(
    bond: str,
    U: Expr | Symbol,
    J_H: Expr | Symbol,
    t2: Expr | Symbol | float,
    delta: Expr | Symbol | float = 0,
    *,
    t1: Expr | Symbol | float = 0,
    t3: Expr | Symbol | float = 0,
    t4: Expr | Symbol | float = 0,
    convention: str = "spin_12",
    carrier: CarrierKind = "hole",
) -> dict[str, Expr]:
    """Derive exact O(t^2) biased-bond dressed charge-density operator at site i on bond gamma."""
    t_mat = directional_hopping_matrix(bond, t2=t2, t1=t1, t3=t3, t4=t4)
    return derive_general_hopping_bond_charge_density_symbolic(
        t_mat, U, J_H, delta, bond=bond, convention=convention, carrier=carrier
    )


def compute_fock_biased_bond_charge_density_66(
    bond: str,
    U: float,
    J_H: float,
    t2: float,
    delta: float = 0.0,
    *,
    soc_mode: SocMode = "soc_projector_charge_denom",
    lam_soc: float | None = None,
    t1: float = 0.0,
    t3: float = 0.0,
    t4: float = 0.0,
    hopping_matrix: ComplexArray | None = None,
    convention: str = "spin_12",
    carrier: CarrierKind = "hole",
) -> BiasedBondChargeDensityResult:
    """Evaluate independent 66-state O(t^2) dressed charge density delta N_i^(2) = V_PQ R_Q O_i R_Q V_QP."""
    sgn = float(_carrier_sign(carrier))
    validated_lam = validate_soc_mode(soc_mode, lam_soc)
    h0, ht, n0, n1, p_basis, _ = build_biased_bond_fock_operators(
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
        hopping_matrix=hopping_matrix,
    )
    n0_diag = np.real(np.diag(n0))
    n1_diag = np.real(np.diag(n1))
    if soc_mode == "finite_soc_full66":
        comp = np.eye(66, dtype=np.complex128) - p_basis @ p_basis.conj().T
        w_q, v_q = np.linalg.eigh(0.5 * (comp + comp.conj().T))
        q_basis = np.asarray(v_q[:, w_q > 0.5], dtype=np.complex128)
    else:
        q_idx = np.where(np.isclose(n0_diag, 2.0) | np.isclose(n1_diag, 2.0))[0]
        q_basis = np.eye(66, dtype=np.complex128)[:, q_idx]

    e0 = float(np.real(np.trace(p_basis.conj().T @ h0 @ p_basis) / 4.0))
    hq = q_basis.conj().T @ (h0 - e0 * np.eye(66, dtype=np.complex128)) @ q_basis
    hq = 0.5 * (hq + hq.conj().T)
    min_gap = float(np.min(np.linalg.eigvalsh(hq)))
    if min_gap <= 0.0:
        raise ValueError(f"Positive charge-gap condition violated: min_gap={min_gap:.6g}.")
    rq = np.linalg.inv(hq)

    vpq = p_basis.conj().T @ ht @ q_basis
    vqp = vpq.conj().T
    o0_qq = sgn * (q_basis.conj().T @ (n0 - np.eye(66, dtype=np.complex128)) @ q_basis)
    o1_qq = sgn * (q_basis.conj().T @ (n1 - np.eye(66, dtype=np.complex128)) @ q_basis)

    dn_i = np.asarray(vpq @ rq @ o0_qq @ rq @ vqp, dtype=np.complex128)
    dn_j = np.asarray(vpq @ rq @ o1_qq @ rq @ vqp, dtype=np.complex128)
    herm_res = max(
        float(np.max(np.abs(dn_i - dn_i.conj().T))),
        float(np.max(np.abs(dn_j - dn_j.conj().T))),
    )
    dn_i = 0.5 * (dn_i + dn_i.conj().T)
    dn_j = 0.5 * (dn_j + dn_j.conj().T)
    neut_res = float(np.max(np.abs(dn_i + dn_j)))

    j_iso, k_val, gamma, gamma_p, d_x, d_y, d_z, scalar_id, j_mat = _extract_full_tensor_num(
        dn_i, bond=bond, convention=convention
    )
    return BiasedBondChargeDensityResult(
        dn_i_4x4=dn_i,
        dn_j_4x4=dn_j,
        scalar_id=scalar_id,
        J=j_iso,
        K=k_val,
        Gamma=gamma,
        Gamma_prime=gamma_p,
        D_x=d_x,
        D_y=d_y,
        D_z=d_z,
        J_matrix=j_mat,
        neutrality_residual=neut_res,
        hermiticity_residual=herm_res,
        delta=delta,
        carrier=carrier,
        soc_mode=soc_mode,
        lam_soc=validated_lam,
    )


def verify_bond_hellmann_feynman_and_connection(
    bond: str,
    U: float,
    J_H: float,
    t2: float,
    delta: float,
    *,
    t1: float = 0.0,
    t3: float = 0.0,
    t4: float = 0.0,
    g_scale: float = 1.0,
    gauge_generator: ComplexArray | None = None,
    eps_delta: float = 1e-5,
) -> HellmannFeynmanCheckResult:
    """Verify Hellmann-Feynman on energies and dH_eff/ddelta == delta N_i + [A_delta, H_eff].

    When `gauge_generator` (a 4x4 Hermitian matrix G) is supplied, applies a delta-dependent
    unitary gauge rotation W(delta) = exp(i * delta * G) to the canonical BDL isometry
    (U_eff' = U_eff @ W(delta)^dagger, H_eff' = W(delta) @ H_eff @ W(delta)^dagger) to
    demonstrate explicitly that a naive operator derivative dH_eff'/ddelta != delta N_i'
    without subtracting the non-vanishing gauge-connection commutator [A_delta', H_eff'],
    while Hellmann-Feynman on eigenvalues remains invariant!
    """
    from scipy.linalg import expm

    _, _, n0, _, _, _ = build_biased_bond_fock_operators(
        bond, U, J_H, t2, delta, t1=t1, t3=t3, t4=t4
    )
    o_i = n0 - np.eye(66, dtype=np.complex128)

    def _eval(d_val: float) -> tuple[ComplexArray, ComplexArray]:
        bdl = compute_fock_biased_bond_bdl(
            bond, U, J_H, t2, d_val, g_scale=g_scale, t1=t1, t3=t3, t4=t4
        )
        h_m = bdl.heff_shift_4x4
        u_m = bdl.u_eff_66x4
        if gauge_generator is not None:
            w_d = np.asarray(expm(1j * d_val * gauge_generator), dtype=np.complex128)
            h_m = w_d @ h_m @ w_d.conj().T
            u_m = u_m @ w_d.conj().T
        return h_m, u_m

    h0, u0 = _eval(delta)
    hp, up = _eval(delta + eps_delta)
    hm, um = _eval(delta - eps_delta)

    dh_dd = (hp - hm) / (2.0 * eps_delta)
    du_dd = (up - um) / (2.0 * eps_delta)
    dn_bdl = u0.conj().T @ o_i @ u0
    a_conn = du_dd.conj().T @ u0
    comm = a_conn @ h0 - h0 @ a_conn

    evals_0, evecs_0 = np.linalg.eigh(0.5 * (h0 + h0.conj().T))
    de_dd = (
        np.linalg.eigvalsh(0.5 * (hp + hp.conj().T)) - np.linalg.eigvalsh(0.5 * (hm + hm.conj().T))
    ) / (2.0 * eps_delta)
    exp_dn = np.array(
        [float(np.real(evecs_0[:, i].conj().T @ dn_bdl @ evecs_0[:, i])) for i in range(4)],
        dtype=np.float64,
    )
    del evals_0
    return HellmannFeynmanCheckResult(
        max_eigenvalue_hf_residual=float(np.max(np.abs(de_dd - exp_dn))),
        max_naive_operator_diff=float(np.max(np.abs(dh_dd - dn_bdl))),
        max_connection_norm=float(np.max(np.abs(a_conn))),
        max_commutator_norm=float(np.max(np.abs(comm))),
        max_corrected_operator_residual=float(np.max(np.abs(dh_dd - (dn_bdl + comm)))),
    )


# ---------------------------------------------------------------------------
# Section B: O(t_a t_b t2') 3rd-Order Triangle Dressed Charge Density
# ---------------------------------------------------------------------------


def derive_triangle_charge_density_symbolic(
    cluster: ClusterGraph,
    site: str,
    U: Expr | Symbol,
    J_H: Expr | Symbol,
    *,
    carrier: CarrierKind = "hole",
    path_tensors: ThreeSitePathTensorsSym | None = None,
) -> tuple[Matrix, dict[str, Expr]]:
    """Derive exact symbolic connected 3rd-order dressed density delta N_site^(3) on a 3-site cluster.

    Uses the unified 12-path BCH expansion (S_1, S_2) over all 6 doublon-moving and 6 holon-moving
    oriented loops. Since proper 2-site bond subclusters have zero odd-order contribution,
    this 3rd-order weight is strictly connected (subcluster-subtracted).
    Returns `(dn3_8x8, pauli_coeffs_dict)` in `cluster.sites` order.
    """
    if cluster.num_sites != 3:
        raise ValueError(f"Expected 3-site ClusterGraph, got {cluster.num_sites} sites.")
    s_idx = cluster.site_index(site)
    sgn = sp.Integer(_carrier_sign(carrier))
    tensors = (
        path_tensors
        if path_tensors is not None
        else compute_three_site_path_tensors_symbolic(cluster)
    )

    u_s, jh_s = sp.sympify(U), sp.sympify(J_H)
    d_base = {
        "P_[L=0]": u_s + 2 * jh_s,
        "P_[L=1]": u_s - 3 * jh_s,
        "P_[L=2]": u_s - jh_s,
    }
    pmap = cluster.potential_map()
    eps = tuple(pmap[s] for s in cluster.sites)
    unbiased = all(sp.expand(e - eps[0]) == 0 for e in eps)

    dn3 = sp.zeros(8, 8)
    if unbiased:
        for l_key in L_KEYS:
            d1 = d_base[l_key]
            for lp_key in L_KEYS:
                d2 = d_base[lp_key]
                acc_o1 = sp.zeros(8, 8)
                acc_o2 = sp.zeros(8, 8)
                for perm in SITE_PERMS_3:
                    a, b, c = perm
                    oa1 = 1 if s_idx == b else (-1 if s_idx == a else 0)
                    oa2 = 1 if s_idx == c else (-1 if s_idx == a else 0)
                    mat_a = tensors.mech_a[(perm, l_key, lp_key)]
                    if oa1 != 0 and mat_a != sp.zeros(8, 8):
                        acc_o1 += oa1 * mat_a
                    if oa2 != 0 and mat_a != sp.zeros(8, 8):
                        acc_o2 += oa2 * mat_a
                if acc_o2 != sp.zeros(8, 8):
                    dn3 -= sgn * acc_o2 / (d2**2 * d1)
                if acc_o1 != sp.zeros(8, 8):
                    dn3 -= sgn * acc_o1 / (d2 * d1**2)

            acc_b = sp.zeros(8, 8)
            for perm in SITE_PERMS_3:
                a, b, c = perm
                ob1 = 1 if s_idx == c else (-1 if s_idx == b else 0)
                ob2 = 1 if s_idx == c else (-1 if s_idx == a else 0)
                ob_sum = ob1 + ob2
                if ob_sum != 0:
                    mat_b = tensors.mech_b[(perm, l_key)]
                    if mat_b != sp.zeros(8, 8):
                        acc_b += ob_sum * mat_b
            if acc_b != sp.zeros(8, 8):
                dn3 -= sgn * acc_b / (d1**3)
    else:
        for perm in SITE_PERMS_3:
            a, b, c = perm
            oa1 = 1 if s_idx == b else (-1 if s_idx == a else 0)
            oa2 = 1 if s_idx == c else (-1 if s_idx == a else 0)
            ob1 = 1 if s_idx == c else (-1 if s_idx == b else 0)
            ob2 = 1 if s_idx == c else (-1 if s_idx == a else 0)
            for l_key in L_KEYS:
                d1_a = d_base[l_key] + eps[b] - eps[a]
                for lp_key in L_KEYS:
                    d2_a = d_base[lp_key] + eps[c] - eps[a]
                    mat_a = tensors.mech_a[(perm, l_key, lp_key)]
                    if mat_a != sp.zeros(8, 8):
                        w_a = -(oa2 / (d2_a**2 * d1_a) + oa1 / (d2_a * d1_a**2))
                        if w_a != 0:
                            dn3 += sgn * w_a * mat_a
                d1_b = d_base[l_key] + eps[c] - eps[b]
                d2_b = d_base[l_key] + eps[c] - eps[a]
                mat_b = tensors.mech_b[(perm, l_key)]
                if mat_b != sp.zeros(8, 8):
                    w_b = -(ob2 / (d2_b**2 * d1_b) + ob1 / (d2_b * d1_b**2))
                    if w_b != 0:
                        dn3 += sgn * w_b * mat_b

    dn3 = dn3.applyfunc(sp.cancel)
    return dn3, decompose_3qubit_pauli_symbolic(dn3)


def compute_triangle_charge_density_12path_numeric(
    cluster: ClusterGraph,
    site: str,
    U: float,
    J_H: float,
    *,
    subs: dict[Symbol, float] | None = None,
    carrier: CarrierKind = "hole",
    path_tensors: ThreeSitePathTensorsNum | None = None,
) -> tuple[ComplexArray, PauliDecomposition3Q]:
    """Evaluate exact numeric 12-path 3rd-order dressed charge density at `site`."""
    if cluster.num_sites != 3:
        raise ValueError(f"Expected 3-site ClusterGraph, got {cluster.num_sites} sites.")
    s_idx = cluster.site_index(site)
    sgn = float(_carrier_sign(carrier))
    tensors = (
        path_tensors
        if path_tensors is not None
        else compute_three_site_path_tensors_numeric(cluster, subs=subs)
    )
    pots = cluster.numeric_potentials(subs=subs)
    assert len(pots) == 3
    d_base = {
        "P_[L=0]": U + 2.0 * J_H,
        "P_[L=1]": U - 3.0 * J_H,
        "P_[L=2]": U - J_H,
    }
    for a in range(3):
        for b in range(3):
            if a != b:
                for dl in d_base.values():
                    if dl + pots[a] - pots[b] <= 0.0:
                        raise ValueError("Positive 3-site charge-gap domain violated.")

    dn3 = np.zeros((8, 8), dtype=np.complex128)
    for perm in SITE_PERMS_3:
        a, b, c = perm
        oa1 = 1 if s_idx == b else (-1 if s_idx == a else 0)
        oa2 = 1 if s_idx == c else (-1 if s_idx == a else 0)
        ob1 = 1 if s_idx == c else (-1 if s_idx == b else 0)
        ob2 = 1 if s_idx == c else (-1 if s_idx == a else 0)
        for l_key in L_KEYS:
            d1_a = d_base[l_key] + pots[b] - pots[a]
            for lp_key in L_KEYS:
                d2_a = d_base[lp_key] + pots[c] - pots[a]
                w_a = -sgn * (oa2 / (d2_a**2 * d1_a) + oa1 / (d2_a * d1_a**2))
                if w_a != 0.0:
                    dn3 += w_a * tensors.mech_a[(perm, l_key, lp_key)]
            d1_b = d_base[l_key] + pots[c] - pots[b]
            d2_b = d_base[l_key] + pots[c] - pots[a]
            w_b = -sgn * (ob2 / (d2_b**2 * d1_b) + ob1 / (d2_b * d1_b**2))
            if w_b != 0.0:
                dn3 += w_b * tensors.mech_b[(perm, l_key)]

    dn3 = np.asarray(0.5 * (dn3 + dn3.conj().T), dtype=np.complex128)
    return dn3, decompose_3qubit_pauli_operator(dn3)


def compute_three_site_charge_density_816(
    cluster: ClusterGraph,
    U: float,
    J_H: float,
    *,
    subs: dict[Symbol, float] | None = None,
    soc_mode: SocMode = "soc_projector_charge_denom",
    lam_soc: float | None = None,
    carrier: CarrierKind = "hole",
) -> ThreeSiteChargeDensityResult:
    """Evaluate independent 816-state O(t^2) and O(t^3) dressed charge density on all 3 sites."""
    if cluster.num_sites != 3:
        raise ValueError(f"Expected 3-site ClusterGraph, got {cluster.num_sites} sites.")
    sgn = float(_carrier_sign(carrier))
    validated_lam = validate_soc_mode(soc_mode, lam_soc)
    pots = cluster.numeric_potentials(subs=subs)
    assert len(pots) == 3
    _, q_basis, hq, _ = _three_site_active_partition(
        U, J_H, (pots[0], pots[1], pots[2]), soc_mode=soc_mode, lam_soc=validated_lam
    )
    rq = np.linalg.inv(hq)
    ht = build_three_site_hopping_816(cluster, subs=subs)
    vpq = _P_BASIS_816.conj().T @ ht @ q_basis
    vqq = q_basis.conj().T @ ht @ q_basis
    vqp = vpq.conj().T

    n_ops = get_three_site_number_operators_816()
    eye816 = np.eye(816, dtype=np.complex128)
    dn2_list: list[ComplexArray] = []
    dn3_list: list[ComplexArray] = []
    herm2 = 0.0
    herm3 = 0.0

    for s in range(3):
        if soc_mode == "soc_projector_charge_denom":
            # Diagonal in Q_charge basis
            q_idx = np.where(np.any(np.abs(q_basis) > 0.5, axis=1))[0]
            o_qq = np.diag(sgn * (_N_DIAGS_816[s][q_idx] - 1.0)).astype(np.complex128)
        else:
            o_full = sgn * (n_ops[s].toarray() - eye816)
            o_qq = q_basis.conj().T @ o_full @ q_basis

        m2 = np.asarray(vpq @ rq @ o_qq @ rq @ vqp, dtype=np.complex128)
        m3 = np.asarray(
            -(vpq @ rq @ o_qq @ rq @ vqq @ rq @ vqp + vpq @ rq @ vqq @ rq @ o_qq @ rq @ vqp),
            dtype=np.complex128,
        )
        herm2 = max(herm2, float(np.max(np.abs(m2 - m2.conj().T))))
        herm3 = max(herm3, float(np.max(np.abs(m3 - m3.conj().T))))
        dn2_list.append(0.5 * (m2 + m2.conj().T))
        dn3_list.append(0.5 * (m3 + m3.conj().T))

    neut2 = float(np.max(np.abs(dn2_list[0] + dn2_list[1] + dn2_list[2])))
    neut3 = float(np.max(np.abs(dn3_list[0] + dn3_list[1] + dn3_list[2])))
    return ThreeSiteChargeDensityResult(
        sites=(cluster.sites[0], cluster.sites[1], cluster.sites[2]),
        dn2_by_site=(dn2_list[0], dn2_list[1], dn2_list[2]),
        dn3_by_site=(dn3_list[0], dn3_list[1], dn3_list[2]),
        pauli2_by_site=(
            decompose_3qubit_pauli_operator(dn2_list[0]),
            decompose_3qubit_pauli_operator(dn2_list[1]),
            decompose_3qubit_pauli_operator(dn2_list[2]),
        ),
        pauli3_by_site=(
            decompose_3qubit_pauli_operator(dn3_list[0]),
            decompose_3qubit_pauli_operator(dn3_list[1]),
            decompose_3qubit_pauli_operator(dn3_list[2]),
        ),
        neutrality_residual_o2=neut2,
        neutrality_residual_o3=neut3,
        hermiticity_residual_o2=herm2,
        hermiticity_residual_o3=herm3,
        carrier=carrier,
        soc_mode=soc_mode,
        lam_soc=validated_lam,
    )


def compute_three_site_charge_density_bdl_816(
    cluster: ClusterGraph,
    U: float,
    J_H: float,
    *,
    g_scale: float = 1.0,
    subs: dict[Symbol, float] | None = None,
    soc_mode: SocMode = "soc_projector_charge_denom",
    lam_soc: float | None = None,
    carrier: CarrierKind = "hole",
) -> ThreeSiteBDLChargeResult:
    """Compute exact non-perturbative BDL dressed charge density U_eff^dagger (N_i - 1) U_eff."""
    sgn = float(_carrier_sign(carrier))
    bdl = compute_three_site_bdl_816(
        cluster, U, J_H, g_scale=g_scale, subs=subs, soc_mode=soc_mode, lam_soc=lam_soc
    )
    n_ops = get_three_site_number_operators_816()
    eye816 = np.eye(816, dtype=np.complex128)
    evals, evecs_8 = np.linalg.eigh(bdl.heff_shift_8x8)

    dn_list: list[ComplexArray] = []
    exp_list: list[FloatArray] = []
    herm_res = 0.0
    for s in range(3):
        o_full = sgn * (n_ops[s].toarray() - eye816)
        dn_m = np.asarray(bdl.u_eff_816x8.conj().T @ o_full @ bdl.u_eff_816x8, dtype=np.complex128)
        herm_res = max(herm_res, float(np.max(np.abs(dn_m - dn_m.conj().T))))
        dn_m = np.asarray(0.5 * (dn_m + dn_m.conj().T), dtype=np.complex128)
        dn_list.append(dn_m)
        exps = np.array(
            [float(np.real(evecs_8[:, k].conj().T @ dn_m @ evecs_8[:, k])) for k in range(8)],
            dtype=np.float64,
        )
        exp_list.append(exps)

    neut_res = float(np.max(np.abs(dn_list[0] + dn_list[1] + dn_list[2])))
    return ThreeSiteBDLChargeResult(
        sites=bdl.sites,
        dn_bdl_by_site=(dn_list[0], dn_list[1], dn_list[2]),
        pauli_bdl_by_site=(
            decompose_3qubit_pauli_operator(dn_list[0]),
            decompose_3qubit_pauli_operator(dn_list[1]),
            decompose_3qubit_pauli_operator(dn_list[2]),
        ),
        neutrality_residual=neut_res,
        hermiticity_residual=herm_res,
        eigenstate_expectations_by_site=(exp_list[0], exp_list[1], exp_list[2]),
        evals_shifted=np.asarray(evals, dtype=np.float64),
        g_scale=g_scale,
        carrier=carrier,
    )


def verify_triangle_hellmann_feynman_and_connection(
    cluster: ClusterGraph,
    site: str,
    U: float,
    J_H: float,
    *,
    g_scale: float = 1.0,
    eps_step: float = 1e-5,
) -> HellmannFeynmanCheckResult:
    """Verify 3-site non-perturbative BDL Hellmann-Feynman and nonzero [A_eps, H_eff] commutator."""
    s_idx = cluster.site_index(site)
    n_op = get_three_site_number_operators_816()[s_idx].toarray()
    o_i = n_op - np.eye(816, dtype=np.complex128)
    pmap = cluster.potential_map()

    def _cluster_at(shift: float) -> ClusterGraph:
        new_pots = tuple(
            (s, sp.expand(pmap[s] + (shift if s == site else 0))) for s in cluster.sites
        )
        return ClusterGraph(sites=cluster.sites, links=cluster.links, site_potentials=new_pots)

    b0 = compute_three_site_bdl_816(_cluster_at(0.0), U, J_H, g_scale=g_scale)
    bp = compute_three_site_bdl_816(_cluster_at(eps_step), U, J_H, g_scale=g_scale)
    bm = compute_three_site_bdl_816(_cluster_at(-eps_step), U, J_H, g_scale=g_scale)

    # Note: H_shift = H - E_0(eps), where E_0(eps) = E_kan + sum_k eps_k, so dE_0/deps_i = +1.
    # Therefore d(H_shift)/deps_i = N_i - 1, giving exact dH_eff_shift/deps_i = delta N_i + [A, H]!
    dh_de = (bp.heff_shift_8x8 - bm.heff_shift_8x8) / (2.0 * eps_step)
    du_de = (bp.u_eff_816x8 - bm.u_eff_816x8) / (2.0 * eps_step)
    dn_bdl = b0.u_eff_816x8.conj().T @ o_i @ b0.u_eff_816x8
    a_conn = du_de.conj().T @ b0.u_eff_816x8
    comm = a_conn @ b0.heff_shift_8x8 - b0.heff_shift_8x8 @ a_conn

    _, evecs_0 = np.linalg.eigh(b0.heff_shift_8x8)
    de_de = (np.linalg.eigvalsh(bp.heff_shift_8x8) - np.linalg.eigvalsh(bm.heff_shift_8x8)) / (
        2.0 * eps_step
    )
    exp_dn = np.array(
        [float(np.real(evecs_0[:, k].conj().T @ dn_bdl @ evecs_0[:, k])) for k in range(8)],
        dtype=np.float64,
    )
    return HellmannFeynmanCheckResult(
        max_eigenvalue_hf_residual=float(np.max(np.abs(de_de - exp_dn))),
        max_naive_operator_diff=float(np.max(np.abs(dh_de - dn_bdl))),
        max_connection_norm=float(np.max(np.abs(a_conn))),
        max_commutator_norm=float(np.max(np.abs(comm))),
        max_corrected_operator_residual=float(np.max(np.abs(dh_de - (dn_bdl + comm)))),
    )


# ---------------------------------------------------------------------------
# Section C: Published Literature Closed-Form Benchmark Formulas
# ---------------------------------------------------------------------------


def pereira_egger_2020_charge_formulas(
    U: Expr | Symbol,
    J_H: Expr | Symbol,
    t2: Expr | Symbol,
    t2_prime: Expr | Symbol,
    delta: Expr | Symbol | float = 0,
) -> dict[str, Expr]:
    """Return exact Pereira & Egger (PRL 125, 227202, 2020) Eqs. (5)-(6), (10), SM Eq. (33).

    - `A1, A2, A3`: spin-1/2 coefficients in Eq. (5)-(6) (matches electron imbalance
      delta N_l^{elec,(3)} = -delta bar_N_l^(3) identically; divide by 4 for Pauli sigma_a sigma_b).
    - `f0, fs`: dimensionless biased-bond functions in Eq. (10) & SM Eq. (33) for
      delta bar_N_i^(2) = -(4 t2^2 delta / U^3) * [f0 + fs * S_i^gamma S_j^gamma].
    """
    u_s, jh_s, t_s, tp_s, d_s = map(sp.sympify, (U, J_H, t2, t2_prime, delta))
    eta = jh_s / u_s
    pref = 4 * eta * t_s**2 * tp_s / (9 * (1 - eta) ** 3 * (1 - 3 * eta) ** 3 * u_s**3)
    a1 = sp.cancel(pref * (3 - 10 * eta + 11 * eta**2))
    a2 = sp.cancel(pref * (5 - 20 * eta + 21 * eta**2))
    a3 = sp.cancel(pref * (-5 + 18 * eta - 17 * eta**2))

    xi0 = d_s / ((1 - 3 * eta) * u_s)
    denom_f = (
        (1 - 3 * eta) ** 3 * (1 - xi0**2) ** 2 * ((1 - eta) ** 2 - (1 - 3 * eta) ** 2 * xi0**2) ** 2
    )
    f0 = sp.cancel(
        (
            6
            + 71 * eta**4
            - 149 * eta**3
            + 111 * eta**2
            - 39 * eta
            + (3 * eta - 1) ** 3 * (13 * eta - 6) * xi0**4
            - 2 * (1 - 3 * eta) ** 2 * (11 * eta**2 - 17 * eta + 6) * xi0**2
        )
        / (9 * denom_f)
    )
    fs = sp.cancel(
        4
        * eta
        * (
            3
            - 13 * eta**3
            + 25 * eta**2
            - 15 * eta
            + (3 * eta - 1) ** 3 * xi0**4
            + 2 * (eta - 1) * (1 - 3 * eta) ** 2 * xi0**2
        )
        / (3 * denom_f)
    )
    return {"A1": a1, "A2": a2, "A3": a3, "f0": f0, "fs": fs}


def freitas_2024_charge_formulas(
    U: Expr | Symbol,
    J_H: Expr | Symbol,
    t1: Expr | Symbol,
    t2: Expr | Symbol,
    t3: Expr | Symbol,
    t2_prime: Expr | Symbol,
) -> dict[str, Expr]:
    """Return Freitas, Bauer, Egger & Pereira (npj Quantum Materials 9, 33, 2024) Methods Eqs. (34)-(35).

    For the top triangle of Fig. 10(b) ((j,l)=NN x, (k,l)=NN y, (j,k)=NNN z, t4=0):
      - `C_110_eq34` (== C_220_eq34): printed Eq. (34) = +(1/2) C^{elec}_{110} = -(1/2) C^{hole}_{110}.
      - `C_120_eq35`: printed Eq. (35) = +(1/2) C^{elec}_{120} = -(1/2) C^{hole}_{120}.
    """
    u_s, jh_s, t1_s, t2_s, t3_s, tp_s = map(sp.sympify, (U, J_H, t1, t2, t3, t2_prime))
    eta = jh_s / u_s
    c110 = sp.cancel(
        (t2_s**2 * tp_s / u_s**3)
        * eta**2
        * (1 - 2 * eta)
        / (9 * (1 - eta) ** 3 * (1 - 3 * eta) ** 3)
    )
    c120 = sp.cancel(
        -(tp_s / u_s**3)
        * eta
        * (t1_s - t3_s)
        * (
            (276 * eta**4 - 94 * eta**2 - 6 * eta + 22) * t1_s
            + (26 * eta**4 - 20 * eta**3 - 7 * eta**2 - 4 * eta + 5) * t3_s
        )
        / (54 * (1 - eta) ** 3 * (1 + 2 * eta) ** 2 * (1 - 3 * eta) ** 3)
    )
    return {"C_110_eq34": c110, "C_120_eq35": c120}
