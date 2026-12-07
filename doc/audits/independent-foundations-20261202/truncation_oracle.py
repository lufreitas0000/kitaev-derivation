"""Physical-hopping audit conditional on the candidate's finite-cluster H0,V.

Uses an independently written lowest-energy spectral-projector/polar alignment
and Pauli-trace coupling extraction. Does not use the production maximum-overlap
selector to define the exact reference subspace.
"""

import json
from pathlib import Path

import numpy as np

from kitaev_derivation.services.fourth_order_exchange import (
    _active_pq_partition,
    compute_fourth_order_fock_exchange,
    compute_nonperturbative_bdl_heff,
)
from kitaev_derivation.services.sparse_fock_oracle import _build_hopping_66, _build_kanamori_66


def centered(h):
    return h - np.trace(h) / len(h) * np.eye(len(h))


def spin_couplings(h):
    pauli = [np.array([[0, 1], [1, 0]]), np.array([[0, -1j], [1j, 0]]), np.diag([1, -1])]
    tensor = np.array([[np.trace(h @ np.kron(a, b)).real for b in pauli] for a in pauli])
    j = (tensor[0, 0] + tensor[1, 1]) / 2
    return {"J": float(j), "K": float(tensor[2, 2] - j),
            "Gamma": float((tensor[0, 1] + tensor[1, 0]) / 2),
            "Gamma_prime": float((tensor[0, 2] + tensor[2, 0] + tensor[1, 2] + tensor[2, 1]) / 4)}


def spectral_direct_rotation(h, p):
    energies, eigenvectors = np.linalg.eigh(h)
    low = eigenvectors[:, :4]
    overlap = p.conj().T @ low
    gram = overlap @ overlap.conj().T
    values, vectors = np.linalg.eigh(gram)
    assert values[0] > 0
    inverse_sqrt = (vectors * (1 / np.sqrt(values))) @ vectors.conj().T
    alignment = inverse_sqrt @ overlap
    exact = alignment @ np.diag(energies[:4]) @ alignment.conj().T
    isometry = low @ alignment.conj().T
    assert np.linalg.norm(isometry.conj().T @ isometry - np.eye(4)) < 1e-12
    assert np.linalg.norm(isometry.conj().T @ h @ isometry - exact) < 1e-12
    return exact, energies, low, np.sqrt(values), isometry


