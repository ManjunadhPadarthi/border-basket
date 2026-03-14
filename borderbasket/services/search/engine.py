from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class SearchEngine:
    """Thin async wrapper around Elasticsearch HTTP API using httpx."""

    def __init__(self, base_url: str) -> None:
        self._base_url = base_url.rstrip("/")

    async def is_available(self) -> bool:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    f"{self._base_url}/_cluster/health", timeout=3.0
                )
                return resp.status_code == 200
        except (httpx.HTTPError, httpx.ConnectError, OSError):
            return False

    async def create_index(
        self, index_name: str, mappings: dict[str, Any]
    ) -> bool:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.head(
                    f"{self._base_url}/{index_name}", timeout=5.0
                )
                if resp.status_code == 200:
                    return True

                resp = await client.put(
                    f"{self._base_url}/{index_name}",
                    json={"mappings": mappings},
                    timeout=10.0,
                )
                if resp.status_code in (200, 201):
                    logger.info("Created ES index %s", index_name)
                    return True
                logger.warning(
                    "Failed to create index %s: %s %s",
                    index_name,
                    resp.status_code,
                    resp.text,
                )
                return False
        except (httpx.HTTPError, OSError) as exc:
            logger.warning("ES unavailable when creating index %s: %s", index_name, exc)
            return False

    async def index_document(
        self, index_name: str, doc_id: str, body: dict[str, Any]
    ) -> bool:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.put(
                    f"{self._base_url}/{index_name}/_doc/{doc_id}",
                    json=body,
                    timeout=5.0,
                )
                return resp.status_code in (200, 201)
        except (httpx.HTTPError, OSError) as exc:
            logger.warning("Failed to index doc %s/%s: %s", index_name, doc_id, exc)
            return False

    async def delete_document(self, index_name: str, doc_id: str) -> bool:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.delete(
                    f"{self._base_url}/{index_name}/_doc/{doc_id}",
                    timeout=5.0,
                )
                return resp.status_code in (200, 404)
        except (httpx.HTTPError, OSError) as exc:
            logger.warning("Failed to delete doc %s/%s: %s", index_name, doc_id, exc)
            return False

    async def search(
        self,
        index_name: str,
        query: dict[str, Any],
        from_: int = 0,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"{self._base_url}/{index_name}/_search",
                    json={"query": query, "from": from_, "size": size},
                    timeout=10.0,
                )
                if resp.status_code != 200:
                    logger.warning(
                        "ES search failed on %s: %s %s",
                        index_name,
                        resp.status_code,
                        resp.text,
                    )
                    return [], 0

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
                        "score": hit.get("_score", 0.0),
                        "source": hit["_source"],
                    }
                    for hit in data["hits"]["hits"]
                ]
                return hits, total
        except (httpx.HTTPError, OSError, KeyError) as exc:
            logger.warning("ES search error on %s: %s", index_name, exc)
            return [], 0
