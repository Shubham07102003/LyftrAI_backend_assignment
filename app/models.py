from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class WebhookMessage(BaseModel):
    model_config = ConfigDict(validate_by_name=True, str_strip_whitespace=True)

    message_id: str = Field(..., min_length=1)
    from_msisdn: str = Field(..., alias="from")
    to_msisdn: str = Field(..., alias="to")
    ts: str = Field(...)
    text: Optional[str] = Field(default=None, max_length=4096)

    @field_validator("from_msisdn", "to_msisdn")
    @classmethod
    def validate_e164(cls, value: str) -> str:
        if not value.startswith("+") or not value[1:].isdigit():
            raise ValueError("must be E.164 format")
        return value

    @field_validator("ts")
    @classmethod
    def validate_ts(cls, value: str) -> str:
        if not value.endswith("Z"):
            raise ValueError("ts must be UTC with Z suffix")
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:  # pragma: no cover - defensive
            raise ValueError("ts must be ISO-8601") from exc
        return value
