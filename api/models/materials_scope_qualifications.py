"""Bounded public scientific scope; private provenance envelopes stay private."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class PriorSourceJudgment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    generation: Literal["original_text", "superseded_zero"]
    verdict: Literal["indeterminate", "incorrect"]


class TcSourceQualification(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    version: Literal["tc-source-qualification-public/1"] = "tc-source-qualification-public/1"
    kind: Literal[
        "unresolved_measurement_field",
        "separate_operating_context",
        "supplement_phase_assignment",
        "approximate_figure_value",
    ]
    policy: Literal[
        "aps-fese-field-scope-qualification/1",
        "aps-snspd-operating-context-repair/1",
        "aps-sr-supplement-phase-qualification/1",
        "aps-ta-original-figure-formal-tc-qualification/1",
    ]
    summary: str = Field(min_length=1, max_length=1600)
    scope: Literal["bound_source_assertion_not_whole_paper"] = (
        "bound_source_assertion_not_whole_paper"
    )
    metadata_sha256: Sha256
    quantity_sha256: Sha256
    source_hashes: list[Sha256] = Field(min_length=1, max_length=8)
    figure_panel: Literal["Figure1(b)"] | None = None
    page: int | None = Field(default=None, ge=1, le=10000)
    approximate_value_only: bool | None = None
    numerical_digitization_performed: bool | None = None
    experimental_uncertainty_assigned: bool | None = None
    field_value_assigned: bool | None = None
    pressure_value_assigned: bool | None = None
    prior_source_judgments: list[PriorSourceJudgment] = Field(default_factory=list, max_length=2)
