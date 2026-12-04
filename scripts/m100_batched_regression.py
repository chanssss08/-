"""Run entire M100 unittest suite in isolated batches without GitHub Actions.

Each test_*.py is assigned exactly once; no omitted files, silent timeouts,
or missing test summaries can be classified as success. Research code only.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

RAN = re.compile(r"Ran (\d+) tests? in [0-9.]+s")


def run(root: Path, output: Path, *, batch_size=10, timeout=120):
    root = root.resolve()
    if not 1 <= batch_size <= 100 or not 1 <= timeout <= 3600:
        raise ValueError("invalid_batch_parameters")
    modules = sorted((root / "tests").glob("test_*.py"))
    if not modules or not (root / "engine.py").is_file() or not (root / "model.py").is_file():
        raise ValueError("missing_full_checkout")
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(root / "tests"), str(root), env.get("PYTHONPATH", "")])
    results, assigned = [], []
    for start in range(0, len(modules), batch_size):
        names = [x.stem for x in modules[start:start + batch_size]]
        assigned.extend(names)
        try:
            p = subprocess.run(
                [sys.executable, "-m", "unittest", *names], cwd=root, env=env,
                capture_output=True, text=True, errors="replace",
                timeout=timeout, check=False)
            body = p.stdout + "\n" + p.stderr
            match = RAN.search(body)
            n = int(match.group(1)) if match else None
            passed = p.returncode == 0 and n is not None and n >= len(names) and "OK" in body
            results.append({"modules": names, "tests_executed": n, "passed": passed,
                            "returncode": p.returncode, "output_tail": body[-5000:]})
        except (OSError, subprocess.TimeoutExpired) as exc:
            results.append({"modules": names, "tests_executed": None,
                            "passed": False, "error": type(exc).__name__})
    accounted = sorted(assigned) == sorted(p.stem for p in modules) and len(set(assigned)) == len(modules)
    passed = accounted and all(x["passed"] for x in results)
    report = {
        "status": "CODE_REGRESSION_PASSED" if passed else "CODE_REGRESSION_FAILED",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "test_modules": len(modules), "batches": len(results),
        "tests_executed": sum(x["tests_executed"] or 0 for x in results),
        "all_modules_accounted_for": accounted, "all_passed": passed,
        "official_model_accuracy_authorized": False, "production_ready": False,
        "results": results}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if passed else 1


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument("--output", type=Path, default=Path("m100_batched_regression_result.json"))
    p.add_argument("--batch-size", type=int, default=10)
    p.add_argument("--timeout", type=int, default=120)
    a = p.parse_args()
    try:
        return run(a.root, a.output, batch_size=a.batch_size, timeout=a.timeout)
    except (ValueError, OSError) as exc:
        print("M100_OFFLINE_TEST_BLOCKED:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
