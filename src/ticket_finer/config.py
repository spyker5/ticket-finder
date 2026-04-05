from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os

import yaml
from dotenv import load_dotenv


@dataclass(frozen=True)
class RouteConfig:
    origin: str
    destination: str
    departure_date: str
    site: str = "generic"
    return_date: str | None = None
    adults: int = 1
    currency_code: str = "BRL"
    max_offers: int = 10
    search_url: str | None = None
    wait_selector: str | None = None
    price_selector: str | None = None
    price_regex: str | None = None
    carrier_selector: str | None = None


@dataclass(frozen=True)
class Settings:
    flight_provider: str
    database_url: str
    scraping_headless: bool
    scraping_timeout_ms: int


def load_settings(env_file: str | Path = ".env") -> Settings:
    load_dotenv(env_file)

    flight_provider = os.getenv("FLIGHT_PROVIDER", "scraping").strip() or "scraping"
    database_url = os.getenv("DATABASE_URL", "sqlite:///data/ticket_finer.db").strip()
    scraping_headless = os.getenv("SCRAPING_HEADLESS", "true").strip().lower() not in {"0", "false", "no"}
    scraping_timeout_ms = int(os.getenv("SCRAPING_TIMEOUT_MS", "45000").strip())

    return Settings(
        flight_provider=flight_provider,
        database_url=database_url,
        scraping_headless=scraping_headless,
        scraping_timeout_ms=scraping_timeout_ms,
    )


def load_routes(config_path: str | Path) -> list[RouteConfig]:
    path = Path(config_path)
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    routes_data = payload.get("routes", [])

    routes: list[RouteConfig] = []
    for item in routes_data:
        routes.append(
            RouteConfig(
                origin=str(item["origin"]).upper(),
                destination=str(item["destination"]).upper(),
                departure_date=str(item["departure_date"]),
                site=str(item.get("site", "generic")).strip().lower(),
                return_date=str(item.get("return_date")) if item.get("return_date") else None,
                adults=int(item.get("adults", 1)),
                currency_code=str(item.get("currency_code", "BRL")).upper(),
                max_offers=int(item.get("max_offers", 10)),
                search_url=str(item.get("search_url")).strip() if item.get("search_url") else None,
                wait_selector=str(item.get("wait_selector")).strip() if item.get("wait_selector") else None,
                price_selector=str(item.get("price_selector")).strip() if item.get("price_selector") else None,
                price_regex=str(item.get("price_regex")).strip() if item.get("price_regex") else None,
                carrier_selector=str(item.get("carrier_selector")).strip() if item.get("carrier_selector") else None,
            )
        )

    return routes
