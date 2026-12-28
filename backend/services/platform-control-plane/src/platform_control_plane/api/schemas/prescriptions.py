from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field


class PrescriptionPreference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    requested: bool
    revision: int = Field(ge=0)


class PrescriptionSettings(PrescriptionPreference):
    tenant_id: UUID
    cleared: bool
    active: bool

    @computed_field
    @property
    def enabled(self) -> bool:
        return self.active and self.requested and self.cleared
