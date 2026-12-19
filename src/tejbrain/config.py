"""Settings: environment variables first, then ~/.config/tejbrain/env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

CONFIG_FILE = Path(os.environ.get("TEJBRAIN_CONFIG", Path.home() / ".config" / "tejbrain" / "env"))


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


@dataclass(frozen=True)
class Settings:
    url: str
    api_key: str
    dataset: str = "main"
    timeout: float = 60.0

    @classmethod
    def load(cls, url: str | None = None, api_key: str | None = None) -> Settings:
        file_values = _read_env_file(CONFIG_FILE)

        def pick(name: str, default: str = "") -> str:
            return os.environ.get(name) or file_values.get(name) or default

        resolved_url = (url or pick("TEJBRAIN_URL")).rstrip("/")
        resolved_key = api_key or pick("TEJBRAIN_API_KEY")
        if not resolved_url or not resolved_key:
            raise ValueError(
                "TejBrain is not configured: set TEJBRAIN_URL and TEJBRAIN_API_KEY "
                f"(environment or {CONFIG_FILE})."
            )
        return cls(
            url=resolved_url,
            api_key=resolved_key,
            dataset=pick("TEJBRAIN_DATASET", "main"),
            timeout=float(pick("TEJBRAIN_TIMEOUT", "60")),
        )
