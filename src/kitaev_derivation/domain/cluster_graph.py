"""Oriented multi-site cluster graph, NNN t2' hopping matrices, and triangle factories.

Implements the cluster-graph layer for KD-04 (Issue #5a) and KD-05 (Issue #6):
  - Oriented links with enforced Hermitian reverse edges (T_{ji} = T_{ij}^dagger).
  - Arbitrary scalar site potentials epsilon_i (energy units, H_onsite = sum_i epsilon_i n_i).
  - Dominant geometric NNN t2' orbital hopping matrices:
      z-NNN: [[0, t2', 0], [t2', 0, 0], [0, 0, 0]]   (orbital basis x=yz, y=zx, z=xy)
      x-NNN: [[0, 0, 0], [0, 0, t2'], [0, t2', 0]]
      y-NNN: [[0, 0, t2'], [0, 0, 0], [t2', 0, 0]]
  - Explicit sign-convention presets reconciling Pereira & Egger (PRL 125, 227202, 2020:
    positive t' = +60 meV) and Freitas, Bauer, Egger & Pereira (npj Quantum Materials 9, 33,
    2024: negative t2' = -60 meV for alpha-RuCl3 following Winter et al. PRB 93, 214431, 2016).
    Electronic t2' is a microscopic t2g orbital hopping amplitude, distinct from Majorana kappa.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import sympy as sp
from numpy.typing import NDArray
from sympy import Expr, Matrix, Symbol

from kitaev_derivation.domain.conventions import BONDS
from kitaev_derivation.services.kinetic_hopping import directional_hopping_matrix

ComplexArray = NDArray[np.complex128]
Orientation = Literal[1, -1]

# Published reference Hubbard-Kanamori parameter sets (all energies in eV).
# Note the opposite sign of the dominant NNN orbital hopping t2' between PE2020 (+60 meV)
# and Freitas et al. 2024 Fig. 4 (-60 meV for alpha-RuCl3, per Winter et al. 2016).
LITERATURE_PRESETS: dict[str, dict[str, float]] = {
    "pereira_egger_2020": {
        "U": 2.4,
        "J_H": 0.4,
        "t1": 0.0,
        "t2": 0.160,
        "t3": 0.0,
        "t4": 0.0,
        "t2_prime": 0.060,
    },
    "freitas_2024_fig4": {
        "U": 2.6,
        "J_H": 0.3,
        "t1": 0.013,
        "t2": 0.160,
        "t3": -0.033,
        "t4": 0.0,
        "t2_prime": -0.060,
    },
}


def nnn_hopping_matrix(bond: str, t2_prime: Expr | Symbol | float) -> Matrix:
    """Return the 3x3 real orbital NNN hopping matrix T_{<<ij>>_bond} for dominant t2'.

    The bond label is defined geometrically (perpendicular to NN bonds of the same type;
    e.g., an NNN z-bond connects the two base vertices of an NN (x, y) wedge).
    Orbital basis: (x=yz, y=zx, z=xy).
    """
    tp = sp.sympify(t2_prime)
    if bond == "z":
        return Matrix([[0, tp, 0], [tp, 0, 0], [0, 0, 0]])
    if bond == "x":
        return Matrix([[0, 0, 0], [0, 0, tp], [0, tp, 0]])
    if bond == "y":
        return Matrix([[0, 0, tp], [0, 0, 0], [tp, 0, 0]])
    raise ValueError(f"Unsupported NNN bond '{bond}'; expected one of {BONDS}.")


def complementary_bond(bond_a: str, bond_b: str) -> str:
    """Return the unique third bond axis in ('x', 'y', 'z') distinct from bond_a and bond_b."""
    if bond_a not in BONDS or bond_b not in BONDS or bond_a == bond_b:
        raise ValueError(
            f"Expected two distinct bond labels in {BONDS}, got ({bond_a!r}, {bond_b!r})."
        )
    return next(b for b in BONDS if b not in (bond_a, bond_b))


@dataclass(frozen=True)
class OrientedLink:
    """Directed cluster link (to_site <- from_site) carrying a 3x3 orbital hopping matrix T_{to,from}.

    Enters the hole hopping Hamiltonian as:
        H_link = -h_{to}^dagger (I_2 kron T_{to,from}) h_{from} + h.c.
    """

    to_site: str
    from_site: str
    bond_type: str
    is_nnn: bool
    hopping_matrix: Matrix

    def __post_init__(self) -> None:
        if self.to_site == self.from_site:
            raise ValueError(f"Self-loop links are forbidden; got site {self.to_site!r}.")
        if self.bond_type not in BONDS:
            raise ValueError(f"Unsupported bond_type {self.bond_type!r}; expected one of {BONDS}.")
        if self.hopping_matrix.shape != (3, 3):
            raise ValueError(f"Expected 3x3 hopping matrix, got shape {self.hopping_matrix.shape}.")

    def reversed(self) -> OrientedLink:
        """Return the Hermitian conjugate reverse link (from_site <- to_site) with T^dagger."""
        return OrientedLink(
            to_site=self.from_site,
            from_site=self.to_site,
            bond_type=self.bond_type,
            is_nnn=self.is_nnn,
            hopping_matrix=self.hopping_matrix.H,
        )


@dataclass(frozen=True)
class ClusterGraph:
    """Isolated finite cluster of magnetic sites with oriented links and scalar site potentials.

    Each undirected edge {u, v} is stored once in `links`; reverse links carry T_{vu} = T_{uv}^H
    automatically so the resulting cluster hopping Hamiltonian is strictly Hermitian.
    """

    sites: tuple[str, ...]
    links: tuple[OrientedLink, ...]
    site_potentials: tuple[tuple[str, Expr], ...] = ()

    def __post_init__(self) -> None:
        if len(set(self.sites)) != len(self.sites):
            raise ValueError(f"Duplicate site labels in cluster: {self.sites!r}.")
        site_set = set(self.sites)
        seen_edges: set[frozenset[str]] = set()
        for link in self.links:
            if link.to_site not in site_set or link.from_site not in site_set:
                raise ValueError(
                    f"Link ({link.to_site}, {link.from_site}) references unknown site."
                )
            edge = frozenset((link.to_site, link.from_site))
            if edge in seen_edges:
                raise ValueError(
                    f"Duplicate undirected edge {tuple(sorted(edge))} in ClusterGraph; "
                    "store one canonical orientation per edge."
                )
            seen_edges.add(edge)
        pot_keys = [k for k, _ in self.site_potentials]
        if len(set(pot_keys)) != len(pot_keys) or not set(pot_keys).issubset(site_set):
            raise ValueError(f"Invalid site_potentials keys {pot_keys!r} for sites {self.sites!r}.")

    @property
    def num_sites(self) -> int:
        return len(self.sites)

    def site_index(self, site: str) -> int:
        return self.sites.index(site)

    def potential_map(self) -> dict[str, Expr]:
        """Return mapping site -> epsilon_site (defaults to 0 for omitted sites)."""
        out = {s: sp.Integer(0) for s in self.sites}
        for s, val in self.site_potentials:
            out[s] = sp.sympify(val)
        return out

    def all_directed_links(self) -> tuple[OrientedLink, ...]:
        """Return all directed links including Hermitian-conjugate reverse links."""
        directed: list[OrientedLink] = []
        for link in self.links:
            directed.append(link)
            directed.append(link.reversed())
        return tuple(directed)

    def hopping_matrix_between(self, to_site: str, from_site: str) -> Matrix:
        """Return exact 3x3 orbital hopping matrix T_{to_site, from_site} (0 if unconnected)."""
        for link in self.links:
            if link.to_site == to_site and link.from_site == from_site:
                return link.hopping_matrix
            if link.to_site == from_site and link.from_site == to_site:
                return link.hopping_matrix.H
        return sp.zeros(3, 3)

    def numeric_hopping_matrix(
        self,
        to_site: str,
        from_site: str,
        subs: dict[Symbol, float] | None = None,
    ) -> ComplexArray:
        """Evaluate 3x3 orbital hopping matrix T_{to_site, from_site} as complex128 array."""
        mat = self.hopping_matrix_between(to_site, from_site)
        eval_mat = mat.evalf(subs=subs) if subs is not None else mat.evalf()
        return np.array(eval_mat.tolist(), dtype=np.complex128)

    def numeric_potentials(self, subs: dict[Symbol, float] | None = None) -> tuple[float, ...]:
        """Return tuple of scalar site potentials (epsilon_{s_0}, ...) in site order."""
        pmap = self.potential_map()
        vals: list[float] = []
        for s in self.sites:
            expr = pmap[s].evalf(subs=subs) if subs is not None else pmap[s].evalf()
            vals.append(float(expr))
        return tuple(vals)

    def proper_bond_subclusters(self) -> tuple[ClusterGraph, ...]:
        """Return all 2-site single-link proper subclusters (inheriting site potentials)."""
        pmap = self.potential_map()
        subclusters: list[ClusterGraph] = []
        for link in self.links:
            s_pair = tuple(s for s in self.sites if s in (link.to_site, link.from_site))
            pots = tuple((s, pmap[s]) for s in s_pair)
            subclusters.append(ClusterGraph(sites=s_pair, links=(link,), site_potentials=pots))
        return tuple(subclusters)

    def relabel(self, mapping: dict[str, str]) -> ClusterGraph:
        """Apply a bijective site relabeling, preserving exact link directions and potentials."""
        if set(mapping.keys()) != set(self.sites) or len(set(mapping.values())) != len(self.sites):
            raise ValueError(f"Relabeling {mapping!r} must be a bijection on {self.sites!r}.")
        new_sites = tuple(mapping[s] for s in self.sites)
        new_links = tuple(
            OrientedLink(
                to_site=mapping[lk.to_site],
                from_site=mapping[lk.from_site],
                bond_type=lk.bond_type,
                is_nnn=lk.is_nnn,
                hopping_matrix=lk.hopping_matrix,
            )
            for lk in self.links
        )
        new_pots = tuple((mapping[s], val) for s, val in self.site_potentials)
        return ClusterGraph(sites=new_sites, links=new_links, site_potentials=new_pots)

    def shifted_potentials(self, uniform_shift: Expr | Symbol | float) -> ClusterGraph:
        """Return a new ClusterGraph with all site potentials shifted by +uniform_shift."""
        sh = sp.sympify(uniform_shift)
        pmap = self.potential_map()
        new_pots = tuple((s, sp.expand(pmap[s] + sh)) for s in self.sites)
        return ClusterGraph(sites=self.sites, links=self.links, site_potentials=new_pots)


def build_nn_nnn_triangle(
    *,
    nnn_bond: str = "z",
    orientation: Orientation = 1,
    sites: tuple[str, str, str] = ("j", "k", "l"),
    t2: Expr | Symbol | float = 0,
    t2_prime: Expr | Symbol | float = 0,
    t1: Expr | Symbol | float = 0,
    t3: Expr | Symbol | float = 0,
    t4: Expr | Symbol | float = 0,
    site_potentials: dict[str, Expr | Symbol | float] | None = None,
) -> ClusterGraph:
    """Construct a canonical oriented 3-site NN-NNN honeycomb triangle (s0, s1, s2).

    Site `s2` (default ``'l'``) is the apex joined to `s0` (``'j'``) and `s1` (``'k'``) by two
    distinct nearest-neighbor bonds (alpha, beta), while the base edge `(s0, s1)` carries the
    complementary geometric NNN bond `nnn_bond = gamma` with amplitude `t2_prime`.

    Orientations for `nnn_bond = 'z'` (base edge `(j, k)` is NNN z):
      - ``orientation = +1`` (cyclic `(x, y, z)`, Freitas et al. 2024 Fig. 10(b) top triangle &
        Pereira-Egger 2020 Fig. 1(b)): `(j, l)` is NN x, `(k, l)` is NN y, `(j, k)` is NNN z.
      - ``orientation = -1`` (anticyclic `(y, x, z)`): `(j, l)` is NN y, `(k, l)` is NN x,
        `(j, k)` is NNN z.
    Other `nnn_bond` values ('x', 'y') follow by cyclic permutation of `(x, y, z)`.
    """
    if nnn_bond not in BONDS:
        raise ValueError(f"Unsupported nnn_bond {nnn_bond!r}; expected one of {BONDS}.")
    if orientation not in (1, -1):
        raise ValueError(f"Expected orientation in (1, -1), got {orientation!r}.")
    if len(sites) != 3 or len(set(sites)) != 3:
        raise ValueError(f"Expected 3 distinct site labels, got {sites!r}.")

    # Cyclic triple (alpha, beta, gamma) with gamma = nnn_bond
    g_idx = BONDS.index(nnn_bond)
    alpha = BONDS[(g_idx + 1) % 3]
    beta = BONDS[(g_idx + 2) % 3]
    if orientation == -1:
        alpha, beta = beta, alpha

    s0, s1, s2 = sites
    links = (
        OrientedLink(
            to_site=s0,
            from_site=s2,
            bond_type=alpha,
            is_nnn=False,
            hopping_matrix=directional_hopping_matrix(alpha, t2=t2, t1=t1, t3=t3, t4=t4),
        ),
        OrientedLink(
            to_site=s1,
            from_site=s2,
            bond_type=beta,
            is_nnn=False,
            hopping_matrix=directional_hopping_matrix(beta, t2=t2, t1=t1, t3=t3, t4=t4),
        ),
        OrientedLink(
            to_site=s0,
            from_site=s1,
            bond_type=nnn_bond,
            is_nnn=True,
            hopping_matrix=nnn_hopping_matrix(nnn_bond, t2_prime),
        ),
    )
    pots: tuple[tuple[str, Expr], ...] = ()
    if site_potentials is not None:
        pots = tuple((s, sp.sympify(val)) for s, val in site_potentials.items())
    return ClusterGraph(sites=sites, links=links, site_potentials=pots)


def build_pure_nnn_triangle(
    *,
    sites: tuple[str, str, str] = ("a", "b", "c"),
    orientation: Orientation = 1,
    t2_prime: Expr | Symbol | float = 0,
    site_potentials: dict[str, Expr | Symbol | float] | None = None,
) -> ClusterGraph:
    """Construct a 3-site all-NNN sublattice triangle (x, y, z NNN bonds) for O((t2')^3) checks.

    On a honeycomb hexagon, the 3 A-sublattice (or 3 B-sublattice) vertices form an equilateral
    triangle whose three edges are NNN x, y, z bonds; this enables testing cubic O((t2')^3)
    channels separately from linear-in-t2' O(t_a t_b t2') NN-NNN triangles.
    """
    if orientation not in (1, -1):
        raise ValueError(f"Expected orientation in (1, -1), got {orientation!r}.")
    if len(sites) != 3 or len(set(sites)) != 3:
        raise ValueError(f"Expected 3 distinct site labels, got {sites!r}.")
    s0, s1, s2 = sites
    b02, b12, b01 = ("x", "y", "z") if orientation == 1 else ("y", "x", "z")
    links = (
        OrientedLink(s0, s2, b02, True, nnn_hopping_matrix(b02, t2_prime)),
        OrientedLink(s1, s2, b12, True, nnn_hopping_matrix(b12, t2_prime)),
        OrientedLink(s0, s1, b01, True, nnn_hopping_matrix(b01, t2_prime)),
    )
    pots: tuple[tuple[str, Expr], ...] = ()
    if site_potentials is not None:
        pots = tuple((s, sp.sympify(val)) for s, val in site_potentials.items())
    return ClusterGraph(sites=sites, links=links, site_potentials=pots)
