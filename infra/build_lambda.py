"""Build the AWS Lambda deployment bundle for CobraVoz (Linux x86_64 wheels)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BUILD_DIR = Path(__file__).resolve().parent / ".lambda_build"

LAMBDA_DEPS = [
    "fastapi>=0.115.0",
    "httpx>=0.28.0",
    "pydantic>=2.9.0",
    "python-dotenv>=1.0.1",
    "mangum>=0.19.0",
    "google-genai>=1.0.0",
    "qrcode[pil]>=8.0",
]


def build() -> Path:
    """Install Linux-compatible Python dependencies and copy app + static into .lambda_build."""
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--quiet",
        "--platform",
        "manylinux2014_x86_64",
        "--implementation",
        "cp",
        "--python-version",
        "3.12",
        "--only-binary=:all:",
        "--target",
        str(BUILD_DIR),
        *LAMBDA_DEPS,
    ]
    subprocess.run(cmd, check=True)

    shutil.copytree(
        ROOT_DIR / "app",
        BUILD_DIR / "app",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copytree(ROOT_DIR / "static", BUILD_DIR / "static")
    return BUILD_DIR


if __name__ == "__main__":
    out = build()
    print(f"Lambda bundle ready at {out}")
