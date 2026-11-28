"""Base of the input YAML models: frozen, no unknown keys, fields by alias or name; the
id pattern of every object."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

ID_PATTERN = r"^[A-Za-z0-9_\-]+$"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)
