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


class FieldRule(BaseModel):
    """Profile v2: where a field's value sits relative to its label, and who owns it.

    Purely declarative — ``labels`` remains the source of truth for the current
    extraction strategies; these rules describe the layout they should follow.
    """

    model_config = _STRICT

    labels: list[str] = []
    # right | below | above | inline
    value_position: str | None = None
    same_row: bool | None = None
    # text | integer | date | amount | currency
    type: str | None = None
    # key of the owning entry in DocumentProfile.sections
    section: str | None = None
    # match the label line exactly (disambiguates header "Nr" from the item column "Nr")
    exact_label_match: bool | None = None
    # the value cell carries "<CUR> <amount>" rather than a bare number
    currency_inline: bool | None = None
    currency_pattern: str | None = None
    notes: str | None = None


class SectionConfig(BaseModel):
    """Profile v2: a named region of the document and the party it describes."""

    model_config = _STRICT

    description: str | None = None
    # order | vendor | ship_to | issuer
    belongs_to: str | None = None
    anchors: list[str] = []
    ends_before: list[str] = []
    # canonical field names sourced from this section
    fields: list[str] = []
    # sibling labels that terminate a value (they are labels, never values)
    value_stop_labels: list[str] = []
    # parties this section's values must never be folded into
    excluded_from: list[str] = []


class ContinuationRowsConfig(BaseModel):
    """Profile v2: a logical line item may span several physical PDF rows."""

    model_config = _STRICT

    enabled: bool = False
    merge_description: bool = False
    description_join: str = " "


class ItemNoWrappingConfig(BaseModel):
    """Profile v2: an item number may wrap onto the following physical row."""

    model_config = _STRICT

    enabled: bool = False
    join_without_space: bool = True
    continues_when_ends_with: list[str] = []


class LineTableConfig(BaseModel):
    model_config = _STRICT

    # canonical column name -> accepted header labels (one column may span several words)
    headers: dict[str, list[str]]
    stop_anchors: list[str] = []
    # v2: how column boundaries are derived, e.g. "header_boundaries"
    column_strategy: str | None = None
    continuation_rows: ContinuationRowsConfig | None = None
    item_no_wrapping: ItemNoWrappingConfig | None = None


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
    # v2: canonical field name -> layout/ownership semantics for that label
    fields: dict[str, FieldRule] = {}
    # v2: named document regions (header, vendor, ship-to, line table, totals, footer)
    sections: dict[str, SectionConfig] = {}
    # canonical field name -> {raw value: normalized value}
    value_mappings: dict[str, dict[str, str]] = {}
    line_table: LineTableConfig
