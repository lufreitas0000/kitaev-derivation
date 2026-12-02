"""Unit tests for Rule 08 pre-publication benchmark invariant gates in scripts/generate_benchmarks.py."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from dataclasses import replace
from pathlib import Path
from types import ModuleType

import pytest

from kitaev_derivation.services.fourth_order_exchange import (
    HexagonRingExchangeResult,
    compute_hexagon_ring_exchange,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_generate_benchmarks() -> ModuleType:
    script_path = REPO_ROOT / "scripts" / "generate_benchmarks.py"
    spec = importlib.util.spec_from_file_location("kd_generate_benchmarks", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_failed_parseval_residual_aborts_without_publishing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """W5-02: Failed Parseval residual must raise ValueError and leave pre-existing outputs untouched."""
    gen = _load_generate_benchmarks()

    sentinel_paths = [
        tmp_path / "data" / "processed" / "benchmarks" / "exchange_vs_fock_oracle.dat",
        tmp_path / "data" / "processed" / "benchmarks" / "exchange_vs_fock_oracle.meta.json",
        tmp_path / "data" / "exports" / "extended_kitaev_material_couplings.dat",
        tmp_path / "data" / "exports" / "extended_kitaev_material_couplings.meta.json",
        tmp_path / "data" / "exports" / "phenomenological_kramers_hexagon_ring_v2.dat",
        tmp_path / "data" / "exports" / "phenomenological_kramers_hexagon_ring_v2.meta.json",
    ]
    for path in sentinel_paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("SENTINEL_UNTOUCHED\n", encoding="utf-8")

    real_hex = compute_hexagon_ring_exchange(u_eff=2.0, t_iso=0.10, t_kitaev=0.0)
    corrupted_hex = replace(real_hex, parseval_residual=0.5)

    def _corrupted_hex_fn(
        u_eff: float, t_iso: float, *, t_kitaev: float = 0.0, bdl_scale: float = 0.08
    ) -> HexagonRingExchangeResult:
        _ = (u_eff, t_iso, t_kitaev, bdl_scale)
        return corrupted_hex

    monkeypatch.setattr(gen, "SECOND_ORDER_CASES", gen.SECOND_ORDER_CASES[:1])
    monkeypatch.setattr(gen, "MATERIAL_BOND_CASES", gen.MATERIAL_BOND_CASES[:1])
    monkeypatch.setattr(gen, "HEXAGON_CASES", (("injected_parseval_fail", 2.0, 0.10, 0.0),))
    monkeypatch.setattr(gen, "compute_hexagon_ring_exchange", _corrupted_hex_fn)

    with pytest.raises(ValueError, match="Parseval residual"):
        gen.generate_all_benchmarks(output_root=tmp_path)

    for path in sentinel_paths:
        assert path.read_text(encoding="utf-8") == "SENTINEL_UNTOUCHED\n"


def test_nonfinite_and_wrong_axis_hexagon_abort_before_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """W5-02: Non-finite values and wrong W_p axis labels fail loudly without writing outputs."""
    gen = _load_generate_benchmarks()
    real_hex = compute_hexagon_ring_exchange(u_eff=2.0, t_iso=0.10, t_kitaev=0.0)

    monkeypatch.setattr(gen, "SECOND_ORDER_CASES", gen.SECOND_ORDER_CASES[:1])
    monkeypatch.setattr(gen, "MATERIAL_BOND_CASES", gen.MATERIAL_BOND_CASES[:1])
    monkeypatch.setattr(gen, "HEXAGON_CASES", (("injected_fail", 2.0, 0.10, 0.0),))

    nan_hex = replace(real_hex, k_ring_wp=float("nan"))

    def _nan_hex_fn(
        u_eff: float, t_iso: float, *, t_kitaev: float = 0.0, bdl_scale: float = 0.08
    ) -> HexagonRingExchangeResult:
        _ = (u_eff, t_iso, t_kitaev, bdl_scale)
        return nan_hex

    monkeypatch.setattr(gen, "compute_hexagon_ring_exchange", _nan_hex_fn)
    with pytest.raises(ValueError, match="non-finite k_ring_wp"):
        gen.generate_all_benchmarks(output_root=tmp_path)

    wrong_axis_hex = replace(real_hex, wp_axes="xyzxyz")
    with pytest.raises(ValueError, match="expected wp_axes='yzxyzx'"):
        gen.validate_hexagon_invariants("wrong_axis", wrong_axis_hex)

    assert not (
        tmp_path / "data" / "exports" / "phenomenological_kramers_hexagon_ring_v2.dat"
    ).exists()
    assert not (tmp_path / "data" / "exports" / "extended_kitaev_material_couplings.dat").exists()


def test_clean_generation_writes_rule08_headers_and_matching_sha256(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """W5-02: Validated generation emits complete Rule 08 headers, config digest match, and SHA-256 sidecars."""
    gen = _load_generate_benchmarks()
    monkeypatch.setattr(gen, "SECOND_ORDER_CASES", gen.SECOND_ORDER_CASES[:1])
    monkeypatch.setattr(gen, "MATERIAL_BOND_CASES", gen.MATERIAL_BOND_CASES[:1])
    monkeypatch.setattr(gen, "HEXAGON_CASES", (("phenom_pure_t_iso_control", 2.0, 0.10, 0.0),))

    digests = gen.generate_all_benchmarks(output_root=tmp_path)
    assert len(digests) == 3

    for rel_str, sha_hex in digests.items():
        dat_path = tmp_path / rel_str
        text = dat_path.read_text(encoding="utf-8")
        assert hashlib.sha256(dat_path.read_bytes()).hexdigest() == sha_hex
        assert "# rng_seed: null (deterministic_exact)" in text
        assert "# git_clean: " in text
        assert "# parameters: " in text

        params_line = next(line for line in text.splitlines() if line.startswith("# parameters: "))
        cfg_line = next(line for line in text.splitlines() if line.startswith("# config_sha256: "))
        params_raw = params_line.removeprefix("# parameters: ")
        cfg_sha = cfg_line.removeprefix("# config_sha256: ")
        assert hashlib.sha256(params_raw.encode("utf-8")).hexdigest() == cfg_sha

        meta = json.loads(dat_path.with_suffix(".meta.json").read_text(encoding="utf-8"))
        assert meta["sha256"] == sha_hex
        assert meta["config_sha256"] == cfg_sha
        assert meta["rng_seed"] is None
        assert meta["determinism"] == "deterministic_exact"
        assert isinstance(meta["git_clean"], bool)
        assert meta["git_dirty"] is (not meta["git_clean"])
