"""Pydantic models for document profiles.

A document profile is pure, versioned configuration (no executable code): detection
anchors, locale rules, field labels, value mappings and line-table headers. Profiles
are validated strictly (``extra="forbid"``) so a typo in a JSON definition fails loudly
at load time rather than silently changing extraction behavior.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

_STRICT = ConfigDict(extra="forbid")


class DetectionAnchor(BaseModel):
    model_config = _STRICT

    text: str
    weight: float = Field(ge=0)
    required: bool = False
    case_sensitive: bool = False


class DetectionConfig(BaseModel):
    model_config = _STRICT

    minimum_score: float = Field(ge=0)
    anchors: list[DetectionAnchor]


class LocaleConfig(BaseModel):
    model_config = _STRICT

    decimal_separator: str
    thousands_separators: list[str] = []
    date_formats: list[str]


class LineTableConfig(BaseModel):
    model_config = _STRICT

    # canonical column name -> accepted header labels (one column may span several words)
    headers: dict[str, list[str]]
    stop_anchors: list[str] = []


class DocumentProfile(BaseModel):
    model_config = _STRICT

    profile_key: str = Field(min_length=1)
    version: int = Field(ge=1)
    active: bool = True
    document_type: str
    language: str
    source_system: str
    issuer: str | None = None
    detection: DetectionConfig
    locale: LocaleConfig
    # canonical field name -> accepted labels in the document
    labels: dict[str, list[str]]
    # canonical field name -> {raw value: normalized value}
    value_mappings: dict[str, dict[str, str]] = {}
    line_table: LineTableConfig
