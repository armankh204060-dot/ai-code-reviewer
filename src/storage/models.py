"""Typed records returned by SQLite review-history operations."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from src.models import ReviewReport


class ReviewRecord(BaseModel):
    """Persisted review summary and its complete validated report."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(..., min_length=1)
    created_at: datetime
    filename: str = Field(..., min_length=1)
    earned_points: float = Field(..., ge=0.0, le=100.0)
    evaluated_max_points: float = Field(..., ge=0.0, le=100.0)
    overall_max_points: float = Field(default=100.0, ge=0.0)
    is_partial: bool
    report: ReviewReport
