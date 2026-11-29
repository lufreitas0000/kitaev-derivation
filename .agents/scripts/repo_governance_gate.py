#!/usr/bin/env python3
"""Standalone zero-dependency repository governance gate (Governance v3.1).

Designed to run identically inside standalone child repositories (local `make verify` /
`make ci` and disposable GitHub Actions runners with zero hub checkout) AND via Hub
`scripts/uow.py check`. Uses 100% Python 3.10+ standard library.

Enforces:
1. No-regression modularity ratchet:
   - `.lean` outside `Lab/` <= 800 LOC on added or net-expanded (`cur_loc > base_loc`) files;
   - Python `src/*.py` <= 900 LOC on added or net-expanded (`cur_loc > base_loc`) files.
2. Rank-0 fixed-dimension production Lean guard (>= 3 concrete `Fin 2..16` theorems with
   0 `variable`/typeclass binders outside `Lab/`).
3. Unresolved Git merge-conflict marker guard (`<<<<<<< ` ... `>>>>>>> `).
4. Staging Debt Escrow (`AUTOMATION_CONTRACT.yaml`) expiry check + unconditional block on
   PRs targeting `main`.
5. Structural & cross-lineage validation of `doc/reviews/*.json` (`W0_gate`, `W4_insider`,
   `W5_red_team`; permanently banning `argon`).
6. PR-to-`main` readiness gate: when `--target-branch` equals the canonical branch (`main`),
   substantive scientific PRs (> 50 changed lines in `src/`, `.lean`, or `doc/{notes,manuscript,labbook}/`,
   or any repo with `AUTOMATION_CONTRACT.yaml`) require `KNOWLEDGE_MAP.md` and >= 1 valid
   approving `W5_red_team` record in `doc/reviews/` (unless labeled `skip-w5-chore`).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

LEAN_LOC_LIMIT = 800
PYTHON_SRC_LOC_LIMIT = 900
MAIN_SCIENTIFIC_DIFF_THRESHOLD = 50

SKIP_DIRS = {
    ".git", ".lake", ".venv", "venv", "build", "dist", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".worktrees", "node_modules",
    "archive_builds", "cache_tikz",
}
TEXT_CHECK_SUFFIXES = {
    ".py", ".lean", ".yaml", ".yml", ".toml", ".json", ".md", ".tex", ".bib", ".sh",
}

FIXED_DIM_PAT = re.compile(r"\bFin\s+(?:[2-9]|1[0-6])\b|\bMatrix\s*\(\s*Fin\s+(?:[2-9]|1[0-6])\b")
THEOREM_DECL_PAT = re.compile(r"(?m)^\s*(?:private\s+|protected\s+)?(?:theorem|lemma)\s+([A-Za-z0-9_'.]+)")
UNIV_BINDER_PAT = re.compile(r"(?m)^\s*variable\b|\[[A-Za-z0-9_.\s]*?(?:Fintype|Finset|Module|Ring|Field|Group|Algebra|InnerProductSpace|NormedAddCommGroup)\b")
CONFLICT_START_RE = re.compile(r"(?m)^<<<<<<< ")
CONFLICT_SEP_RE = re.compile(r"(?m)^=======\s*$")
CONFLICT_END_RE = re.compile(r"(?m)^>>>>>>> ")

APPROVING_W5_VERDICTS = {"APPROVE", "ACCEPTED_FOR_SCOPE", "KEEP", "COMPRESS", "GENERALIZE", "PASS"}


def _git(repo: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", str(repo), *args],
        text=True,
        capture_output=True,
        check=False,
    )


def _strip_lean_comments(src: str) -> str:
    out: list[str] = []
    i, n, depth = 0, len(src), 0
    while i < n:
        if depth == 0 and src[i : i + 2] == "--":
            nl = src.find("\n", i + 2)
            if nl == -1:
                break
            out.append("\n")
            i = nl + 1
            continue
        if src[i : i + 2] == "/-":
            depth += 1
            i += 2
            continue
        if depth > 0 and src[i : i + 2] == "-/":
            depth -= 1
            i += 2
            continue
        if depth == 0:
            out.append(src[i])
        elif src[i] == "\n":
            out.append("\n")
        i += 1
    return "".join(out)


def _is_skipped_rel(rel: str) -> bool:
    parts = Path(rel).parts
    return any(p in SKIP_DIRS for p in parts)


def _is_lab_lean(rel: str) -> bool:
    norm = f"/{rel.strip('/')}/"
    return "/Lab/" in norm or "/BosonizeStubs/" in norm or "/FiniteQMBStubs/" in norm


def _is_python_src(rel: str) -> bool:
    norm = f"/{rel.strip('/')}"
    return norm.startswith("/src/") or "/src/" in norm


def _is_scientific_path(rel: str) -> bool:
    if rel.endswith(".lean") and not _is_lab_lean(rel):
        return True
    if rel.endswith(".py") and _is_python_src(rel):
        return True
    norm = rel.strip("/")
    return norm.startswith(("doc/notes/", "doc/manuscript/", "doc/labbook/", "notes/latex/"))


def _iter_candidate_files(repo: Path) -> list[Path]:
    proc = _git(repo, ["rev-parse", "--is-inside-work-tree"])
    if proc.returncode == 0:
        tracked = _git(repo, ["ls-files"]).stdout.splitlines()
        untracked = _git(repo, ["ls-files", "--others", "--exclude-standard"]).stdout.splitlines()
        rels = sorted(set(tracked) | set(untracked))
        out: list[Path] = []
        for rel in rels:
            if not rel or _is_skipped_rel(rel):
                continue
            p = repo / rel
            if p.is_file() and not p.is_symlink():
                out.append(p)
        return out

    out = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fname in sorted(files):
            p = Path(root) / fname
            if p.is_file() and not p.is_symlink():
                out.append(p)
    return out


def _resolve_effective_base_ref(repo: Path, explicit_base: str | None, canonical_branch: str) -> str | None:
    if explicit_base:
        eb = explicit_base.strip()
        if eb and not set(eb) <= {"0"}:
            if _git(repo, ["rev-parse", "--verify", f"{eb}^{{commit}}"]).returncode == 0:
                return eb
    if _git(repo, ["rev-parse", "--verify", "HEAD^{commit}"]).returncode != 0:
        return None
    branch = _git(repo, ["symbolic-ref", "--short", "-q", "HEAD"]).stdout.strip()
    if branch and branch != canonical_branch:
        for cand in (f"origin/{canonical_branch}", canonical_branch):
            if _git(repo, ["rev-parse", "--verify", f"{cand}^{{commit}}"]).returncode == 0:
                mb = _git(repo, ["merge-base", "HEAD", cand])
                if mb.returncode == 0 and mb.stdout.strip():
                    return mb.stdout.strip()
    return "HEAD"


def _base_file_loc(repo: Path, base_ref: str | None, rel_posix: str) -> int | None:
    if not base_ref:
        return None
    proc = _git(repo, ["show", f"{base_ref}:{rel_posix}"])
    if proc.returncode != 0:
        return None
    return len(proc.stdout.splitlines())


def _parse_automation_contract_escrow(repo: Path) -> dict[str, Any]:
    cpath = repo / "AUTOMATION_CONTRACT.yaml"
    if not cpath.is_file():
        return {"present": False, "current_sprint": 0, "escrows": [], "expired": []}
    text = cpath.read_text(encoding="utf-8", errors="replace")
    cur_m = re.search(r"(?m)^\s*current_sprint:\s*(\d+)\b", text)
    cur_sprint = int(cur_m.group(1)) if cur_m else 0

    escrows: list[dict[str, Any]] = []
    expired: list[str] = []
    in_escrow = False
    escrow_indent = 0
    current_item: dict[str, Any] | None = None

    for raw in text.splitlines():
        stripped = raw.split("#", 1)[0].rstrip()
        if not stripped.strip():
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        s = stripped.strip()
        if re.match(r"^staging_debt_escrow:\s*(\[\s*\])?$", s):
            if s.endswith("[]"):
                in_escrow = False
            else:
                in_escrow = True
                escrow_indent = indent
            continue
        if in_escrow:
            if indent <= escrow_indent and not s.startswith("-"):
                if current_item is not None:
                    escrows.append(current_item)
                    current_item = None
                in_escrow = False
                continue
            if s.startswith("- "):
                if current_item is not None:
                    escrows.append(current_item)
                current_item = {}
                s = s[2:].strip()
            if current_item is not None and ":" in s:
                k, v = s.split(":", 1)
                val = v.strip().strip("'\"")
                current_item[k.strip()] = int(val) if val.isdigit() else val

    if current_item is not None:
        escrows.append(current_item)

    for item in escrows:
        created = int(item.get("created_sprint", 0) or 0)
        horizon = int(item.get("horizon_sprints", item.get("max_sprints", 3)) or 3)
        eid = str(item.get("id") or item.get("path") or "escrow")
        if cur_sprint > created + horizon:
            expired.append(f"{eid} (created_sprint={created}, horizon_sprints={horizon}, current_sprint={cur_sprint})")
    return {"present": True, "current_sprint": cur_sprint, "escrows": escrows, "expired": expired}


try:
    from gate_core.lineage import provider_family as _lineage_family, sub_lineage as _sub_lineage
except ImportError:
    def _lineage_family(lineage: str) -> str:
        low = lineage.strip().lower()
        if "argon" in low:
            raise ValueError(f"Banned Argon model lineage is forbidden by Rule 09 §2.1: {lineage!r}")
        if any(tok in low for tok in ("gemini", "google", "neon", "carbon", "hydrogen", "flash")):
            return "google"
        if any(tok in low for tok in ("claude", "anthropic", "opus", "sonnet", "haiku")):
            return "anthropic"
        if any(tok in low for tok in ("gpt", "openai", "codex", "o3", "o4", "sol", "terra", "luna", "astra")):
            return "openai"
        if any(tok in low for tok in ("qwen", "ollama", "llama", "deepseek", "local")):
            return "local"
        return re.sub(r"[^a-z0-9]+", "-", low).strip("-") or "unknown"

    def _sub_lineage(lineage: str) -> str:
        """Distinct intra-vendor sub-lineage for `inner_dev` review_scope (mirrors gate_core.lineage)."""
        fam = _lineage_family(lineage)
        low = lineage.strip().lower()
        if fam == "google":
            if "neon" in low:
                return "google-neon"
            if "hydrogen" in low:
                return "google-hydrogen"
            if "flash" in low:
                return "google-flash"
            if "carbon" in low or low == "gemini-pro-orchestrator":
                return "google-carbon"
            return "google-other"
        if fam == "anthropic":
            for tok, out in (("opus", "anthropic-opus"), ("sonnet", "anthropic-sonnet"), ("haiku", "anthropic-haiku")):
                if tok in low:
                    return out
            return "anthropic-other"
        if fam == "openai":
            for tok, out in (("sol", "openai-sol"), ("terra", "openai-terra"), ("luna", "openai-luna")):
                if tok in low:
                    return out
            return "openai-gpt"
        if fam == "local":
            return "local-qwen" if "qwen" in low else "local-other"
        return fam


def validate_review_json(
    data: dict[str, Any],
    source: str = "<record>",
    *,
    require_cross_vendor: bool | None = None,
) -> None:
    kind = str(data.get("review_kind", "W4_insider"))
    if kind not in {"W4_insider", "W0_gate", "W5_red_team"}:
        raise ValueError(f"{source}: unsupported review_kind {kind!r}")

    scope = str(data.get("review_scope") or "").strip().lower()
    if scope and scope not in {"inner_dev", "release_main"}:
        raise ValueError(f"{source}: unsupported review_scope {scope!r}")
    strict_vendor = (require_cross_vendor is True) or (require_cross_vendor is None and scope != "inner_dev")
    cmp_fn = _lineage_family if strict_vendor else _sub_lineage

    if kind == "W0_gate":
        revs = data.get("reviewers")
        if not isinstance(revs, list) or len(revs) < 2:
            raise ValueError(f"{source}: W0_gate requires >= 2 reviewers")
        lins = set()
        for r in revs:
            if not isinstance(r, dict):
                raise ValueError(f"{source}: invalid reviewer object in W0_gate")
            lin = str(r.get("model_lineage") or "").strip()
            if not lin:
                raise ValueError(f"{source}: W0_gate reviewer missing model_lineage")
            lins.add(cmp_fn(lin))
        if len(lins) < 2:
            raise ValueError(f"{source}: W0_gate requires >= 2 distinct model lineages; got {sorted(lins)}")
        return

    author_agent = str(data.get("author_agent") or "").strip()
    rev_agent = str(data.get("reviewer_agent") or "").strip()
    if author_agent and rev_agent and author_agent == rev_agent:
        raise ValueError(f"{source}: author_agent and reviewer_agent must be distinct ({rev_agent!r})")

    raw_author_lin = str(data.get("author_lineage") or data.get("producer_lineage") or "").strip()
    raw_rev_lin = str(data.get("reviewer_lineage") or "").strip()
    for val in (raw_author_lin, raw_rev_lin, author_agent, rev_agent):
        if "argon" in val.lower():
            raise ValueError(f"{source}: Banned Argon model lineage is forbidden by Rule 09 §2.1: {val!r}")

    if kind == "W5_red_team":
        if not raw_author_lin or not raw_rev_lin:
            raise ValueError(f"{source}: W5_red_team requires non-empty author_lineage and reviewer_lineage")
        if cmp_fn(raw_author_lin) == cmp_fn(raw_rev_lin):
            raise ValueError(f"{source}: W5_red_team requires distinct author_lineage and reviewer_lineage ({raw_rev_lin!r})")
        sources = data.get("prior_art_sources")
        if not isinstance(sources, list) or len(sources) == 0:
            raise ValueError(f"{source}: W5_red_team requires non-empty prior_art_sources list")
    else:
        # W4_insider: enforce distinct lineages when declared; accept legacy schema_version=1 records that declare distinct author_agent != reviewer_agent
        if raw_author_lin and raw_rev_lin and cmp_fn(raw_author_lin) == cmp_fn(raw_rev_lin):
            raise ValueError(f"{source}: W4_insider requires distinct author_lineage and reviewer_lineage ({raw_rev_lin!r})")
        if not (raw_author_lin and raw_rev_lin) and not (author_agent and rev_agent):
            raise ValueError(f"{source}: W4_insider requires distinct author/reviewer lineages or agents")


def _scientific_diff_lines(repo: Path, base_ref: str | None) -> int:
    if not base_ref:
        total = 0
        for p in _iter_candidate_files(repo):
            rel = p.relative_to(repo).as_posix()
            if _is_scientific_path(rel):
                total += len(p.read_text(encoding="utf-8", errors="replace").splitlines())
        return total

    proc = _git(repo, ["diff", "--numstat", base_ref])
    if proc.returncode != 0:
        return 0
    changed = 0
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        add_s, del_s, rel = parts
        if _is_scientific_path(rel):
            changed += (int(add_s) if add_s.isdigit() else 0) + (int(del_s) if del_s.isdigit() else 0)
    # Also include untracked scientific files
    for rel in _git(repo, ["ls-files", "--others", "--exclude-standard"]).stdout.splitlines():
        if rel and not _is_skipped_rel(rel) and _is_scientific_path(rel):
            p = repo / rel
            if p.is_file():
                changed += len(p.read_text(encoding="utf-8", errors="replace").splitlines())
    return changed


_CONST_EXACT = frozenset({
    "VERSION",
    "rules/AGENTS.md",
    "scripts/constitution_gate.py",
    "scripts/repo_governance_gate.py",
    "docs/CONSTITUTIONAL_AND_LEGISLATIVE_PROTOCOL.md",
    ".github/workflows/pi-auth-gate.yml",
    ".github/CODEOWNERS",
    "constitution_manifest.json",
    "constitution_manifest.json.sig",
    "governance/pi_allowed_signers.pub",
})
_CONST_PREFIXES = ("core/", "scripts/gate_core/", "governance/ratification/")


def _is_const_path_local(rel: str) -> bool:
    import posixpath as _pp

    raw = str(rel or "").strip().replace("\\", "/")
    if not raw:
        return False
    norm = _pp.normpath(raw).lstrip("/")
    return norm in _CONST_EXACT or any(norm.startswith(p) for p in _CONST_PREFIXES)


def _git_has_blob(repo: Path, ref: str, rel: str) -> bool:
    return _git(repo, ["cat-file", "-e", f"{ref}:{rel}"]).returncode == 0


def _git_blob_bytes(repo: Path, ref: str, rel: str) -> bytes | None:
    proc = subprocess.run(
        ["git", "--no-optional-locks", "-C", str(repo), "cat-file", "-p", f"{ref}:{rel}"],
        capture_output=True,
        check=False,
        timeout=15,
    )
    return proc.stdout if proc.returncode == 0 else None


_UBD_CORE_FIELDS = (
    "schema_version", "id", "slug", "title", "summary", "tier", "door", "risk",
    "states_affected", "decision_makers", "options", "recommended",
    "non_llm_anchors", "confirmation_check", "deadline", "debate", "red_objections",
)


def _verify_const_sig_standalone(
    repo: Path,
    eff_base: str | None,
    payload_sha: str,
    sig_path: Path,
    *,
    namespace: str = "pi-auth-code",
    scope_id: str = "constitution_manifest.json",
    action: str = "modify",
    constitution_verifier: Any | None = None,
) -> None:
    """Verify a PI OpenSSH signature without ever trusting working-tree signers or code."""
    if constitution_verifier is not None:
        constitution_verifier.verify(
            namespace=namespace,
            scope_id=scope_id,
            action=action,
            payload_sha256=payload_sha,
            signature=sig_path,
        )
        return

    host_signers = Path("/etc/projects-hub/pi_allowed_signers")
    fed_verify = Path("/usr/local/bin/fed-verify-sig")
    if os.environ.get("SEC_INC_02B_ENFORCE") == "1" or host_signers.is_file():
        if not fed_verify.is_file() or not os.access(fed_verify, os.X_OK):
            raise PermissionError(f"Root PI verifier missing: {fed_verify}")
        proc = subprocess.run(
            [
                str(fed_verify),
                "--namespace", namespace,
                "--scope-id", scope_id,
                "--action", action,
                "--sha256", payload_sha,
                "--sig", str(sig_path),
            ],
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        if proc.returncode != 0:
            raise PermissionError((proc.stderr or proc.stdout or f"exit {proc.returncode}").strip())
        return

    # Standalone runner without host root anchor: trust ONLY eff_base's governance/pi_allowed_signers.pub!
    if not eff_base:
        raise PermissionError("Cannot anchor pi_allowed_signers.pub without eff_base or host root verifier")
    base_signers = _git_blob_bytes(repo, eff_base, "governance/pi_allowed_signers.pub")
    if not base_signers:
        raise PermissionError(f"Missing trusted governance/pi_allowed_signers.pub at base {eff_base}")
    import tempfile as _tf

    envelope = (
        f"SEC_INC_02B_V1\nnamespace={namespace}\nscope_id={scope_id}\n"
        f"action={action}\npayload_sha256={payload_sha}\n"
    ).encode("utf-8")
    with _tf.TemporaryDirectory(prefix="rgg_signers_") as td:
        sfile = Path(td) / "allowed_signers.pub"
        sfile.write_bytes(base_signers)
        proc = subprocess.run(
            [
                "/usr/bin/ssh-keygen", "-Y", "verify",
                "-f", str(sfile), "-I", "pi@projects-hub",
                "-n", namespace, "-s", str(sig_path),
            ],
            input=envelope,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            capture_output=True,
            check=False,
            timeout=15,
        )
    if proc.returncode != 0:
        raise PermissionError(proc.stderr.decode("utf-8", errors="replace").strip() or f"exit {proc.returncode}")


def _check_constitutional_modifications(
    repo: Path,
    eff_base: str | None,
    *,
    targeting_main: bool,
    allow_unsigned_constitution: bool = False,
    constitution_verifier: Any | None = None,
) -> tuple[list[str], list[str]]:
    """Layer 2 fail-closed guard on unsigned edits/deletions of protected constitutional paths.

    Never imports working-tree code from `repo` and never trusts working-tree `pi_allowed_signers.pub`.
    """
    is_const_repo = (
        (repo / "rules" / "AGENTS.md").is_file()
        and (repo / "scripts" / "constitution_gate.py").is_file()
    ) or (
        bool(eff_base)
        and (
            _git_has_blob(repo, eff_base, "rules/AGENTS.md")
            or _git_has_blob(repo, eff_base, "scripts/constitution_gate.py")
            or _git_has_blob(repo, eff_base, "constitution_manifest.json")
        )
    )
    if not is_const_repo:
        return [], []

    changed: set[str] = set()
    if eff_base:
        diff_out = _git(repo, ["diff", "--no-renames", "--name-only", eff_base]).stdout.splitlines()
        changed.update(ln.strip() for ln in diff_out if ln.strip())
    untracked = _git(repo, ["ls-files", "--others", "--exclude-standard"]).stdout.splitlines()
    changed.update(ln.strip() for ln in untracked if ln.strip())

    touched = sorted(rel for rel in changed if _is_const_path_local(rel))
    # On main (eff_base == "HEAD"), committed drift yields an empty diff against HEAD;
    # always verify the live manifest on disk whenever constitution_manifest.json or
    # scripts/constitution_gate.py exists or is tracked at eff_base.
    manifest_enrolled = (
        (repo / "constitution_manifest.json").exists()
        or (repo / "constitution_manifest.json").is_symlink()
        or (repo / "scripts" / "constitution_gate.py").exists()
        or (bool(eff_base) and _git_has_blob(repo, eff_base, "constitution_manifest.json"))
    )
    if not touched and not manifest_enrolled:
        return [], []
    label_touched = touched if touched else ["constitution_manifest.json (committed state check)"]

    try:
        import hashlib as _hl

        mpath = repo / "constitution_manifest.json"
        spath = repo / "constitution_manifest.json.sig"
        if mpath.is_symlink() or not mpath.is_file():
            raise PermissionError("Missing or symlinked constitution_manifest.json")
        if spath.is_symlink() or not spath.is_file():
            raise PermissionError("Missing or symlinked constitution_manifest.json.sig")
        raw_manifest = mpath.read_bytes()
        doc = json.loads(raw_manifest.decode("utf-8"))
        files = doc.get("files") if isinstance(doc, dict) else None
        if not isinstance(files, dict) or not files:
            raise PermissionError("constitution_manifest.json missing non-empty 'files' map")
        root_res = repo.resolve()
        for rel, exp_sha in sorted(files.items()):
            cand = repo / str(rel)
            if cand.is_symlink() or not cand.is_file():
                raise PermissionError(f"Protected constitutional file missing or symlinked: {rel}")
            cand.resolve().relative_to(root_res)
            if _hl.sha256(cand.read_bytes()).hexdigest() != str(exp_sha):
                raise PermissionError(f"Protected constitutional file drifted from manifest: {rel}")
        # Reject unmanifested new protected files or deleted core anchor files
        for req_rel in ("rules/AGENTS.md", "scripts/constitution_gate.py"):
            if not (repo / req_rel).is_file() or req_rel not in files:
                raise PermissionError(f"Core constitutional anchor deleted or unmanifested: {req_rel}")
        for sub in ("core", "scripts/gate_core"):
            sdir = repo / sub
            if sdir.is_dir() and not sdir.is_symlink():
                for fp in sorted(sdir.rglob("*")):
                    if fp.is_file() and "__pycache__" not in fp.parts and fp.suffix != ".pyc":
                        rel_p = fp.relative_to(repo).as_posix()
                        if rel_p not in files:
                            raise PermissionError(f"Unmanifested protected file added: {rel_p}")
        manifest_sha = _hl.sha256(raw_manifest).hexdigest()
        _verify_const_sig_standalone(
            repo,
            eff_base,
            manifest_sha,
            spath,
            constitution_verifier=constitution_verifier,
        )
        # Verify UBD ratification binding (ubd-resolve) whenever ratification dir exists, was touched, or targeting main
        expected_ubd = str(doc.get("ratification_ubd") or "").strip()
        ver = str(doc.get("constitution_version") or "").strip()
        rat_dir = repo / "governance" / "ratification"
        rat_touched = any(t.startswith("governance/ratification/") for t in touched)
        if rat_touched or rat_dir.exists() or rat_dir.is_symlink() or targeting_main:
            if not expected_ubd:
                raise PermissionError("constitution_manifest.json missing required ratification_ubd")
            if not ver:
                raise PermissionError("constitution_manifest.json missing required constitution_version")
            uj = rat_dir / f"{expected_ubd}.json"
            us = rat_dir / f"{expected_ubd}.json.sig"
            if rat_dir.is_symlink() or uj.is_symlink() or not uj.is_file() or us.is_symlink() or not us.is_file():
                raise PermissionError(f"Missing or symlinked ratification evidence: governance/ratification/{expected_ubd}.json{{,.sig}}")
            uj.resolve().relative_to(root_res)
            us.resolve().relative_to(root_res)
            urec = json.loads(uj.read_text(encoding="utf-8"))
            if not isinstance(urec, dict) or str(urec.get("id") or "").strip() != expected_ubd:
                raise PermissionError(f"Ratification docket mismatch: expected {expected_ubd!r}")
            anchors = {str(a).strip() for a in (urec.get("non_llm_anchors") or [])} if isinstance(urec.get("non_llm_anchors"), list) else set()
            if f"constitution_manifest_sha256:{manifest_sha}" not in anchors:
                raise PermissionError("Ratification UBD signed non_llm_anchors missing exact constitution_manifest_sha256")
            if f"constitution_version:{ver}" not in anchors:
                raise PermissionError("Ratification UBD signed non_llm_anchors missing exact constitution_version")
            core = {f: urec.get(f) for f in _UBD_CORE_FIELDS if f in urec}
            ubd_sha = _hl.sha256(json.dumps(core, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
            _verify_const_sig_standalone(
                repo,
                eff_base,
                ubd_sha,
                us,
                namespace="ubd-resolve",
                scope_id=expected_ubd,
                action="OPT1",
                constitution_verifier=constitution_verifier,
            )
        return [], []
    except Exception as exc:
        msg = (
            f"[CONSTITUTION-UNSIGNED] Protected constitutional path(s) modified ({label_touched}) "
            f"without valid PI-signed constitution_manifest.json.sig: {exc}"
        )
        if allow_unsigned_constitution and not targeting_main:
            return [], [f"[STAGED-RC] {msg}"]
        return [msg], []


def evaluate_repository(
    repo_path: Path,
    *,
    base_ref: str | None = None,
    target_branch: str = "",
    canonical_branch: str = "main",
    pr_labels: set[str] | None = None,
    allow_unsigned_constitution: bool = False,
    constitution_verifier: Any | None = None,
) -> dict[str, Any]:
    repo = repo_path.resolve()
    labels = {x.strip() for x in (pr_labels or set()) if x.strip()}
    eff_base = _resolve_effective_base_ref(repo, base_ref, canonical_branch)
    targeting_main = bool(target_branch and target_branch.strip() == canonical_branch)

    errors: list[str] = []
    warnings: list[str] = []

    escrow_info = _parse_automation_contract_escrow(repo)
    escrowed_paths = {
        str(e.get("path") or "").strip("/")
        for e in escrow_info["escrows"]
        if e.get("path")
    }
    for exp in escrow_info["expired"]:
        errors.append(f"[ESCROW-EXPIRED] Staging Debt Escrow expired in AUTOMATION_CONTRACT.yaml: {exp}")
    if targeting_main and escrow_info["escrows"]:
        errors.append(
            f"[ESCROW-MAIN-BLOCK] {len(escrow_info['escrows'])} active staging_debt_escrow item(s) in "
            f"AUTOMATION_CONTRACT.yaml must be retired before merging into '{canonical_branch}'."
        )

    candidates = _iter_candidate_files(repo)

    # 1. Modularity ratchet + 2. Rank-0 Lean + 3. Conflict markers
    for p in candidates:
        rel = p.relative_to(repo).as_posix()
        suffix = p.suffix.lower()
        need_text = (
            suffix in TEXT_CHECK_SUFFIXES
            or p.name in {"Makefile", "AGENTS.md", "CONVENTIONS.md", "KNOWLEDGE_MAP.md"}
        )
        if not need_text:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")

        if CONFLICT_START_RE.search(text) and CONFLICT_SEP_RE.search(text) and CONFLICT_END_RE.search(text):
            errors.append(f"[CONFLICT-MARKERS] Unresolved Git merge-conflict markers in {rel}")

        cur_loc = len(text.splitlines())

        if suffix == ".lean" and not _is_lab_lean(rel):
            prev_loc = _base_file_loc(repo, eff_base, rel)
            if cur_loc > LEAN_LOC_LIMIT and (prev_loc is None or cur_loc > prev_loc):
                msg = (
                    f"[RATCHET-LEAN-800] {rel} has {cur_loc} LOC (> {LEAN_LOC_LIMIT} limit; "
                    f"baseline={prev_loc if prev_loc is not None else 'new'}). Split into focused modules."
                )
                if not targeting_main and rel in escrowed_paths and not escrow_info["expired"]:
                    warnings.append(f"[ESCROWED] {msg}")
                else:
                    errors.append(msg)
            elif cur_loc > LEAN_LOC_LIMIT and prev_loc is not None:
                warnings.append(f"[LEGACY-LEAN-GRANDFATHERED] {rel} ({cur_loc} LOC <= baseline {prev_loc} LOC)")

            # Check Rank-0 fixed-dim theorems on net-new or modified Lean files
            if prev_loc is None or _git(repo, ["diff", "--quiet", eff_base or "HEAD", "--", rel]).returncode != 0:
                stripped = _strip_lean_comments(text)
                thms = len(THEOREM_DECL_PAT.findall(stripped))
                has_univ = bool(UNIV_BINDER_PAT.search(stripped))
                fixed_hits = len(FIXED_DIM_PAT.findall(stripped))
                if thms >= 3 and not has_univ and fixed_hits >= 3:
                    errors.append(
                        f"[RANK0-LEAN] {rel} defines {thms} theorem(s) over concrete fixed dimensions "
                        f"({fixed_hits} Fin 2..16 hits) with 0 universal binders outside Lab/."
                    )

        elif suffix == ".py" and _is_python_src(rel):
            prev_loc = _base_file_loc(repo, eff_base, rel)
            if cur_loc > PYTHON_SRC_LOC_LIMIT and (prev_loc is None or cur_loc > prev_loc):
                msg = (
                    f"[RATCHET-PY-900] {rel} has {cur_loc} LOC (> {PYTHON_SRC_LOC_LIMIT} limit; "
                    f"baseline={prev_loc if prev_loc is not None else 'new'}). Extract domain/services submodules."
                )
                if not targeting_main and rel in escrowed_paths and not escrow_info["expired"]:
                    warnings.append(f"[ESCROWED] {msg}")
                else:
                    errors.append(msg)
            elif cur_loc > PYTHON_SRC_LOC_LIMIT and prev_loc is not None:
                warnings.append(f"[LEGACY-PY-GRANDFATHERED] {rel} ({cur_loc} LOC <= baseline {prev_loc} LOC)")

    # 4. Validate doc/reviews/*.json & governance/reviews/*.json (binding candidate_commit on release_main PRs)
    head_sha = _git(repo, ["rev-parse", "--verify", "HEAD^{commit}"]).stdout.strip()
    base_resolved = _git(repo, ["rev-parse", "--verify", f"{eff_base}^{{commit}}"]).stdout.strip() if eff_base else ""
    valid_candidate_shas: set[str] = set()
    if head_sha:
        valid_candidate_shas.add(head_sha)
        cur_c = head_sha
        # Allow up to 2 trailing attestation-only commits (review receipts and/or detached PI .sig only)
        for _ in range(2):
            par_c = _git(repo, ["rev-parse", "--verify", f"{cur_c}~1^{{commit}}"]).stdout.strip()
            if not par_c:
                break
            cfiles = [
                ln.strip()
                for ln in _git(repo, ["diff", "--no-renames", "--name-only", f"{par_c}..{cur_c}"]).stdout.splitlines()
                if ln.strip()
            ]
            is_attest_only = bool(cfiles) and all(
                f.startswith(("doc/reviews/", "governance/reviews/"))
                or f == "constitution_manifest.json.sig"
                or (f.startswith("governance/ratification/") and f.endswith(".json.sig"))
                for f in cfiles
            )
            if not is_attest_only:
                break
            valid_candidate_shas.add(par_c)
            cur_c = par_c
    has_commits_ahead = bool(head_sha and base_resolved and head_sha != base_resolved)
    has_wt_code_edits = any(
        ln.strip() and not ln[3:].strip().startswith(("doc/reviews/", "governance/reviews/"))
        for ln in _git(repo, ["status", "--porcelain"]).stdout.splitlines()
    )

    valid_w5_approvals: list[str] = []
    cross_vendor_w5_approvals: list[str] = []
    for reviews_dir in (repo / "doc" / "reviews", repo / "governance" / "reviews"):
        if not reviews_dir.is_dir():
            continue
        for rfile in sorted(reviews_dir.glob("*.json")):
            rel_r = rfile.relative_to(repo).as_posix()
            try:
                rdata = json.loads(rfile.read_text(encoding="utf-8"))
                if not isinstance(rdata, dict):
                    raise ValueError(f"{rel_r}: top-level JSON must be an object")
                validate_review_json(rdata, source=rel_r)
                if rdata.get("review_kind") == "W5_red_team":
                    verdict = str(rdata.get("verdict") or rdata.get("disposition") or "").upper()
                    if verdict in APPROVING_W5_VERDICTS:
                        valid_w5_approvals.append(rel_r)
                        raw_a = str(rdata.get("author_lineage") or rdata.get("producer_lineage") or "")
                        raw_r = str(rdata.get("reviewer_lineage") or "")
                        cand_c = str(rdata.get("candidate_commit") or "").strip()
                        r_scope = str(rdata.get("review_scope") or "").strip().lower()
                        # Unbound empty candidate_commit is tolerated ONLY for uncommitted local working-tree fixtures without release_main scope
                        allow_unbound_wt = (not cand_c) and (not has_commits_ahead) and has_wt_code_edits and r_scope != "release_main"
                        commit_bound = allow_unbound_wt or (
                            bool(cand_c) and (not valid_candidate_shas or cand_c in valid_candidate_shas)
                        )
                        if raw_a and raw_r and _lineage_family(raw_a) != _lineage_family(raw_r) and commit_bound:
                            cross_vendor_w5_approvals.append(rel_r)
            except Exception as exc:
                errors.append(f"[REVIEW-RECORD-INVALID] {exc}")

    # 5. PR-to-main readiness gate
    sci_diff_lines = _scientific_diff_lines(repo, eff_base) if targeting_main else 0
    if targeting_main and "skip-w5-chore" not in labels:
        if escrow_info["present"] or sci_diff_lines > MAIN_SCIENTIFIC_DIFF_THRESHOLD:
            if not (repo / "KNOWLEDGE_MAP.md").is_file():
                errors.append(
                    f"[MAIN-GATE-KNOWLEDGE-MAP] PR targeting '{canonical_branch}' ({sci_diff_lines} scientific diff lines) "
                    f"requires root KNOWLEDGE_MAP.md (or 'skip-w5-chore' label for pure CI/chore fixes)."
                )
            if not cross_vendor_w5_approvals:
                errors.append(
                    f"[MAIN-GATE-W5-REQUIRED] PR targeting '{canonical_branch}' ({sci_diff_lines} scientific diff lines) "
                    f"requires >= 1 valid cross-vendor W5_red_team JSON record in doc/reviews/ with approving verdict."
                )

    # 6. Layer 2 Constitutional protection guard (when running on project-governance)
    const_errs, const_warns = _check_constitutional_modifications(
        repo,
        eff_base,
        targeting_main=targeting_main,
        allow_unsigned_constitution=allow_unsigned_constitution,
        constitution_verifier=constitution_verifier,
    )
    errors.extend(const_errs)
    warnings.extend(const_warns)

    return {
        "ok": len(errors) == 0,
        "repo": str(repo),
        "effective_base_ref": eff_base,
        "target_branch": target_branch,
        "canonical_branch": canonical_branch,
        "scientific_diff_lines": sci_diff_lines,
        "valid_w5_records": valid_w5_approvals,
        "cross_vendor_w5_records": cross_vendor_w5_approvals,
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Standalone Governance v3.1 repository gate (stdlib-only).")
    ap.add_argument("--repo", type=Path, default=Path("."), help="Target repository root (default: .)")
    ap.add_argument("--base-ref", default=os.environ.get("GOVERNANCE_BASE_REF", ""), help="Git base commit/ref for ratchet comparison")
    ap.add_argument("--target-branch", default=os.environ.get("GITHUB_BASE_REF", ""), help="Target PR base branch (e.g. main)")
    ap.add_argument("--canonical-branch", default="main", help="Canonical protected branch name (default: main)")
    ap.add_argument("--pr-labels", default=os.environ.get("GITHUB_PR_LABELS", ""), help="Comma-separated GitHub PR labels")
    ap.add_argument("--allow-unsigned-constitution", action="store_true", help="Downgrade unsigned staged RC edits to warning on non-main branches")
    ap.add_argument("--json", action="store_true", help="Emit structured JSON report")
    args = ap.parse_args(argv)

    labels = {s.strip() for s in args.pr_labels.split(",") if s.strip()}
    report = evaluate_repository(
        args.repo,
        base_ref=args.base_ref or None,
        target_branch=args.target_branch,
        canonical_branch=args.canonical_branch,
        pr_labels=labels,
        allow_unsigned_constitution=bool(args.allow_unsigned_constitution),
    )
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for w in report["warnings"]:
            print(f"WARN: {w}", file=sys.stderr)
        if report["errors"]:
            for e in report["errors"]:
                print(f"FAIL: {e}", file=sys.stderr)
            return 1
        print(
            f"[OK] Governance v3.1 gate passed ({Path(report['repo']).name}, "
            f"base={report['effective_base_ref'] or 'none'})."
        )
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
