"""A compact read model for admitted, source-scoped Tc observations."""
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from models.materials_display_policy import TcDisplayPolicy
from models.materials_scope_qualifications import Sha256, TcSourceQualification
from models.ml_foundation import ProductionAdmissionResponse


class TcEvidenceLocation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    locator: str = Field(min_length=1, max_length=512)
    page: int | None = Field(default=None, ge=1, le=10000)
    evidence_kind: Literal["text", "figure"] = "text"
    quote_sha256: Sha256 | None = None
    document_sha256: Sha256 | None = None
    image_sha256: Sha256 | None = None
    image_role: Literal["full_page", "detail"] | None = None
    figure_panel: str | None = Field(default=None, min_length=1, max_length=80)
    qualification_sha256: Sha256 | None = None
    field_paths: list[str] = Field(default_factory=list, max_length=128)

    @model_validator(mode="after")
    def distinct_source_coordinates(self):
        graphical = (self.image_sha256, self.image_role, self.figure_panel, self.qualification_sha256)
        if self.evidence_kind == "text":
            if self.quote_sha256 is None or any(x is not None for x in graphical):
                raise ValueError("Text evidence requires a quotation hash and no figure fields")
        elif (self.quote_sha256 is not None or self.page is None or self.document_sha256 is None
              or any(x is None for x in graphical)):
            raise ValueError("Figure evidence requires source coordinates and no quotation hash")
        if any(not path or len(path) > 512 for path in self.field_paths):
            raise ValueError("Bounded evidence field paths required")
        return self


class AdmittedTcResult(BaseModel):
    id: str
    material_id: str
    formula: str
    # Source-bound presentation only; the original fields remain unchanged.
    display: dict[str, str] = Field(default_factory=dict)
    family: str = 'unclassified'
    compositions: list[dict[str, str]]
    sample_label: str | None
    sample_form: str | None
    substrate: str | None
    value_kelvin: float | None
    value_lower_kelvin: float | None
    value_upper_kelvin: float | None
    value_relation: str
    quantity: dict[str, Any]
    criterion: str
    criterion_raw: str | None = None
    method: str
    method_raw: str | None
    measurement_context: str | None
    pressure_regime: Literal['explicit_ambient', 'nonambient', 'unknown']
    pressure_gpa: float | None
    pressure_raw: str | None
    paper_id: str
    paper_title: str
    source_url: str
    source_versions: list[str]
    evidence: list[TcEvidenceLocation]
    validity_status: str
    review: ProductionAdmissionResponse
    source_qualifications: list[TcSourceQualification] = Field(default_factory=list, max_length=4)


class AdmittedTcPage(BaseModel):
    display_policy: TcDisplayPolicy = Field(default_factory=TcDisplayPolicy)
    items: list[AdmittedTcResult]
    total: int
    material_count: int
    paper_count: int
    limit: int
    offset: int
    dataset: Literal['materials-production90/1'] = 'materials-production90/1'
    count_scope: str = 'Matching reported results; source-scoped material identities and papers.'
