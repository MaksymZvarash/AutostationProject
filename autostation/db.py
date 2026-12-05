from __future__ import annotations

import sqlite3
import shutil
from pathlib import Path
from contextlib import contextmanager
from typing import Iterator

SCHEMA_VERSION = 2

TABLE_STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS Routes (
        route_id INTEGER PRIMARY KEY AUTOINCREMENT,
        route_code VARCHAR(20) NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS RouteStops (
        stop_id INTEGER PRIMARY KEY AUTOINCREMENT,
        route_id INTEGER NOT NULL,
        stop_order INTEGER NOT NULL CHECK (stop_order >= 1),
        settlement_name VARCHAR(100) NOT NULL,
        offset_minutes INTEGER NOT NULL CHECK (offset_minutes >= 0),
        fare_from_previous NUMERIC(10,2) NOT NULL CHECK (fare_from_previous >= 0),
        FOREIGN KEY (route_id) REFERENCES Routes(route_id)
            ON UPDATE CASCADE ON DELETE CASCADE,
        UNIQUE (route_id, stop_order),
        UNIQUE (route_id, settlement_name)
    )""",
    """CREATE TABLE IF NOT EXISTS Schedules (
        schedule_id INTEGER PRIMARY KEY AUTOINCREMENT,
        route_id INTEGER NOT NULL,
        departure_time TEXT NOT NULL,
        weekdays_mask INTEGER NOT NULL CHECK (weekdays_mask BETWEEN 1 AND 127),
        total_seats INTEGER NOT NULL CHECK (total_seats > 0),
        is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
        valid_from TEXT,
        valid_until TEXT,
        FOREIGN KEY (route_id) REFERENCES Routes(route_id)
            ON UPDATE CASCADE ON DELETE RESTRICT,
        CHECK (valid_from IS NULL OR valid_until IS NULL OR valid_from <= valid_until)
    )""",
    """CREATE TABLE IF NOT EXISTS Trips (
        trip_id INTEGER PRIMARY KEY AUTOINCREMENT,
        schedule_id INTEGER NOT NULL,
        service_date TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (schedule_id) REFERENCES Schedules(schedule_id)
            ON UPDATE CASCADE ON DELETE RESTRICT,
        UNIQUE (schedule_id, service_date)
    )""",
    """CREATE TABLE IF NOT EXISTS Tickets (
        ticket_id INTEGER PRIMARY KEY AUTOINCREMENT,
        trip_id INTEGER NOT NULL,
        passenger_full_name VARCHAR(150) NOT NULL,
        passenger_phone VARCHAR(20),
        seat_number INTEGER NOT NULL CHECK (seat_number > 0),
        boarding_stop_id INTEGER NOT NULL,
        alighting_stop_id INTEGER NOT NULL,
        purchase_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        price_at_purchase NUMERIC(10,2) NOT NULL CHECK (price_at_purchase >= 0),
        FOREIGN KEY (trip_id) REFERENCES Trips(trip_id)
            ON UPDATE CASCADE ON DELETE RESTRICT,
        FOREIGN KEY (boarding_stop_id) REFERENCES RouteStops(stop_id)
            ON UPDATE CASCADE ON DELETE RESTRICT,
        FOREIGN KEY (alighting_stop_id) REFERENCES RouteStops(stop_id)
            ON UPDATE CASCADE ON DELETE RESTRICT
    )""",
]

INDEX_STATEMENTS = [
    "CREATE INDEX IF NOT EXISTS idx_route_stops_route_order ON RouteStops(route_id, stop_order)",
    "CREATE INDEX IF NOT EXISTS idx_schedules_route ON Schedules(route_id, is_active)",
    "CREATE INDEX IF NOT EXISTS idx_trips_schedule_date ON Trips(schedule_id, service_date)",
    "CREATE INDEX IF NOT EXISTS idx_tickets_trip_seat ON Tickets(trip_id, seat_number)",
    "CREATE INDEX IF NOT EXISTS idx_tickets_boarding ON Tickets(boarding_stop_id)",
    "CREATE INDEX IF NOT EXISTS idx_tickets_alighting ON Tickets(alighting_stop_id)",
]

TRIGGER_STATEMENTS = [
    """CREATE TRIGGER IF NOT EXISTS trg_ticket_validate_segment_insert
    BEFORE INSERT ON Tickets
    BEGIN
        SELECT CASE WHEN NOT EXISTS (
            SELECT 1
            FROM Trips t
            JOIN Schedules s ON s.schedule_id = t.schedule_id
            JOIN RouteStops b ON b.stop_id = NEW.boarding_stop_id AND b.route_id = s.route_id
            JOIN RouteStops a ON a.stop_id = NEW.alighting_stop_id AND a.route_id = s.route_id
            WHERE t.trip_id = NEW.trip_id AND b.stop_order < a.stop_order
        ) THEN RAISE(ABORT, 'INVALID_TICKET_SEGMENT') END;
        SELECT CASE WHEN EXISTS (
            SELECT 1
            FROM Tickets old
            JOIN RouteStops old_b ON old_b.stop_id = old.boarding_stop_id
            JOIN RouteStops old_a ON old_a.stop_id = old.alighting_stop_id
            JOIN Trips t ON t.trip_id = old.trip_id
            JOIN Schedules s ON s.schedule_id = t.schedule_id
            JOIN RouteStops new_b ON new_b.stop_id = NEW.boarding_stop_id
            JOIN RouteStops new_a ON new_a.stop_id = NEW.alighting_stop_id
            WHERE old.trip_id = NEW.trip_id
              AND old.seat_number = NEW.seat_number
              AND old_b.stop_order < new_a.stop_order
              AND new_b.stop_order < old_a.stop_order
        ) THEN RAISE(ABORT, 'SEAT_SEGMENT_CONFLICT') END;
    END""",
    """CREATE TRIGGER IF NOT EXISTS trg_ticket_validate_segment_update
    BEFORE UPDATE OF trip_id, seat_number, boarding_stop_id, alighting_stop_id ON Tickets
    BEGIN
        SELECT CASE WHEN NOT EXISTS (
            SELECT 1
            FROM Trips t
            JOIN Schedules s ON s.schedule_id = t.schedule_id
            JOIN RouteStops b ON b.stop_id = NEW.boarding_stop_id AND b.route_id = s.route_id
            JOIN RouteStops a ON a.stop_id = NEW.alighting_stop_id AND a.route_id = s.route_id
            WHERE t.trip_id = NEW.trip_id AND b.stop_order < a.stop_order
        ) THEN RAISE(ABORT, 'INVALID_TICKET_SEGMENT') END;
        SELECT CASE WHEN EXISTS (
            SELECT 1
            FROM Tickets old
            JOIN RouteStops old_b ON old_b.stop_id = old.boarding_stop_id
            JOIN RouteStops old_a ON old_a.stop_id = old.alighting_stop_id
            JOIN RouteStops new_b ON new_b.stop_id = NEW.boarding_stop_id
            JOIN RouteStops new_a ON new_a.stop_id = NEW.alighting_stop_id
            WHERE old.trip_id = NEW.trip_id
              AND old.ticket_id <> NEW.ticket_id
              AND old.seat_number = NEW.seat_number
              AND old_b.stop_order < new_a.stop_order
              AND new_b.stop_order < old_a.stop_order
        ) THEN RAISE(ABORT, 'SEAT_SEGMENT_CONFLICT') END;
    END""",
]

SCHEMA_SQL = "\n".join(TABLE_STATEMENTS + INDEX_STATEMENTS + TRIGGER_STATEMENTS)


class Database:

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def initialize(self) -> None:
        con = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys = OFF")
            version = int(con.execute("PRAGMA user_version").fetchone()[0])
            tables = {
                row[0] for row in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "Routes" not in tables:
                self._create_schema(con)
                con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            elif version < SCHEMA_VERSION:
                columns = {
                    row[1] for row in con.execute("PRAGMA table_info(Trips)").fetchall()
                }
                if "departure_at" in columns:
                    backup_path = self.path.with_name(self.path.stem + "_backup_before_v2" + self.path.suffix)
                    if self.path.exists() and not backup_path.exists():
                        shutil.copy2(self.path, backup_path)
                    self._migrate_v1_to_v2(con)
                else:
                    raise RuntimeError(
                        "Виявлено невідому версію бази даних. Зробіть резервну копію та зверніться до адміністратора."
                    )
            else:
                self._create_schema(con)
            con.execute("PRAGMA foreign_keys = ON")
            fk_errors = con.execute("PRAGMA foreign_key_check").fetchall()
            if fk_errors:
                raise RuntimeError("Перевірка зовнішніх ключів бази даних виявила помилки.")
        finally:
            con.close()

    @staticmethod
    def _create_schema(con: sqlite3.Connection) -> None:
        for statement in TABLE_STATEMENTS + INDEX_STATEMENTS + TRIGGER_STATEMENTS:
            con.execute(statement)

    def _migrate_v1_to_v2(self, con: sqlite3.Connection) -> None:
        """Preserve old routes, dated trips and tickets as one-date schedules."""
        con.execute("BEGIN IMMEDIATE")
        try:
            old_routes = [dict(r) for r in con.execute("SELECT * FROM Routes ORDER BY route_id")]
            old_trips = [dict(r) for r in con.execute("SELECT * FROM Trips ORDER BY trip_id")]
            old_tickets = [dict(r) for r in con.execute("SELECT * FROM Tickets ORDER BY ticket_id")]

            con.execute("DROP INDEX IF EXISTS idx_trips_route_departure")
            con.execute("DROP INDEX IF EXISTS idx_tickets_trip")
            con.execute("ALTER TABLE Tickets RENAME TO legacy_Tickets")
            con.execute("ALTER TABLE Trips RENAME TO legacy_Trips")
            con.execute("ALTER TABLE Routes RENAME TO legacy_Routes")
            self._create_schema(con)

            for route in old_routes:
                con.execute(
                    "INSERT INTO Routes(route_id, route_code) VALUES (?, ?)",
                    (route["route_id"], route["route_code"]),
                )
                con.execute(
                    "INSERT INTO RouteStops(route_id, stop_order, settlement_name, offset_minutes, fare_from_previous) VALUES (?,1,?,0,0)",
                    (route["route_id"], route["departure_point"]),
                )
                con.execute(
                    "INSERT INTO RouteStops(route_id, stop_order, settlement_name, offset_minutes, fare_from_previous) VALUES (?,2,?,1,0)",
                    (route["route_id"], route["destination_point"]),
                )

            route_stop_ids: dict[int, tuple[int, int]] = {}
            for route in old_routes:
                rows = con.execute(
                    "SELECT stop_id FROM RouteStops WHERE route_id=? ORDER BY stop_order",
                    (route["route_id"],),
                ).fetchall()
                route_stop_ids[route["route_id"]] = (int(rows[0][0]), int(rows[1][0]))

            for trip in old_trips:
                departure = datetime_from_iso(trip["departure_at"])
                arrival = datetime_from_iso(trip["arrival_at"])
                duration = max(1, int((arrival - departure).total_seconds() // 60))
                days_mask = 1 << (departure.isoweekday() - 1)
                con.execute(
                    """INSERT INTO Schedules(
                        schedule_id, route_id, departure_time, weekdays_mask,
                        total_seats, is_active, valid_from, valid_until
                    ) VALUES (?, ?, ?, ?, ?, 1, ?, ?)""",
                    (
                        trip["trip_id"], trip["route_id"], departure.strftime("%H:%M"),
                        days_mask, trip["total_seats"], departure.strftime("%Y-%m-%d"),
                        departure.strftime("%Y-%m-%d"),
                    ),
                )
                origin_id, destination_id = route_stop_ids[trip["route_id"]]
                con.execute(
                    "UPDATE RouteStops SET offset_minutes=? WHERE stop_id=?",
                    (duration, destination_id),
                )
                con.execute(
                    "UPDATE RouteStops SET fare_from_previous=? WHERE stop_id=?",
                    (trip["ticket_price"], destination_id),
                )
                con.execute(
                    "INSERT INTO Trips(trip_id, schedule_id, service_date) VALUES (?, ?, ?)",
                    (trip["trip_id"], trip["trip_id"], departure.strftime("%Y-%m-%d")),
                )

            for ticket in old_tickets:
                trip = next(t for t in old_trips if t["trip_id"] == ticket["trip_id"])
                origin_id, destination_id = route_stop_ids[trip["route_id"]]
                con.execute(
                    """INSERT INTO Tickets(
                        ticket_id, trip_id, passenger_full_name, passenger_phone,
                        seat_number, boarding_stop_id, alighting_stop_id,
                        purchase_at, price_at_purchase
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        ticket["ticket_id"], ticket["trip_id"], ticket["passenger_full_name"],
                        ticket["passenger_phone"], ticket["seat_number"], origin_id,
                        destination_id, ticket["purchase_at"], ticket["price_at_purchase"],
                    ),
                )

            con.execute("DROP TABLE legacy_Tickets")
            con.execute("DROP TABLE legacy_Trips")
            con.execute("DROP TABLE legacy_Routes")
            con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            con.commit()
        except Exception:
            con.rollback()
            raise

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        con = self.connect()
        try:
            yield con
        finally:
            con.close()


def datetime_from_iso(value: str):
    from datetime import datetime
    return datetime.strptime(value, "%Y-%m-%d %H:%M")