def audit_case(case):
    model_keys = ("U", "J_H", "t1", "t2", "t3", "t4", "soc_mode", "lam_soc")
    inputs = {key: case[key] for key in model_keys}
    h0, p, q, active, e0 = _active_pq_partition(
        inputs["U"], inputs["J_H"], soc_mode=inputs["soc_mode"], lam_soc=inputs["lam_soc"])
    v = _build_hopping_66("z", **{key: inputs[key] for key in ("t1", "t2", "t3", "t4")})
    h0a, va, pa = active.conj().T @ h0 @ active, active.conj().T @ v @ active, active.conj().T @ p
    assert np.linalg.norm(h0a @ pa - e0 * pa) < 1e-12
    assert np.linalg.norm(pa.conj().T @ va @ pa) < 1e-12
    coefficients = compute_fourth_order_fock_exchange("z", **inputs)
    h2, h4 = coefficients.heff_2, coefficients.heff_4
    for actual, suffix in ((spin_couplings(h2), "2"), (spin_couplings(h4), "4")):
        for name, value in actual.items():
            field = {"Gamma": "Gamma", "Gamma_prime": "Gamma_prime"}.get(name, name)
            assert abs(value - getattr(coefficients, field + suffix)) < 1e-12
    full_q_gap = float(np.linalg.eigvalsh(q.conj().T @ (h0 - e0 * np.eye(66)) @ q)[0])
    _, n0, _ = _build_kanamori_66(inputs["U"], inputs["J_H"])
    charge_mask = np.abs(np.diag(n0.toarray()).real - 1) > 0.5
    charge_gap = float(np.linalg.eigvalsh(h0[np.ix_(charge_mask, charge_mask)])[0] - e0)
    vnorm = float(np.linalg.norm(va, 2))
    previous_low = pa
    rows = []
    gs = [0.0, 0.025, 0.05, 0.1, 0.2, 0.35, 0.5, 0.75, 1.0]
    for g in gs:
        h = h0a + g * va
        exact, energies, low, singular, isometry = spectral_direct_rotation(h, pa)
        step_overlap = float(np.linalg.svd(previous_low.conj().T @ low, compute_uv=False)[-1])
        previous_low = low
        gap45 = float(energies[4] - energies[3])
        assert gap45 > 0
        row = {"g": g, "gap_fourth_to_fifth_eV": gap45,
               "min_parent_overlap_singular_value": float(singular[0]),
               "min_previous_step_subspace_overlap": step_overlap}
        if g == 0:
            rows.append(row)
            continue
        approximation2 = e0 * np.eye(4) + g**2 * h2
        approximation4 = approximation2 + g**4 * h4
        reference_scale = float(np.linalg.norm(centered(exact), 2))
        for order, approximation in ((2, approximation2), (4, approximation4)):
            absolute = float(np.linalg.norm(centered(approximation - exact), 2))
            spectrum_error = float(np.max(np.abs(np.linalg.eigvalsh(centered(approximation))
                                                 - np.linalg.eigvalsh(centered(exact)))))
            row[f"order{order}_centered_op_error_eV"] = absolute
            row[f"order{order}_centered_op_relative_error"] = absolute / reference_scale
            row[f"order{order}_centered_spectrum_max_error_eV"] = spectrum_error
        legacy_selector = compute_nonperturbative_bdl_heff(h0, v, p, g, active_basis=active)
        row["candidate_selector_vs_lowest_four_max_abs_eV"] = float(np.max(np.abs(legacy_selector - exact)))
        assert row["candidate_selector_vs_lowest_four_max_abs_eV"] < 1e-11
        row["exact_spin_couplings_eV"] = spin_couplings(exact)
        if g == 1:
            row["order2_spin_couplings_eV"] = spin_couplings(approximation2)
            row["order4_spin_couplings_eV"] = spin_couplings(approximation4)
            for order in (2, 4):
                row[f"order{order}_coupling_absolute_errors_eV"] = {
                    name: abs(value - row["exact_spin_couplings_eV"][name])
                    for name, value in row[f"order{order}_spin_couplings_eV"].items()}
                row[f"order{order}_coupling_relative_errors"] = {
                    name: abs(value - row["exact_spin_couplings_eV"][name]) / abs(row["exact_spin_couplings_eV"][name])
                    if row["exact_spin_couplings_eV"][name] != 0 else None
                    for name, value in row[f"order{order}_spin_couplings_eV"].items()}
            exact_e, exact_v = np.linalg.eigh(exact)
            assert exact_e[1] - exact_e[0] > 1e-12
            ground = low[:, 0]
            row["exact_ground_parent_weight"] = float(np.linalg.norm(pa.conj().T @ ground)**2)
            for order, approximation in ((2, approximation2), (4, approximation4)):
                approx_e, approx_v = np.linalg.eigh(approximation)
                assert approx_e[1] - approx_e[0] > 1e-12
                effective_ground = approx_v[:, 0]
                row[f"order{order}_dressed_ground_fidelity"] = float(abs(ground.conj() @ isometry @ effective_ground)**2)
                row[f"order{order}_bare_ground_fidelity"] = float(abs(ground.conj() @ pa @ effective_ground)**2)
        rows.append(row)
    # Diagnostic power estimates from disjoint pairs; no fitted convergence claim.
    powers = []
    positive = {row["g"]: row for row in rows if row["g"] > 0}
    for low_g, high_g in ((0.05, 0.1), (0.1, 0.2)):
        errors = [positive[g]["order4_centered_op_error_eV"] for g in (low_g, high_g)]
        powers.append({"g_low": low_g, "g_high": high_g,
                       "observed_power": float(np.log(errors[1] / errors[0]) / np.log(high_g / low_g))})
    return {"material_ref": case["material_ref"], "parameters": inputs,
            "active_dimension": len(h0a), "unperturbed_Q_gap_eV": full_q_gap,
            "unperturbed_charge_gap_eV": charge_gap,
            "neutral_SOC_gap_eV": 1.5 * inputs["lam_soc"] if inputs["lam_soc"] is not None else None,
            "hopping_operator_norm_eV": vnorm,
            "BDL_sufficient_radius_degenerate_P0": full_q_gap / (16 * vnorm),
            "coefficient_Richardson_max_abs_eV": coefficients.richardson_bdl_max_diff,
            "order4_small_g_power_diagnostics": powers, "scan": rows}


def analytic_hubbard_control():
    u, t = 4.0, 0.2
    h0, p, _, active, _ = _active_pq_partition(u, 0.0,
                                              soc_mode="soc_projector_charge_denom", lam_soc=None)
    v = _build_hopping_66("z", t1=t, t2=0.0, t3=t, t4=0.0)
    exact, _, _, _, _ = spectral_direct_rotation(active.conj().T @ (h0 + v) @ active,
                                                 active.conj().T @ p)
    result = compute_fourth_order_fock_exchange("z", U=u, J_H=0.0, t2=0.0,
                                               t1=t, t3=t, soc_mode="soc_projector_charge_denom")
    # The singlet block [[0,-2t],[-2t,U]] gives the exact triplet/singlet gap.
    exact_j = (np.sqrt(u*u + 16*t*t) - u) / 2
    assert abs(spin_couplings(exact)["J"] - exact_j) < 1e-12
    assert abs(result.J2 - 4*t*t/u) < 1e-12
    assert abs(result.J4 + 16*t**4/u**3) < 1e-12
    return {"U_eV": u, "scalar_hopping_eV": t, "exact_J_eV": float(exact_j),
            "independent_direct_rotation_J_eV": spin_couplings(exact)["J"],
            "J2_eV": result.J2, "J4_eV": result.J4}


if __name__ == "__main__":
    metadata = json.loads(Path("data/exports/extended_kitaev_material_couplings.meta.json").read_text())
    result = {"candidate_sha": "1db307092d45232a9af513d74aa453049e0ce841",
              "reference": "lowest-four spectral projector, independent positive-Gram polar alignment",
              "unit_convention": "spin_12 couplings in eV; hopping g dimensionless",
              "numpy_version": np.__version__,
              "analytic_Hubbard_dimer_control": analytic_hubbard_control(),
              "cases": [audit_case(case) for case in metadata["parameters"]["cases"]]}
    print(json.dumps(result, indent=2))
