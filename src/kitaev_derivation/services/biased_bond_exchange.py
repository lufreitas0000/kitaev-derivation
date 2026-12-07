"""Voltage/scalar-biased two-site bond superexchange at O(t^2) and exact DM selection rule.

Implements Issue #2 (KD-03): extends the second-order Hubbard-Kanamori -> j_eff=1/2
Schrieffer-Wolff derivation to a scalar onsite potential difference

    H_E = (delta / 2) * (n_i - n_j),    delta = epsilon_i - epsilon_j,

where n_i = h_i^dagger h_i is the hole number operator at site i and delta has energy units.
In the fixed two-hole sector (n_i + n_j = 2), virtual doublon configurations carry directed
charge-transfer gaps:

    Delta_L^(i) = Delta_L + delta   (doublon at i, holon at j),
    Delta_L^(j) = Delta_L - delta   (doublon at j, holon at i),

with Delta_0 = U + 2 J_H, Delta_1 = U - 3 J_H, Delta_2 = U - J_H, requiring
Delta_L - |delta| > 0 for all L in {0, 1, 2}.

Provides:
  1. Exact CAR-AST biased Schrieffer-Wolff operator construction matching schrieffer_wolff.py.
  2. Exact SymPy F_L-multiplet contraction for arbitrary 3x3 real hopping matrices T_{ij}
     (enabling both fast symmetric derivations and explicit asymmetric-hopping DM tests).
  3. Independent 66-state scipy.sparse Fock-space oracle with H_E included (both perturbative
     resolvent in soc_projector_charge_denom / finite_soc_full66 modes and non-perturbative BDL).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import sympy as sp
from numpy.typing import NDArray
from scipy import sparse
from sympy import Expr, Matrix, Symbol

from kitaev_derivation.domain.algebra import (
    AbstractQuantumOperator,
    MultipletProjector,
    OperatorString,
    OperatorSum,
    ParticleProjector,
    ScaledOperator,
    collect_terms,
)
from kitaev_derivation.domain.conventions import (
    ORBITALS,
    SPINS,
    SocMode,
    kramers_doublet_vectors,
    pauli_matrices,
    validate_soc_mode,
)
from kitaev_derivation.domain.kanamori_soc import d4_multiplet_basis, kanamori_eigenvalues
from kitaev_derivation.services.kinetic_hopping import (
    build_t1_operator,
    build_tm1_operator,
    directional_hopping_matrix,
)
from kitaev_derivation.services.schrieffer_wolff import _combine_directed_channel
from kitaev_derivation.services.sparse_fock_oracle import (
    _act_hop,
    _build_hopping_66,
    _build_kanamori_66,
    _build_site_bilinear,
    _kramers_basis_66,
    _single_site_operators,
)

ComplexArray = NDArray[np.complex128]
FloatArray = NDArray[np.float64]

_MODES_6: tuple[tuple[str, str], ...] = tuple((o, s) for s in SPINS for o in ORBITALS)


def _build_exact_fl_tensors() -> dict[str, dict[tuple[int, int, int, int], Expr]]:
    """Precompute exact SymPy F_L(s1, s2, s3, s4) = <s1| h_{s2} P_L^(2) h^dagger_{s3} |s4>."""
    d4 = d4_multiplet_basis()

    def _amp(
        bstate: dict[tuple[tuple[str, str], tuple[str, str]], Expr],
        m3: tuple[str, str],
        m4: tuple[str, str],
    ) -> Expr:
        if m3 == m4:
            return sp.Integer(0)
        if m3 < m4:
            return bstate.get((m3, m4), sp.Integer(0))
        return -bstate.get((m4, m3), sp.Integer(0))

    tensors: dict[str, dict[tuple[int, int, int, int], Expr]] = {}
    for l_key, bstates in d4.items():
        entries: dict[tuple[int, int, int, int], Expr] = {}
        for s1 in range(6):
            for s2 in range(6):
                for s3 in range(6):
                    for s4 in range(6):
                        val: Expr = sp.Integer(0)
                        for b in bstates:
                            a_left = sp.conjugate(_amp(b, _MODES_6[s2], _MODES_6[s1]))
                            if a_left == 0:
                                continue
                            a_right = _amp(b, _MODES_6[s3], _MODES_6[s4])
                            if a_right != 0:
                                val += a_left * a_right
                        val = sp.simplify(val)
                        if val != 0:
                            entries[(s1, s2, s3, s4)] = val
        tensors[l_key] = entries
    return tensors


_EXACT_FL_TENSORS: dict[str, dict[tuple[int, int, int, int], Expr]] = _build_exact_fl_tensors()
_KRAMERS_V62: Matrix = Matrix.hstack(*kramers_doublet_vectors())


@dataclass(frozen=True)
class BiasedBondFockResult:
    """Independent 66-state Fock-space second-order exchange on a scalar-biased bond."""

    J: float
    K: float
    Gamma: float
    Gamma_prime: float
    D_x: float
    D_y: float
    D_z: float
    scalar_id: float
    J_matrix: FloatArray
    heff_4x4: ComplexArray
    e0_ground: float
    min_d4_gap: float
    delta: float
    soc_mode: SocMode = "soc_projector_charge_denom"
    lam_soc: float | None = None


def validate_biased_charge_gaps(U: float, J_H: float, delta: float) -> float:
    """Validate finite parameters and strictly positive directed charge gaps Delta_L - |delta| > 0.

    Returns the minimum directed doublon gap min_L (Delta_L - |delta|).
    """
    for name, val in (("U", U), ("J_H", J_H), ("delta", delta)):
        if not math.isfinite(val):
            raise ValueError(f"{name} must be finite, got {val!r}.")
    gaps = (
        U + 2.0 * J_H - abs(delta),
        U - 3.0 * J_H - abs(delta),
        U - J_H - abs(delta),
    )
    min_gap = min(gaps)
    if min_gap <= 0.0:
        raise ValueError(
            "Positive biased charge-gap domain violated: require Delta_L - |delta| > 0 for all "
            f"L in {{0,1,2}}, got min_gap={min_gap:.6g} for U={U}, J_H={J_H}, delta={delta}."
        )
    return float(min_gap)


def apply_biased_resolvent(
    h_t1: OperatorSum,
    U: Expr | Symbol,
    J_H: Expr | Symbol,
    bias_shift: Expr | Symbol | float = 0,
    site: str | None = None,
) -> OperatorSum:
    """Apply directed Kanamori resolvent R = -(Delta_L + bias_shift)^{-1} P_{[L]} to T_1."""
    shift = sp.sympify(bias_shift)
    resolved_terms: list[AbstractQuantumOperator] = []

    for term in h_t1.terms:
        if not isinstance(term, ScaledOperator) or not isinstance(term.op, OperatorString):
            resolved_terms.append(term)
            continue

        factors = term.op.factors
        p2_idx = next(
            (i for i, f in enumerate(factors) if isinstance(f, ParticleProjector) and f.holes == 2),
            None,
        )
        if p2_idx is None:
            resolved_terms.append(term)
            continue

        p2 = factors[p2_idx]
        assert isinstance(p2, ParticleProjector)
        proj_site = site if site is not None else p2.site
        eig_map = kanamori_eigenvalues(U, J_H, proj_site)

        for label, delta_e in eig_map.items():
            new_factors = list(factors)
            new_factors[p2_idx] = MultipletProjector(label.L_label, proj_site)
            new_scalar = -term.scalar / (delta_e + shift)
            resolved_terms.append(ScaledOperator(new_scalar, OperatorString(tuple(new_factors))))

    return OperatorSum(tuple(resolved_terms))


def compute_biased_bond_effective_hamiltonian(
    bond: str,
    U: Expr | Symbol,
    J_H: Expr | Symbol,
    t2: Expr | Symbol | float,
    delta: Expr | Symbol | float = 0,
    site_i: str = "i",
    site_j: str = "j",
    *,
    t1: Expr | Symbol | float = 0,
    t3: Expr | Symbol | float = 0,
    t4: Expr | Symbol | float = 0,
) -> OperatorSum:
    """Build exact CAR-AST O(t^2) biased-bond SW operator H_eff^(2)(delta).

    Channel 1 (doublon at site_i, holon at site_j) carries denominator Delta_L + delta.
    Channel 2 (doublon at site_j, holon at site_i) carries denominator Delta_L - delta.
    At delta = 0 this reduces identically to compute_bond_effective_hamiltonian.
    """
    d_sym = sp.sympify(delta)
    t1_ij = build_t1_operator(bond, t2=t2, to_site=site_i, from_site=site_j, t1=t1, t3=t3, t4=t4)
    tm1_ji = build_tm1_operator(bond, t2=t2, to_site=site_j, from_site=site_i, t1=t1, t3=t3, t4=t4)

    t1_ji = build_t1_operator(bond, t2=t2, to_site=site_j, from_site=site_i, t1=t1, t3=t3, t4=t4)
    tm1_ij = build_tm1_operator(bond, t2=t2, to_site=site_i, from_site=site_j, t1=t1, t3=t3, t4=t4)

    terms = _combine_directed_channel(
        tm1_ji, apply_biased_resolvent(t1_ij, U, J_H, bias_shift=d_sym, site=site_i)
    )
    terms.extend(
        _combine_directed_channel(
            tm1_ij, apply_biased_resolvent(t1_ji, U, J_H, bias_shift=-d_sym, site=site_j)
        )
    )
    return collect_terms(OperatorSum(tuple(terms)))


def _single_channel_kramers_matrix_4x4(t_orb_to_from: Matrix) -> dict[str, Matrix]:
    """Return exact 4x4 Kramers-projected A_{i,L} = P_0 T_{-1,j<-i} P_{i,L}^{(2)} T_{1,i<-j} P_0.

    Here `t_orb_to_from` is the 3x3 orbital matrix T_{ij} for hopping j -> i (so T_{ji} = T_{ij}^H).
    The 4x4 basis order is (|+,+>, |+,->, |-,+>, |-,->) for (site_i, site_j).
    """
    t6_ij = sp.kronecker_product(sp.eye(2), t_orb_to_from)
    t6_ji = t6_ij.H
    vt_ji = _KRAMERS_V62.H * t6_ji  # 2x6
    tv_ij = t6_ij * _KRAMERS_V62  # 6x2

    out: dict[str, Matrix] = {}
    for l_key, fl_entries in _EXACT_FL_TENSORS.items():
        m4 = sp.zeros(4, 4)
        for (si_p, s2, s3, si), fval in fl_entries.items():
            for pi_p in range(2):
                vi_p = sp.conjugate(_KRAMERS_V62[si_p, pi_p])
                if vi_p == 0:
                    continue
                for pi in range(2):
                    vi = _KRAMERS_V62[si, pi]
                    if vi == 0:
                        continue
                    fac_i = vi_p * vi * fval
                    for pj_p in range(2):
                        vj_p = vt_ji[pj_p, s2]
                        if vj_p == 0:
                            continue
                        for pj in range(2):
                            vj = tv_ij[s3, pj]
                            if vj == 0:
                                continue
                            m4[2 * pi_p + pj_p, 2 * pi + pj] += fac_i * vj_p * vj
        out[l_key] = m4.applyfunc(sp.expand)
    return out


def _swap_two_qubit_sites(m4: Matrix) -> Matrix:
    """Conjugate a 4x4 matrix by the site-swap operator SWAP |a, b> = |b, a>."""
    perm = (0, 2, 1, 3)
    swapped = sp.zeros(4, 4)
    for r in range(4):
        for c in range(4):
            swapped[r, c] = m4[perm[r], perm[c]]
    return swapped


def compute_biased_bond_channel_matrices_symbolic(
    t_orb_ij: Matrix,
) -> tuple[dict[str, Matrix], dict[str, Matrix]]:
    """Return exact 4x4 directed doublon matrices (A_{i,L}, A_{j,L}) in Kramers basis.

    For H_hop = -h_i^dagger T_{ij} h_j - h_j^dagger T_{ij}^H h_i:
        H_eff^(2)(delta) = -sum_L [ A_{i,L} / (Delta_L + delta) + A_{j,L} / (Delta_L - delta) ],
        delta N_i^(2)(delta) = +sum_L [ A_{i,L} / (Delta_L + delta)^2 - A_{j,L} / (Delta_L - delta)^2 ].
    """
    a_i = _single_channel_kramers_matrix_4x4(t_orb_ij)
    # Channel j-doublon has hopping i -> j with matrix T_{ji} = T_{ij}^H, then swap sites (j, i) -> (i, j)
    a_j_raw = _single_channel_kramers_matrix_4x4(t_orb_ij.H)
    a_j = {l_key: _swap_two_qubit_sites(mat) for l_key, mat in a_j_raw.items()}
    return a_i, a_j


def _extract_pauli_and_tensor_from_4x4_sym(
    m4: Matrix,
    bond: str,
    convention: str,
) -> dict[str, Expr]:
    """Extract scalar identity, all 9 J_{ab}, (J, K, Gamma, Gamma'), and (D_x, D_y, D_z)."""
    paulis = pauli_matrices()
    axes = ("x", "y", "z")
    scale = sp.Integer(4) if convention == "spin_12" else sp.Integer(1)
    if convention not in ("spin_12", "pauli"):
        raise ValueError(f"Unknown convention {convention!r}; expected 'spin_12' or 'pauli'.")

    scalar_id = sp.cancel(sp.expand(sp.trace(m4) / 4))
    j_mat: dict[tuple[str, str], Expr] = {}
    for a in axes:
        for b in axes:
            op_ab = sp.kronecker_product(paulis[a], paulis[b])
            c_pauli = sp.cancel(sp.expand(sp.trace(m4 * op_ab) / 4))
            j_mat[(a, b)] = sp.cancel(scale * c_pauli)

    if bond == "z":
        j_iso = sp.cancel((j_mat[("x", "x")] + j_mat[("y", "y")]) / 2)
        k_val = sp.cancel(j_mat[("z", "z")] - j_iso)
        gamma = sp.cancel((j_mat[("x", "y")] + j_mat[("y", "x")]) / 2)
        gamma_p = sp.cancel(
            (j_mat[("x", "z")] + j_mat[("z", "x")] + j_mat[("y", "z")] + j_mat[("z", "y")]) / 4
        )
    elif bond == "x":
        j_iso = sp.cancel((j_mat[("y", "y")] + j_mat[("z", "z")]) / 2)
        k_val = sp.cancel(j_mat[("x", "x")] - j_iso)
        gamma = sp.cancel((j_mat[("y", "z")] + j_mat[("z", "y")]) / 2)
        gamma_p = sp.cancel(
            (j_mat[("x", "y")] + j_mat[("y", "x")] + j_mat[("x", "z")] + j_mat[("z", "x")]) / 4
        )
    elif bond == "y":
        j_iso = sp.cancel((j_mat[("x", "x")] + j_mat[("z", "z")]) / 2)
        k_val = sp.cancel(j_mat[("y", "y")] - j_iso)
        gamma = sp.cancel((j_mat[("x", "z")] + j_mat[("z", "x")]) / 2)
        gamma_p = sp.cancel(
            (j_mat[("x", "y")] + j_mat[("y", "x")] + j_mat[("y", "z")] + j_mat[("z", "y")]) / 4
        )
    else:
        raise ValueError(f"Unsupported bond {bond!r}; expected one of ('x', 'y', 'z').")

    d_x = sp.cancel((j_mat[("y", "z")] - j_mat[("z", "y")]) / 2)
    d_y = sp.cancel((j_mat[("z", "x")] - j_mat[("x", "z")]) / 2)
    d_z = sp.cancel((j_mat[("x", "y")] - j_mat[("y", "x")]) / 2)

    out: dict[str, Expr] = {
        "scalar_id": scalar_id,
        "J": j_iso,
        "K": k_val,
        "Gamma": gamma,
        "Gamma_prime": gamma_p,
        "D_x": d_x,
        "D_y": d_y,
        "D_z": d_z,
    }
    for a in axes:
        for b in axes:
            out[f"J_{a}{b}"] = j_mat[(a, b)]
    return out


def derive_general_hopping_bond_exchange_symbolic(
    t_orb_ij: Matrix,
    U: Expr | Symbol,
    J_H: Expr | Symbol,
    delta: Expr | Symbol | float = 0,
    *,
    bond: str = "z",
    convention: str = "spin_12",
) -> dict[str, Expr]:
    """Derive exact O(t^2) biased-bond exchange for an arbitrary 3x3 orbital matrix T_{ij}.

    Supports both symmetric and asymmetric hopping matrices so tests can verify the exact
    null-DM theorem for symmetric T_{ij} and nonzero DM for asymmetric T_{ij} != T_{ij}^T.
    """
    u_s, jh_s, d_s = sp.sympify(U), sp.sympify(J_H), sp.sympify(delta)
    deltas = {
        "P_[L=0]": u_s + 2 * jh_s,
        "P_[L=1]": u_s - 3 * jh_s,
        "P_[L=2]": u_s - jh_s,
    }
    a_i, a_j = compute_biased_bond_channel_matrices_symbolic(t_orb_ij)
    heff = sp.zeros(4, 4)
    for l_key, dl in deltas.items():
        heff -= a_i[l_key] / (dl + d_s) + a_j[l_key] / (dl - d_s)
    return _extract_pauli_and_tensor_from_4x4_sym(heff, bond=bond, convention=convention)


def derive_biased_bond_exchange_symbolic(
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
    include_zero_bias_diffs: bool = True,
) -> dict[str, Expr]:
    """Derive exact O(t^2) voltage/scalar-biased bond exchange (J, K, Gamma, Gamma', D, J_ab).

    Uses real symmetric Rau-Lee-Kee hopping T_bond(t1, t2, t3, t4) and scalar onsite bias
    H_E = (delta / 2) * (n_i - n_j). When `include_zero_bias_diffs=True`, also populates
    `dJ`, `dK`, `dGamma`, `dGamma_prime`, and `d_scalar_id` relative to delta = 0.
    """
    t_mat = directional_hopping_matrix(bond, t2=t2, t1=t1, t3=t3, t4=t4)
    res = derive_general_hopping_bond_exchange_symbolic(
        t_mat, U, J_H, delta, bond=bond, convention=convention
    )
    if include_zero_bias_diffs:
        res0 = derive_general_hopping_bond_exchange_symbolic(
            t_mat, U, J_H, 0, bond=bond, convention=convention
        )
        res["dJ"] = sp.cancel(res["J"] - res0["J"])
        res["dK"] = sp.cancel(res["K"] - res0["K"])
        res["dGamma"] = sp.cancel(res["Gamma"] - res0["Gamma"])
        res["dGamma_prime"] = sp.cancel(res["Gamma_prime"] - res0["Gamma_prime"])
        res["d_scalar_id"] = sp.cancel(res["scalar_id"] - res0["scalar_id"])
    return res


def _build_general_hopping_66(t_orb_ij: ComplexArray) -> ComplexArray:
    """Build 66x66 hopping operator -h_0^dagger T_{01} h_1 - h_1^dagger T_{01}^dagger h_0."""
    if t_orb_ij.shape != (3, 3):
        raise ValueError(f"Expected 3x3 orbital hopping matrix, got {t_orb_ij.shape}.")
    t6 = np.kron(np.eye(2, dtype=np.complex128), np.asarray(t_orb_ij, dtype=np.complex128))
    rows: list[int] = []
    cols: list[int] = []
    vals: list[complex] = []
    for k in range(66):
        for r in range(6):
            for c in range(6):
                v = t6[r, c]
                if abs(v) < 1e-15:
                    continue
                res1 = _act_hop(k, r, 6 + c)
                if res1 is not None:
                    rows.append(res1[0])
                    cols.append(k)
                    vals.append(-v * res1[1])
                res2 = _act_hop(k, 6 + c, r)
                if res2 is not None:
                    rows.append(res2[0])
                    cols.append(k)
                    vals.append(-np.conj(v) * res2[1])
    mat = sparse.csc_matrix((vals, (rows, cols)), shape=(66, 66), dtype=np.complex128).toarray()
    return np.asarray(mat, dtype=np.complex128)


def _extract_full_tensor_num(
    heff_4x4: ComplexArray,
    bond: str,
    convention: str,
) -> tuple[float, float, float, float, float, float, float, float, FloatArray]:
    """Extract (J, K, Gamma, Gamma', Dx, Dy, Dz, scalar_id, J_matrix) from a 4x4 Hermitian matrix."""
    if convention not in ("spin_12", "pauli"):
        raise ValueError(f"Unknown convention {convention!r}; expected 'spin_12' or 'pauli'.")
    paulis = (
        np.array([[0, 1], [1, 0]], dtype=np.complex128),
        np.array([[0, -1j], [1j, 0]], dtype=np.complex128),
        np.array([[1, 0], [0, -1]], dtype=np.complex128),
    )
    scale = 4.0 if convention == "spin_12" else 1.0
    ops = [0.5 * p for p in paulis]
    scalar_id = float(np.real(np.trace(heff_4x4) / 4.0))
    j_mat = np.zeros((3, 3), dtype=np.float64)
    for a in range(3):
        for b in range(3):
            j_mat[a, b] = float(np.real(scale * np.trace(heff_4x4 @ np.kron(ops[a], ops[b]))))

    if bond == "z":
        j_iso = 0.5 * (j_mat[0, 0] + j_mat[1, 1])
        k_val = j_mat[2, 2] - j_iso
        gamma = 0.5 * (j_mat[0, 1] + j_mat[1, 0])
        gamma_p = 0.25 * (j_mat[0, 2] + j_mat[2, 0] + j_mat[1, 2] + j_mat[2, 1])
    elif bond == "x":
        j_iso = 0.5 * (j_mat[1, 1] + j_mat[2, 2])
        k_val = j_mat[0, 0] - j_iso
        gamma = 0.5 * (j_mat[1, 2] + j_mat[2, 1])
        gamma_p = 0.25 * (j_mat[0, 1] + j_mat[1, 0] + j_mat[0, 2] + j_mat[2, 0])
    elif bond == "y":
        j_iso = 0.5 * (j_mat[0, 0] + j_mat[2, 2])
        k_val = j_mat[1, 1] - j_iso
        gamma = 0.5 * (j_mat[0, 2] + j_mat[2, 0])
        gamma_p = 0.25 * (j_mat[0, 1] + j_mat[1, 0] + j_mat[1, 2] + j_mat[2, 1])
    else:
        raise ValueError(f"Unsupported bond {bond!r}; expected one of ('x', 'y', 'z').")

    d_x = 0.5 * (j_mat[1, 2] - j_mat[2, 1])
    d_y = 0.5 * (j_mat[2, 0] - j_mat[0, 2])
    d_z = 0.5 * (j_mat[0, 1] - j_mat[1, 0])
    return (
        float(j_iso),
        float(k_val),
        float(gamma),
        float(gamma_p),
        float(d_x),
        float(d_y),
        float(d_z),
        scalar_id,
        j_mat,
    )


def build_biased_bond_fock_operators(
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
) -> tuple[ComplexArray, ComplexArray, ComplexArray, ComplexArray, ComplexArray, ComplexArray]:
    """Build 66-state (H_0, H_t, n_0, n_1, p_basis, active_basis) for a scalar-biased bond."""
    validated_lam = validate_soc_mode(soc_mode, lam_soc)
    if soc_mode == "soc_projector_charge_denom":
        validate_biased_charge_gaps(U, J_H, delta)
    else:
        for name, val in (("U", U), ("J_H", J_H), ("delta", delta)):
            if not math.isfinite(val):
                raise ValueError(f"{name} must be finite, got {val!r}.")

    v_kan, n0_sp, n1_sp = _build_kanamori_66(U, J_H)
    n0 = np.asarray(n0_sp.toarray(), dtype=np.complex128)
    n1 = np.asarray(n1_sp.toarray(), dtype=np.complex128)
    h_bias = 0.5 * delta * (n0 - n1)
    p_basis = _kramers_basis_66()

    if soc_mode == "finite_soc_full66":
        assert validated_lam is not None
        _, _, _, h_so_unit6 = _single_site_operators()
        h_so_66 = (
            _build_site_bilinear(h_so_unit6, 0) + _build_site_bilinear(h_so_unit6, 1)
        ).toarray()
        h0 = np.asarray(v_kan + validated_lam * h_so_66 + h_bias, dtype=np.complex128)
        active_basis = np.eye(66, dtype=np.complex128)
    else:
        n0_diag = np.real(np.diag(n0))
        n1_diag = np.real(np.diag(n1))
        q_idx = np.where(np.isclose(n0_diag, 2.0) | np.isclose(n1_diag, 2.0))[0]
        q_basis = np.eye(66, dtype=np.complex128)[:, q_idx]
        active_basis = np.hstack([p_basis, q_basis])
        h0 = np.asarray(v_kan + h_bias, dtype=np.complex128)

    if hopping_matrix is not None:
        ht = _build_general_hopping_66(hopping_matrix)
    else:
        ht = _build_hopping_66(bond, t1=t1, t2=t2, t3=t3, t4=t4)
    return h0, ht, n0, n1, p_basis, active_basis


def compute_fock_biased_bond_exchange(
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
) -> BiasedBondFockResult:
    """Evaluate exact 66-state second-order SW exchange with scalar bias H_E = (delta/2)(n_0 - n_1)."""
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
    q_mask = np.isclose(n0_diag, 2.0) | np.isclose(n1_diag, 2.0)

    e0 = float(np.real(p_basis[:, 0].conj().T @ h0 @ p_basis[:, 0]))
    hq = h0[np.ix_(q_mask, q_mask)] - e0 * np.eye(int(np.sum(q_mask)), dtype=np.complex128)
    hq = 0.5 * (hq + hq.conj().T)
    min_gap = float(np.min(np.linalg.eigvalsh(hq)))
    if min_gap <= 0.0:
        raise ValueError(
            f"Positive charge-gap condition violated in 66-state oracle: min_d4_gap={min_gap:.6g}."
        )
    hq_inv = np.linalg.inv(hq)
    heff_4x4 = np.asarray(
        -p_basis.conj().T @ ht[:, q_mask] @ hq_inv @ ht[q_mask, :] @ p_basis,
        dtype=np.complex128,
    )
    heff_4x4 = 0.5 * (heff_4x4 + heff_4x4.conj().T)

    j_iso, k_val, gamma, gamma_p, d_x, d_y, d_z, scalar_id, j_mat = _extract_full_tensor_num(
        heff_4x4, bond=bond, convention=convention
    )
    return BiasedBondFockResult(
        J=j_iso,
        K=k_val,
        Gamma=gamma,
        Gamma_prime=gamma_p,
        D_x=d_x,
        D_y=d_y,
        D_z=d_z,
        scalar_id=scalar_id,
        J_matrix=j_mat,
        heff_4x4=heff_4x4,
        e0_ground=e0,
        min_d4_gap=min_gap,
        delta=delta,
        soc_mode=soc_mode,
        lam_soc=validated_lam,
    )


@dataclass(frozen=True)
class BiasedBondBDLResult:
    """Exact non-perturbative BDL direct rotation on the 66-state biased bond."""

    heff_shift_4x4: ComplexArray
    heff_4x4: ComplexArray
    u_eff_66x4: ComplexArray
    evals_shifted: FloatArray
    e0_ground: float


def compute_fock_biased_bond_bdl(
    bond: str,
    U: float,
    J_H: float,
    t2: float,
    delta: float = 0.0,
    *,
    g_scale: float = 1.0,
    soc_mode: SocMode = "soc_projector_charge_denom",
    lam_soc: float | None = None,
    t1: float = 0.0,
    t3: float = 0.0,
    t4: float = 0.0,
    hopping_matrix: ComplexArray | None = None,
) -> BiasedBondBDLResult:
    """Compute exact non-perturbative BDL direct rotation on the 66-state biased bond.

    Shifts H_0 by -E_0 before diagonalization to prevent float64 catastrophic cancellation
    at small g_scale. Returns `BiasedBondBDLResult` where `u_eff_66x4` is the canonical
    BDL polar-aligned isometry (`u_eff^dagger (H - E_0) u_eff == heff_shift_4x4`, and
    `u_eff^dagger O u_eff == P e^S O e^{-S} P` for any 66x66 observable O).
    """
    h0, ht, _, _, p_basis, active_basis = build_biased_bond_fock_operators(
        bond,
        U,
        J_H,
        t2,
        delta,
        soc_mode=soc_mode,
        lam_soc=lam_soc,
        t1=t1,
        t3=t3,
        t4=t4,
        hopping_matrix=hopping_matrix,
    )
    e0 = float(np.real(np.trace(p_basis.conj().T @ h0 @ p_basis) / 4.0))
    h0_shifted = h0 - e0 * np.eye(66, dtype=np.complex128)
    # Build orthonormal (P_0, Q_act) basis for zero-cancellation Rayleigh-quotient precision
    if soc_mode == "soc_projector_charge_denom":
        q_basis = active_basis[:, 4:]
    else:
        comp_proj = np.eye(66, dtype=np.complex128) - p_basis @ p_basis.conj().T
        w_q, v_q = np.linalg.eigh(0.5 * (comp_proj + comp_proj.conj().T))
        q_basis = np.asarray(v_q[:, w_q > 0.5], dtype=np.complex128)

    # Verify exact degeneracy of P_0 under H_0 (and exact P_0-Q_act decoupling)
    hp_res = p_basis.conj().T @ h0_shifted @ p_basis
    hpq_res = p_basis.conj().T @ h0_shifted @ q_basis
    if float(np.max(np.abs(hp_res))) > 1e-12 or float(np.max(np.abs(hpq_res))) > 1e-12:
        raise RuntimeError(
            "Internal invariant violated: Kramers P_0 manifold is not an exact degenerate "
            f"eigenspace of H_0 (max |P(H0-E0)P|={np.max(np.abs(hp_res)):.3e}, "
            f"max |P H0 Q|={np.max(np.abs(hpq_res)):.3e})."
        )

    hq = q_basis.conj().T @ h0_shifted @ q_basis
    hq = 0.5 * (hq + hq.conj().T)
    vpq = p_basis.conj().T @ ht @ q_basis
    vqq = q_basis.conj().T @ ht @ q_basis
    vpp = p_basis.conj().T @ ht @ p_basis

    n_q = hq.shape[0]
    h_act = np.zeros((4 + n_q, 4 + n_q), dtype=np.complex128)
    h_act[:4, :4] = g_scale * vpp
    h_act[:4, 4:] = g_scale * vpq
    h_act[4:, :4] = g_scale * vpq.conj().T
    h_act[4:, 4:] = hq + g_scale * vqq
    h_act = 0.5 * (h_act + h_act.conj().T)

    evals, evecs = np.linalg.eigh(h_act)
    proj_weights = np.sum(np.abs(evecs[:4, :]) ** 2, axis=0)
    idx4 = np.argsort(proj_weights)[-4:]
    sub_vecs = evecs[:, idx4]

    # Polar decomposition of P_0^dagger V_low = W Sigma V_h -> U_align = W V_h
    w_mat, _, vh_mat = np.linalg.svd(sub_vecs[:4, :])
    u_align = w_mat @ vh_mat
    u_act = sub_vecs @ u_align.conj().T
    u_p = u_act[:4, :]
    u_q = u_act[4:, :]

    # Exact block Rayleigh quotient avoids O(eps_mach * ||H_0||) eigenvalue cancellation
    heff_shift = (
        g_scale
        * (u_p.conj().T @ vpp @ u_p + u_p.conj().T @ vpq @ u_q + u_q.conj().T @ vpq.conj().T @ u_p)
        + u_q.conj().T @ (hq + g_scale * vqq) @ u_q
    )
    heff_shift = np.asarray(0.5 * (heff_shift + heff_shift.conj().T), dtype=np.complex128)
    sub_evals = np.asarray(np.linalg.eigvalsh(heff_shift), dtype=np.float64)
    pq_basis = np.hstack([p_basis, q_basis])
    u_eff_66x4 = np.asarray(pq_basis @ u_act, dtype=np.complex128)
    heff_4x4 = np.asarray(heff_shift + e0 * np.eye(4, dtype=np.complex128), dtype=np.complex128)
    return BiasedBondBDLResult(
        heff_shift_4x4=heff_shift,
        heff_4x4=heff_4x4,
        u_eff_66x4=u_eff_66x4,
        evals_shifted=sub_evals,
        e0_ground=e0,
    )
