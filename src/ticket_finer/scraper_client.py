from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
import uuid

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from ticket_finer.config import RouteConfig, Settings
from ticket_finer.models import FlightOffer


class ScrapingClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def search_offers(self, route: RouteConfig) -> list[FlightOffer]:
        if route.site == "generic" and not route.search_url:
            raise ValueError(
                f"Route {route.origin}->{route.destination} is missing search_url for scraping"
            )

        page_text, carriers, booking_url = self._fetch_page_text(route)
        prices = self._extract_prices(page_text, route)

        offers: list[FlightOffer] = []
        for index, price in enumerate(prices[: route.max_offers]):
            offers.append(
                FlightOffer(
                    provider="scraping",
                    source_site=route.site,
                    origin=route.origin,
                    destination=route.destination,
                    departure_date=route.departure_date,
                    return_date=route.return_date,
                    price_total=price,
                    currency=route.currency_code,
                    raw_id=f"{uuid.uuid4()}-{index}",
                    last_ticketing_date=None,
                    carrier_codes=",".join(carriers),
                    stops=0,
                    booking_url=booking_url,
                )
            )

        return offers

    def _fetch_page_text(self, route: RouteConfig) -> tuple[str, list[str], str]:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=self.settings.scraping_headless)
            page = browser.new_page(locale="pt-BR")

            if route.site == "google_flights":
                self._open_google_flights(page, route)
            elif route.site == "skyscanner":
                self._open_skyscanner(page, route)
            elif route.site == "kayak":
                self._open_kayak(page, route)
            elif route.site == "decolar":
                self._open_decolar(page, route)
            elif route.site == "viajanet":
                self._open_viajanet(page, route)
            else:
                search_url = route.search_url.format(
                    origin=route.origin,
                    destination=route.destination,
                    departure_date=route.departure_date,
                    return_date=route.return_date or "",
                    adults=route.adults,
                    currency_code=route.currency_code,
                )
                page.goto(
                    search_url,
                    wait_until="domcontentloaded",
                    timeout=self.settings.scraping_timeout_ms,
                )

            try:
                page.wait_for_load_state(
                    "networkidle",
                    timeout=min(self.settings.scraping_timeout_ms, 15000),
                )
            except PlaywrightTimeoutError:
                pass

            if route.wait_selector:
                page.wait_for_selector(route.wait_selector, timeout=self.settings.scraping_timeout_ms)

            body_text = page.locator("body").inner_text()
            if route.price_selector:
                selected_text = " ".join(page.locator(route.price_selector).all_inner_texts())
                if selected_text.strip():
                    body_text = selected_text

            carriers: list[str] = []
            if route.carrier_selector:
                carriers = [
                    item.strip()
                    for item in page.locator(route.carrier_selector).all_inner_texts()
                    if item.strip()
                ]

            current_url = page.url
            browser.close()
            return body_text, sorted(set(carriers)), current_url

    def _open_google_flights(self, page, route: RouteConfig) -> None:
        currency = route.currency_code.upper()
        page.goto(
            f"https://www.google.com/travel/flights?hl=pt-BR&curr={currency}",
            wait_until="domcontentloaded",
            timeout=self.settings.scraping_timeout_ms,
        )
        self._dismiss_google_dialogs(page)
        self._safe_click_first(page, ["text=Ida e volta", "text=Round trip"])
        if route.return_date is None:
            self._safe_click_first(page, ["text=Somente ida", "text=One way"])

        self._safe_fill_first(
            page,
            ['input[aria-label="Where from?"]', 'input[placeholder="Where from?"]'],
            route.origin,
        )
        page.keyboard.press("Enter")
        self._safe_fill_first(
            page,
            ['input[aria-label="Where to?"]', 'input[placeholder="Where to?"]'],
            route.destination,
        )
        page.keyboard.press("Enter")

        self._safe_fill_first(
            page,
            ['input[aria-label="Departure"]', 'input[placeholder="Departure"]'],
            route.departure_date,
            clear=True,
        )
        if route.return_date:
            self._safe_fill_first(
                page,
                ['input[aria-label="Return"]', 'input[placeholder="Return"]'],
                route.return_date,
                clear=True,
            )

        self._safe_click_first(page, ["button:has-text('Pesquisar')", "button:has-text('Search')"])

    def _open_skyscanner(self, page, route: RouteConfig) -> None:
        market = "br"
        locale = "pt-BR"
        currency = route.currency_code.upper()
        page.goto(
            f"https://www.skyscanner.com.br/transporte/voos/?locale={locale}&currency={currency}&market={market}",
            wait_until="domcontentloaded",
            timeout=self.settings.scraping_timeout_ms,
        )
        self._dismiss_skyscanner_dialogs(page)

        if route.return_date is None:
            self._safe_click_first(page, ["text=Só ida", "text=One way"])

        self._safe_fill_first(
            page,
            ['input[placeholder*="Origem"]', 'input[aria-label*="From"]', 'input[placeholder*="From"]'],
            route.origin,
        )
        page.keyboard.press("Enter")
        self._safe_fill_first(
            page,
            ['input[placeholder*="Destino"]', 'input[aria-label*="To"]', 'input[placeholder*="To"]'],
            route.destination,
        )
        page.keyboard.press("Enter")

        self._safe_fill_first(
            page,
            ['input[placeholder*="Partida"]', 'input[aria-label*="Depart"]'],
            route.departure_date,
            clear=True,
        )
        if route.return_date:
            self._safe_fill_first(
                page,
                ['input[placeholder*="Volta"]', 'input[aria-label*="Return"]'],
                route.return_date,
                clear=True,
            )

        self._safe_click_first(page, ["button:has-text('Buscar')", "button:has-text('Search')"])

    def _dismiss_google_dialogs(self, page) -> None:
        self._safe_click_first(
            page,
            ["button:has-text('Aceitar tudo')", "button:has-text('Accept all')", "button:has-text('I agree')"],
        )

    def _dismiss_skyscanner_dialogs(self, page) -> None:
        self._safe_click_first(
            page,
            ["button:has-text('Aceitar')", "button:has-text('Accept')", "button:has-text('Concordo')"],
        )

    def _open_kayak(self, page, route: RouteConfig) -> None:
        search_url = (
            f"https://www.kayak.com.br/flights/{route.origin}-{route.destination}/"
            f"{route.departure_date}/{route.return_date or route.departure_date}"
            f"?sort=bestflight_a"
        )
        page.goto(
            search_url,
            wait_until="domcontentloaded",
            timeout=self.settings.scraping_timeout_ms,
        )
        self._safe_click_first(page, ["button:has-text('Aceitar')", "button:has-text('Accept')"])

    def _open_decolar(self, page, route: RouteConfig) -> None:
        page.goto(
            "https://www.decolar.com/shop/flights/search",
            wait_until="domcontentloaded",
            timeout=self.settings.scraping_timeout_ms,
        )
        self._safe_click_first(page, ["button:has-text('Aceitar')", "button:has-text('Entendi')"])
        self._safe_fill_first(
            page,
            ['input[placeholder*="Origem"]', 'input[aria-label*="Origem"]'],
            route.origin,
        )
        page.keyboard.press("Enter")
        self._safe_fill_first(
            page,
            ['input[placeholder*="Destino"]', 'input[aria-label*="Destino"]'],
            route.destination,
        )
        page.keyboard.press("Enter")
        self._safe_fill_first(
            page,
            ['input[placeholder*="Ida"]', 'input[aria-label*="Ida"]'],
            route.departure_date,
            clear=True,
        )
        if route.return_date:
            self._safe_fill_first(
                page,
                ['input[placeholder*="Volta"]', 'input[aria-label*="Volta"]'],
                route.return_date,
                clear=True,
            )
        self._safe_click_first(page, ["button:has-text('Buscar')", "button:has-text('Pesquisar')"])

    def _open_viajanet(self, page, route: RouteConfig) -> None:
        page.goto(
            "https://www.viajanet.com.br/",
            wait_until="domcontentloaded",
            timeout=self.settings.scraping_timeout_ms,
        )
        self._safe_click_first(page, ["button:has-text('Aceitar')", "button:has-text('Concordo')"])
        self._safe_fill_first(
            page,
            ['input[placeholder*="Origem"]', 'input[aria-label*="Origem"]'],
            route.origin,
        )
        page.keyboard.press("Enter")
        self._safe_fill_first(
            page,
            ['input[placeholder*="Destino"]', 'input[aria-label*="Destino"]'],
            route.destination,
        )
        page.keyboard.press("Enter")
        self._safe_fill_first(
            page,
            ['input[placeholder*="Ida"]', 'input[aria-label*="Ida"]'],
            route.departure_date,
            clear=True,
        )
        if route.return_date:
            self._safe_fill_first(
                page,
                ['input[placeholder*="Volta"]', 'input[aria-label*="Volta"]'],
                route.return_date,
                clear=True,
            )
        self._safe_click_first(page, ["button:has-text('Buscar')", "button:has-text('Pesquisar')"])

    def _safe_click_first(self, page, selectors: list[str]) -> bool:
        for selector in selectors:
            locator = page.locator(selector).first
            try:
                locator.wait_for(timeout=3000)
                locator.click()
                return True
            except PlaywrightTimeoutError:
                continue
            except Exception:
                continue
        return False

    def _safe_fill_first(self, page, selectors: list[str], value: str, clear: bool = False) -> bool:
        for selector in selectors:
            locator = page.locator(selector).first
            try:
                locator.wait_for(timeout=3000)
                locator.click()
                if clear:
                    locator.fill("")
                locator.fill(value)
                return True
            except PlaywrightTimeoutError:
                continue
            except Exception:
                continue
        return False

    def _extract_prices(self, page_text: str, route: RouteConfig) -> list[float]:
        pattern = route.price_regex or self._default_price_regex(route.currency_code)
        matches = re.findall(pattern, page_text)

        values: list[float] = []
        for match in matches:
            value = match if isinstance(match, str) else next((part for part in match if part), "")
            normalized = self._parse_price(value)
            if normalized is not None:
                values.append(normalized)

        return sorted(set(values))

    def _default_price_regex(self, currency_code: str) -> str:
        if currency_code == "BRL":
            return r"R\$\s?([0-9\.\,]+)"
        if currency_code == "USD":
            return r"US?\$\s?([0-9\.\,]+)"
        if currency_code == "EUR":
            return r"EUR\s?([0-9\.\,]+)|€\s?([0-9\.\,]+)"
        return r"([0-9]{2,}[0-9\.\,]*)"

    def _parse_price(self, raw_value: str) -> float | None:
        cleaned = raw_value.strip().replace("\u00a0", "").replace(" ", "")

        if "," in cleaned and "." in cleaned:
            if cleaned.rfind(",") > cleaned.rfind("."):
                cleaned = cleaned.replace(".", "").replace(",", ".")
            else:
                cleaned = cleaned.replace(",", "")
        elif "." in cleaned:
            dot_parts = cleaned.split(".")
            if len(dot_parts) > 1 and all(part.isdigit() for part in dot_parts):
                last_group = dot_parts[-1]
                if len(last_group) == 3:
                    cleaned = "".join(dot_parts)
        elif "," in cleaned:
            comma_parts = cleaned.split(",")
            if len(comma_parts) > 1 and all(part.isdigit() for part in comma_parts):
                last_group = comma_parts[-1]
                if len(last_group) == 3:
                    cleaned = "".join(comma_parts)
                else:
                    cleaned = cleaned.replace(",", ".")

        try:
            return float(Decimal(cleaned))
        except (InvalidOperation, ValueError):
            return None
