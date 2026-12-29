"""One-command verifier for ClaimBridge.

The script builds the frontend (unless told it is already built), locates an
installed Chromium/Edge executable, then runs the independent pytest suite.
It never imports the candidate's backend modules in the verifier process.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def _frontend_command() -> list[str]:
    node = os.environ.get("CLAIMBRIDGE_NODE") or shutil.which("node")
    pnpm_script = os.environ.get("CLAIMBRIDGE_PNPM_SCRIPT")
    if pnpm_script:
        if not node or not Path(pnpm_script).is_file():
            raise SystemExit("CLAIMBRIDGE_NODE and CLAIMBRIDGE_PNPM_SCRIPT must point to real files")
        return [node, pnpm_script]
    pnpm = shutil.which("pnpm")
    if pnpm:
        return [pnpm]
    npm = shutil.which("npm")
    if npm:
        return [npm]
    raise SystemExit("需要 Node.js，并安装 pnpm 或 npm 后再运行判分器")


def build_frontend() -> None:
    command = _frontend_command()
    package_manager = Path(command[-1]).name.lower()
    env = os.environ.copy()
    node = os.environ.get("CLAIMBRIDGE_NODE")
    if node:
        env["PATH"] = str(Path(node).parent) + os.pathsep + env.get("PATH", "")
    print("[verifier] frontend install:", package_manager)
    if "pnpm" in package_manager:
        install = command + ["install", "--frozen-lockfile"]
    else:
        install = command + ["install"]
    subprocess.run(install, cwd=FRONTEND, env=env, check=True)
    print("[verifier] frontend build:", package_manager)
    subprocess.run(command + ["run", "build"], cwd=FRONTEND, env=env, check=True)


def _browser_executable() -> str | None:
    configured = os.environ.get("VERIFIER_BROWSER_EXE") or os.environ.get("CLAIMBRIDGE_BROWSER_EXE")
    if configured and Path(configured).is_file():
        return configured
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-frontend-build", action="store_true", help="use the existing frontend/dist")
    parser.add_argument("--browser", default=None, help="Chromium/Edge executable path")
    parser.add_argument("--pytest-args", nargs=argparse.REMAINDER, default=[], help="extra pytest arguments")
    args = parser.parse_args()

    if not args.skip_frontend_build:
        build_frontend()
    if not (FRONTEND / "dist" / "index.html").is_file():
        raise SystemExit("frontend/dist/index.html is missing; run without --skip-frontend-build first")

    env = os.environ.copy()
    browser = args.browser or _browser_executable()
    if browser:
        env["VERIFIER_BROWSER_EXE"] = browser
        print("[verifier] browser:", browser)
    else:
        print("[verifier] browser: using Playwright Chromium default")
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    command = [sys.executable, "-m", "pytest", "-q", "verifier"]
    if args.pytest_args:
        command.extend(args.pytest_args)
    print("[verifier] run:", " ".join(command))
    completed = subprocess.run(command, cwd=ROOT, env=env)
    return int(completed.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
