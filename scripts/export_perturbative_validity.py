"""Generate ACID provenance-stamped physical-hopping g in [0, 1] perturbative validity benchmarks.

Produces `data/processed/benchmarks/perturbative_validity_g_scan.dat` and its SHA-256 sidecar
`data/processed/benchmarks/perturbative_validity_g_scan.meta.json` under `conventions-v3.0`,
enforcing hard Rule 08 pre-publication invariant gates before any atomic write:
  1. Finiteness of all exported energies, norms, gaps, singular values, and scaling slopes.
  2. Exact polar-vs-positive-Gram inverse square root alignment agreement <= 1e-12 across all valid points.
  3. Exact operator neutrality max|sum_i delta bar_N_i^BDL| <= 1e-14 on all bonds and 3-site clusters.
  4. Analytic Hubbard-dimer non-LLM control parity <= 1e-13.
  5. Verified local residual scaling exponents: R_2(g) ~ g^4, R_4(g) ~ g^6 on bonds, and
     even-wedge O(g^4) vs odd-in-t2' O(g^5) on 816-state 3-site NN-NNN triangles.
  6. Fail-closed verification that the small-SOC counterexample (lam_soc=0.02 eV) is flagged invalid
     with singular overlap and max-overlap ranks (0, 1, 3, 4).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from kitaev_derivation.domain.cluster_graph import LITERATURE_PRESETS, build_nn_nnn_triangle
from kitaev_derivation.domain.conventions import SocMode
from kitaev_derivation.services.perturbative_validity import (
    DEFAULT_G_GRID,
    BondValidityScanResult,
    ThreeSiteChargeValidityScanResult,
    compute_hubbard_dimer_analytic_control,
    scan_bond_perturbative_validity,
    scan_three_site_charge_validity,
)

ROOT = Path(__file__).resolve().parents[1]
CONVENTIONS_TAG = "conventions-v3.0"

BOND_SCAN_CASES: tuple[
    tuple[str, SocMode, float, float, float | None, float, float, float, float, float], ...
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
        0.0,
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
        0.0,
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
        0.0,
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
        0.0,
    ),
    (
        "alpha_RuCl3_biased_d0p30_soc_proj",
        "soc_projector_charge_denom",
        2.6,
        0.30,
        None,
        0.013,
        0.160,
        -0.033,
        -0.020,
        0.30,
    ),
)

TRIANGLE_SCAN_CASES: tuple[dict[str, object], ...] = (
    {
        "regime": "tri_pe2020_soc_proj",
        "soc_mode": "soc_projector_charge_denom",
        "lam_soc": None,
        **LITERATURE_PRESETS["pereira_egger_2020"],
        "eps_j": 0.0,
        "eps_k": 0.0,
        "eps_l": 0.0,
    },
    {
        "regime": "tri_freitas2024_soc_proj",
        "soc_mode": "soc_projector_charge_denom",
        "lam_soc": None,
        **LITERATURE_PRESETS["freitas_2024_fig4"],
        "eps_j": 0.0,
        "eps_k": 0.0,
        "eps_l": 0.0,
    },
    {
        "regime": "tri_RuCl3_t4_biased_soc_proj",
        "soc_mode": "soc_projector_charge_denom",
        "lam_soc": None,
        "U": 2.6,
        "J_H": 0.3,
        "t1": 0.013,
        "t2": 0.160,
        "t3": -0.033,
        "t4": -0.020,
        "t2_prime": -0.060,
        "eps_j": 0.10,
        "eps_k": -0.05,
        "eps_l": -0.05,
    },
    {
        "regime": "tri_freitas2024_finSOC_0p15",
        "soc_mode": "finite_soc_full66",
        "lam_soc": 0.15,
        **LITERATURE_PRESETS["freitas_2024_fig4"],
        "eps_j": 0.0,
        "eps_k": 0.0,
        "eps_l": 0.0,
    },
)


def _git_sha(repo_root: Path = ROOT) -> str:
    res = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo_root, capture_output=True, text=True, check=False
    )
    sha = res.stdout.strip()
    return sha if len(sha) == 40 else "0" * 40


def _git_is_clean(repo_root: Path = ROOT) -> bool:
    res = subprocess.run(
        ["git", "status", "--porcelain"], cwd=repo_root, capture_output=True, text=True, check=False
    )
    return res.returncode == 0 and res.stdout.strip() == ""


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _canonical_json(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def _assert_finite(label: str, vals: dict[str, float]) -> None:
    for k, v in vals.items():
        if not math.isfinite(v):
            raise ValueError(f"Rule 08 invariant failed ({label}): non-finite {k}={v!r}.")


def validate_bond_scan_invariants(
    label: str,
    scan: BondValidityScanResult,
    *,
    polar_tol: float = 1e-12,
    neut_tol: float = 1e-14,
) -> tuple[float, float]:
    """Enforce finiteness, valid adiabaticity, polar/Gram parity, neutrality, and R2/R4 scaling."""
    if not scan.all_points_valid:
        raise ValueError(f"Rule 08 invariant failed ({label}): invalid g={scan.first_invalid_g}.")
    max_polar = 0.0
    max_neut = 0.0
    for pt in scan.points:
        _assert_finite(
            f"{label}:g={pt.g}",
            {
                "spectral_gap": pt.track.spectral_gap,
                "sigma_min_p0": pt.track.sigma_min_p0,
                "centered_err_2": pt.centered_err_2,
                "centered_err_24": pt.centered_err_24,
                "dn_neutrality": pt.dn_neutrality_residual,
            },
        )
        max_polar = max(max_polar, pt.track.polar_vs_gram_invsqrt_diff)
        max_neut = max(max_neut, pt.dn_neutrality_residual)
    if max_polar > polar_tol:
        raise ValueError(f"Rule 08 invariant failed ({label}): polar vs Gram {max_polar:.3e}.")
    if max_neut > neut_tol:
        raise ValueError(f"Rule 08 invariant failed ({label}): neutrality {max_neut:.3e}.")
    if not scan.r2_scaling_exponents or not scan.r4_scaling_exponents:
        raise ValueError(f"Rule 08 invariant failed ({label}): missing R2/R4 scaling exponents.")
    for ga, gb, slope in scan.r2_scaling_exponents:
        if not (3.9 <= slope <= 4.1):
            raise ValueError(
                f"Rule 08 invariant failed ({label}): R2 slope ({ga},{gb})={slope:.4f} != 4."
            )
    for ga, gb, slope in scan.r4_scaling_exponents:
        if not (5.9 <= slope <= 6.1):
            raise ValueError(
                f"Rule 08 invariant failed ({label}): R4 slope ({ga},{gb})={slope:.4f} != 6."
            )
    return max_polar, max_neut


def validate_triangle_scan_invariants(
    label: str,
    scan: ThreeSiteChargeValidityScanResult,
    *,
    polar_tol: float = 1e-12,
    neut_tol: float = 1e-14,
) -> tuple[float, float]:
    """Enforce finiteness, adiabaticity, polar/Gram parity, neutrality, and O(g^4)/O(g^5) scaling."""
    if not scan.all_points_valid:
        raise ValueError(f"Rule 08 invariant failed ({label}): invalid g={scan.first_invalid_g}.")
    max_polar = 0.0
    max_neut = 0.0
    for pt in scan.points:
        _assert_finite(
            f"{label}:g={pt.g}",
            {
                "spectral_gap": pt.track.spectral_gap,
                "sigma_min_p0": pt.track.sigma_min_p0,
                "dn_apex_err_23": pt.dn_apex_err_23,
                "dn_neutrality": pt.dn_neutrality_residual,
            },
        )
        max_polar = max(max_polar, pt.track.polar_vs_gram_invsqrt_diff)
        max_neut = max(max_neut, pt.dn_neutrality_residual)
    if max_polar > polar_tol:
        raise ValueError(f"Rule 08 invariant failed ({label}): polar vs Gram {max_polar:.3e}.")
    if max_neut > neut_tol:
        raise ValueError(f"Rule 08 invariant failed ({label}): neutrality {max_neut:.3e}.")
    for ga, gb, slope in scan.dn23_scaling_exponents:
        if not (3.9 <= slope <= 4.1):
            raise ValueError(
                f"Rule 08 invariant failed ({label}): dN23 slope ({ga},{gb})={slope:.4f} != 4."
            )
    for ga, gb, slope in scan.dn_odd_scaling_exponents:
        if not (4.9 <= slope <= 5.1):
            raise ValueError(
                f"Rule 08 invariant failed ({label}): dN_odd slope ({ga},{gb})={slope:.4f} != 5."
            )
    return max_polar, max_neut


def build_perturbative_validity_export(
    *,
    git_sha: str,
    git_clean: bool,
    ts_utc: str,
    g_grid: tuple[float, ...] = DEFAULT_G_GRID,
) -> tuple[str, dict[str, object]]:
    """Compute, strictly validate, and serialize the physical-hopping g-scan benchmark table."""
    config_obj = {
        "conventions_tag": CONVENTIONS_TAG,
        "g_grid": list(g_grid),
        "bond_cases": list(BOND_SCAN_CASES),
        "triangle_cases": list(TRIANGLE_SCAN_CASES),
        "small_soc_counterexample": {
            "U": 3.0,
            "J_H": 0.48,
            "lam_soc": 0.02,
            "t1": 0.05,
            "t2": 0.16,
            "t3": -0.19,
            "t4": -0.02,
        },
        "hubbard_dimer_control": {"U": 4.0, "t": 0.2, "g": 1.0},
    }
    config_sha = hashlib.sha256(_canonical_json(config_obj).encode("utf-8")).hexdigest()

    # Analytic Hubbard-dimer non-LLM control
    hd_ctrl = compute_hubbard_dimer_analytic_control(U=4.0, t=0.2, g=1.0)
    if hd_ctrl.bdl_vs_analytic_diff > 1e-13:
        raise ValueError(
            f"Rule 08 invariant failed (Hubbard dimer): diff={hd_ctrl.bdl_vs_analytic_diff:.3e}."
        )

    # Small-SOC intruder counterexample (must fail closed cleanly!)
    intruder_scan = scan_bond_perturbative_validity(
        "z",
        U=3.0,
        J_H=0.48,
        t2=0.16,
        soc_mode="finite_soc_full66",
        lam_soc=0.02,
        t1=0.05,
        t3=-0.19,
        t4=-0.02,
        g_grid=g_grid,
        strict=False,
    )
    intruder_g1 = intruder_scan.point_at(1.0)
    if intruder_scan.all_points_valid or intruder_g1.track.max_overlap_ranks != (0, 1, 3, 4):
        raise ValueError("Rule 08 invariant failed: small-SOC intruder counterexample not flagged.")

    lines = [
        "# generator_script: scripts/export_perturbative_validity.py",
        f"# git_sha: {git_sha}",
        f"# git_clean: {'true' if git_clean else 'false'}",
        f"# git_dirty: {'false' if git_clean else 'true'}",
        f"# config_sha256: {config_sha}",
        f"# timestamp: {ts_utc}",
        "# rng_seed: null (deterministic_exact)",
        f"# conventions_tag: {CONVENTIONS_TAG}",
        f"# parameters: {_canonical_json(config_obj)}",
        "# METRICS: centered spectral-norm errors relative to exact BDL direct rotation in same SW gauge; R_BDL = Delta / (16 ||V||_2) (BDL Lemma 3.4 conservative sufficient bound); bond couplings in spin_12 meV (Pauli = spin_12 / 4); triangle odd_rel_err_3 isolates odd-in-t2' connected channel from O(t_NN^4) isolated-wedge background.",
        "regime kind soc_mode g r_bdl gap_next sigma_min_p0 h_rel_err_2 h_rel_err_high dn_rel_err_pert dn_odd_rel_err_3 J_24_meV J_ex_meV K_24_meV K_ex_meV valid",
    ]

    max_polar_all = 0.0
    max_neut_all = 0.0
    bond_summaries: list[dict[str, object]] = []

    for label, mode_v, u_v, jh_v, lam_v, t1_v, t2_v, t3_v, t4_v, d_v in BOND_SCAN_CASES:
        scan = scan_bond_perturbative_validity(
            "z",
            u_v,
            jh_v,
            t2_v,
            d_v,
            soc_mode=mode_v,
            lam_soc=lam_v,
            t1=t1_v,
            t3=t3_v,
            t4=t4_v,
            g_grid=g_grid,
        )
        mp, mn = validate_bond_scan_invariants(label, scan)
        max_polar_all = max(max_polar_all, mp)
        max_neut_all = max(max_neut_all, mn)

        for pt in scan.points:
            if pt.g == 0.0:
                continue
            j_c, k_c = pt.couplings["J"], pt.couplings["K"]
            lines.append(
                f"{label} bond_66 {mode_v} {pt.g:.3f} {scan.scales.bdl_sufficient_radius:.6f} "
                f"{pt.track.spectral_gap:.6f} {pt.track.sigma_min_p0:.6f} "
                f"{pt.centered_rel_err_2:.6e} {pt.centered_rel_err_24:.6e} "
                f"{pt.dn_i_rel_err_2:.6e} NA "
                f"{j_c.val_24 * 1e3:+.6f} {j_c.val_exact * 1e3:+.6f} "
                f"{k_c.val_24 * 1e3:+.6f} {k_c.val_exact * 1e3:+.6f} "
                f"{1 if pt.track.subspace_valid else 0}"
            )

        pt1 = scan.point_at(1.0)
        bond_summaries.append(
            {
                "regime": label,
                "soc_mode": mode_v,
                "lam_soc": lam_v,
                "delta": d_v,
                "min_charge_gap": scan.scales.min_charge_gap,
                "neutral_soc_gap": scan.scales.neutral_soc_gap,
                "v_norm": scan.scales.v_norm,
                "charge_indicator_t_over_delta": scan.scales.charge_indicator_t_over_delta,
                "soc_indicator_t2_over_ch_soc": scan.scales.soc_indicator_t2_over_ch_soc,
                "bdl_sufficient_radius": scan.scales.bdl_sufficient_radius,
                "warnings": list(scan.scales.warnings),
                "g1_centered_rel_err_2": pt1.centered_rel_err_2,
                "g1_centered_rel_err_24": pt1.centered_rel_err_24,
                "g1_gap45": pt1.track.spectral_gap,
                "g1_sigma_min_p0": pt1.track.sigma_min_p0,
                "g1_dn_i_rel_err_2": pt1.dn_i_rel_err_2,
                "g1_couplings_meV": {
                    k: {
                        "val_2": c.val_2 * 1e3,
                        "val_24": c.val_24 * 1e3,
                        "val_exact": c.val_exact * 1e3,
                        "abs_err_2": c.abs_err_2 * 1e3,
                        "rel_err_2": c.rel_err_2,
                        "abs_err_24": c.abs_err_24 * 1e3,
                        "rel_err_24": c.rel_err_24,
                        "sign_changed_2_to_exact": c.sign_changed_2_to_exact,
                    }
                    for k, c in pt1.couplings.items()
                },
                "r2_scaling_exponents": [list(x) for x in scan.r2_scaling_exponents],
                "r4_scaling_exponents": [list(x) for x in scan.r4_scaling_exponents],
                "dn2_scaling_exponents": [list(x) for x in scan.dn2_scaling_exponents],
            }
        )

    tri_summaries: list[dict[str, object]] = []
    for tcase in TRIANGLE_SCAN_CASES:
        t_label = str(tcase["regime"])
        t_mode_raw = tcase["soc_mode"]
        if t_mode_raw == "soc_projector_charge_denom":
            t_mode: SocMode = "soc_projector_charge_denom"
        elif t_mode_raw == "finite_soc_full66":
            t_mode = "finite_soc_full66"
        else:
            raise ValueError(f"Unsupported soc_mode {t_mode_raw!r}.")
        lam_raw = tcase["lam_soc"]
        t_lam = float(lam_raw) if isinstance(lam_raw, (int, float)) else None
        t_u = float(tcase["U"])  # type: ignore[arg-type]
        t_jh = float(tcase["J_H"])  # type: ignore[arg-type]
        tri = build_nn_nnn_triangle(
            nnn_bond="z",
            orientation=1,
            t1=float(tcase["t1"]),  # type: ignore[arg-type]
            t2=float(tcase["t2"]),  # type: ignore[arg-type]
            t3=float(tcase["t3"]),  # type: ignore[arg-type]
            t4=float(tcase["t4"]),  # type: ignore[arg-type]
            t2_prime=float(tcase["t2_prime"]),  # type: ignore[arg-type]
            site_potentials={
                "j": float(tcase["eps_j"]),  # type: ignore[arg-type]
                "k": float(tcase["eps_k"]),  # type: ignore[arg-type]
                "l": float(tcase["eps_l"]),  # type: ignore[arg-type]
            },
        )
        tscan = scan_three_site_charge_validity(
            tri, t_u, t_jh, soc_mode=t_mode, lam_soc=t_lam, g_grid=g_grid
        )
        mp, mn = validate_triangle_scan_invariants(t_label, tscan)
        max_polar_all = max(max_polar_all, mp)
        max_neut_all = max(max_neut_all, mn)

        for tpt in tscan.points:
            if tpt.g == 0.0:
                continue
            odd_str = (
                f"{tpt.dn_apex_odd_rel_err_3:.6e}"
                if tpt.dn_apex_odd_rel_err_3 is not None
                else "NA"
            )
            lines.append(
                f"{t_label} triangle_816 {t_mode} {tpt.g:.3f} {tscan.scales.bdl_sufficient_radius:.6f} "
                f"{tpt.track.spectral_gap:.6f} {tpt.track.sigma_min_p0:.6f} "
                f"{tpt.heff_centered_rel_err_2:.6e} {tpt.heff_centered_rel_err_23:.6e} "
                f"{tpt.dn_apex_rel_err_23:.6e} {odd_str} NA NA NA NA "
                f"{1 if tpt.track.subspace_valid else 0}"
            )

        tpt1 = tscan.point_at(1.0)
        tri_summaries.append(
            {
                "regime": t_label,
                "soc_mode": t_mode,
                "lam_soc": t_lam,
                "bdl_sufficient_radius": tscan.scales.bdl_sufficient_radius,
                "g1_gap89": tpt1.track.spectral_gap,
                "g1_sigma_min_p0": tpt1.track.sigma_min_p0,
                "g1_dn_apex_norm_exact": tpt1.dn_apex_norm_exact,
                "g1_dn_apex_err_23": tpt1.dn_apex_err_23,
                "g1_dn_apex_rel_err_23": tpt1.dn_apex_rel_err_23,
                "g1_wedge_t2p0_apex_norm": tscan.wedge_t2p0_apex_norm_g1,
                "g1_dn_apex_odd_norm": tpt1.dn_apex_odd_norm,
                "g1_dn_apex_odd_err_3": tpt1.dn_apex_odd_err_3,
                "g1_dn_apex_odd_rel_err_3": tpt1.dn_apex_odd_rel_err_3,
                "dn23_scaling_exponents": [list(x) for x in tscan.dn23_scaling_exponents],
                "dn_odd_scaling_exponents": [list(x) for x in tscan.dn_odd_scaling_exponents],
            }
        )

    payload = "\n".join(lines) + "\n"
    sha = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    meta: dict[str, object] = {
        "schema_version": 3,
        "conventions_tag": CONVENTIONS_TAG,
        "dataset": "perturbative_validity_g_scan",
        "source_repo": "kitaev-derivation",
        "git_sha": git_sha,
        "git_clean": git_clean,
        "git_dirty": not git_clean,
        "sha256": sha,
        "config_sha256": config_sha,
        "rng_seed": None,
        "determinism": "deterministic_exact",
        "unit_convention": (
            "Energies in eV (coupling columns in spin_12 meV; Pauli = spin_12 / 4 per "
            "qsl_conventions.json conventions-v3.0); charge density delta bar_N_i^eff dimensionless hole imbalance."
        ),
        "geometry": (
            "Isolated two-site z-bond (34-state and 66-state) plus 3-site NN-NNN honeycomb triangle "
            "(608-state and 816-state), adiabatically continued across H(g) = H_0 + g V for g in [0, 1]."
        ),
        "invariants_verified": {
            "max_polar_vs_gram_invsqrt_diff": max_polar_all,
            "polar_tol": 1e-12,
            "max_neutrality_residual": max_neut_all,
            "neutrality_tol": 1e-14,
            "hubbard_dimer_bdl_vs_analytic_diff": hd_ctrl.bdl_vs_analytic_diff,
            "hubbard_dimer_tol": 1e-13,
            "small_soc_intruder_flagged_fail_closed": (not intruder_scan.all_points_valid),
        },
        "hubbard_dimer_control": {
            "U": hd_ctrl.U,
            "t": hd_ctrl.t,
            "g": hd_ctrl.g,
            "j_exact_analytic": hd_ctrl.j_exact_analytic,
            "j_2": hd_ctrl.j_2,
            "j_4": hd_ctrl.j_4,
            "exact_convergence_radius": hd_ctrl.exact_convergence_radius,
            "bdl_sufficient_radius": hd_ctrl.bdl_sufficient_radius,
        },
        "small_soc_counterexample": {
            "lam_soc": 0.02,
            "first_invalid_g": intruder_scan.first_invalid_g,
            "g1_domain_status": intruder_g1.track.domain_status,
            "g1_gap45_meV": intruder_g1.track.spectral_gap * 1e3,
            "g1_sigma_min_p0": intruder_g1.track.sigma_min_p0,
            "g1_max_overlap_ranks": list(intruder_g1.track.max_overlap_ranks),
            "g1_eval_mismatch_meV": intruder_g1.track.max_overlap_eval_mismatch * 1e3,
        },
        "parameters": {
            "bond_scans": bond_summaries,
            "triangle_scans": tri_summaries,
        },
    }
    return payload, meta


def generate_perturbative_validity_export(
    output_root: Path = ROOT,
    *,
    git_root: Path = ROOT,
    g_grid: tuple[float, ...] = DEFAULT_G_GRID,
) -> dict[str, str]:
    """Validate all invariants in memory, then atomically write .dat and .meta.json sidecar."""
    git_sha = _git_sha(git_root)
    git_clean = _git_is_clean(git_root)
    ts_utc = datetime.now(UTC).isoformat()

    payload, meta = build_perturbative_validity_export(
        git_sha=git_sha, git_clean=git_clean, ts_utc=ts_utc, g_grid=g_grid
    )
    dat_path = (
        output_root / "data" / "processed" / "benchmarks" / "perturbative_validity_g_scan.dat"
    )
    _atomic_write_text(dat_path, payload)
    actual_sha = hashlib.sha256(dat_path.read_bytes()).hexdigest()
    if actual_sha != meta["sha256"]:
        raise RuntimeError(f"Post-write SHA-256 mismatch on {dat_path}.")
    meta_path = dat_path.with_suffix(".meta.json")
    _atomic_write_text(meta_path, json.dumps(meta, indent=2) + "\n")
    rel_str = str(dat_path.relative_to(output_root))
    print(f"Wrote {rel_str} (sha256={actual_sha[:12]}..., git_clean={git_clean})")
    return {rel_str: actual_sha}


def main() -> int:
    generate_perturbative_validity_export(output_root=ROOT, git_root=ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
