"""Pluggable multi-kernel verification runner (Lean 4, lean4lean, nanoda, axiom audit)."""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from mathvault.config import MathVaultConfig
from mathvault.models import ExtractedProposition


@dataclass(slots=True)
class KernelResult:
    name: str
    passed: bool
    duration_seconds: float
    command: list[str]
    message: str = ""
    stdout: str = ""
    stderr: str = ""


@dataclass(slots=True)
class VerificationReport:
    passed: bool
    results: list[KernelResult] = field(default_factory=list)
    extracted_path: str | None = None
    audit_errors: list[str] = field(default_factory=list)


CommandExecutor = Callable[[list[str], Path, int], subprocess.CompletedProcess[str]]


def default_executor(
    cmd: list[str], cwd: Path, timeout: int
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


class KernelRunner(ABC):
    name: str

    @abstractmethod
    def run(
        self,
        config: MathVaultConfig,
        modules: list[str],
        cwd: Path,
        executor: CommandExecutor,
    ) -> KernelResult:
        raise NotImplementedError


def _exec_command(
    name: str,
    cmd: list[str],
    cwd: Path,
    timeout: int,
    executor: CommandExecutor,
) -> KernelResult:
    start = time.monotonic()
    try:
        proc = executor(cmd, cwd, timeout)
    except FileNotFoundError as exc:
        elapsed = time.monotonic() - start
        return KernelResult(
            name=name,
            passed=False,
            duration_seconds=elapsed,
            command=cmd,
            message=f"Executable not found: {exc}",
        )
    except subprocess.TimeoutExpired:
        elapsed = time.monotonic() - start
        return KernelResult(
            name=name,
            passed=False,
            duration_seconds=elapsed,
            command=cmd,
            message=f"Timed out after {timeout}s",
        )
    elapsed = time.monotonic() - start
    passed = proc.returncode == 0
    msg = "OK" if passed else f"Exited with code {proc.returncode}"
    return KernelResult(
        name=name,
        passed=passed,
        duration_seconds=elapsed,
        command=cmd,
        message=msg,
        stdout=proc.stdout[-4000:],
        stderr=proc.stderr[-4000:],
    )


class Lean4KernelRunner(KernelRunner):
    name = "lean4"

    def run(
        self,
        config: MathVaultConfig,
        modules: list[str],
        cwd: Path,
        executor: CommandExecutor,
    ) -> KernelResult:
        cmd = [*config.kernels.lean4_command, *modules]
        return _exec_command(
            self.name, cmd, cwd, config.kernels.timeout_seconds, executor
        )


class Lean4LeanKernelRunner(KernelRunner):
    name = "lean4lean"

    def run(
        self,
        config: MathVaultConfig,
        modules: list[str],
        cwd: Path,
        executor: CommandExecutor,
    ) -> KernelResult:
        target_mods = modules or [config.lean.default_module]
        cmd = [*config.kernels.lean4lean_command, *target_mods]
        return _exec_command(
            self.name, cmd, cwd, config.kernels.timeout_seconds, executor
        )


class NanodaKernelRunner(KernelRunner):
    name = "nanoda"

    def run(
        self,
        config: MathVaultConfig,
        modules: list[str],
        cwd: Path,
        executor: CommandExecutor,
    ) -> KernelResult:
        target_mods = modules or [config.lean.default_module]
        start = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="mathvault-nanoda-") as tmpdir:
            export_path = Path(tmpdir) / "vault.export"
            export_cmd = [*config.kernels.lean4export_command, *target_mods]
            try:
                export_proc = executor(export_cmd, cwd, config.kernels.timeout_seconds)
            except FileNotFoundError as exc:
                return KernelResult(
                    name=self.name,
                    passed=False,
                    duration_seconds=time.monotonic() - start,
                    command=export_cmd,
                    message=f"lean4export executable not found: {exc}",
                )
            except subprocess.TimeoutExpired:
                return KernelResult(
                    name=self.name,
                    passed=False,
                    duration_seconds=time.monotonic() - start,
                    command=export_cmd,
                    message=f"lean4export timed out after {config.kernels.timeout_seconds}s",
                )

            if export_proc.returncode != 0:
                return KernelResult(
                    name=self.name,
                    passed=False,
                    duration_seconds=time.monotonic() - start,
                    command=export_cmd,
                    message=f"lean4export failed with code {export_proc.returncode}",
                    stdout=export_proc.stdout[-4000:],
                    stderr=export_proc.stderr[-4000:],
                )

            export_path.write_text(export_proc.stdout, encoding="utf-8")
            nanoda_cmd = [*config.kernels.nanoda_command, str(export_path)]
            res = _exec_command(
                self.name,
                nanoda_cmd,
                cwd,
                config.kernels.timeout_seconds,
                executor,
            )
            res.duration_seconds = time.monotonic() - start
            return res


