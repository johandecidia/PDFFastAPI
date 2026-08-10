"""Deterministic loading + validation of document profiles from JSON files."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from .models import DocumentProfile


class ProfileLoadError(Exception):
    """Raised when a profile directory cannot be loaded into valid profiles."""


def load_profiles_from_dir(directory: Path) -> list[DocumentProfile]:
    """Load every ``*.json`` profile in ``directory``, validated and deterministic.

    Raises :class:`ProfileLoadError` on invalid JSON, schema violations, or a duplicate
    ``profile_key`` — surfacing configuration errors loudly at startup.
    """
    if not directory.is_dir():
        raise ProfileLoadError(f"Profile directory does not exist: {directory}")

    profiles: list[DocumentProfile] = []
    seen: dict[str, str] = {}

    for path in sorted(directory.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ProfileLoadError(f"Invalid JSON in profile {path.name}: {exc}") from exc

        try:
            profile = DocumentProfile.model_validate(raw)
        except ValidationError as exc:
            raise ProfileLoadError(f"Invalid profile {path.name}: {exc}") from exc

        if profile.profile_key in seen:
            raise ProfileLoadError(
                f"Duplicate profile_key {profile.profile_key!r} in "
                f"{path.name} and {seen[profile.profile_key]}"
            )
        seen[profile.profile_key] = path.name
        profiles.append(profile)

    return profiles
