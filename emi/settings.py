"""Configuration, environment variables and secret redaction.

Secrets (EIA_API_KEY, ANTHROPIC_API_KEY, EMI_SMTP_PASSWORD) are read from the process environment or
from a local, git-ignored .env file. They are only ever placed in outbound request
URLs/headers; every string that could reach a log, exception, database row or report
passes through `redact()` first.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET_ENV_VARS = ("EIA_API_KEY", "ANTHROPIC_API_KEY", "EMI_SMTP_PASSWORD")


def load_dotenv(path: Path | None = None) -> None:
    """Minimal .env loader (no dependency). Existing environment variables win."""
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


_KEY_PARAM = re.compile(r"(api_key=)[^&\s\"']+", re.IGNORECASE)


def redact(text: object) -> str:
    """Remove secrets from any text before it is logged, stored or raised."""
    s = str(text)
    s = _KEY_PARAM.sub(r"\1***", s)
    for var in SECRET_ENV_VARS:
        val = os.environ.get(var)
        if val and len(val) >= 6:
            s = s.replace(val, "***")
    return s


@dataclass(frozen=True)
class Settings:
    eia_api_key: str | None
    anthropic_api_key: str | None
    llm_model: str | None
    db_path: Path
    out_dir: Path
    raw_dir: Path
    sample_dir: Path
    http_timeout_s: float
    http_max_attempts: int


def settings(root: Path | None = None) -> Settings:
    root = root or ROOT
    load_dotenv(root / ".env")
    out = Path(os.environ.get("EMI_OUT_DIR", root / "output"))
    return Settings(
        eia_api_key=os.environ.get("EIA_API_KEY") or None,
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY") or None,
        llm_model=os.environ.get("EMI_LLM_MODEL") or None,
        db_path=Path(os.environ.get("EMI_DB_PATH", out / "energy.db")),
        out_dir=out,
        raw_dir=Path(os.environ.get("EMI_RAW_DIR", root / "data" / "raw")),
        sample_dir=root / "data" / "sample",
        http_timeout_s=float(os.environ.get("EMI_HTTP_TIMEOUT_S", 30)),
        http_max_attempts=int(os.environ.get("EMI_HTTP_MAX_ATTEMPTS", 4)),
    )


def load_config(path: Path | None = None) -> dict:
    return json.loads((path or ROOT / "config" / "series.json").read_text(encoding="utf-8"))