def build_kernel_registry() -> dict[str, KernelRunner]:
    return {
        "lean4": Lean4KernelRunner(),
        "lean4lean": Lean4LeanKernelRunner(),
        "nanoda": NanodaKernelRunner(),
    }


def audit_extracted_graph(
    extracted_path: Path,
    config: MathVaultConfig,
) -> list[str]:
    """Check unauthorized axioms and disproof type validity in extracted JSON."""
    data = json.loads(extracted_path.read_text(encoding="utf-8"))
    allowed = set(config.lean.allowed_axioms)
    errors: list[str] = []
    for raw in data.get("propositions", []):
        prop = ExtractedProposition.from_dict(raw)
        bad_axioms = [ax for ax in prop.axioms if ax != "sorryAx" and ax not in allowed]
        if bad_axioms:
            errors.append(
                f"{prop.name}: unauthorized axioms detected: {', '.join(bad_axioms)}"
            )
        if prop.disproof_of and prop.disproof_type_valid is False:
            errors.append(
                f"{prop.name}: @[mv_disproof {prop.disproof_of}] "
                f"does not prove ¬ {prop.disproof_of}"
            )
    return errors


def run_all_kernels(
    config: MathVaultConfig,
    modules: list[str] | None = None,
    cwd: Path | None = None,
    extracted_output: Path | None = None,
    run_extract: bool = True,
    executor: CommandExecutor = default_executor,
) -> VerificationReport:
    """Execute all configured kernels and optionally run `mv-extract` + axiom audit."""
    work_dir = cwd or Path.cwd()
    target_modules = modules or [config.lean.default_module]
    registry = build_kernel_registry()

    results: list[KernelResult] = []
    all_passed = True

    for kernel_name in config.kernels.required:
        runner = registry.get(kernel_name)
        if runner is None:
            results.append(
                KernelResult(
                    name=kernel_name,
                    passed=False,
                    duration_seconds=0.0,
                    command=[],
                    message=f"Unknown kernel: {kernel_name}",
                )
            )
            all_passed = False
            continue
        res = runner.run(config, target_modules, work_dir, executor)
        results.append(res)
        if not res.passed:
            all_passed = False

    audit_errors: list[str] = []
    out_path = extracted_output or (work_dir / "data" / "extracted_graph.json")
    if run_extract and all_passed:
        extract_cmd = ["lake", "exe", "mv-extract", *target_modules, "--output", str(out_path)]
        extract_res = _exec_command(
            "mv-extract",
            extract_cmd,
            work_dir,
            config.kernels.timeout_seconds,
            executor,
        )
        results.append(extract_res)
        if not extract_res.passed:
            all_passed = False
        elif out_path.exists():
            audit_errors = audit_extracted_graph(out_path, config)
            if audit_errors:
                all_passed = False

    return VerificationReport(
        passed=all_passed,
        results=results,
        extracted_path=str(out_path) if out_path.exists() else None,
        audit_errors=audit_errors,
    )
