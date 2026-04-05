from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FlightOffer:
    provider: str
    source_site: str
    origin: str
    destination: str
    departure_date: str
    return_date: str | None
    price_total: float
    currency: str
    raw_id: str
    last_ticketing_date: str | None
    carrier_codes: str
    stops: int
    booking_url: str | None = None
