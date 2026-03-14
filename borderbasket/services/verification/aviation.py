import logging
from datetime import date

import httpx

from services.verification.schemas import FlightAPIResult
from shared.config import get_settings

logger = logging.getLogger(__name__)

AVIATIONSTACK_BASE_URL = "http://api.aviationstack.com/v1"


async def check_flight(
    flight_number: str,
    departure_date: date,
    origin: str | None = None,
    destination: str | None = None,
) -> FlightAPIResult:
    """Verify a flight against the AviationStack API.

    Returns a degraded 'not_configured' result when no API key is set,
    so the rest of the pipeline can still run.
    """
    api_key = get_settings().AVIATIONSTACK_API_KEY
    if not api_key:
        logger.warning(
            "AVIATIONSTACK_API_KEY not configured — skipping flight API verification for %s",
            flight_number,
        )
        return FlightAPIResult(
            flight_exists=False,
            route_matches=False,
            date_matches=False,
            status="not_configured",
        )

    iata_code = flight_number[:2]
    flight_num = flight_number[2:]

    params: dict[str, str] = {
        "access_key": api_key,
        "airline_iata": iata_code,
        "flight_number": flight_num,
        "flight_date": departure_date.isoformat(),
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{AVIATIONSTACK_BASE_URL}/flights", params=params)
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPStatusError as exc:
        logger.error("AviationStack HTTP error %s for %s", exc.response.status_code, flight_number)
        return FlightAPIResult(status="api_error")
    except httpx.RequestError as exc:
        logger.error("AviationStack request failed for %s: %s", flight_number, exc)
        return FlightAPIResult(status="api_error")

    flights = data.get("data", [])
    if not flights:
        return FlightAPIResult(
            flight_exists=False,
            route_matches=False,
            date_matches=False,
            status="not_found",
        )

    flight = flights[0]
    flight_exists = True
    date_matches = flight.get("flight_date") == departure_date.isoformat()

    route_matches = True
    if origin:
        dep_iata = (flight.get("departure") or {}).get("iata", "")
        if dep_iata and origin.upper() not in (dep_iata.upper(), ""):
            origin_upper = origin.upper().strip()
            if len(origin_upper) == 3 and dep_iata.upper() != origin_upper:
                route_matches = False

    if destination and route_matches:
        arr_iata = (flight.get("arrival") or {}).get("iata", "")
        if arr_iata and destination.upper() not in (arr_iata.upper(), ""):
            dest_upper = destination.upper().strip()
            if len(dest_upper) == 3 and arr_iata.upper() != dest_upper:
                route_matches = False

    return FlightAPIResult(
        flight_exists=flight_exists,
        route_matches=route_matches,
        date_matches=date_matches,
        status="verified",
    )
