"""Adversarial check of maximum-P0-overlap versus lowest-energy state selection."""

import json

import numpy as np
from scipy.linalg import eigh as scipy_eigh

from kitaev_derivation.services.fourth_order_exchange import (
    _active_pq_partition,
    compute_nonperturbative_bdl_heff,
)
from kitaev_derivation.services.sparse_fock_oracle import _build_hopping_66


def audit():
    rows = []
    for lam_soc in (0.15, 0.05, 0.02, 0.005, 0.001):
        h0, p, _, active, _ = _active_pq_partition(3.0, 0.48,
                                                  soc_mode="finite_soc_full66", lam_soc=lam_soc)
        v = _build_hopping_66("z", t1=0.05, t2=0.16, t3=-0.19, t4=-0.02)
        h = h0 + v
        energies, vectors = np.linalg.eigh(h)
        second_energies, second_vectors = scipy_eigh(h, driver="evr")
        assert np.max(np.abs(energies - second_energies)) < 1e-12
        projector_error = float(np.linalg.norm(vectors[:, :4] @ vectors[:, :4].conj().T
                                              - second_vectors[:, :4] @ second_vectors[:, :4].conj().T))
        assert projector_error < 1e-9
        weights = np.sum(np.abs(p.conj().T @ vectors)**2, axis=0)
        chosen = np.argsort(weights)[-4:]
        low_singular = np.linalg.svd(p.conj().T @ vectors[:, :4], compute_uv=False)
        candidate = compute_nonperturbative_bdl_heff(h0, v, p, 1.0, active_basis=active)
        candidate_energies = np.linalg.eigvalsh(candidate)
        assert np.max(np.abs(candidate_energies - np.sort(energies[chosen]))) < 1e-12
        rows.append({"lam_soc_eV": lam_soc,
                     "energy_ranks_chosen_by_max_overlap_zero_based": sorted(int(i) for i in chosen),
                     "is_lowest_four": set(chosen) == {0, 1, 2, 3},
                     "gap_fourth_to_fifth_eV": float(energies[4] - energies[3]),
                     "min_lowest_four_parent_overlap_singular_value": float(low_singular[-1]),
                     "numpy_vs_scipy_low_projector_frobenius": projector_error,
                     "lowest_four_energies_eV": energies[:4].tolist(),
                     "selected_four_energies_eV": candidate_energies.tolist(),
                     "lowest_four_parent_weights": weights[:4].tolist(),
                     "maximum_spectral_mismatch_eV": float(np.max(np.abs(candidate_energies - energies[:4])))})
    assert rows[0]["is_lowest_four"] and rows[1]["is_lowest_four"]
    assert not rows[2]["is_lowest_four"]
    assert rows[2]["min_lowest_four_parent_overlap_singular_value"] < 1e-10
    assert rows[2]["maximum_spectral_mismatch_eV"] > 0.01
    return {"candidate_sha": "1db307092d45232a9af513d74aa453049e0ce841",
            "U_eV": 3.0, "J_H_eV": 0.48, "hopping_g": 1.0,
            "hoppings_eV": {"t1": 0.05, "t2": 0.16, "t3": -0.19, "t4": -0.02},
            "numpy_version": np.__version__, "rows": rows}


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
