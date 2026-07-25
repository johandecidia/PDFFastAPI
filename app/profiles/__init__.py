"""File-based document profiles (detection, locale, labels, line-table config)."""

from .loader import ProfileLoadError, load_profiles_from_dir
from .models import (
    DetectionAnchor,
    DetectionConfig,
    DocumentProfile,
    LineTableConfig,
    LocaleConfig,
)
from .repository import DEFINITIONS_DIR, FileProfileRepository, ProfileRepository

__all__ = [
    "DetectionAnchor",
    "DetectionConfig",
    "DocumentProfile",
    "LineTableConfig",
    "LocaleConfig",
    "ProfileLoadError",
    "load_profiles_from_dir",
    "ProfileRepository",
    "FileProfileRepository",
    "DEFINITIONS_DIR",
]
