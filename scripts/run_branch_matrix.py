"""Build and run the independent verifier on each task-package branch.

This utility switches the current worktree like a release operator would. It
refuses to run on a dirty tree, restores the original branch, and writes a
compact machine-readable matrix to evidence/branch-matrix.json.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from verifier.run_verifier import _browser_executable, build_frontend  # noqa: E402


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, text=True, capture_output=True)


def current_branch() -> str:
    result = git("rev-parse", "--abbrev-ref", "HEAD")
    if result.returncode != 0:
        raise SystemExit(result.stderr)
    return result.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--branches",
        default="review-p18901,solution-ref,alt-ref,evade-1,evade-2,evade-3",
        help="comma-separated branch list; local-only alias main maps to review-p18901",
    )
    parser.add_argument("--out", default=str(ROOT / "evidence" / "branch-matrix.json"))
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument("--skip-build", action="store_true")
    args = parser.parse_args()
    requested = [item.strip() for item in args.branches.split(",") if item.strip()]
    branches = ["review-p18901" if item == "main" else item for item in requested]
    branches = list(dict.fromkeys(branches))

    status = git("status", "--porcelain").stdout.strip()
    if status and not args.allow_dirty:
        raise SystemExit("worktree is dirty; commit or stash changes before running the matrix")
    original = current_branch()
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    browser = _browser_executable()
    if browser:
        env["VERIFIER_BROWSER_EXE"] = browser
    results = []
    start = time.time()
    try:
        for branch in branches:
            checked = git("checkout", branch)
            if checked.returncode != 0:
                results.append({"branch": branch, "error": checked.stderr.strip() or checked.stdout.strip()})
                continue
            print(f"[matrix] branch={branch}", flush=True)
            branch_start = time.time()
            build_result = None
            if not args.skip_build:
                # build_frontend reads CLAIMBRIDGE_NODE / CLAIMBRIDGE_PNPM_SCRIPT when supplied.
                try:
                    build_frontend()
                    build_result = "ok"
                except SystemExit as exc:
                    build_result = f"skipped: {exc}"
                except subprocess.CalledProcessError as exc:
                    build_result = f"failed: exit {exc.returncode}"
            command = [sys.executable, "-m", "pytest", "-q", "--tb=no", "-rf", "verifier"]
            completed = subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True)
            output = completed.stdout + "\n" + completed.stderr
            failed = []
            for line in output.splitlines():
                if line.startswith("FAILED "):
                    failed.append(line.split(" ", 1)[1].strip())
            summary_line = ""
            for line in reversed(output.splitlines()):
                if " passed" in line or " failed" in line or " error" in line:
                    summary_line = line.strip()
                    break
            result = {
                "branch": branch,
                "build": build_result,
                "returncode": completed.returncode,
                "summary": summary_line,
                "failed": failed,
                "seconds": round(time.time() - branch_start, 2),
            }
            results.append(result)
            print(f"[matrix] {branch}: {summary_line or result.get('error', 'no summary')}", flush=True)
    finally:
        restored = git("checkout", original)
        if restored.returncode != 0:
            print(restored.stderr, file=sys.stderr)
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {
                    "generated_by": "scripts/run_branch_matrix.py",
                    "baseline_branch": "review-p18901",
                    "branch_alias": {"main": "review-p18901"},
                    "branches": branches,
                    "seconds": round(time.time() - start, 2),
                    "results": results,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"[matrix] restored branch={original}; wrote {out_path}", flush=True)
    unexpected = []
    for result in results:
        branch = result.get("branch", "")
        if "error" in result:
            unexpected.append(result)
            continue
        should_pass = branch in {"solution-ref", "alt-ref"}
        should_fail = branch == "review-p18901" or branch.startswith("evade-")
        if should_pass and result.get("returncode") != 0:
            unexpected.append(result)
        if should_fail and result.get("returncode") == 0:
            unexpected.append(result)
    return 1 if unexpected else 0


if __name__ == "__main__":
    raise SystemExit(main())
