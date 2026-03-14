from __future__ import annotations

import logging
from typing import Any

from shared.config import get_settings
from services.search.engine import SearchEngine
from services.search.indexer import (
    TRIP_INDEX,
    TRIP_MAPPINGS,
    REQUEST_INDEX,
    REQUEST_MAPPINGS,
    index_trip,
    index_request,
)
from services.search.schemas import (
    RequestSearchQuery,
    SearchResponse,
    TripSearchQuery,
)

logger = logging.getLogger(__name__)

_engine: SearchEngine | None = None


def get_engine() -> SearchEngine:
    global _engine
    if _engine is None:
        _engine = SearchEngine(get_settings().ELASTICSEARCH_URL)
    return _engine


async def ensure_indices() -> None:
    engine = get_engine()
    await engine.create_index(TRIP_INDEX, TRIP_MAPPINGS)
    await engine.create_index(REQUEST_INDEX, REQUEST_MAPPINGS)


def _build_trip_query(q: TripSearchQuery) -> dict[str, Any]:
    must: list[dict[str, Any]] = []
    filters: list[dict[str, Any]] = []

    if q.query:
        must.append({
            "multi_match": {
                "query": q.query,
                "fields": ["origin_city", "destination_city", "traveler_name"],
                "type": "best_fields",
                "fuzziness": "AUTO",
            }
        })

    if q.origin_city:
        must.append({
            "match": {"origin_city": {"query": q.origin_city, "fuzziness": "AUTO"}}
        })

    if q.destination_city:
        must.append({
            "match": {
                "destination_city": {"query": q.destination_city, "fuzziness": "AUTO"}
            }
        })

    date_range: dict[str, str] = {}
    if q.date_from:
        date_range["gte"] = q.date_from
    if q.date_to:
        date_range["lte"] = q.date_to
    if date_range:
        filters.append({"range": {"travel_date": date_range}})

    if q.min_capacity is not None:
        filters.append({"range": {"available_capacity_kg": {"gte": q.min_capacity}}})

    if q.trust_tier:
        tier_score_thresholds = {
            "ELITE": 80,
            "TRUSTED": 50,
            "VERIFIED": 20,
            "NEW": 0,
        }
        min_score = tier_score_thresholds.get(q.trust_tier.upper(), 0)
        filters.append({"range": {"traveler_trust_score": {"gte": min_score}}})

    filters.append({"term": {"status": "ACTIVE"}})

    if not must:
        must.append({"match_all": {}})

    return {"bool": {"must": must, "filter": filters}}


async def search_trips(query: TripSearchQuery) -> SearchResponse:
    engine = get_engine()
    es_query = _build_trip_query(query)

    sort_clause: list[dict[str, Any]] = [
        {"_score": {"order": "desc"}},
        {"traveler_trust_score": {"order": "desc"}},
    ]

    full_body = {
        "query": es_query,
        "from": query.from_offset,
        "size": query.size,
        "sort": sort_clause,
    }

    try:
        import httpx

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{engine._base_url}/{TRIP_INDEX}/_search",
                json=full_body,
                timeout=10.0,
            )
            if resp.status_code != 200:
                logger.warning("Trip search failed: %s %s", resp.status_code, resp.text)
                return SearchResponse.build([], 0, query.page, query.size)

            data = resp.json()
            total_value = data["hits"]["total"]
            total = (
                total_value["value"]
                if isinstance(total_value, dict)
                else int(total_value)
            )
            hits = [
                {
                    "id": hit["_id"],
                    "score": hit.get("_score") or 0.0,
                    "source": hit["_source"],
                }
                for hit in data["hits"]["hits"]
            ]
            return SearchResponse.build(hits, total, query.page, query.size)
    except (httpx.HTTPError, OSError, KeyError) as exc:
        logger.warning("Trip search error: %s", exc)
        return SearchResponse.build([], 0, query.page, query.size)


def _build_request_query(q: RequestSearchQuery) -> dict[str, Any]:
    must: list[dict[str, Any]] = []
    filters: list[dict[str, Any]] = []

    if q.query:
        must.append({
            "multi_match": {
                "query": q.query,
                "fields": ["item_name^2", "item_description", "requester_name"],
                "type": "best_fields",
                "fuzziness": "AUTO",
            }
        })

    if q.destination:
        must.append({
            "match": {
                "destination_address": {"query": q.destination, "fuzziness": "AUTO"}
            }
        })

    budget_range: dict[str, int] = {}
    if q.min_budget is not None:
        budget_range["gte"] = q.min_budget
    if q.max_budget is not None:
        budget_range["lte"] = q.max_budget
    if budget_range:
        filters.append({"range": {"max_budget_cents": budget_range}})

    if q.status:
        filters.append({"term": {"status": q.status.upper()}})
    else:
        filters.append({"term": {"status": "OPEN"}})

    if not must:
        must.append({"match_all": {}})

    return {"bool": {"must": must, "filter": filters}}


async def search_requests(query: RequestSearchQuery) -> SearchResponse:
    engine = get_engine()
    es_query = _build_request_query(query)
    hits, total = await engine.search(
        REQUEST_INDEX, es_query, from_=query.from_offset, size=query.size
    )
    return SearchResponse.build(hits, total, query.page, query.size)


async def on_trip_created(trip_data: dict[str, Any]) -> None:
    """Handle a trip-created event (e.g. from Kafka consumer)."""
    engine = get_engine()

    class _TripProxy:
        def __init__(self, d: dict[str, Any]) -> None:
            self.id = d["id"]
            self.origin_city = d.get("origin_city", "")
            self.destination_city = d.get("destination_city", "")
            self.travel_date = None
            self.available_capacity_kg = d.get("available_capacity_kg", 0)
            self.status = d.get("status", "ACTIVE")

            raw_date = d.get("travel_date")
            if raw_date:
                from datetime import datetime, date

                if isinstance(raw_date, (datetime, date)):
                    self.travel_date = raw_date
                elif isinstance(raw_date, str):
                    from datetime import datetime as dt

                    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
                        try:
                            self.travel_date = dt.fromisoformat(raw_date)
                            break
                        except ValueError:
                            continue

    class _TravelerProxy:
        def __init__(self, d: dict[str, Any]) -> None:
            self.trust_score = d.get("traveler_trust_score", 0)
            self.full_name = d.get("traveler_name", "")

    trip = _TripProxy(trip_data)
    traveler = _TravelerProxy(trip_data)
    await index_trip(engine, trip, traveler)


async def on_request_created(request_data: dict[str, Any]) -> None:
    """Handle a request-created event (e.g. from Kafka consumer)."""
    engine = get_engine()

    class _RequestProxy:
        def __init__(self, d: dict[str, Any]) -> None:
            self.id = d["id"]
            self.item_name = d.get("item_name", "")
            self.item_description = d.get("item_description", "")
            self.destination_address = d.get("destination_address", "")
            self.max_budget_cents = d.get("max_budget_cents", 0)
            self.estimated_value_cents = d.get("estimated_value_cents", 0)
            self.status = d.get("status", "OPEN")

    class _RequesterProxy:
        def __init__(self, d: dict[str, Any]) -> None:
            self.full_name = d.get("requester_name", "")

    req = _RequestProxy(request_data)
    requester = _RequesterProxy(request_data)
    await index_request(engine, req, requester)
