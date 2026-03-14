import logging
import re
from datetime import datetime

from services.verification.schemas import OCRResult, ReceiptOCRResult

logger = logging.getLogger(__name__)

_FLIGHT_NUMBER_RE = re.compile(r"\b([A-Z]{2})\s*(\d{3,4})\b")
_PNR_RE = re.compile(r"\b([A-Z0-9]{6})\b")
_DATE_PATTERNS = [
    re.compile(r"\b(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})\b"),
    re.compile(r"\b(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})\b"),
    re.compile(
        r"\b(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+(\d{4})\b",
        re.IGNORECASE,
    ),
]
_TIME_RE = re.compile(r"\b(\d{1,2}):(\d{2})\b")
_PRICE_RE = re.compile(r"\$\s*([\d,]+\.?\d{0,2})")
_CITY_KEYWORDS = [
    "NEW YORK", "LOS ANGELES", "CHICAGO", "HOUSTON", "DALLAS", "MIAMI",
    "LONDON", "PARIS", "TOKYO", "DUBAI", "ISTANBUL", "SINGAPORE",
    "SAN FRANCISCO", "SEATTLE", "BOSTON", "ATLANTA", "DENVER",
    "TORONTO", "MUMBAI", "DELHI", "BANGALORE", "HYDERABAD",
    "JFK", "LAX", "ORD", "IAH", "DFW", "MIA", "LHR", "CDG",
    "NRT", "DXB", "IST", "SIN", "SFO", "SEA", "BOS", "ATL", "DEN",
    "YYZ", "BOM", "DEL", "BLR", "HYD",
]
_MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _simulate_ocr(image_bytes: bytes) -> str:
    """Return simulated OCR text from image bytes.

    In production this would call Tesseract, Google Vision, or AWS Textract.
    """
    logger.info(
        "Simulating OCR on %d bytes — real OCR (Tesseract/Textract) would be used in production",
        len(image_bytes),
    )
    return (
        "BOARDING PASS\n"
        "PASSENGER: JOHN DOE\n"
        "FLIGHT: AA 1234\n"
        "FROM: JFK NEW YORK\n"
        "TO: LHR LONDON\n"
        "DATE: 15 Apr 2026\n"
        "TIME: 18:30\n"
        "BOOKING REF: ABC123\n"
        "SEAT: 12A\n"
        "GATE: B42\n"
    )


def _simulate_receipt_ocr(image_bytes: bytes) -> str:
    """Return simulated receipt OCR text."""
    logger.info(
        "Simulating receipt OCR on %d bytes — real OCR would be used in production",
        len(image_bytes),
    )
    return (
        "APPLE STORE\n"
        "1 Apple Way, Cupertino CA\n"
        "ITEM: iPhone 15 Pro Max 256GB\n"
        "PRICE: $1,199.00\n"
        "DATE: 03/10/2026\n"
        "PAYMENT: VISA ****4242\n"
        "THANK YOU!\n"
    )


def _extract_passenger_name(text: str) -> str | None:
    patterns = [
        re.compile(r"PASSENGER\s*:\s*(.+)", re.IGNORECASE),
        re.compile(r"NAME\s*:\s*(.+)", re.IGNORECASE),
        re.compile(r"PAX\s*:\s*(.+)", re.IGNORECASE),
    ]
    for pat in patterns:
        m = pat.search(text)
        if m:
            return m.group(1).strip()
    return None


def _extract_flight_number(text: str) -> str | None:
    m = _FLIGHT_NUMBER_RE.search(text)
    if m:
        return f"{m.group(1)}{m.group(2)}"
    return None


def _extract_pnr(text: str) -> str | None:
    ref_patterns = [
        re.compile(r"(?:BOOKING\s*REF|PNR|CONFIRMATION)\s*[:#]?\s*([A-Z0-9]{6})", re.IGNORECASE),
    ]
    for pat in ref_patterns:
        m = pat.search(text)
        if m:
            return m.group(1).upper()

    for m in _PNR_RE.finditer(text):
        candidate = m.group(1)
        if any(c.isalpha() for c in candidate) and any(c.isdigit() for c in candidate):
            return candidate
    return None


