from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import threading

from ticket_finer.models import FlightOffer

try:
    import sqlite3
except ModuleNotFoundError:
    sqlite3 = None


_JSON_FILE_LOCK = threading.Lock()


def _strip_prefix(value: str, prefix: str) -> str:
    if value.startswith(prefix):
        return value[len(prefix):]
    return value


def _strip_suffix(value: str, suffix: str) -> str:
    if suffix and value.endswith(suffix):
        return value[: -len(suffix)]
    return value


class Database:
    def __init__(self, database_url: str) -> None:
        if database_url.startswith("sqlite:///") and sqlite3 is not None:
            self.backend = SQLiteDatabase(database_url)
        elif database_url.startswith("sqlite:///") and sqlite3 is None:
            json_url = "json:///" + _strip_suffix(_strip_prefix(database_url, "sqlite:///"), ".db") + ".json"
            self.backend = JSONDatabase(json_url)
        elif database_url.startswith("json:///"):
            self.backend = JSONDatabase(database_url)
        else:
            raise ValueError("Supported database URLs: sqlite:///... or json:///...")

    def insert_offer(self, offer: FlightOffer) -> None:
        self.backend.insert_offer(offer)

    def get_lowest_price(
        self,
        origin: str,
        destination: str,
        departure_date: str,
        return_date: str | None,
    ) -> float | None:
        return self.backend.get_lowest_price(origin, destination, departure_date, return_date)

    def close(self) -> None:
        self.backend.close()

    def list_offers(self) -> list[dict[str, object]]:
        return self.backend.list_offers()


class SQLiteDatabase:
    def __init__(self, database_url: str) -> None:
        self.path = self._resolve_path(database_url, "sqlite:///")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self._create_schema()

    def _resolve_path(self, database_url: str, prefix: str) -> Path:
        return Path(_strip_prefix(database_url, prefix))

    def _create_schema(self) -> None:
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS flight_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider TEXT NOT NULL,
                source_site TEXT,
                origin TEXT NOT NULL,
                destination TEXT NOT NULL,
                departure_date TEXT NOT NULL,
                return_date TEXT,
                price_total REAL NOT NULL,
                currency TEXT NOT NULL,
                raw_id TEXT NOT NULL,
                last_ticketing_date TEXT,
                carrier_codes TEXT NOT NULL,
                stops INTEGER NOT NULL,
                booking_url TEXT,
                captured_at TEXT NOT NULL
            )
            """
        )
        columns = [row[1] for row in self.connection.execute("PRAGMA table_info(flight_observations)").fetchall()]
        if "source_site" not in columns:
            self.connection.execute("ALTER TABLE flight_observations ADD COLUMN source_site TEXT")
        if "booking_url" not in columns:
            self.connection.execute("ALTER TABLE flight_observations ADD COLUMN booking_url TEXT")
        self.connection.commit()

    def insert_offer(self, offer: FlightOffer) -> None:
        payload = asdict(offer)
        payload["captured_at"] = datetime.now(timezone.utc).isoformat()
        self.connection.execute(
            """
            INSERT INTO flight_observations (
                provider,
                source_site,
                origin,
                destination,
                departure_date,
                return_date,
                price_total,
                currency,
                raw_id,
                last_ticketing_date,
                carrier_codes,
                stops,
                booking_url,
                captured_at
            ) VALUES (
                :provider,
                :source_site,
                :origin,
                :destination,
                :departure_date,
                :return_date,
                :price_total,
                :currency,
                :raw_id,
                :last_ticketing_date,
                :carrier_codes,
                :stops,
                :booking_url,
                :captured_at
            )
            """,
            payload,
        )
        self.connection.commit()

    def get_lowest_price(
        self,
        origin: str,
        destination: str,
        departure_date: str,
        return_date: str | None,
    ) -> float | None:
        row = self.connection.execute(
            """
            SELECT MIN(price_total) AS lowest_price
            FROM flight_observations
            WHERE origin = ?
              AND destination = ?
              AND departure_date = ?
              AND COALESCE(return_date, '') = COALESCE(?, '')
            """,
            (origin, destination, departure_date, return_date),
        ).fetchone()

        if row is None or row["lowest_price"] is None:
            return None
        return float(row["lowest_price"])

    def close(self) -> None:
        self.connection.close()

    def list_offers(self) -> list[dict[str, object]]:
        rows = self.connection.execute(
            """
            SELECT
                provider,
                source_site,
                origin,
                destination,
                departure_date,
                return_date,
                price_total,
                currency,
                raw_id,
                last_ticketing_date,
                carrier_codes,
                stops,
                booking_url,
                captured_at
            FROM flight_observations
            ORDER BY captured_at DESC
            """
        ).fetchall()
        return [dict(row) for row in rows]


class JSONDatabase:
    def __init__(self, database_url: str) -> None:
        self.path = Path(_strip_prefix(database_url, "json:///"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            with _JSON_FILE_LOCK:
                self.path.write_text("[]", encoding="utf-8")

    def insert_offer(self, offer: FlightOffer) -> None:
        payload = asdict(offer)
        payload["captured_at"] = datetime.now(timezone.utc).isoformat()
        rows = self._read_rows()
        rows.append(payload)
        self._write_rows(rows)

    def get_lowest_price(
        self,
        origin: str,
        destination: str,
        departure_date: str,
        return_date: str | None,
    ) -> float | None:
        rows = self._read_rows()
        values = [
            float(row["price_total"])
            for row in rows
            if row["origin"] == origin
            and row["destination"] == destination
            and row["departure_date"] == departure_date
            and (row.get("return_date") or None) == return_date
        ]
        return min(values) if values else None

    def _read_rows(self) -> list[dict[str, object]]:
        with _JSON_FILE_LOCK:
            return json.loads(self.path.read_text(encoding="utf-8"))

    def _write_rows(self, rows: list[dict[str, object]]) -> None:
        temp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        content = json.dumps(rows, ensure_ascii=True, indent=2)
        with _JSON_FILE_LOCK:
            temp_path.write_text(content, encoding="utf-8")
            temp_path.replace(self.path)

    def close(self) -> None:
        return None

    def list_offers(self) -> list[dict[str, object]]:
        rows = self._read_rows()
        rows.sort(key=lambda row: str(row.get("captured_at", "")), reverse=True)
        return rows
