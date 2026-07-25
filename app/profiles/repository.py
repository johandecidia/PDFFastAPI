"""Profile repositories.

``ProfileRepository`` is the interface the resolver and extraction engine depend on.
The MVP ships :class:`FileProfileRepository` (JSON files on disk, loaded once and cached
in memory). A future ``PostgresProfileRepository`` can implement the same Protocol
without changing the resolver or engine.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from .loader import load_profiles_from_dir
from .models import DocumentProfile

DEFINITIONS_DIR = Path(__file__).parent / "definitions"


@runtime_checkable
class ProfileRepository(Protocol):
    def get_by_key(self, profile_key: str) -> DocumentProfile | None:
        """Return a profile by key (active or not), or None if unknown."""
        ...

    def list_active(self) -> list[DocumentProfile]:
        """Return active profiles only — the candidate set for auto-detection."""
        ...


class FileProfileRepository:
    """Loads + validates profiles from a directory once, then serves from memory."""

    def __init__(self, directory: Path | None = None) -> None:
        self._directory = directory or DEFINITIONS_DIR
        self._by_key: dict[str, DocumentProfile] = {
            profile.profile_key: profile
            for profile in load_profiles_from_dir(self._directory)
        }

    def get_by_key(self, profile_key: str) -> DocumentProfile | None:
        return self._by_key.get(profile_key)

    def list_active(self) -> list[DocumentProfile]:
        return [profile for profile in self._by_key.values() if profile.active]

    def list_all(self) -> list[DocumentProfile]:
        return list(self._by_key.values())
