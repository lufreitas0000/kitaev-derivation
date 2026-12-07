"""Reusable 12-path (6 doublon + 6 holon) 3rd-order Kramers contraction engine for 3-site clusters.

Computes exact symbolic and numeric 8x8 Kramers-projected geometric hopping tensors
(Mechanism A: doublon moves b -> c with holon fixed at a; Mechanism B: holon moves b -> a
with doublon fixed at c) shared by:
  - `three_site_oracle.py` (3rd-order mixed NN-NNN triangular H_eff^(3) at O(t_a t_b t2')), and
  - `charge_density.py` (3rd-order dressed charge-density operator delta N_i^(3) at O(t_a t_b t2')).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import sympy as sp
from numpy.typing import NDArray
from sympy import Expr, Matrix, Symbol

from kitaev_derivation.domain.cluster_graph import ClusterGraph
from kitaev_derivation.domain.conventions import pauli_matrices
from kitaev_derivation.services.biased_bond_exchange import _EXACT_FL_TENSORS, _KRAMERS_V62

ComplexArray = NDArray[np.complex128]
FloatArray = NDArray[np.float64]

L_KEYS: tuple[str, str, str] = ("P_[L=0]", "P_[L=1]", "P_[L=2]")
PAULI_LABELS_3Q: str = "Ixyz"
SITE_PERMS_3: tuple[tuple[int, int, int], ...] = (
    (0, 1, 2),
    (0, 2, 1),
    (1, 0, 2),
    (1, 2, 0),
    (2, 0, 1),
    (2, 1, 0),
)


def _build_kramers_projected_fl() -> tuple[
    dict[str, dict[tuple[int, int, int, int], Expr]],
    dict[str, ComplexArray],
    ComplexArray,
]:
    """Precompute exact SymPy and NumPy Kramers-projected F_L(p', x, u, p) tensors."""
    v62_np = np.array(_KRAMERS_V62.evalf().tolist(), dtype=np.complex128)
    fl_sym_proj: dict[str, dict[tuple[int, int, int, int], Expr]] = {}
    fl_np_proj: dict[str, ComplexArray] = {}

    for l_key in L_KEYS:
        raw = _EXACT_FL_TENSORS[l_key]
        raw_np = np.zeros((6, 6, 6, 6), dtype=np.complex128)
        for (s1, s2, s3, s4), val in raw.items():
            raw_np[s1, s2, s3, s4] = complex(val.evalf())
        fl_np_proj[l_key] = np.asarray(
            np.einsum("ai,abcd,dj->ibcj", v62_np.conj(), raw_np, v62_np, optimize=True),
            dtype=np.complex128,
        )

        acc: dict[tuple[int, int, int, int], Expr] = {}
        for (s1, s2, s3, s4), val in raw.items():
            for p_bra in range(2):
                vb = sp.conjugate(_KRAMERS_V62[s1, p_bra])
                if vb == 0:
                    continue
                for p_ket in range(2):
                    vk = _KRAMERS_V62[s4, p_ket]
                    if vk == 0:
                        continue
                    key = (p_bra, s2, s3, p_ket)
                    acc[key] = acc.get(key, sp.Integer(0)) + vb * val * vk
        fl_sym_proj[l_key] = {k: sp.expand(v) for k, v in acc.items() if sp.expand(v) != 0}
    return fl_sym_proj, fl_np_proj, v62_np


FL_PROJ_SYM, FL_PROJ_NP, KRAMERS_V62_NP = _build_kramers_projected_fl()


@dataclass(frozen=True)
class ThreeSitePathTensorsSym:
    """Exact symbolic 12-path 8x8 Kramers geometric tensors for a 3-site cluster.

    - `mech_a[(a, b, c), L_b, L_c]`: doublon-moving loop a -> b(L_b) -> c(L_c) -> a.
    - `mech_b[(a, b, c), L_c]`: holon-moving loop b -> c(L_c), a -> b, c -> a.
    """

    sites: tuple[str, str, str]
    mech_a: dict[tuple[tuple[int, int, int], str, str], Matrix]
    mech_b: dict[tuple[tuple[int, int, int], str], Matrix]


@dataclass(frozen=True)
class ThreeSitePathTensorsNum:
    """Exact numeric 12-path 8x8 Kramers geometric tensors for a 3-site cluster."""

    sites: tuple[str, str, str]
    mech_a: dict[tuple[tuple[int, int, int], str, str], ComplexArray]
    mech_b: dict[tuple[tuple[int, int, int], str], ComplexArray]


def _permute_3qubit_matrix_sym(
    tensor_abc: dict[tuple[int, int, int, int, int, int], Expr],
    perm_abc: tuple[int, int, int],
) -> Matrix:
    """Map sparse (a', b', c', a, b, c) Kramers matrix entries back to canonical (0, 1, 2) 8x8."""
    inv_p = [0, 0, 0]
    for pos, site in enumerate(perm_abc):
        inv_p[site] = pos
    mat = sp.zeros(8, 8)
    for (pa_p, pb_p, pc_p, pa, pb, pc), val in tensor_abc.items():
        bra_t = (pa_p, pb_p, pc_p)
        ket_t = (pa, pb, pc)
        row = 4 * bra_t[inv_p[0]] + 2 * bra_t[inv_p[1]] + bra_t[inv_p[2]]
        col = 4 * ket_t[inv_p[0]] + 2 * ket_t[inv_p[1]] + ket_t[inv_p[2]]
        mat[row, col] = sp.expand(mat[row, col] + val)
    return mat


def compute_three_site_path_tensors_symbolic(cluster: ClusterGraph) -> ThreeSitePathTensorsSym:
    """Compute exact symbolic 12-path 8x8 Kramers geometric tensors (Mechanism A & B)."""
    if cluster.num_sites != 3:
        raise ValueError(f"Expected 3-site ClusterGraph, got {cluster.num_sites} sites.")
    sites = (cluster.sites[0], cluster.sites[1], cluster.sites[2])
    t6_map: dict[tuple[int, int], Matrix] = {}
    for a in range(3):
        for b in range(3):
            if a != b:
                t_orb = cluster.hopping_matrix_between(sites[a], sites[b])
                t6_map[(a, b)] = sp.kronecker_product(sp.eye(2), t_orb)

    mech_a: dict[tuple[tuple[int, int, int], str, str], Matrix] = {}
    mech_b: dict[tuple[tuple[int, int, int], str], Matrix] = {}

    for perm in SITE_PERMS_3:
        a, b, c = perm
        t_ac, t_cb, t_ba = t6_map[(a, c)], t6_map[(c, b)], t6_map[(b, a)]
        vt_ac = (_KRAMERS_V62.H * t_ac).applyfunc(sp.expand)
        tv_ba = (t_ba * _KRAMERS_V62).applyfunc(sp.expand)
        tv_cb = (t_cb * _KRAMERS_V62).applyfunc(sp.expand)
        vt_ba_v = (_KRAMERS_V62.H * tv_ba).applyfunc(sp.expand)
        t_cb_nz = [(w, x, t_cb[w, x]) for w in range(6) for x in range(6) if t_cb[w, x] != 0]

        b_by_l: dict[str, dict[int, list[tuple[int, int, int, Expr]]]] = {}
        for l_key in L_KEYS:
            b_acc: dict[tuple[int, int, int, int], Expr] = {}
            for (pb_p, x, u, pb), fv in FL_PROJ_SYM[l_key].items():
                for pa in range(2):
                    tv = tv_ba[u, pa]
                    if tv != 0:
                        k = (pb_p, x, pa, pb)
                        b_acc[k] = b_acc.get(k, sp.Integer(0)) + fv * tv
            by_x: dict[int, list[tuple[int, int, int, Expr]]] = {}
            for (pb_p, x, pa, pb), val in b_acc.items():
                val_e = sp.expand(val)
                if val_e != 0:
                    by_x.setdefault(x, []).append((pb_p, pa, pb, val_e))
            b_by_l[l_key] = by_x

        c_by_lp: dict[str, dict[int, list[tuple[int, int, int, Expr]]]] = {}
        for lp_key in L_KEYS:
            c_acc: dict[tuple[int, int, int, int], Expr] = {}
            for (pc_p, z, w, pc), fv in FL_PROJ_SYM[lp_key].items():
                for pa_p in range(2):
                    vv = vt_ac[pa_p, z]
                    if vv != 0:
                        k = (pa_p, pc_p, w, pc)
                        c_acc[k] = c_acc.get(k, sp.Integer(0)) + vv * fv
            by_w: dict[int, list[tuple[int, int, int, Expr]]] = {}
            for (pa_p, pc_p, w, pc), val in c_acc.items():
                val_e = sp.expand(val)
                if val_e != 0:
                    by_w.setdefault(w, []).append((pa_p, pc_p, pc, val_e))
            c_by_lp[lp_key] = by_w

        # Mechanism A: sign = (-1) from (-T)^3 * (+1 fermionic parity)
        for l_key in L_KEYS:
            by_x = b_by_l[l_key]
            for lp_key in L_KEYS:
                by_w = c_by_lp[lp_key]
                acc_a: dict[tuple[int, int, int, int, int, int], Expr] = {}
                for w, x, tval in t_cb_nz:
                    c_list = by_w.get(w)
                    b_list = by_x.get(x)
                    if not c_list or not b_list:
                        continue
                    for pa_p, pc_p, pc, cv in c_list:
                        ct = -cv * tval
                        for pb_p, pa, pb, bv in b_list:
                            key6 = (pa_p, pb_p, pc_p, pa, pb, pc)
                            acc_a[key6] = acc_a.get(key6, sp.Integer(0)) + ct * bv
                mech_a[(perm, l_key, lp_key)] = _permute_3qubit_matrix_sym(acc_a, perm)

        # Mechanism B: sign = (+1) from (-T)^3 * (-1 fermionic parity)
        vt_ba_nz = [
            (pb_p, pa, vt_ba_v[pb_p, pa])
            for pb_p in range(2)
            for pa in range(2)
            if vt_ba_v[pb_p, pa] != 0
        ]
        for l_key in L_KEYS:
            cb_acc: dict[tuple[int, int, int, int], Expr] = {}
            for (pc_p, z, u, pc), fv in FL_PROJ_SYM[l_key].items():
                for pa_p in range(2):
                    va = vt_ac[pa_p, z]
                    if va == 0:
                        continue
                    for pb in range(2):
                        vb = tv_cb[u, pb]
                        if vb == 0:
                            continue
                        k4 = (pa_p, pc_p, pb, pc)
                        cb_acc[k4] = cb_acc.get(k4, sp.Integer(0)) + va * fv * vb
            acc_b: dict[tuple[int, int, int, int, int, int], Expr] = {}
            for (pa_p, pc_p, pb, pc), cv in cb_acc.items():
                cv_e = sp.expand(cv)
                if cv_e == 0:
                    continue
                for pb_p, pa, bv in vt_ba_nz:
                    key6 = (pa_p, pb_p, pc_p, pa, pb, pc)
                    acc_b[key6] = acc_b.get(key6, sp.Integer(0)) + cv_e * bv
            mech_b[(perm, l_key)] = _permute_3qubit_matrix_sym(acc_b, perm)

    return ThreeSitePathTensorsSym(sites=sites, mech_a=mech_a, mech_b=mech_b)


def compute_three_site_path_tensors_numeric(
    cluster: ClusterGraph,
    subs: dict[Symbol, float] | None = None,
) -> ThreeSitePathTensorsNum:
    """Compute exact numeric 12-path 8x8 Kramers geometric tensors via np.einsum."""
    if cluster.num_sites != 3:
        raise ValueError(f"Expected 3-site ClusterGraph, got {cluster.num_sites} sites.")
    sites = (cluster.sites[0], cluster.sites[1], cluster.sites[2])
    t6_map: dict[tuple[int, int], ComplexArray] = {}
    for a in range(3):
        for b in range(3):
            if a != b:
                t_orb = cluster.numeric_hopping_matrix(sites[a], sites[b], subs=subs)
                t6_map[(a, b)] = np.asarray(
                    np.kron(np.eye(2, dtype=np.complex128), t_orb), dtype=np.complex128
                )

    mech_a: dict[tuple[tuple[int, int, int], str, str], ComplexArray] = {}
    mech_b: dict[tuple[tuple[int, int, int], str], ComplexArray] = {}

    for perm in SITE_PERMS_3:
        a, b, c = perm
        t_ac, t_cb, t_ba = t6_map[(a, c)], t6_map[(c, b)], t6_map[(b, a)]
        vt_ac = KRAMERS_V62_NP.conj().T @ t_ac
        tv_ba = t_ba @ KRAMERS_V62_NP
        tv_cb = t_cb @ KRAMERS_V62_NP
        vt_ba_v = KRAMERS_V62_NP.conj().T @ tv_ba

        inv_p = [0, 0, 0]
        for pos, site in enumerate(perm):
            inv_p[site] = pos
        axes_perm = (inv_p[0], inv_p[1], inv_p[2], 3 + inv_p[0], 3 + inv_p[1], 3 + inv_p[2])

        for l_key in L_KEYS:
            b_l = np.einsum("bxuB,uA->bxAB", FL_PROJ_NP[l_key], tv_ba, optimize=True)
            for lp_key in L_KEYS:
                c_lp = np.einsum("az,czwC->acwC", vt_ac, FL_PROJ_NP[lp_key], optimize=True)
                m_a = -np.einsum("acwC,wx,bxAB->abcABC", c_lp, t_cb, b_l, optimize=True)
                mech_a[(perm, l_key, lp_key)] = np.asarray(
                    m_a.transpose(axes_perm).reshape(8, 8), dtype=np.complex128
                )

            c_b = np.einsum("az,czuC,uB->acBC", vt_ac, FL_PROJ_NP[l_key], tv_cb, optimize=True)
            m_b = np.einsum("acBC,bA->abcABC", c_b, vt_ba_v, optimize=True)
            mech_b[(perm, l_key)] = np.asarray(
                m_b.transpose(axes_perm).reshape(8, 8), dtype=np.complex128
            )

    return ThreeSitePathTensorsNum(sites=sites, mech_a=mech_a, mech_b=mech_b)


def decompose_3qubit_pauli_symbolic(mat_8x8: Matrix) -> dict[str, Expr]:
    """Decompose an exact SymPy 8x8 matrix over all 64 three-qubit Pauli strings in 'Ixyz'."""
    p = pauli_matrices()
    p_list = (p["I"], p["x"], p["y"], p["z"])
    out: dict[str, Expr] = {}
    for a in range(4):
        for b in range(4):
            p_ab = sp.kronecker_product(p_list[a], p_list[b])
            for c in range(4):
                op_abc = sp.kronecker_product(p_ab, p_list[c])
                val = sp.cancel(sp.expand(sp.trace(mat_8x8 * op_abc) / 8))
                if val != 0:
                    label = f"{PAULI_LABELS_3Q[a]}{PAULI_LABELS_3Q[b]}{PAULI_LABELS_3Q[c]}"
                    out[label] = val
    return out


def derive_three_site_third_order_hamiltonian_symbolic(
    cluster: ClusterGraph,
    U: Expr | Symbol,
    J_H: Expr | Symbol,
    *,
    path_tensors: ThreeSitePathTensorsSym | None = None,
) -> tuple[Matrix, dict[str, Expr]]:
    """Derive exact symbolic 3rd-order triangular H_eff^(3) = +P V_PQ R_Q V_QQ R_Q V_QP P.

    Returns `(heff3_8x8, pauli_coeffs_dict)` where keys are 3-character Pauli strings
    over 'Ixyz' (in `cluster.sites` order) for `H_eff^(3) = sum c_P sigma^{p0} sigma^{p1} sigma^{p2}`.
    """
    if cluster.num_sites != 3:
        raise ValueError(f"Expected 3-site ClusterGraph, got {cluster.num_sites} sites.")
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

    heff3 = sp.zeros(8, 8)
    if unbiased:
        for l_key in L_KEYS:
            for lp_key in L_KEYS:
                sum_a = sp.zeros(8, 8)
                for perm in SITE_PERMS_3:
                    sum_a += tensors.mech_a[(perm, l_key, lp_key)]
                if sum_a != sp.zeros(8, 8):
                    heff3 += sum_a / (d_base[l_key] * d_base[lp_key])
            sum_b = sp.zeros(8, 8)
            for perm in SITE_PERMS_3:
                sum_b += tensors.mech_b[(perm, l_key)]
            if sum_b != sp.zeros(8, 8):
                heff3 += sum_b / (d_base[l_key] ** 2)
    else:
        for perm in SITE_PERMS_3:
            a, b, c = perm
            for l_key in L_KEYS:
                d1_a = d_base[l_key] + eps[b] - eps[a]
                for lp_key in L_KEYS:
                    d2_a = d_base[lp_key] + eps[c] - eps[a]
                    mat_a = tensors.mech_a[(perm, l_key, lp_key)]
                    if mat_a != sp.zeros(8, 8):
                        heff3 += mat_a / (d1_a * d2_a)
                d1_b = d_base[l_key] + eps[c] - eps[b]
                d2_b = d_base[l_key] + eps[c] - eps[a]
                mat_b = tensors.mech_b[(perm, l_key)]
                if mat_b != sp.zeros(8, 8):
                    heff3 += mat_b / (d1_b * d2_b)

    heff3 = heff3.applyfunc(sp.cancel)
    return heff3, decompose_3qubit_pauli_symbolic(heff3)
