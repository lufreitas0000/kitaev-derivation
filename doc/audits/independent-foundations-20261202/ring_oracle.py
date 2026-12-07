"""Independent bit-occupation Fock and signed-permutation Pauli audit.

The bit basis and hopping builder are independent of production code. The
production service is imported only for a pinned candidate comparison.
"""

from itertools import product
import json

import numpy as np


def independent_ring(u_eff, t_iso, t_kitaev):
    states = [m for m in range(1 << 12) if m.bit_count() == 6]
    lookup = {mask: i for i, mask in enumerate(states)}
    physical = []
    for code in range(64):
        mask = sum(1 << (2 * site + ((code >> (5 - site)) & 1)) for site in range(6))
        physical.append(lookup[mask])
    physical_set = set(physical)
    charge = [i for i in range(924) if i not in physical_set]
    assert len(states) == 924 and len(physical) == 64 and len(charge) == 860
    doubles = [sum(((states[i] >> (2 * s)) & 3) == 3 for s in range(6)) for i in charge]
    inverse_energy = 1 / (u_eff * np.array(doubles))
    paulis = [np.array([[0, 1], [1, 0]]), np.array([[0, -1j], [1j, 0]]),
              np.diag([1, -1])]

    def hopping(pi_flux):
        matrix = np.zeros((924, 924), dtype=complex)
        for edge in range(6):
            link = t_iso * np.eye(2) + 1j * t_kitaev * paulis[edge % 3]
            if pi_flux and edge == 5:
                link = -link
            for spin_i, spin_j in product(range(2), repeat=2):
                i = 2 * edge + spin_i
                j = 2 * ((edge + 1) % 6) + spin_j
                for destination, source, value in ((i, j, -link[spin_i, spin_j]),
                                                   (j, i, -link[spin_i, spin_j].conjugate())):
                    if value == 0:
                        continue
                    lo, hi = sorted((destination, source))
                    between = ((1 << hi) - 1) ^ ((1 << (lo + 1)) - 1)
                    for column, mask in enumerate(states):
                        if ((mask >> source) & 1) and not ((mask >> destination) & 1):
                            row = lookup[mask ^ (1 << source) ^ (1 << destination)]
                            sign = -1 if (mask & between).bit_count() % 2 else 1
                            matrix[row, column] += value * sign
        assert np.array_equal(matrix, matrix.conj().T)
        return matrix

    def winding(v):
        p_to_q = v[np.ix_(charge, physical)]
        in_q = v[np.ix_(charge, charge)]
        current = inverse_energy[:, None] * p_to_q
        for _ in range(4):
            current = inverse_energy[:, None] * (in_q @ current)
        return -v[np.ix_(physical, charge)] @ current

    return (winding(hopping(False)) - winding(hopping(True))) / 2


def permutation_pauli(label):
    """Column action of a Pauli string; no Kronecker products or tensor transform."""
    xmask = zmask = number_y = 0
    for site, letter in enumerate(label):
        bit = 1 << (5 - site)
        if letter in "XY":
            xmask |= bit
        if letter in "YZ":
            zmask |= bit
        number_y += letter == "Y"
    indices = np.arange(64)
    targets = indices ^ xmask
    phase = (1j ** number_y) * np.array([(-1) ** ((k & zmask).bit_count()) for k in indices])
    return targets, phase


def pauli_matrix(label):
    targets, phase = permutation_pauli(label)
    matrix = np.zeros((64, 64), dtype=complex)
    matrix[targets, np.arange(64)] = phase
    return matrix


def independent_decomposition(h):
    coefficients = {}
    for letters in product("IXYZ", repeat=6):
        label = "".join(letters)
        targets, phase = permutation_pauli(label)
        coefficient = np.sum(phase * h[np.arange(64), targets]) / 64
        assert abs(coefficient.imag) < 1e-18
        coefficients[label] = float(coefficient.real)
    return coefficients


def audit():
    from kitaev_derivation.services.fourth_order_exchange import compute_hexagon_ring_exchange

    true_wp = pauli_matrix("YZXYZX")
    old_wp = pauli_matrix("XYZXYZ")
    true_commutators, old_commutators = [], []
    for edge, axis in enumerate("XYZXYZ"):
        label = ["I"] * 6
        label[edge] = label[(edge + 1) % 6] = axis
        bond = pauli_matrix(label)
        true_commutators.append(float(np.linalg.norm(true_wp @ bond - bond @ true_wp)))
        old_commutators.append(float(np.linalg.norm(old_wp @ bond - bond @ old_wp)))
    assert true_commutators == [0] * 6 and old_commutators == [16] * 6
    assert np.array_equal(true_wp @ true_wp, np.eye(64))
    rows = []
    for parameters in ((2.0, 0.10, 0.16), (2.5, 0.15, 0.20)):
        u_eff, t_iso, t_kitaev = parameters
        independent = independent_ring(*parameters)
        result = compute_hexagon_ring_exchange(u_eff, t_iso, t_kitaev=t_kitaev)
        inverse_map = np.argsort(result.bits_map)
        candidate = result.heff_ring[np.ix_(inverse_map, inverse_map)]
        error = float(np.max(np.abs(candidate - independent)))
        norm = float(np.linalg.norm(independent))
        # A floating arithmetic equivalence check, not a physical metrology threshold.
        assert error < 1e-12 * norm
        coefficients = independent_decomposition(independent)
        square_norm = norm**2
        wp_coefficient = coefficients["YZXYZX"]
        fraction = 64 * wp_coefficient**2 / square_norm
        parseval = abs(square_norm - 64 * sum(c * c for c in coefficients.values()))
        assert parseval < 1e-12 * square_norm
        assert abs(result.k_ring_wp - wp_coefficient) < 1e-12 * norm
        assert abs(result.wp_frobenius_fraction - fraction) < 1e-12
        rows.append({"u_eff": u_eff, "t_iso": t_iso, "t_kitaev": t_kitaev,
                     "independent_vs_candidate_max_abs": error,
                     "true_wp_coefficient": wp_coefficient,
                     "legacy_string_coefficient": coefficients["XYZXYZ"],
                     "scalar_coefficient": coefficients["IIIIII"],
                     "wp_squared_frobenius_fraction": fraction,
                     "ring_frobenius_norm": norm,
                     "independent_parseval_residual": parseval,
                     "nonzero_strings_above_1e_minus14": sum(abs(c) > 1e-14 for c in coefficients.values()),
                     "candidate_resolvent_vs_bdl_max_abs": result.resolvent_vs_bdl_max_diff})
    return {"candidate_sha": "1db307092d45232a9af513d74aa453049e0ce841",
            "physical_dimensions": {"full": 924, "one_per_site": 64, "charge": 860},
            "true_wp_bond_commutators_frobenius": true_commutators,
            "legacy_string_bond_commutators_frobenius": old_commutators,
            "numpy_version": np.__version__, "rows": rows}


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
