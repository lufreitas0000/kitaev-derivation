"""Three-site NNN t2' cluster superexchange and exact 816-state fixed-3-hole Fock oracle.

Implements KD-04 (Issue #5a):
  1. Direct NNN O((t2')^2) exchange (symbolic + independent 66-state Fock oracle).
  2. Exact 816-state fixed-three-hole sparse Fock oracle:
       C(18, 3) = 816 = 216 (neutral d5-d5-d5, containing 8-dim j_eff=1/2 P_0)
                      + 540 (single doublon-holon d4-d5-d6 across 6 permutations)
                      +  60 (triple occupancy d3-d6-d6 across 3 permutations)
     supporting both `soc_projector_charge_denom` (608-state active space) and
     `finite_soc_full66` (full 816-state space with lam_soc > 0), plus canonical BDL
     direct rotation U_eff (816x8) for both effective Hamiltonians and dressed observables.
  3. Re-exports the exact 12-path symbolic/numeric contraction engine from `three_site_paths.py`
     for mixed NN-NNN triangular H_eff^(3) at O(t_a t_b t2') across both orientations.

Note: Fourth-order connected O(t_a^2 t_b^2) three-site exchange (Issue #5b) is explicitly
deferred to a separate follow-up UoW; the 816-state oracle already retains exact d3-d6-d6
triple-occupancy multiplets needed for future fourth-order work.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import combinations

import numpy as np
from numpy.typing import NDArray
from scipy import sparse
from sympy import Expr, Symbol

from kitaev_derivation.domain.cluster_graph import ClusterGraph, nnn_hopping_matrix
from kitaev_derivation.domain.conventions import SocMode, validate_soc_mode
from kitaev_derivation.services.biased_bond_exchange import (
    BiasedBondFockResult,
    compute_fock_biased_bond_exchange,
    derive_general_hopping_bond_exchange_symbolic,
)
from kitaev_derivation.services.sparse_fock_oracle import _single_site_operators
from kitaev_derivation.services.three_site_paths import (
    KRAMERS_V62_NP,
    PAULI_LABELS_3Q,
    ThreeSitePathTensorsNum,
    ThreeSitePathTensorsSym,
    compute_three_site_path_tensors_numeric,
    compute_three_site_path_tensors_symbolic,
    decompose_3qubit_pauli_symbolic,
    derive_three_site_third_order_hamiltonian_symbolic,
)

__all__ = [
    "PauliDecomposition3Q",
    "ThreeSiteBDLResult",
    "ThreeSiteOracleResult",
    "ThreeSitePathTensorsNum",
    "ThreeSitePathTensorsSym",
    "build_three_site_hopping_816",
    "build_three_site_kanamori_816",
    "compute_fock_direct_nnn_exchange",
    "compute_three_site_bdl_816",
    "compute_three_site_effective_hamiltonian_816",
    "compute_three_site_kanamori_spectrum",
    "compute_three_site_path_tensors_numeric",
    "compute_three_site_path_tensors_symbolic",
    "decompose_3qubit_pauli_operator",
    "decompose_3qubit_pauli_symbolic",
    "derive_direct_nnn_exchange_symbolic",
    "derive_three_site_third_order_hamiltonian_symbolic",
    "get_three_site_number_operators_816",
]

ComplexArray = NDArray[np.complex128]
FloatArray = NDArray[np.float64]

_PAULI_4_NP: tuple[ComplexArray, ...] = (
    np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.complex128),
    np.array([[0.0, 1.0], [1.0, 0.0]], dtype=np.complex128),
    np.array([[0.0, -1.0j], [1.0j, 0.0]], dtype=np.complex128),
    np.array([[1.0, 0.0], [0.0, -1.0]], dtype=np.complex128),
)

# Exact 816-state 3-hole Fock basis over 18 modes (6 modes per site x 3 sites)
_BASIS_816: tuple[tuple[int, int, int], ...] = tuple(combinations(range(18), 3))
_STATE_TO_IDX_816: dict[tuple[int, int, int], int] = {st: idx for idx, st in enumerate(_BASIS_816)}


def _build_kramers_basis_816() -> ComplexArray:
    """Build exact 816x8 isometry for the 3-site j_eff=1/2 ground manifold P_0."""
    p_basis = np.zeros((816, 8), dtype=np.complex128)
    col = 0
    for s0 in range(2):
        for s1 in range(2):
            for s2 in range(2):
                for a in range(6):
                    va = KRAMERS_V62_NP[a, s0]
                    if abs(va) < 1e-15:
                        continue
                    for b in range(6):
                        vb = KRAMERS_V62_NP[b, s1]
                        if abs(vb) < 1e-15:
                            continue
                        for c in range(6):
                            vc = KRAMERS_V62_NP[c, s2]
                            if abs(vc) < 1e-15:
                                continue
                            p_basis[_STATE_TO_IDX_816[(a, 6 + b, 12 + c)], col] += va * vb * vc
                col += 1
    return p_basis


_P_BASIS_816: ComplexArray = _build_kramers_basis_816()


@dataclass(frozen=True)
class PauliDecomposition3Q:
    """Exact 4^3 = 64-string Pauli expansion of an 8x8 Hermitian 3-qubit operator."""

    coeffs: FloatArray
    parseval_residual: float
    scalar_identity_coeff: float
    nonzero_terms: dict[str, float]

    def coeff(self, pauli_string: str) -> float:
        """Return exact real coefficient c_P = Tr(P O) / 8 for a 3-char string in 'Ixyz'."""
        if len(pauli_string) != 3 or any(ch not in PAULI_LABELS_3Q for ch in pauli_string):
            raise ValueError(
                f"Expected 3-character Pauli string over 'Ixyz', got {pauli_string!r}."
            )
        idx = tuple(PAULI_LABELS_3Q.index(ch) for ch in pauli_string)
        return float(self.coeffs[idx])


@dataclass(frozen=True)
class ThreeSiteOracleResult:
    """Exact 816-state 2nd- and 3rd-order Schrieffer-Wolff effective Hamiltonian on 3 sites."""

    sites: tuple[str, str, str]
    heff_2: ComplexArray
    heff_3: ComplexArray
    pauli_2: PauliDecomposition3Q
    pauli_3: PauliDecomposition3Q
    e0_ground: float
    min_charge_gap: float
    soc_mode: SocMode
    lam_soc: float | None = None


@dataclass(frozen=True)
class ThreeSiteBDLResult:
    """Exact non-perturbative 816-state BDL direct rotation on a 3-site cluster."""

    sites: tuple[str, str, str]
    heff_shift_8x8: ComplexArray
    heff_8x8: ComplexArray
    u_eff_816x8: ComplexArray
    evals_shifted: FloatArray
    e0_ground: float
    soc_mode: SocMode
    lam_soc: float | None = None


def derive_direct_nnn_exchange_symbolic(
    bond: str,
    U: Expr | Symbol,
    J_H: Expr | Symbol,
    t2_prime: Expr | Symbol | float,
    delta: Expr | Symbol | float = 0,
    *,
    convention: str = "spin_12",
) -> dict[str, Expr]:
    """Derive exact O((t2')^2) direct NNN bond superexchange on a geometric NNN bond."""
    t_nnn = nnn_hopping_matrix(bond, t2_prime)
    return derive_general_hopping_bond_exchange_symbolic(
        t_nnn, U, J_H, delta, bond=bond, convention=convention
    )


def compute_fock_direct_nnn_exchange(
    bond: str,
    U: float,
    J_H: float,
    t2_prime: float,
    delta: float = 0.0,
    *,
    soc_mode: SocMode = "soc_projector_charge_denom",
    lam_soc: float | None = None,
    convention: str = "spin_12",
) -> BiasedBondFockResult:
    """Evaluate independent 66-state Fock-space direct NNN O((t2')^2) superexchange."""
    t_nnn_np = np.array(nnn_hopping_matrix(bond, t2_prime).evalf().tolist(), dtype=np.complex128)
    return compute_fock_biased_bond_exchange(
        bond,
        U,
        J_H,
        0.0,
        delta,
        soc_mode=soc_mode,
        lam_soc=lam_soc,
        hopping_matrix=t_nnn_np,
        convention=convention,
    )


def _act_hop_816(state_idx: int, c_mode: int, a_mode: int) -> tuple[int, int] | None:
    """Apply h^dagger_{c_mode} h_{a_mode} on 3-hole Slater determinant with exact CAR sign."""
    st = _BASIS_816[state_idx]
    if a_mode not in st:
        return None
    p = list(st)
    pos = p.index(a_mode)
    sgn = -1 if (pos % 2) else 1
    p.pop(pos)
    if c_mode in p:
        return None
    ins = 0
    while ins < len(p) and p[ins] < c_mode:
        ins += 1
    if ins % 2:
        sgn = -sgn
    p.insert(ins, c_mode)
    return _STATE_TO_IDX_816[(p[0], p[1], p[2])], sgn


def _build_site_bilinear_816(op6: ComplexArray, site: int) -> sparse.csc_matrix:
    rows: list[int] = []
    cols: list[int] = []
    vals: list[complex] = []
    offset = 6 * site
    for k in range(816):
        for r in range(6):
            for c in range(6):
                v = op6[r, c]
                if abs(v) < 1e-15:
                    continue
                res = _act_hop_816(k, offset + r, offset + c)
                if res is not None:
                    rows.append(res[0])
                    cols.append(k)
                    vals.append(v * res[1])
    return sparse.csc_matrix((vals, (rows, cols)), shape=(816, 816), dtype=np.complex128)


def _build_cached_site_ops_816() -> tuple[
    tuple[sparse.csc_matrix, sparse.csc_matrix, sparse.csc_matrix],
    sparse.csc_matrix,
    sparse.csc_matrix,
    sparse.csc_matrix,
    sparse.csc_matrix,
]:
    """Precompute site number, Kanamori unit blocks, and SOC matrices on 816-state Fock space."""
    n6, s6, l_hole6, h_so_unit6 = _single_site_operators()
    eye816 = sparse.identity(816, dtype=np.complex128, format="csc")
    n_ops = tuple(_build_site_bilinear_816(n6, s) for s in range(3))

    n_sq_sum = sparse.csc_matrix((816, 816), dtype=np.complex128)
    s_sq_sum = sparse.csc_matrix((816, 816), dtype=np.complex128)
    l_sq_sum = sparse.csc_matrix((816, 816), dtype=np.complex128)
    h_so_tot = sparse.csc_matrix((816, 816), dtype=np.complex128)

    for s in range(3):
        dn = n_ops[s] - eye816
        n_sq_sum = n_sq_sum + (dn @ dn)
        for smat in s6:
            si = _build_site_bilinear_816(smat, s)
            s_sq_sum = s_sq_sum + (si @ si)
        for lmat in l_hole6:
            li = _build_site_bilinear_816(lmat, s)
            l_sq_sum = l_sq_sum + (li @ li)
        h_so_tot = h_so_tot + _build_site_bilinear_816(h_so_unit6, s)

    return (n_ops[0], n_ops[1], n_ops[2]), n_sq_sum, s_sq_sum, l_sq_sum, h_so_tot


_N_OPS_816, _N_SQ_816, _S_SQ_816, _L_SQ_816, _H_SO_816 = _build_cached_site_ops_816()
_N_DIAGS_816: tuple[FloatArray, FloatArray, FloatArray] = (
    np.asarray(np.real(_N_OPS_816[0].diagonal()), dtype=np.float64),
    np.asarray(np.real(_N_OPS_816[1].diagonal()), dtype=np.float64),
    np.asarray(np.real(_N_OPS_816[2].diagonal()), dtype=np.float64),
)
_NEUTRAL_MASK_816: NDArray[np.bool_] = (
    np.isclose(_N_DIAGS_816[0], 1.0)
    & np.isclose(_N_DIAGS_816[1], 1.0)
    & np.isclose(_N_DIAGS_816[2], 1.0)
)
_TRIPLE_MASK_816: NDArray[np.bool_] = (
    np.isclose(_N_DIAGS_816[0], 3.0)
    | np.isclose(_N_DIAGS_816[1], 3.0)
    | np.isclose(_N_DIAGS_816[2], 3.0)
)
_SINGLE_DOUBLON_MASK_816: NDArray[np.bool_] = (~_NEUTRAL_MASK_816) & (~_TRIPLE_MASK_816)
_Q_CHARGE_MASK_816: NDArray[np.bool_] = ~_NEUTRAL_MASK_816


def get_three_site_number_operators_816() -> tuple[
    sparse.csc_matrix, sparse.csc_matrix, sparse.csc_matrix
]:
    """Return cached sparse hole-number operators (N_0, N_1, N_2) on the 816-state basis."""
    return _N_OPS_816


def build_three_site_kanamori_816(
    U: float,
    J_H: float,
    site_potentials: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> ComplexArray:
    """Build exact 816x816 Kanamori + scalar onsite potential matrix."""
    for name, val in (
        ("U", U),
        ("J_H", J_H),
        *[(f"eps_{i}", e) for i, e in enumerate(site_potentials)],
    ):
        if not math.isfinite(val):
            raise ValueError(f"{name} must be finite, got {val!r}.")
    mat = 0.5 * (U - 3.0 * J_H) * _N_SQ_816 - 2.0 * J_H * _S_SQ_816 - 0.5 * J_H * _L_SQ_816
    for s, eps_s in enumerate(site_potentials):
        if eps_s != 0.0:
            mat = mat + eps_s * _N_OPS_816[s]
    arr = np.asarray(mat.toarray(), dtype=np.complex128)
    return np.asarray(0.5 * (arr + arr.conj().T), dtype=np.complex128)


def build_three_site_hopping_816(
    cluster: ClusterGraph,
    subs: dict[Symbol, float] | None = None,
) -> ComplexArray:
    """Build exact 816x816 Hermitian hopping operator H_t = -sum_{u<v} (h_u^dag T_{uv} h_v + h.c.)."""
    if cluster.num_sites != 3:
        raise ValueError(f"Expected 3-site ClusterGraph, got {cluster.num_sites} sites.")
    rows: list[int] = []
    cols: list[int] = []
    vals: list[complex] = []

    for link in cluster.links:
        sa = cluster.site_index(link.to_site)
        sb = cluster.site_index(link.from_site)
        t_orb = cluster.numeric_hopping_matrix(link.to_site, link.from_site, subs=subs)
        t6 = np.kron(np.eye(2, dtype=np.complex128), t_orb)
        oa, ob = 6 * sa, 6 * sb
        for k in range(816):
            for r in range(6):
                for c in range(6):
                    v = t6[r, c]
                    if abs(v) < 1e-15:
                        continue
                    res1 = _act_hop_816(k, oa + r, ob + c)
                    if res1 is not None:
                        rows.append(res1[0])
                        cols.append(k)
                        vals.append(-v * res1[1])
                    res2 = _act_hop_816(k, ob + c, oa + r)
                    if res2 is not None:
                        rows.append(res2[0])
                        cols.append(k)
                        vals.append(-np.conj(v) * res2[1])
    mat = sparse.csc_matrix((vals, (rows, cols)), shape=(816, 816), dtype=np.complex128).toarray()
    return np.asarray(mat, dtype=np.complex128)


def compute_three_site_kanamori_spectrum(
    U: float, J_H: float
) -> tuple[float, list[tuple[float, int]], list[tuple[float, int]]]:
    """Return `(e0_ground, d4_d5_d6_gaps, d3_d6_d6_gaps)` with exact multiplicities on 816 states."""
    v_kan = build_three_site_kanamori_816(U, J_H)
    e0 = float(np.linalg.eigvalsh(v_kan[np.ix_(_NEUTRAL_MASK_816, _NEUTRAL_MASK_816)])[0])

    e_d4 = (
        np.linalg.eigvalsh(v_kan[np.ix_(_SINGLE_DOUBLON_MASK_816, _SINGLE_DOUBLON_MASK_816)]) - e0
    )
    v_d4, c_d4 = np.unique(np.round(e_d4, 10), return_counts=True)
    d4_gaps = [(float(v), int(c)) for v, c in zip(v_d4, c_d4, strict=True)]

    e_d3 = np.linalg.eigvalsh(v_kan[np.ix_(_TRIPLE_MASK_816, _TRIPLE_MASK_816)]) - e0
    v_d3, c_d3 = np.unique(np.round(e_d3, 10), return_counts=True)
    d3_gaps = [(float(v), int(c)) for v, c in zip(v_d3, c_d3, strict=True)]
    return e0, d4_gaps, d3_gaps


def decompose_3qubit_pauli_operator(
    op_8x8: ComplexArray,
    *,
    zero_tol: float = 1e-14,
) -> PauliDecomposition3Q:
    """Decompose an 8x8 Hermitian 3-qubit operator over all 4^3 = 64 Pauli strings in 'Ixyz'."""
    if op_8x8.shape != (8, 8):
        raise ValueError(f"Expected (8, 8) operator, got {op_8x8.shape}.")
    coeffs = np.zeros((4, 4, 4), dtype=np.float64)
    nonzero: dict[str, float] = {}
    for a in range(4):
        for b in range(4):
            p_ab = np.kron(_PAULI_4_NP[a], _PAULI_4_NP[b])
            for c in range(4):
                op_abc = np.kron(p_ab, _PAULI_4_NP[c])
                val = float(np.real(np.trace(op_8x8 @ op_abc) / 8.0))
                coeffs[a, b, c] = val
                if abs(val) > zero_tol:
                    label = f"{PAULI_LABELS_3Q[a]}{PAULI_LABELS_3Q[b]}{PAULI_LABELS_3Q[c]}"
                    nonzero[label] = val
    frob2 = float(np.sum(np.abs(op_8x8) ** 2))
    parseval = float(abs(frob2 - 8.0 * float(np.sum(coeffs**2))))
    return PauliDecomposition3Q(
        coeffs=coeffs,
        parseval_residual=parseval,
        scalar_identity_coeff=float(coeffs[0, 0, 0]),
        nonzero_terms=nonzero,
    )


def _three_site_active_partition(
    U: float,
    J_H: float,
    site_potentials: tuple[float, float, float],
    *,
    soc_mode: SocMode,
    lam_soc: float | None = None,
) -> tuple[ComplexArray, ComplexArray, ComplexArray, float]:
    """Return `(h0_816, q_basis, hq_shifted, e0)` for explicit SOC mode on 3 sites."""
    validated_lam = validate_soc_mode(soc_mode, lam_soc)
    v_kan = build_three_site_kanamori_816(U, J_H, site_potentials)
    if soc_mode == "finite_soc_full66":
        assert validated_lam is not None
        h0 = np.asarray(v_kan + validated_lam * _H_SO_816.toarray(), dtype=np.complex128)
        comp = np.eye(816, dtype=np.complex128) - _P_BASIS_816 @ _P_BASIS_816.conj().T
        w_q, v_q = np.linalg.eigh(0.5 * (comp + comp.conj().T))
        q_basis = np.asarray(v_q[:, w_q > 0.5], dtype=np.complex128)
    else:
        h0 = v_kan
        q_idx = np.where(_Q_CHARGE_MASK_816)[0]
        q_basis = np.eye(816, dtype=np.complex128)[:, q_idx]

    e0 = float(np.real(np.trace(_P_BASIS_816.conj().T @ h0 @ _P_BASIS_816) / 8.0))
    hq = q_basis.conj().T @ (h0 - e0 * np.eye(816, dtype=np.complex128)) @ q_basis
    hq = np.asarray(0.5 * (hq + hq.conj().T), dtype=np.complex128)
    min_gap = float(np.min(np.linalg.eigvalsh(hq)))
    if min_gap <= 0.0:
        raise ValueError(
            f"Positive 3-site excitation gap violated: min_gap={min_gap:.6g} "
            f"(U={U}, J_H={J_H}, site_potentials={site_potentials}, soc_mode={soc_mode!r})."
        )
    return h0, q_basis, hq, e0


def compute_three_site_effective_hamiltonian_816(
    cluster: ClusterGraph,
    U: float,
    J_H: float,
    *,
    subs: dict[Symbol, float] | None = None,
    soc_mode: SocMode = "soc_projector_charge_denom",
    lam_soc: float | None = None,
) -> ThreeSiteOracleResult:
    """Evaluate exact 816-state 2nd- and 3rd-order Schrieffer-Wolff H_eff on a 3-site cluster."""
    if cluster.num_sites != 3:
        raise ValueError(f"Expected 3-site ClusterGraph, got {cluster.num_sites} sites.")
    validated_lam = validate_soc_mode(soc_mode, lam_soc)
    pots = cluster.numeric_potentials(subs=subs)
    assert len(pots) == 3
    _, q_basis, hq, e0 = _three_site_active_partition(
        U, J_H, (pots[0], pots[1], pots[2]), soc_mode=soc_mode, lam_soc=validated_lam
    )
    min_gap = float(np.min(np.linalg.eigvalsh(hq)))
    rq = np.linalg.inv(hq)

    ht = build_three_site_hopping_816(cluster, subs=subs)
    vpq = _P_BASIS_816.conj().T @ ht @ q_basis
    vqq = q_basis.conj().T @ ht @ q_basis
    vqp = vpq.conj().T

    heff_2 = np.asarray(-vpq @ rq @ vqp, dtype=np.complex128)
    heff_2 = 0.5 * (heff_2 + heff_2.conj().T)
    heff_3 = np.asarray(vpq @ rq @ vqq @ rq @ vqp, dtype=np.complex128)
    heff_3 = 0.5 * (heff_3 + heff_3.conj().T)

    return ThreeSiteOracleResult(
        sites=(cluster.sites[0], cluster.sites[1], cluster.sites[2]),
        heff_2=heff_2,
        heff_3=heff_3,
        pauli_2=decompose_3qubit_pauli_operator(heff_2),
        pauli_3=decompose_3qubit_pauli_operator(heff_3),
        e0_ground=e0,
        min_charge_gap=min_gap,
        soc_mode=soc_mode,
        lam_soc=validated_lam,
    )


def compute_three_site_bdl_816(
    cluster: ClusterGraph,
    U: float,
    J_H: float,
    *,
    g_scale: float = 1.0,
    subs: dict[Symbol, float] | None = None,
    soc_mode: SocMode = "soc_projector_charge_denom",
    lam_soc: float | None = None,
) -> ThreeSiteBDLResult:
    """Compute exact non-perturbative BDL direct rotation on the 816-state 3-site Fock space.

    Uses zero-cancellation block Rayleigh quotient and polar alignment so `u_eff_816x8` is the
    canonical BDL isometry (`u_eff^dagger (H - E_0) u_eff == heff_shift_8x8` and
    `u_eff^dagger (N_i - 1) u_eff` gives the exact BDL-dressed charge-density operator).
    """
    if cluster.num_sites != 3:
        raise ValueError(f"Expected 3-site ClusterGraph, got {cluster.num_sites} sites.")
    validated_lam = validate_soc_mode(soc_mode, lam_soc)
    pots = cluster.numeric_potentials(subs=subs)
    assert len(pots) == 3
    _, q_basis, hq, e0 = _three_site_active_partition(
        U, J_H, (pots[0], pots[1], pots[2]), soc_mode=soc_mode, lam_soc=validated_lam
    )

    ht = build_three_site_hopping_816(cluster, subs=subs)
    vpq = _P_BASIS_816.conj().T @ ht @ q_basis
    vqq = q_basis.conj().T @ ht @ q_basis
    vpp = _P_BASIS_816.conj().T @ ht @ _P_BASIS_816

    n_q = hq.shape[0]
    h_act = np.zeros((8 + n_q, 8 + n_q), dtype=np.complex128)
    h_act[:8, :8] = g_scale * vpp
    h_act[:8, 8:] = g_scale * vpq
    h_act[8:, :8] = g_scale * vpq.conj().T
    h_act[8:, 8:] = hq + g_scale * vqq
    h_act = 0.5 * (h_act + h_act.conj().T)

    _, evecs = np.linalg.eigh(h_act)
    proj_weights = np.sum(np.abs(evecs[:8, :]) ** 2, axis=0)
    idx8 = np.argsort(proj_weights)[-8:]
    sub_vecs = evecs[:, idx8]

    w_mat, _, vh_mat = np.linalg.svd(sub_vecs[:8, :])
    u_align = w_mat @ vh_mat
    u_act = sub_vecs @ u_align.conj().T
    u_p = u_act[:8, :]
    u_q = u_act[8:, :]

    heff_shift = (
        g_scale
        * (u_p.conj().T @ vpp @ u_p + u_p.conj().T @ vpq @ u_q + u_q.conj().T @ vpq.conj().T @ u_p)
        + u_q.conj().T @ (hq + g_scale * vqq) @ u_q
    )
    heff_shift = np.asarray(0.5 * (heff_shift + heff_shift.conj().T), dtype=np.complex128)
    sub_evals = np.asarray(np.linalg.eigvalsh(heff_shift), dtype=np.float64)
    pq_basis = np.hstack([_P_BASIS_816, q_basis])
    u_eff_816x8 = np.asarray(pq_basis @ u_act, dtype=np.complex128)
    heff_8x8 = np.asarray(heff_shift + e0 * np.eye(8, dtype=np.complex128), dtype=np.complex128)
    return ThreeSiteBDLResult(
        sites=(cluster.sites[0], cluster.sites[1], cluster.sites[2]),
        heff_shift_8x8=heff_shift,
        heff_8x8=heff_8x8,
        u_eff_816x8=u_eff_816x8,
        evals_shifted=sub_evals,
        e0_ground=e0,
        soc_mode=soc_mode,
        lam_soc=validated_lam,
    )
