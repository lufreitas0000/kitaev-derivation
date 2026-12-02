"""Generate ACID provenance-stamped exchange benchmark tables comparing SymPy CAS vs. 66-state Fock oracle.

Enforces Rule 08 pre-publication invariant gates (finiteness, SymPy-vs-Fock parity, BDL Richardson
bounds, 6-bond W_p commutation <= 1e-14, and 4^6 Pauli Parseval residual <= 1e-18) across all staged
exports before atomically writing any `.dat` or `.meta.json` artifact.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import sympy as sp

from kitaev_derivation.domain.conventions import SocMode
from kitaev_derivation.services.exchange_extraction import derive_bond_exchange_symbolic
from kitaev_derivation.services.fourth_order_exchange import (
    HEXAGON_WP_AXIS_LABEL,
    HEXAGON_WP_OUTWARD_AXES,
    FourthOrderExchangeResult,
    HexagonRingExchangeResult,
    build_hexagon_plaquette_operators,
    compute_fourth_order_fock_exchange,
    compute_hexagon_ring_exchange,
)
from kitaev_derivation.services.sparse_fock_oracle import (
    compute_fock_schrieffer_wolff_exchange,
    compute_fock_soc_finite_exchange,
)

ROOT = Path(__file__).resolve().parents[1]

SECOND_ORDER_CASES: tuple[
    tuple[str, float, float, float, float, float, float, SocMode, float | None], ...
] = (
    ("JK_JH0_cancel", 4.0, 0.0, 0.0, 0.25, 0.0, 0.0, "soc_projector_charge_denom", None),
    ("JK_pure_t2", 4.0, 0.6, 0.0, 0.25, 0.0, 0.0, "soc_projector_charge_denom", None),
    ("RLK_t1_t2_t3", 4.0, 0.6, 0.05, 0.25, -0.15, 0.0, "soc_projector_charge_denom", None),
    ("Trigonal_t4", 4.0, 0.6, 0.05, 0.25, -0.15, 0.04, "soc_projector_charge_denom", None),
    ("RuCl3_lam_0p15", 3.0, 0.48, 0.05, 0.16, -0.19, -0.02, "finite_soc_full66", 0.15),
)

MATERIAL_BOND_CASES: tuple[
    tuple[str, SocMode, float, float, float | None, float, float, float, float], ...
] = (
    (
        "alpha_RuCl3_soc_proj_ref",
        "soc_projector_charge_denom",
        3.0,
        0.48,
        None,
        0.05,
        0.16,
        -0.19,
        -0.02,
    ),
    (
        "alpha_RuCl3_finSOC_0p15_ref",
        "finite_soc_full66",
        3.0,
        0.48,
        0.15,
        0.05,
        0.16,
        -0.19,
        -0.02,
    ),
    (
        "Na2IrO3_soc_proj_ref",
        "soc_projector_charge_denom",
        2.0,
        0.30,
        None,
        0.05,
        0.25,
        -0.20,
        -0.01,
    ),
    (
        "Na2IrO3_finSOC_0p40_ref",
        "finite_soc_full66",
        2.0,
        0.30,
        0.40,
        0.05,
        0.25,
        -0.20,
        -0.01,
    ),
)

HEXAGON_CASES: tuple[tuple[str, float, float, float], ...] = (
    ("phenom_RuCl3_scale_kramers_hex", 2.0, 0.10, 0.16),
    ("phenom_Na2IrO3_scale_kramers_hex", 2.5, 0.15, 0.20),
    ("phenom_pure_t_iso_control", 2.0, 0.10, 0.0),
    ("phenom_pure_t_kitaev_control", 2.0, 0.0, 0.16),
)


def _git_sha(repo_root: Path = ROOT) -> str:
    res = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    sha = res.stdout.strip()
    return sha if len(sha) == 40 else "0" * 40


def _git_is_clean(repo_root: Path = ROOT) -> bool:
    res = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0 and res.stdout.strip() == ""


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _assert_all_finite(label: str, values: dict[str, float]) -> None:
    for key, val in values.items():
        if not math.isfinite(val):
            raise ValueError(f"Rule 08 invariant failed for {label}: non-finite {key}={val!r}.")


def validate_second_order_invariants(
    label: str,
    *,
    j_s: float,
    k_s: float,
    g_s: float,
    gp_s: float,
    j_proj: float,
    k_proj: float,
    max_diff_proj: float,
    j_soc: float,
    k_soc: float,
    soc_shift: float,
    parity_tol: float = 1e-13,
) -> None:
    """Enforce finiteness and SymPy-vs-Fock parity <= 1e-13 before publishing 2nd-order benchmarks."""
    _assert_all_finite(
        label,
        {
            "J_sym": j_s,
            "K_sym": k_s,
            "Gamma_sym": g_s,
            "Gamma_prime_sym": gp_s,
            "J_fock_proj": j_proj,
            "K_fock_proj": k_proj,
            "max_abs_diff_proj": max_diff_proj,
            "J_fock_soc": j_soc,
            "K_fock_soc": k_soc,
            "max_soc_shift": soc_shift,
        },
    )
    if max_diff_proj > parity_tol:
        raise ValueError(
            f"Rule 08 invariant failed for {label}: SymPy vs Fock parity residual "
            f"{max_diff_proj:.3e} exceeds {parity_tol:.1e}."
        )


def validate_fourth_order_invariants(
    label: str,
    res4: FourthOrderExchangeResult,
    *,
    bdl_tol: float = 1e-8,
) -> None:
    """Enforce finiteness and Richardson-BDL agreement before publishing 4th-order bond exports."""
    _assert_all_finite(
        label,
        {
            "J2": res4.J2,
            "K2": res4.K2,
            "Gamma2": res4.Gamma2,
            "Gamma_prime2": res4.Gamma_prime2,
            "J4": res4.J4,
            "K4": res4.K4,
            "Gamma4": res4.Gamma4,
            "Gamma_prime4": res4.Gamma_prime4,
            "J_total": res4.J_total,
            "K_total": res4.K_total,
            "Gamma_total": res4.Gamma_total,
            "Gamma_prime_total": res4.Gamma_prime_total,
            "richardson_bdl_max_diff": res4.richardson_bdl_max_diff,
        },
    )
    if res4.richardson_bdl_max_diff > bdl_tol:
        raise ValueError(
            f"Rule 08 invariant failed for {label}: 4th-order Richardson-BDL residual "
            f"{res4.richardson_bdl_max_diff:.3e} exceeds {bdl_tol:.1e}."
        )


def validate_hexagon_invariants(
    label: str,
    hres: HexagonRingExchangeResult,
    *,
    parseval_tol: float = 1e-18,
    comm_tol: float = 1e-14,
    bdl_tol: float = 1e-5,
) -> dict[str, float]:
    """Enforce Rule 08 invariants (Parseval <= 1e-18, 6-bond commutation <= 1e-14, finiteness)."""
    if hres.wp_axes != HEXAGON_WP_AXIS_LABEL:
        raise ValueError(
            f"Rule 08 invariant failed for {label}: expected wp_axes={HEXAGON_WP_AXIS_LABEL!r}, "
            f"got {hres.wp_axes!r}."
        )
    _assert_all_finite(
        label,
        {
            "k_ring_wp": hres.k_ring_wp,
            "wp_frobenius_fraction": hres.wp_frobenius_fraction,
            "wp_residual_frobenius_norm": hres.wp_residual_frobenius_norm,
            "scalar_identity_coeff": hres.scalar_identity_coeff,
            "weight6_frobenius_fraction": hres.weight6_frobenius_fraction,
            "parseval_residual": hres.parseval_residual,
            "ring_frobenius_norm": hres.ring_frobenius_norm,
            "resolvent_vs_bdl_max_diff": hres.resolvent_vs_bdl_max_diff,
        },
    )
    if hres.parseval_residual > parseval_tol:
        raise ValueError(
            f"Rule 08 invariant failed for {label}: Parseval residual "
            f"{hres.parseval_residual:.3e} exceeds {parseval_tol:.1e}."
        )
    if hres.resolvent_vs_bdl_max_diff > bdl_tol:
        raise ValueError(
            f"Rule 08 invariant failed for {label}: 6th-order Richardson-BDL residual "
            f"{hres.resolvent_vs_bdl_max_diff:.3e} exceeds {bdl_tol:.1e}."
        )

    wp_op, bond_ops = build_hexagon_plaquette_operators(
        hres.bits_map, wp_axes=HEXAGON_WP_OUTWARD_AXES
    )
    trace_err = float(abs(np.trace(wp_op @ wp_op) - 64.0))
    square_err = float(np.linalg.norm(wp_op @ wp_op - np.eye(64, dtype=np.complex128)))
    max_comm = max(float(np.linalg.norm(wp_op @ b_op - b_op @ wp_op)) for b_op in bond_ops)
    if trace_err > comm_tol or square_err > comm_tol or max_comm > comm_tol:
        raise ValueError(
            f"Rule 08 invariant failed for {label}: W_p commutation/normalization violation "
            f"(max_bond_comm={max_comm:.3e}, trace_err={trace_err:.3e}, square_err={square_err:.3e})."
        )
    return {
        "max_bond_commutator_frob": max_comm,
        "wp_trace_err": trace_err,
        "wp_square_err": square_err,
        "parseval_residual": hres.parseval_residual,
    }


def _canonical_json(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def _provenance_headers(
    *,
    git_sha: str,
    git_clean: bool,
    config_sha256: str,
    ts_utc: str,
    params_obj: object,
) -> list[str]:
    clean_str = "true" if git_clean else "false"
    dirty_str = "false" if git_clean else "true"
    params_json = _canonical_json(params_obj)
    return [
        "# generator_script: scripts/generate_benchmarks.py",
        f"# git_sha: {git_sha}",
        f"# git_clean: {clean_str}",
        f"# git_dirty: {dirty_str}",
        f"# config_sha256: {config_sha256}",
        f"# timestamp: {ts_utc}",
        "# rng_seed: null (deterministic_exact)",
        f"# parameters: {params_json}",
    ]


def build_second_order_export(
    *, git_sha: str, git_clean: bool, ts_utc: str
) -> tuple[str, dict[str, object]]:
    """Compute, validate, and serialize the 2nd-order SymPy vs 66-state Fock benchmark table."""
    U, J_H, t1, t2, t3, t4 = sp.symbols("U J_H t1 t2 t3 t4", real=True)
    sym_z = derive_bond_exchange_symbolic(
        "z", U, J_H, t2, t1=t1, t3=t3, t4=t4, convention="spin_12"
    )
    config_obj = {"bond": "z", "convention": "spin_12", "cases": list(SECOND_ORDER_CASES)}
    config_sha = hashlib.sha256(_canonical_json(config_obj).encode("utf-8")).hexdigest()

    lines = [
        *_provenance_headers(
            git_sha=git_sha,
            git_clean=git_clean,
            config_sha256=config_sha,
            ts_utc=ts_utc,
            params_obj=config_obj,
        ),
        "# CONVENTION: spin_12 (H = sum J_{ab} S_i^a S_j^b on z-bond; Pauli = spin_12 / 4); explicit soc_mode separates soc_projector_charge_denom (34-state charge-denominator approx) from finite_soc_full66 (66-state lam_soc > 0)",
        "regime soc_mode U J_H t1 t2 t3 t4 lam_soc J_sym K_sym Gamma_sym Gp_sym J_fock_proj K_fock_proj max_abs_diff_proj J_fock_soc K_fock_soc max_soc_shift",
    ]
    summary_rows: list[dict[str, float | str | None]] = []
    max_parity_all = 0.0
    for name, u_v, jh_v, t1_v, t2_v, t3_v, t4_v, mode_v, lam_v in SECOND_ORDER_CASES:
        subs = {U: u_v, J_H: jh_v, t1: t1_v, t2: t2_v, t3: t3_v, t4: t4_v}
        j_s = float(sym_z["J"].evalf(subs=subs))
        k_s = float(sym_z["K"].evalf(subs=subs))
        g_s = float(sym_z["Gamma"].evalf(subs=subs))
        gp_s = float(sym_z["Gamma_prime"].evalf(subs=subs))

        fock_proj = compute_fock_schrieffer_wolff_exchange(
            "z", u_v, jh_v, t2_v, t1=t1_v, t3=t3_v, t4=t4_v
        )
        max_diff_proj = max(
            abs(j_s - fock_proj.J),
            abs(k_s - fock_proj.K),
            abs(g_s - fock_proj.Gamma),
            abs(gp_s - fock_proj.Gamma_prime),
        )
        if mode_v == "finite_soc_full66":
            fock_soc = compute_fock_soc_finite_exchange(
                "z",
                u_v,
                jh_v,
                t2_v,
                soc_mode="finite_soc_full66",
                lam_soc=lam_v,
                t1=t1_v,
                t3=t3_v,
                t4=t4_v,
            )
            j_soc, k_soc = fock_soc.J, fock_soc.K
            soc_shift = max(abs(j_soc - fock_proj.J), abs(k_soc - fock_proj.K))
            lam_str = f"{lam_v:.4f}" if lam_v is not None else "NA"
        else:
            j_soc, k_soc = fock_proj.J, fock_proj.K
            soc_shift = 0.0
            lam_str = "NA"

        validate_second_order_invariants(
            name,
            j_s=j_s,
            k_s=k_s,
            g_s=g_s,
            gp_s=gp_s,
            j_proj=fock_proj.J,
            k_proj=fock_proj.K,
            max_diff_proj=max_diff_proj,
            j_soc=j_soc,
            k_soc=k_soc,
            soc_shift=soc_shift,
        )
        max_parity_all = max(max_parity_all, max_diff_proj)

        lines.append(
            f"{name} {mode_v} {u_v:.4f} {jh_v:.4f} {t1_v:.4f} {t2_v:.4f} {t3_v:.4f} {t4_v:.4f} {lam_str} "
            f"{j_s:.10f} {k_s:.10f} {g_s:.10f} {gp_s:.10f} "
            f"{fock_proj.J:.10f} {fock_proj.K:.10f} {max_diff_proj:.3e} "
            f"{j_soc:.10f} {k_soc:.10f} {soc_shift:.3e}"
        )
        summary_rows.append(
            {
                "regime": name,
                "soc_mode": mode_v,
                "lam_soc": lam_v,
                "J_sym": j_s,
                "K_sym": k_s,
                "Gamma_sym": g_s,
                "Gamma_prime_sym": gp_s,
                "J_fock_proj": fock_proj.J,
                "K_fock_proj": fock_proj.K,
                "max_abs_diff_proj": max_diff_proj,
                "J_fock_soc": j_soc,
                "K_fock_soc": k_soc,
                "max_soc_shift": soc_shift,
            }
        )

    payload = "\n".join(lines) + "\n"
    sha = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    meta: dict[str, object] = {
        "schema_version": 2,
        "dataset": "exchange_vs_fock_oracle",
        "source_repo": "kitaev-derivation",
        "git_sha": git_sha,
        "git_clean": git_clean,
        "git_dirty": not git_clean,
        "sha256": sha,
        "config_sha256": config_sha,
        "rng_seed": None,
        "determinism": "deterministic_exact",
        "unit_convention": "spin_12 (Pauli = spin_12 / 4 per qsl_conventions.json)",
        "geometry": "two-site z-bond t2g edge-sharing octahedra",
        "invariants_verified": {"max_sympy_vs_fock_parity": max_parity_all, "parity_tol": 1e-13},
        "parameters": {"cases": summary_rows},
    }
    return payload, meta


def build_fourth_order_export(
    *, git_sha: str, git_clean: bool, ts_utc: str
) -> tuple[str, dict[str, object]]:
    """Compute, validate, and serialize the multiorbital t2g isolated-bond 2nd+4th-order table."""
    config_obj = {
        "bond": "z",
        "convention": "spin_12",
        "bdl_scale": 0.042,
        "cases": list(MATERIAL_BOND_CASES),
    }
    config_sha = hashlib.sha256(_canonical_json(config_obj).encode("utf-8")).hexdigest()
    lines = [
        *_provenance_headers(
            git_sha=git_sha,
            git_clean=git_clean,
            config_sha256=config_sha,
            ts_utc=ts_utc,
            params_obj=config_obj,
        ),
        "# model_scope: multiorbital_t2g_isolated_bond_66state_and_34state",
        "# soc_modes: soc_projector_charge_denom (34-state charge-denom approx, lam_soc=NA) vs finite_soc_full66 (66-state, lam_soc > 0)",
        "# CONVENTION: idealized Hubbard-Kanamori-SOC model parameters (not trigonal crystal-field DFT); J2..Gp_tot in spin_12 on z-bond (Pauli = spin_12 / 4); phenomenological Kramers hexagon ring columns segregated into data/exports/phenomenological_kramers_hexagon_ring_v2.dat per doc/errata/ERRATUM_20261202_k_ring_wp_v2.md",
        "material_ref soc_mode U J_H lam_soc t1 t2 t3 t4 J2 K2 G2 Gp2 J4 K4 G4 Gp4 J_tot K_tot G_tot Gp_tot bdl_diff4",
    ]
    mat_rows: list[dict[str, float | str | None]] = []
    max_bdl_diff = 0.0
    for label, mode_v, u_v, jh_v, lam_v, t1_v, t2_v, t3_v, t4_v in MATERIAL_BOND_CASES:
        res4 = compute_fourth_order_fock_exchange(
            "z",
            u_v,
            jh_v,
            t2_v,
            soc_mode=mode_v,
            lam_soc=lam_v,
            t1=t1_v,
            t3=t3_v,
            t4=t4_v,
            convention="spin_12",
        )
        validate_fourth_order_invariants(label, res4)
        max_bdl_diff = max(max_bdl_diff, res4.richardson_bdl_max_diff)
        lam_str = f"{lam_v:.3f}" if lam_v is not None else "NA"
        lines.append(
            f"{label} {mode_v} {u_v:.3f} {jh_v:.3f} {lam_str} {t1_v:.3f} {t2_v:.3f} {t3_v:.3f} {t4_v:.3f} "
            f"{res4.J2:.8f} {res4.K2:.8f} {res4.Gamma2:.8f} {res4.Gamma_prime2:.8f} "
            f"{res4.J4:.8f} {res4.K4:.8f} {res4.Gamma4:.8f} {res4.Gamma_prime4:.8f} "
            f"{res4.J_total:.8f} {res4.K_total:.8f} {res4.Gamma_total:.8f} {res4.Gamma_prime_total:.8f} "
            f"{res4.richardson_bdl_max_diff:.3e}"
        )
        mat_rows.append(
            {
                "material_ref": label,
                "soc_mode": mode_v,
                "U": u_v,
                "J_H": jh_v,
                "lam_soc": lam_v,
                "t1": t1_v,
                "t2": t2_v,
                "t3": t3_v,
                "t4": t4_v,
                "J2": res4.J2,
                "K2": res4.K2,
                "Gamma2": res4.Gamma2,
                "Gamma_prime2": res4.Gamma_prime2,
                "J4": res4.J4,
                "K4": res4.K4,
                "Gamma4": res4.Gamma4,
                "Gamma_prime4": res4.Gamma_prime4,
                "J_total": res4.J_total,
                "K_total": res4.K_total,
                "Gamma_total": res4.Gamma_total,
                "Gamma_prime_total": res4.Gamma_prime_total,
                "richardson_bdl_max_diff": res4.richardson_bdl_max_diff,
            }
        )

    payload = "\n".join(lines) + "\n"
    sha = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    meta: dict[str, object] = {
        "schema_version": 2,
        "dataset": "extended_kitaev_material_couplings",
        "source_repo": "kitaev-derivation",
        "git_sha": git_sha,
        "git_clean": git_clean,
        "git_dirty": not git_clean,
        "sha256": sha,
        "config_sha256": config_sha,
        "rng_seed": None,
        "determinism": "deterministic_exact",
        "unit_convention": "spin_12 for J2..Gp_tot (Pauli = spin_12 / 4); idealized multiorbital t2g Hubbard-Kanamori-SOC isolated-bond model",
        "geometry": "two-site z-bond t2g 66-state Fock 2nd+4th order BDL",
        "erratum_note": "Phenomenological 924-state Kramers hexagon columns removed and segregated into data/exports/phenomenological_kramers_hexagon_ring_v2.dat per doc/errata/ERRATUM_20261202_k_ring_wp_v2.md (Issue #8).",
        "invariants_verified": {"max_richardson_bdl_diff": max_bdl_diff, "bdl_tol": 1e-8},
        "parameters": {"cases": mat_rows},
    }
    return payload, meta


def build_hexagon_ring_export(
    *, git_sha: str, git_clean: bool, ts_utc: str
) -> tuple[str, dict[str, object]]:
    """Compute, validate, and serialize the segregated phenomenological Kramers hexagon export."""
    config_obj = {
        "wp_axes": HEXAGON_WP_AXIS_LABEL,
        "bdl_scale": 0.08,
        "cases": list(HEXAGON_CASES),
    }
    config_sha = hashlib.sha256(_canonical_json(config_obj).encode("utf-8")).hexdigest()
    lines = [
        *_provenance_headers(
            git_sha=git_sha,
            git_clean=git_clean,
            config_sha256=config_sha,
            ts_utc=ts_utc,
            params_obj=config_obj,
        ),
        "# model_scope: phenomenological_2mode_kramers_hexagon_924_state (NOT microscopic multiorbital t2g C(36,6)=1947792-state)",
        "# wp_convention: W_p = sigma_0^y sigma_1^z sigma_2^x sigma_3^y sigma_4^z sigma_5^x (outward axes yzxyzx commuting with edge bonds xyzxyz; ||[W_p, B_e]||_F == 0)",
        "# supersedes: extended_kitaev_material_couplings.dat (92f5b600 -> sha256=50a6611c...; b8d2aa7 / main 1154603 / kitaev-mf b6b7b02 -> sha256=063db9a3...; see doc/errata/ERRATUM_20261202_k_ring_wp_v2.md)",
        "model_ref hex_u_eff hex_t_iso hex_t_k wp_axes k_ring_wp wp_frob_frac wp_residual_norm scalar_id_coeff nonzero_paulis weight6_frac parseval_res ring_frob_norm ring_bdl_diff",
    ]
    hex_rows: list[dict[str, object]] = []
    max_parseval = 0.0
    max_bond_comm = 0.0
    for h_label, u_hex, t_iso_hex, t_k_hex in HEXAGON_CASES:
        hres = compute_hexagon_ring_exchange(u_eff=u_hex, t_iso=t_iso_hex, t_kitaev=t_k_hex)
        inv_metrics = validate_hexagon_invariants(h_label, hres)
        max_parseval = max(max_parseval, inv_metrics["parseval_residual"])
        max_bond_comm = max(max_bond_comm, inv_metrics["max_bond_commutator_frob"])
        lines.append(
            f"{h_label} {u_hex:.3f} {t_iso_hex:.3f} {t_k_hex:.3f} {hres.wp_axes} "
            f"{hres.k_ring_wp:.8e} {hres.wp_frobenius_fraction:.6e} "
            f"{hres.wp_residual_frobenius_norm:.8e} {hres.scalar_identity_coeff:.8e} "
            f"{hres.nonzero_pauli_count:d} {hres.weight6_frobenius_fraction:.6f} "
            f"{hres.parseval_residual:.3e} {hres.ring_frobenius_norm:.8e} "
            f"{hres.resolvent_vs_bdl_max_diff:.3e}"
        )
        hex_rows.append(
            {
                "model_ref": h_label,
                "hex_u_eff": u_hex,
                "hex_t_iso": t_iso_hex,
                "hex_t_kitaev": t_k_hex,
                "wp_axes": hres.wp_axes,
                "k_ring_wp": hres.k_ring_wp,
                "wp_frobenius_fraction": hres.wp_frobenius_fraction,
                "wp_residual_frobenius_norm": hres.wp_residual_frobenius_norm,
                "scalar_identity_coeff": hres.scalar_identity_coeff,
                "nonzero_pauli_count": hres.nonzero_pauli_count,
                "weight6_frobenius_fraction": hres.weight6_frobenius_fraction,
                "parseval_residual": hres.parseval_residual,
                "ring_frobenius_norm": hres.ring_frobenius_norm,
                "ring_bdl_diff": hres.resolvent_vs_bdl_max_diff,
                "top_pauli_terms": [{"pauli": p, "coeff": c} for p, c in hres.top_pauli_terms[:5]],
            }
        )

    payload = "\n".join(lines) + "\n"
    sha = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    meta: dict[str, object] = {
        "schema_version": 2,
        "dataset": "phenomenological_kramers_hexagon_ring_v2",
        "source_repo": "kitaev-derivation",
        "git_sha": git_sha,
        "git_clean": git_clean,
        "git_dirty": not git_clean,
        "sha256": sha,
        "config_sha256": config_sha,
        "rng_seed": None,
        "determinism": "deterministic_exact",
        "unit_convention": "Pauli operator W_p = sigma_0^y sigma_1^z sigma_2^x sigma_3^y sigma_4^z sigma_5^x (Tr(W_p^2)=64); phenomenological 2-mode Kramers Hubbard T_gamma = t_iso I + i t_K sigma^gamma",
        "geometry": "6-site 924-state phenomenological Kramers hexagon (edges 0-1..5-0 carry xyzxyz)",
        "model_scope": "phenomenological_reduced_2mode_kramers_not_microscopic_t2g",
        "invariants_verified": {
            "max_parseval_residual": max_parseval,
            "parseval_tol": 1e-18,
            "max_bond_commutator_frob": max_bond_comm,
            "comm_tol": 1e-14,
        },
        "supersedes": {
            "dataset": "extended_kitaev_material_couplings.dat (k_ring_wp column)",
            "generator_git_sha": "92f5b600fd21dea6a6b331bea236d3f9acd346e4",
            "affected_revisions": [
                {
                    "repo": "kitaev-derivation",
                    "git_sha": "92f5b600fd21dea6a6b331bea236d3f9acd346e4",
                    "header_git_sha": "98d813a7ac0a202776c4b7b645df38e0974ce593",
                    "path": "data/exports/extended_kitaev_material_couplings.dat",
                    "sha256": "50a6611c6f4eae12b6c78e93ff2df96939afa6ae86df48342ad503047a85bea2",
                },
                {
                    "repo": "kitaev-derivation",
                    "git_sha": "b8d2aa7652b433f2cb4c4f6b802a122d6ceb3a27",
                    "header_git_sha": "92f5b600fd21dea6a6b331bea236d3f9acd346e4",
                    "path": "data/exports/extended_kitaev_material_couplings.dat",
                    "sha256": "063db9a3ca3b61d4f1a05dcb234cc735b8293d7fba55f6ee4555ac2c6c74e457",
                    "note": "Identical blob on release base main @ 1154603159891e9eb64060ff42b514c8241c4b5f; legacy header stamped GIT_SHA 92f5b600.",
                },
                {
                    "repo": "kitaev-mf",
                    "git_sha": "b6b7b023521df9fce22fcd7d15adf953ddc032e0",
                    "header_git_sha": "92f5b600fd21dea6a6b331bea236d3f9acd346e4",
                    "path": "data/external/kitaev_derivation/extended_kitaev_material_couplings.dat",
                    "sha256": "063db9a3ca3b61d4f1a05dcb234cc735b8293d7fba55f6ee4555ac2c6c74e457",
                    "note": "Downstream import from kitaev-derivation b8d2aa7; legacy k_ring_wp column quarantined.",
                },
            ],
            "erratum": "doc/errata/ERRATUM_20261202_k_ring_wp_v2.md",
        },
        "parameters": {"cases": hex_rows},
    }
    return payload, meta


def generate_all_benchmarks(output_root: Path = ROOT, *, git_root: Path = ROOT) -> dict[str, str]:
    """Stage and validate all three benchmark/export tables in memory, then publish atomically."""
    git_sha = _git_sha(git_root)
    git_clean = _git_is_clean(git_root)
    ts_utc = datetime.now(UTC).isoformat()

    # Stage & validate EVERY export before touching the filesystem (all-or-nothing Rule 08 gate)
    staged: list[tuple[Path, str, dict[str, object]]] = [
        (
            output_root / "data" / "processed" / "benchmarks" / "exchange_vs_fock_oracle.dat",
            *build_second_order_export(git_sha=git_sha, git_clean=git_clean, ts_utc=ts_utc),
        ),
        (
            output_root / "data" / "exports" / "extended_kitaev_material_couplings.dat",
            *build_fourth_order_export(git_sha=git_sha, git_clean=git_clean, ts_utc=ts_utc),
        ),
        (
            output_root / "data" / "exports" / "phenomenological_kramers_hexagon_ring_v2.dat",
            *build_hexagon_ring_export(git_sha=git_sha, git_clean=git_clean, ts_utc=ts_utc),
        ),
    ]

    digests: dict[str, str] = {}
    for dat_path, payload, meta in staged:
        _atomic_write_text(dat_path, payload)
        actual_sha = hashlib.sha256(dat_path.read_bytes()).hexdigest()
        if actual_sha != meta["sha256"]:
            raise RuntimeError(f"Post-write SHA-256 mismatch on {dat_path}.")
        _atomic_write_text(dat_path.with_suffix(".meta.json"), json.dumps(meta, indent=2) + "\n")
        rel_str = str(dat_path.relative_to(output_root))
        digests[rel_str] = actual_sha
        print(f"Wrote {rel_str} (sha256={actual_sha[:12]}..., git_clean={git_clean})")
    return digests


def main() -> int:
    generate_all_benchmarks(output_root=ROOT, git_root=ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
