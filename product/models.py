from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, field_validator


class ShortenRequest(BaseModel):
    target_url: str = Field(..., description="The long URL to shorten")
    vanity_code: Optional[str] = Field(None, description="Optional custom short code")
    ttl_seconds: Optional[int] = Field(None, description="Optional expiry, in seconds from now")

    @field_validator("target_url")
    @classmethod
    def must_look_like_url(cls, v: str) -> str:
        if not (v.startswith("http://") or v.startswith("https://")):
            raise ValueError("target_url must start with http:// or https://")
        return v

    @field_validator("vanity_code")
    @classmethod
    def vanity_code_charset(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if not v.isalnum() or not (3 <= len(v) <= 32):
            raise ValueError("vanity_code must be 3-32 alphanumeric characters")
        return v


class ShortenResponse(BaseModel):
    code: str
    short_url: str
    target_url: str
    expires_at: Optional[float] = None


class AnalyticsResponse(BaseModel):
    code: str
    total_clicks: int
    by_referrer: dict
