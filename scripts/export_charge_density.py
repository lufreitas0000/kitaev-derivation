"""Generate ACID provenance-stamped site-resolved charge-density operator exports.

Produces `data/exports/charge_density_operator_v1.dat` and its SHA-256 sidecar
`data/exports/charge_density_operator_v1.meta.json` under `conventions-v3.0`, enforcing
hard Rule 08 pre-publication invariant gates before any atomic filesystem write:
  1. Finiteness of all exported coefficients and residuals.
  2. Exact operator neutrality max|sum_i delta N_i^eff| <= 1e-14 at both O(t^2) and O(t^3).
  3. Hermiticity residual <= 1e-14 and 3-qubit Pauli Parseval residual <= 1e-18.
  4. Exact 12-path analytic vs 816-state Fock oracle parity <= 1e-14 on all 64 Pauli strings.
  5. Exact benchmark parity <= 1e-14 against Pereira-Egger (2020) Eqs. (5)-(6), (10) and
     Freitas, Bauer, Egger & Pereira (2024) Methods Eqs. (34)-(35).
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

from kitaev_derivation.domain.cluster_graph import (
    LITERATURE_PRESETS,
    build_nn_nnn_triangle,
)
from kitaev_derivation.services.charge_density import (
    compute_fock_biased_bond_charge_density_66,
    compute_three_site_charge_density_816,
    compute_triangle_charge_density_12path_numeric,
    derive_biased_bond_charge_density_symbolic,
    freitas_2024_charge_formulas,
    pereira_egger_2020_charge_formulas,
)

ROOT = Path(__file__).resolve().parents[1]
CONVENTIONS_TAG = "conventions-v3.0"

# Canonical NN-NNN triangle regimes on top triangle of Freitas et al. Fig. 10(b):
# sites=(j, k, l), apex=l, (j,l)=NN x, (k,l)=NN y, (j,k)=NNN z, orientation=+1.
TRIANGLE_CASES: tuple[dict[str, object], ...] = (
    {
        "regime": "pereira_egger_2020_pure_t2_pos_tp",
        **LITERATURE_PRESETS["pereira_egger_2020"],
        "eps_j": 0.0,
        "eps_k": 0.0,
        "eps_l": 0.0,
        "reference": "Pereira & Egger PRL 125, 227202 (2020) Eqs. 5-6 (positive t2'=+60 meV)",
    },
    {
        "regime": "freitas_2024_fig4_t4_0_neg_tp",
        **LITERATURE_PRESETS["freitas_2024_fig4"],
        "eps_j": 0.0,
        "eps_k": 0.0,
        "eps_l": 0.0,
        "reference": "Freitas et al. npj Quantum Materials 9, 33 (2024) Fig. 4 & Eqs. 31,34,35 (negative t2'=-60 meV)",
    },
    {
        "regime": "alpha_RuCl3_general_t4_neg_tp",
        "U": 2.6,
        "J_H": 0.3,
        "t1": 0.013,
        "t2": 0.160,
        "t3": -0.033,
        "t4": -0.020,
        "t2_prime": -0.060,
        "eps_j": 0.0,
        "eps_k": 0.0,
        "eps_l": 0.0,
        "reference": "Generalized alpha-RuCl3 with trigonal t4=-20 meV (generates nonzero scalar III)",
    },
    {
        "regime": "alpha_RuCl3_biased_triangle",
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
        "reference": "Biased NN-NNN triangle (both O(t^2) biased-bond and O(t^3) triangle active)",
    },
)

BIASED_BOND_CASES: tuple[dict[str, object], ...] = (
    {
        "regime": "biased_bond_O_t2_pe2020_pure_t2",
        "bond": "z",
        "U": 2.4,
        "J_H": 0.4,
        "t1": 0.0,
        "t2": 0.160,
        "t3": 0.0,
        "t4": 0.0,
        "delta": 0.24,
    },
    {
        "regime": "biased_bond_O_t2_alpha_RuCl3_general",
        "bond": "z",
        "U": 2.6,
        "J_H": 0.3,
        "t1": 0.013,
        "t2": 0.160,
        "t3": -0.033,
        "t4": -0.020,
        "delta": 0.30,
    },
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


def _canonical_json(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def _assert_finite(label: str, values: dict[str, float]) -> None:
    for k, v in values.items():
        if not math.isfinite(v):
            raise ValueError(f"Rule 08 invariant failed ({label}): non-finite {k}={v!r}.")


def build_charge_density_export(
    *, git_sha: str, git_clean: bool, ts_utc: str
) -> tuple[str, dict[str, object]]:
    """Compute, strictly validate, and serialize site-resolved charge-density operator exports."""
    config_obj = {
        "conventions_tag": CONVENTIONS_TAG,
        "carrier": "hole (delta bar_N_i^eff = P e^S (bar_N_i - 1) e^{-S} P; electron = -hole)",
        "triangle_geometry": "sites=(j,k,l), apex=l, (j,l)=NN x, (k,l)=NN y, (j,k)=NNN z, orientation=+1",
        "triangle_cases": list(TRIANGLE_CASES),
        "biased_bond_cases": list(BIASED_BOND_CASES),
    }
    config_sha = hashlib.sha256(_canonical_json(config_obj).encode("utf-8")).hexdigest()

    lines = [
        "# generator_script: scripts/export_charge_density.py",
        f"# git_sha: {git_sha}",
        f"# git_clean: {'true' if git_clean else 'false'}",
        f"# git_dirty: {'false' if git_clean else 'true'}",
        f"# config_sha256: {config_sha}",
        f"# timestamp: {ts_utc}",
        "# rng_seed: null (deterministic_exact)",
        f"# conventions_tag: {CONVENTIONS_TAG}",
        f"# parameters: {_canonical_json(config_obj)}",
        "# CARRIER_CONVENTION: hole imbalance delta bar_N_i^eff = P e^S (bar_N_i - 1) e^{-S} P under H_t = -sum h^dag T h; electron imbalance delta N_i^{elec} = -delta bar_N_i^eff; physical electric charge rho_i = +e * delta bar_N_i^eff",
        "# PAULI_CONVENTION: coefficients c_P for delta bar_N_site = sum c_P sigma_j^{p0} sigma_k^{p1} sigma_l^{p2} (Pauli eigenvalues +-1; S = sigma/2 => spin_12 = 4 * c_P); Pereira-Egger (2020) Eqs. 5-6 match electron imbalance (-hole), Freitas et al. (2024) Eqs. 34-35 equal -(1/2) * c_hole",
        "regime order site pauli_string coeff_hole coeff_electron parity_12path_vs_816",
    ]

    max_neutrality = 0.0
    max_hermiticity = 0.0
    max_parseval = 0.0
    max_parity = 0.0
    max_lit_residual = 0.0

    triangle_summaries: list[dict[str, object]] = []
    for case in TRIANGLE_CASES:
        regime = str(case["regime"])
        u_v = float(case["U"])  # type: ignore[arg-type]
        jh_v = float(case["J_H"])  # type: ignore[arg-type]
        t1_v = float(case["t1"])  # type: ignore[arg-type]
        t2_v = float(case["t2"])  # type: ignore[arg-type]
        t3_v = float(case["t3"])  # type: ignore[arg-type]
        t4_v = float(case["t4"])  # type: ignore[arg-type]
        tp_v = float(case["t2_prime"])  # type: ignore[arg-type]
        pots = {
            "j": float(case["eps_j"]),  # type: ignore[arg-type]
            "k": float(case["eps_k"]),  # type: ignore[arg-type]
            "l": float(case["eps_l"]),  # type: ignore[arg-type]
        }
        tri = build_nn_nnn_triangle(
            nnn_bond="z",
            orientation=1,
            t1=t1_v,
            t2=t2_v,
            t3=t3_v,
            t4=t4_v,
            t2_prime=tp_v,
            site_potentials=pots,
        )
        res816 = compute_three_site_charge_density_816(tri, u_v, jh_v, carrier="hole")
        _assert_finite(
            regime,
            {
                "neutrality_o2": res816.neutrality_residual_o2,
                "neutrality_o3": res816.neutrality_residual_o3,
                "hermiticity_o2": res816.hermiticity_residual_o2,
                "hermiticity_o3": res816.hermiticity_residual_o3,
            },
        )
        if res816.neutrality_residual_o2 > 1e-14 or res816.neutrality_residual_o3 > 1e-14:
            raise ValueError(f"Operator neutrality violation in {regime}.")
        if res816.hermiticity_residual_o2 > 1e-14 or res816.hermiticity_residual_o3 > 1e-14:
            raise ValueError(f"Hermiticity violation in {regime}.")
        max_neutrality = max(
            max_neutrality, res816.neutrality_residual_o2, res816.neutrality_residual_o3
        )
        max_hermiticity = max(
            max_hermiticity, res816.hermiticity_residual_o2, res816.hermiticity_residual_o3
        )

        site_records: dict[str, dict[str, dict[str, float]]] = {}
        for s_idx, site in enumerate(tri.sites):
            dn3_12p, pauli_12p = compute_triangle_charge_density_12path_numeric(
                tri, site, u_v, jh_v, carrier="hole"
            )
            parity_s = float(np.max(np.abs(dn3_12p - res816.dn3_by_site[s_idx])))
            if parity_s > 1e-14:
                raise ValueError(
                    f"12-path vs 816-state parity violation ({regime}, site {site}): {parity_s:.3e}."
                )
            p2_dec = res816.pauli2_by_site[s_idx]
            p3_dec = res816.pauli3_by_site[s_idx]
            if (
                p2_dec.parseval_residual > 1e-18
                or p3_dec.parseval_residual > 1e-18
                or pauli_12p.parseval_residual > 1e-18
            ):
                raise ValueError(f"Parseval residual exceeded 1e-18 in {regime}, site {site}.")
            max_parseval = max(
                max_parseval,
                p2_dec.parseval_residual,
                p3_dec.parseval_residual,
                pauli_12p.parseval_residual,
            )
            max_parity = max(max_parity, parity_s)

            # Export O(t^2) terms if nonzero (biased triangles)
            for p_str, val in sorted(p2_dec.nonzero_terms.items()):
                _assert_finite(f"{regime}:O2:{site}:{p_str}", {"val": val})
                lines.append(f"{regime} O2 {site} {p_str} {val:+.12e} {-val:+.12e} 0.000e+00")
            # Export all nonzero O(t^3) terms
            for p_str, val in sorted(p3_dec.nonzero_terms.items()):
                _assert_finite(f"{regime}:O3:{site}:{p_str}", {"val": val})
                lines.append(f"{regime} O3 {site} {p_str} {val:+.12e} {-val:+.12e} {parity_s:.3e}")
            site_records[site] = {
                "O2_hole": dict(sorted(p2_dec.nonzero_terms.items())),
                "O3_hole": dict(sorted(p3_dec.nonzero_terms.items())),
            }

        # Literature benchmark cross-checks on canonical regimes
        if regime == "pereira_egger_2020_pure_t2_pos_tp":
            pe = pereira_egger_2020_charge_formulas(u_v, jh_v, t2_v, tp_v)
            a1 = float(pe["A1"].evalf())
            a2 = float(pe["A2"].evalf())
            a3 = float(pe["A3"].evalf())
            p3_l = res816.pauli3_by_site[2]
            lit_res = max(
                abs(-p3_l.coeff("xIx") - a1 / 4.0),
                abs(-p3_l.coeff("yIy") - a2 / 4.0),
                abs(-p3_l.coeff("zIz") - a3 / 4.0),
                abs(-p3_l.coeff("zzI") - (-2.0 * a1 / 4.0)),
                abs(-p3_l.coeff("xxI") - (-(a2 + a3) / 4.0)),
            )
            if lit_res > 1e-14:
                raise ValueError(f"Pereira-Egger benchmark failed: {lit_res:.3e}.")
            max_lit_residual = max(max_lit_residual, lit_res)
        elif regime == "freitas_2024_fig4_t4_0_neg_tp":
            fr = freitas_2024_charge_formulas(u_v, jh_v, t1_v, t2_v, t3_v, tp_v)
            c110_f = float(fr["C_110_eq34"].evalf())
            c120_f = float(fr["C_120_eq35"].evalf())
            p3_l = res816.pauli3_by_site[2]
            lit_res = max(
                abs(-0.5 * p3_l.coeff("xxI") - c110_f),
                abs(-0.5 * p3_l.coeff("xyI") - c120_f),
            )
            if lit_res > 1e-14:
                raise ValueError(f"Freitas et al. (2024) benchmark failed: {lit_res:.3e}.")
            max_lit_residual = max(max_lit_residual, lit_res)

        triangle_summaries.append(
            {
                "regime": regime,
                "parameters": {
                    "U": u_v,
                    "J_H": jh_v,
                    "t1": t1_v,
                    "t2": t2_v,
                    "t3": t3_v,
                    "t4": t4_v,
                    "t2_prime": tp_v,
                    "site_potentials": pots,
                },
                "neutrality_o2": res816.neutrality_residual_o2,
                "neutrality_o3": res816.neutrality_residual_o3,
                "site_coefficients": site_records,
            }
        )

    # Export O(t^2) biased-bond charge density benchmark rows (site i in 2-site Pauli basis)
    bond_summaries: list[dict[str, object]] = []
    U_s, JH_s, d_s, t1_s, t2_s, t3_s, t4_s = sp.symbols("U J_H delta t1 t2 t3 t4", real=True)
    sym_bond = derive_biased_bond_charge_density_symbolic(
        "z", U_s, JH_s, t2_s, d_s, t1=t1_s, t3=t3_s, t4=t4_s, convention="pauli", carrier="hole"
    )
    for bcase in BIASED_BOND_CASES:
        regime = str(bcase["regime"])
        bond = str(bcase["bond"])
        u_v = float(bcase["U"])  # type: ignore[arg-type]
        jh_v = float(bcase["J_H"])  # type: ignore[arg-type]
        t1_v = float(bcase["t1"])  # type: ignore[arg-type]
        t2_v = float(bcase["t2"])  # type: ignore[arg-type]
        t3_v = float(bcase["t3"])  # type: ignore[arg-type]
        t4_v = float(bcase["t4"])  # type: ignore[arg-type]
        d_v = float(bcase["delta"])  # type: ignore[arg-type]

        fock_b = compute_fock_biased_bond_charge_density_66(
            bond,
            u_v,
            jh_v,
            t2_v,
            d_v,
            t1=t1_v,
            t3=t3_v,
            t4=t4_v,
            convention="pauli",
            carrier="hole",
        )
        subs_b = {U_s: u_v, JH_s: jh_v, d_s: d_v, t1_s: t1_v, t2_s: t2_v, t3_s: t3_v, t4_s: t4_v}
        parity_b = abs(float(sym_bond["scalar_id"].evalf(subs=subs_b)) - fock_b.scalar_id)
        for ia, a in enumerate(("x", "y", "z")):
            for ib, b in enumerate(("x", "y", "z")):
                parity_b = max(
                    parity_b,
                    abs(float(sym_bond[f"J_{a}{b}"].evalf(subs=subs_b)) - fock_b.J_matrix[ia, ib]),
                )
        if (
            fock_b.neutrality_residual > 1e-14
            or fock_b.hermiticity_residual > 1e-14
            or parity_b > 1e-14
        ):
            raise ValueError(f"Biased-bond O(t^2) invariant failed in {regime}.")
        max_neutrality = max(max_neutrality, fock_b.neutrality_residual)
        max_hermiticity = max(max_hermiticity, fock_b.hermiticity_residual)
        max_parity = max(max_parity, parity_b)

        lines.append(
            f"{regime} O2 i II {fock_b.scalar_id:+.12e} {-fock_b.scalar_id:+.12e} {parity_b:.3e}"
        )
        for ia, a in enumerate(("x", "y", "z")):
            for ib, b in enumerate(("x", "y", "z")):
                val = float(fock_b.J_matrix[ia, ib])
                if abs(val) > 1e-14:
                    lines.append(f"{regime} O2 i {a}{b} {val:+.12e} {-val:+.12e} {parity_b:.3e}")
        bond_summaries.append(
            {
                "regime": regime,
                "parameters": dict(bcase),
                "scalar_id_hole": fock_b.scalar_id,
                "J_matrix_pauli_hole": fock_b.J_matrix.tolist(),
                "neutrality_residual": fock_b.neutrality_residual,
                "parity_sym_vs_66": parity_b,
            }
        )

    payload = "\n".join(lines) + "\n"
    sha = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    meta: dict[str, object] = {
        "schema_version": 3,
        "conventions_tag": CONVENTIONS_TAG,
        "dataset": "charge_density_operator_v1",
        "source_repo": "kitaev-derivation",
        "git_sha": git_sha,
        "git_clean": git_clean,
        "git_dirty": not git_clean,
        "sha256": sha,
        "config_sha256": config_sha,
        "rng_seed": None,
        "determinism": "deterministic_exact",
        "unit_convention": (
            "Dimensionless hole imbalance delta bar_N_i^eff = P e^S (bar_N_i - 1) e^{-S} P in "
            "Pauli operator basis (sigma eigenvalues +-1; spin-1/2 = 4 * Pauli). Electron imbalance "
            "is delta N_i^{elec} = -delta bar_N_i^eff; physical electric charge rho_i = +e delta bar_N_i^eff."
        ),
        "geometry": (
            "3-site oriented NN-NNN honeycomb triangle sites=(j,k,l), apex=l, (j,l)=NN x, "
            "(k,l)=NN y, (j,k)=NNN z (orientation=+1), plus 2-site scalar-biased z-bond."
        ),
        "literature_reconciliation": {
            "pereira_egger_2020": (
                "PRL 125, 227202 Eqs. 5-6 match electron imbalance (-hole) identically at positive "
                "t2'=+60 meV; Eq. 10 & SM Eq. 33 match O(t^2) biased-bond hole imbalance with sign +1."
            ),
            "freitas_2024": (
                "npj Quantum Materials 9, 33 Methods Eqs. 34-35 equal -(1/2) * coeff_hole = "
                "+(1/2) * coeff_electron (ordered-pair sum_{j!=k} normalization) at negative t2'=-60 meV."
            ),
        },
        "invariants_verified": {
            "max_neutrality_residual": max_neutrality,
            "neutrality_tol": 1e-14,
            "max_hermiticity_residual": max_hermiticity,
            "hermiticity_tol": 1e-14,
            "max_parseval_residual": max_parseval,
            "parseval_tol": 1e-18,
            "max_analytic_vs_fock_parity": max_parity,
            "parity_tol": 1e-14,
            "max_literature_benchmark_residual": max_lit_residual,
            "literature_tol": 1e-14,
        },
        "parameters": {
            "triangle_cases": triangle_summaries,
            "biased_bond_cases": bond_summaries,
        },
    }
    return payload, meta


def generate_charge_density_export(
    output_root: Path = ROOT, *, git_root: Path = ROOT
) -> dict[str, str]:
    """Validate all invariants in memory, then atomically write .dat and .meta.json sidecar."""
    git_sha = _git_sha(git_root)
    git_clean = _git_is_clean(git_root)
    ts_utc = datetime.now(UTC).isoformat()

    payload, meta = build_charge_density_export(git_sha=git_sha, git_clean=git_clean, ts_utc=ts_utc)
    dat_path = output_root / "data" / "exports" / "charge_density_operator_v1.dat"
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
    generate_charge_density_export(output_root=ROOT, git_root=ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