def _extract_date(text: str) -> datetime | None:
    for pat in _DATE_PATTERNS:
        m = pat.search(text)
        if not m:
            continue
        groups = m.groups()
        try:
            if len(groups) == 3 and groups[1].isalpha() if isinstance(groups[1], str) and not groups[1].isdigit() else False:
                day = int(groups[0])
                month = _MONTH_MAP.get(groups[1][:3].lower())
                year = int(groups[2])
                if month:
                    return datetime(year, month, day)
            elif len(groups[0]) == 4:
                return datetime(int(groups[0]), int(groups[1]), int(groups[2]))
            else:
                month_val, day_val, year_val = int(groups[0]), int(groups[1]), int(groups[2])
                if month_val > 12:
                    day_val, month_val = month_val, day_val
                return datetime(year_val, month_val, day_val)
        except (ValueError, TypeError):
            continue
    return None


def _extract_time(text: str) -> tuple[int, int] | None:
    m = _TIME_RE.search(text)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def _extract_cities(text: str) -> tuple[str | None, str | None]:
    upper = text.upper()
    found: list[str] = []
    for city in _CITY_KEYWORDS:
        if city in upper and city not in found:
            found.append(city)
    if len(found) >= 2:
        return found[0], found[1]
    if len(found) == 1:
        return found[0], None
    return None, None


def _extract_departure_arrival(text: str) -> tuple[str | None, str | None]:
    from_pat = re.compile(r"FROM\s*:\s*(.+)", re.IGNORECASE)
    to_pat = re.compile(r"TO\s*:\s*(.+)", re.IGNORECASE)
    dep = None
    arr = None
    m = from_pat.search(text)
    if m:
        dep = m.group(1).strip()
    m = to_pat.search(text)
    if m:
        arr = m.group(1).strip()
    if dep or arr:
        return dep, arr
    return _extract_cities(text)


async def extract_flight_info(image_bytes: bytes) -> OCRResult:
    raw_text = _simulate_ocr(image_bytes)

    passenger_name = _extract_passenger_name(raw_text)
    flight_number = _extract_flight_number(raw_text)
    pnr = _extract_pnr(raw_text)
    dep_date = _extract_date(raw_text)
    dep_time = _extract_time(raw_text)
    dep_city, arr_city = _extract_departure_arrival(raw_text)

    departure_dt = dep_date
    if dep_date and dep_time:
        departure_dt = dep_date.replace(hour=dep_time[0], minute=dep_time[1])

    return OCRResult(
        passenger_name=passenger_name,
        flight_number=flight_number,
        departure_city=dep_city,
        arrival_city=arr_city,
        departure_datetime=departure_dt,
        pnr=pnr,
    )


async def extract_receipt_info(image_bytes: bytes) -> ReceiptOCRResult:
    raw_text = _simulate_receipt_ocr(image_bytes)

    store_name = None
    lines = [ln.strip() for ln in raw_text.strip().splitlines() if ln.strip()]
    if lines:
        store_name = lines[0]

    item_name = None
    item_pat = re.compile(r"ITEM\s*:\s*(.+)", re.IGNORECASE)
    m = item_pat.search(raw_text)
    if m:
        item_name = m.group(1).strip()

    price_cents = None
    pm = _PRICE_RE.search(raw_text)
    if pm:
        price_str = pm.group(1).replace(",", "")
        try:
            price_cents = int(round(float(price_str) * 100))
        except ValueError:
            pass

    purchase_date = None
    dt = _extract_date(raw_text)
    if dt:
        purchase_date = dt.date()

    return ReceiptOCRResult(
        store_name=store_name,
        item_name=item_name,
        price_cents=price_cents,
        purchase_date=purchase_date,
    )
