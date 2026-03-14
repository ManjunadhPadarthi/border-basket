from __future__ import annotations

import math
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class TripSearchQuery(BaseModel):
    query: str | None = None
    origin_city: str | None = None
    destination_city: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    min_capacity: float | None = None
    trust_tier: str | None = None
    page: int = Field(1, ge=1)
    size: int = Field(20, ge=1, le=100)

    @property
    def from_offset(self) -> int:
        return (self.page - 1) * self.size


class RequestSearchQuery(BaseModel):
    query: str | None = None
    destination: str | None = None
    min_budget: int | None = None
    max_budget: int | None = None
    status: str | None = None
    page: int = Field(1, ge=1)
    size: int = Field(20, ge=1, le=100)

    @property
    def from_offset(self) -> int:
        return (self.page - 1) * self.size


class SearchResultItem(BaseModel):
    id: UUID
    score: float
    source: dict[str, Any]


class SearchResponse(BaseModel):
    items: list[SearchResultItem]
    total: int
    page: int
    size: int
    pages: int

    @classmethod
    def build(
        cls,
        hits: list[dict[str, Any]],
        total: int,
        page: int,
        size: int,
    ) -> SearchResponse:
        items = [
            SearchResultItem(
                id=UUID(hit["id"]),
                score=hit.get("score", 0.0) or 0.0,
                source=hit["source"],
            )
            for hit in hits
        ]
        return cls(
            items=items,
            total=total,
            page=page,
            size=size,
            pages=max(1, math.ceil(total / size)),
        )
