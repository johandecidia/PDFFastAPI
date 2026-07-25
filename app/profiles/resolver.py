"""Profile resolution: pick the right document profile for a document.

Precedence:
1. Explicit ``profile_key`` (wins even on a weak detection score; controlled error if
   unknown or not a purchase order).
2. ``language_hint`` restricts the candidate set (controlled error if unsupported).
3. Automatic detection: score every active profile's anchors and pick the best that
   clears its ``minimum_score`` and has no missing required anchors.

Ambiguous (two qualified profiles too close) or unrecognized documents never silently
pick a profile — they return a ``needs_review`` hint with a warning code.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from app.document_reader import DocumentRepresentation

from .models import DocumentProfile
from .repository import ProfileRepository

# Two qualified profiles whose scores are within this margin are treated as ambiguous.
AMBIGUITY_MARGIN = 0.5

PURCHASE_ORDER = "purchase_order"

# Python's \s matches Unicode whitespace (NBSP, narrow/figure spaces, newlines),
# so this collapses every kind of separator to a single space for anchor matching.
_WS_RE = re.compile(r"\s+")


class ProfileResolutionError(Exception):
    """Base for controlled, client-facing resolution errors (API maps to 4xx)."""

    status_code = 422


class UnknownProfileKeyError(ProfileResolutionError):
    def __init__(self, profile_key: str) -> None:
        super().__init__(f"Unknown profile_key: {profile_key!r}")
        self.profile_key = profile_key


class UnsupportedLanguageError(ProfileResolutionError):
    def __init__(self, language: str, supported: list[str]) -> None:
        super().__init__(
            f"Unsupported language {language!r}; supported: {sorted(supported)}"
        )
        self.language = language
        self.supported = supported


class ProfileDocumentTypeMismatch(ProfileResolutionError):
    def __init__(self, profile_key: str, document_type: str) -> None:
        super().__init__(
            f"Profile {profile_key!r} is for document_type {document_type!r}, "
            f"not {PURCHASE_ORDER!r}"
        )
        self.profile_key = profile_key
        self.document_type = document_type


class ProfileMatch(BaseModel):
    profile_key: str
    language: str
    score: float
    matched_anchors: list[str]
    missing_required_anchors: list[str]


class ResolvedProfile(BaseModel):
    profile: DocumentProfile | None
    match: ProfileMatch | None
    detected_language: str | None
    status_hint: str  # "ok" | "needs_review"
    warning_codes: list[str] = []
    warnings: list[str] = []
    candidates: list[ProfileMatch] = []


def _flatten(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def _anchor_present(anchor, flat: str, flat_lower: str) -> bool:
    needle = _flatten(anchor.text)
    if anchor.case_sensitive:
        return needle in flat
    return needle.lower() in flat_lower


def _score(profile: DocumentProfile, flat: str, flat_lower: str) -> ProfileMatch:
    matched: list[str] = []
    missing_required: list[str] = []
    score = 0.0
    for anchor in profile.detection.anchors:
        if _anchor_present(anchor, flat, flat_lower):
            matched.append(anchor.text)
            score += anchor.weight
        elif anchor.required:
            missing_required.append(anchor.text)
    return ProfileMatch(
        profile_key=profile.profile_key,
        language=profile.language,
        score=score,
        matched_anchors=matched,
        missing_required_anchors=missing_required,
    )


def _is_qualified(profile: DocumentProfile, match: ProfileMatch) -> bool:
    return (
        not match.missing_required_anchors
        and match.score >= profile.detection.minimum_score
    )


def resolve_profile(
    document: DocumentRepresentation,
    repository: ProfileRepository,
    language_hint: str | None = None,
    profile_key: str | None = None,
) -> ResolvedProfile:
    flat = _flatten(document.full_text)
    flat_lower = flat.lower()

    if profile_key:
        return _resolve_explicit(profile_key, repository, flat, flat_lower)

    return _resolve_auto(repository, flat, flat_lower, language_hint)


def _resolve_explicit(
    profile_key: str,
    repository: ProfileRepository,
    flat: str,
    flat_lower: str,
) -> ResolvedProfile:
    profile = repository.get_by_key(profile_key)
    if profile is None:
        raise UnknownProfileKeyError(profile_key)
    if profile.document_type != PURCHASE_ORDER:
        raise ProfileDocumentTypeMismatch(profile_key, profile.document_type)

    match = _score(profile, flat, flat_lower)
    warnings: list[str] = []
    status_hint = "ok"

    # Explicit choice is honored even on a weak score, but we surface the risk.
    if match.missing_required_anchors:
        status_hint = "needs_review"
        warnings.append(
            "Selected profile is missing required anchors: "
            + ", ".join(match.missing_required_anchors)
        )
    elif match.score < profile.detection.minimum_score:
        warnings.append(
            f"Selected profile matched weakly "
            f"(score {match.score} < minimum {profile.detection.minimum_score})"
        )

    return ResolvedProfile(
        profile=profile,
        match=match,
        detected_language=profile.language,
        status_hint=status_hint,
        warning_codes=[],
        warnings=warnings,
        candidates=[match],
    )


def _resolve_auto(
    repository: ProfileRepository,
    flat: str,
    flat_lower: str,
    language_hint: str | None,
) -> ResolvedProfile:
    candidates = repository.list_active()

    if language_hint:
        supported = sorted({p.language for p in candidates})
        if language_hint not in supported:
            raise UnsupportedLanguageError(language_hint, supported)
        candidates = [p for p in candidates if p.language == language_hint]

    scored = [(p, _score(p, flat, flat_lower)) for p in candidates]
    scored.sort(key=lambda pm: pm[1].score, reverse=True)
    all_matches = [m for _p, m in scored]

    qualified = [(p, m) for p, m in scored if _is_qualified(p, m)]

    if not qualified:
        return ResolvedProfile(
            profile=None,
            match=None,
            detected_language=language_hint,
            status_hint="needs_review",
            warning_codes=["unknown_document_profile"],
            warnings=["No document profile matched with sufficient confidence"],
            candidates=all_matches,
        )

    if len(qualified) >= 2:
        top_score = qualified[0][1].score
        second_score = qualified[1][1].score
        if top_score - second_score < AMBIGUITY_MARGIN:
            return ResolvedProfile(
                profile=None,
                match=None,
                detected_language=None,
                status_hint="needs_review",
                warning_codes=["ambiguous_document_profile"],
                warnings=[
                    "Multiple document profiles matched too closely to choose one: "
                    + ", ".join(m.profile_key for _p, m in qualified[:2])
                ],
                candidates=all_matches,
            )

    winner_profile, winner_match = qualified[0]
    return ResolvedProfile(
        profile=winner_profile,
        match=winner_match,
        detected_language=winner_profile.language,
        status_hint="ok",
        warning_codes=[],
        warnings=[],
        candidates=all_matches,
    )
