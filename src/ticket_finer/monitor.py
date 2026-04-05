from __future__ import annotations

from dataclasses import dataclass

from ticket_finer.config import RouteConfig, Settings
from ticket_finer.database import Database
from ticket_finer.models import FlightOffer
from ticket_finer.scraper_client import ScrapingClient


@dataclass(frozen=True)
class MonitorResult:
    route: RouteConfig
    cheapest_offer: FlightOffer | None
    previous_lowest: float | None
    is_new_lowest: bool


class PriceMonitor:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        if settings.flight_provider != "scraping":
            raise ValueError(f"Unsupported flight provider: {settings.flight_provider}")
        self.client = ScrapingClient(settings)
        self.database = Database(settings.database_url)

    def check_route(self, route: RouteConfig) -> MonitorResult:
        previous_lowest = self.database.get_lowest_price(
            origin=route.origin,
            destination=route.destination,
            departure_date=route.departure_date,
            return_date=route.return_date,
        )

        offers = self.client.search_offers(route)
        if not offers:
            return MonitorResult(
                route=route,
                cheapest_offer=None,
                previous_lowest=previous_lowest,
                is_new_lowest=False,
            )

        cheapest_offer = min(offers, key=lambda offer: offer.price_total)
        for offer in offers:
            self.database.insert_offer(offer)

        is_new_lowest = previous_lowest is None or cheapest_offer.price_total < previous_lowest

        return MonitorResult(
            route=route,
            cheapest_offer=cheapest_offer,
            previous_lowest=previous_lowest,
            is_new_lowest=is_new_lowest,
        )

    def close(self) -> None:
        self.database.close()
