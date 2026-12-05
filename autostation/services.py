from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from .db import Database


class AppError(Exception):
    """Базовий клас помилок, який може відображаться користувачу."""


class ValidationError(AppError):
    pass


class NotFoundError(AppError):
    pass


class ConflictError(AppError):
    pass


class DependencyError(AppError):
    pass


WEEKDAY_NAMES = {1: "Пн", 2: "Вт", 3: "Ср", 4: "Чт", 5: "Пт", 6: "Сб", 7: "Нд"}


def _required_text(value: str, field_name: str, max_length: int) -> str:
    result = (value or "").strip()
    if not result:
        raise ValidationError(f"Поле «{field_name}» обов'язкове.")
    if len(result) > max_length:
        raise ValidationError(f"Поле «{field_name}» не може містити більше {max_length} символів.")
    return result


def _parse_date(value: str) -> str:
    raw = (value or "").strip()
    try:
        parsed = datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValidationError("Дата має формат РРРР-ММ-ДД, наприклад 2026-11-22.") from exc
    return parsed.isoformat()


def _parse_time(value: str, field_name: str = "Час відправлення") -> str:
    raw = (value or "").strip()
    try:
        parsed = datetime.strptime(raw, "%H:%M").time()
    except ValueError as exc:
        raise ValidationError(f"Поле «{field_name}» має формат ГГ:ХХ, наприклад 08:30.") from exc
    return parsed.strftime("%H:%M")


def _parse_price(value: Any) -> Decimal:
    try:
        price = Decimal(str(value).replace(",", ".").strip())
    except (InvalidOperation, ValueError, AttributeError) as exc:
        raise ValidationError("Вартість квитка повинна бути числом.") from exc
    if not price.is_finite() or price < 0:
        raise ValidationError("Вартість квитка не може бути від'ємною.")
    if price.as_tuple().exponent < -2:
        raise ValidationError("Вартість квитка може містити не більше двох знаків після коми.")
    if price > Decimal("99999999.99"):
        raise ValidationError("Вартість квитка перевищує допустиме значення.")
    return price.quantize(Decimal("0.01"))


def _positive_int(value: Any, field_name: str) -> int:
    try:
        number = int(str(value).strip())
    except (ValueError, TypeError) as exc:
        raise ValidationError(f"Поле «{field_name}» повинно бути цілим числом.") from exc
    if number <= 0:
        raise ValidationError(f"Поле «{field_name}» повинно бути більшим за нуль.")
    return number


def _nonnegative_int(value: Any, field_name: str) -> int:
    try:
        number = int(str(value).strip())
    except (ValueError, TypeError) as exc:
        raise ValidationError(f"Поле «{field_name}» повинно бути цілим числом.") from exc
    if number < 0:
        raise ValidationError(f"Поле «{field_name}» не може бути від'ємним.")
    return number


def weekdays_to_mask(weekdays: Iterable[int]) -> int:
    days = set()
    for day in weekdays:
        try:
            parsed = int(day)
        except (ValueError, TypeError) as exc:
            raise ValidationError("Дні роботи розкладу задані некоректно.") from exc
        if parsed < 1 or parsed > 7:
            raise ValidationError("День тижня повинен бути в діапазоні від 1 до 7.")
        days.add(parsed)
    if not days:
        raise ValidationError("Оберіть хоча б один день роботи рейсу.")
    return sum(1 << (day - 1) for day in days)


def mask_to_weekdays(mask: int) -> list[int]:
    return [day for day in range(1, 8) if mask & (1 << (day - 1))]


def format_weekdays(mask: int) -> str:
    return ", ".join(WEEKDAY_NAMES[d] for d in mask_to_weekdays(mask))


def _normalize_stops(stops: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(stops, start=1):
        name = _required_text(str(item.get("settlement_name", "")), f"Назва зупинки №{index}", 100)
        folded = name.casefold()
        if folded in seen:
            raise ValidationError(f"Населений пункт «{name}» повторюється в маршруті.")
        seen.add(folded)
        offset = _nonnegative_int(item.get("offset_minutes", 0), f"Хвилини від початку для «{name}»")
        fare = _parse_price(item.get("fare_from_previous", 0))
        result.append({
            "settlement_name": name,
            "offset_minutes": offset,
            "fare_from_previous": fare,
        })
    if len(result) < 2:
        raise ValidationError("Маршрут повинен містити щонайменше початкову та кінцеву зупинки.")
    if result[0]["offset_minutes"] != 0:
        raise ValidationError("Для першої зупинки кількість хвилин від початку має дорівнювати 0.")
    if result[0]["fare_from_previous"] != Decimal("0.00"):
        raise ValidationError("Для першої зупинки тариф від попередньої зупинки має дорівнювати 0.")
    previous = -1
    for stop in result:
        if stop["offset_minutes"] <= previous:
            raise ValidationError("Часові відхилення зупинок повинні строго зростати.")
        previous = stop["offset_minutes"]
    return result


def parse_stops_text(text: str) -> list[dict[str, Any]]:
    stops: list[dict[str, Any]] = []
    for line_number, raw_line in enumerate((text or "").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 3:
            raise ValidationError(
                f"Рядок {line_number}: використовуйте формат Населений пункт | хвилини | тариф, наприклад Чернівці | 0 | 0."
            )
        stops.append({
            "settlement_name": parts[0],
            "offset_minutes": parts[1],
            "fare_from_previous": parts[2],
        })
    return _normalize_stops(stops)


def format_stops_text(stops: Iterable[dict[str, Any]]) -> str:
    return "\n".join(
        f"{item['settlement_name']} | {item['offset_minutes']} | {item['fare_from_previous']:.2f}"
        for item in stops
    )


class RouteService:
    def __init__(self, database: Database):
        self.db = database

    def list_routes(self) -> list[dict[str, Any]]:
        with self.db.connection() as con:
            rows = con.execute(
                """SELECT r.route_id, r.route_code,
                          MIN(CASE WHEN rs.stop_order=1 THEN rs.settlement_name END) AS departure_point,
                          MAX(CASE WHEN rs.stop_order=(SELECT MAX(x.stop_order) FROM RouteStops x WHERE x.route_id=r.route_id)
                                   THEN rs.settlement_name END) AS destination_point,
                          COUNT(rs.stop_id) AS stops_count
                   FROM Routes r LEFT JOIN RouteStops rs ON rs.route_id=r.route_id
                   GROUP BY r.route_id ORDER BY r.route_code"""
            ).fetchall()
            return [dict(row) for row in rows]

    def get_route(self, route_id: int) -> dict[str, Any]:
        with self.db.connection() as con:
            route = con.execute("SELECT * FROM Routes WHERE route_id=?", (route_id,)).fetchone()
            if route is None:
                raise NotFoundError("Маршрут не знайдено.")
            result = dict(route)
            result["stops"] = [dict(row) for row in con.execute(
                "SELECT * FROM RouteStops WHERE route_id=? ORDER BY stop_order", (route_id,)
            )]
            if result["stops"]:
                result["departure_point"] = result["stops"][0]["settlement_name"]
                result["destination_point"] = result["stops"][-1]["settlement_name"]
            return result

    def get_stops(self, route_id: int) -> list[dict[str, Any]]:
        with self.db.connection() as con:
            return [dict(row) for row in con.execute(
                "SELECT * FROM RouteStops WHERE route_id=? ORDER BY stop_order", (route_id,)
            )]

    def add_route(self, route_code: str, stops: Iterable[dict[str, Any]]) -> int:
        code = _required_text(route_code, "Код маршруту", 20).upper()
        normalized = _normalize_stops(stops)
        try:
            with self.db.connection() as con:
                cursor = con.execute("INSERT INTO Routes(route_code) VALUES (?)", (code,))
                route_id = int(cursor.lastrowid)
                self._insert_stops(con, route_id, normalized)
                return route_id
        except sqlite3.IntegrityError as exc:
            if "Routes.route_code" in str(exc) or "UNIQUE constraint failed" in str(exc):
                raise ConflictError("Маршрут із таким кодом уже існує.") from exc
            raise ValidationError("Не вдалося зберегти маршрут. Перевірте введені дані.") from exc

    @staticmethod
    def _insert_stops(con: sqlite3.Connection, route_id: int, stops: list[dict[str, Any]]) -> None:
        con.executemany(
            """INSERT INTO RouteStops(route_id, stop_order, settlement_name, offset_minutes, fare_from_previous)
               VALUES (?, ?, ?, ?, ?)""",
            [
                (route_id, index, item["settlement_name"], item["offset_minutes"], str(item["fare_from_previous"]))
                for index, item in enumerate(stops, start=1)
            ],
        )

    def update_route(self, route_id: int, route_code: str, stops: Iterable[dict[str, Any]]) -> None:
        code = _required_text(route_code, "Код маршруту", 20).upper()
        normalized = _normalize_stops(stops)
        try:
            with self.db.connection() as con:
                route = con.execute("SELECT 1 FROM Routes WHERE route_id=?", (route_id,)).fetchone()
                if route is None:
                    raise NotFoundError("Маршрут не знайдено.")
                sold_ticket = con.execute(
                    """SELECT 1 FROM Tickets k JOIN Trips t ON t.trip_id=k.trip_id
                       JOIN Schedules s ON s.schedule_id=t.schedule_id
                       WHERE s.route_id=? LIMIT 1""", (route_id,)
                ).fetchone()
                if sold_ticket:
                    raise DependencyError("Не можна змінювати зупинки маршруту, за яким уже продано квитки. Це може змінити історію продажів.")
                con.execute("DELETE FROM Trips WHERE schedule_id IN (SELECT schedule_id FROM Schedules WHERE route_id=?)", (route_id,))
                con.execute("UPDATE Routes SET route_code=? WHERE route_id=?", (code, route_id))
                con.execute("DELETE FROM RouteStops WHERE route_id=?", (route_id,))
                self._insert_stops(con, route_id, normalized)
        except sqlite3.IntegrityError as exc:
            raise ConflictError("Маршрут із таким кодом уже існує або дані суперечать обмеженням.") from exc

    def delete_route(self, route_id: int) -> None:
        try:
            with self.db.connection() as con:
                cursor = con.execute("DELETE FROM Routes WHERE route_id=?", (route_id,))
                if cursor.rowcount == 0:
                    raise NotFoundError("Маршрут не знайдено.")
        except sqlite3.IntegrityError as exc:
            raise DependencyError("Неможливо видалити маршрут, оскільки для нього вже створено розклад або рейси.") from exc


class ScheduleService:
    def __init__(self, database: Database):
        self.db = database

    def list_schedules(self) -> list[dict[str, Any]]:
        with self.db.connection() as con:
            rows = con.execute(
                """SELECT s.*, r.route_code,
                          (SELECT settlement_name FROM RouteStops WHERE route_id=r.route_id ORDER BY stop_order LIMIT 1) AS departure_point,
                          (SELECT settlement_name FROM RouteStops WHERE route_id=r.route_id ORDER BY stop_order DESC LIMIT 1) AS destination_point
                   FROM Schedules s JOIN Routes r ON r.route_id=s.route_id
                   ORDER BY r.route_code, s.departure_time"""
            ).fetchall()
            result = [dict(row) for row in rows]
            for item in result:
                item["weekdays_text"] = format_weekdays(item["weekdays_mask"])
            return result

    def get_schedule(self, schedule_id: int) -> dict[str, Any]:
        with self.db.connection() as con:
            row = con.execute("SELECT * FROM Schedules WHERE schedule_id=?", (schedule_id,)).fetchone()
            if row is None:
                raise NotFoundError("Запис розкладу не знайдено.")
            return dict(row)

    def add_schedule(self, route_id: int, departure_time: str, weekdays: Iterable[int], total_seats: Any) -> int:
        time_value = _parse_time(departure_time)
        mask = weekdays_to_mask(weekdays)
        seats = _positive_int(total_seats, "Кількість місць")
        with self.db.connection() as con:
            if con.execute("SELECT 1 FROM Routes WHERE route_id=?", (route_id,)).fetchone() is None:
                raise NotFoundError("Обраний маршрут не знайдено.")
            if con.execute("SELECT COUNT(*) FROM RouteStops WHERE route_id=?", (route_id,)).fetchone()[0] < 2:
                raise ValidationError("Спочатку додайте до маршруту початкову та кінцеву зупинки.")
            try:
                cursor = con.execute(
                    "INSERT INTO Schedules(route_id, departure_time, weekdays_mask, total_seats) VALUES (?, ?, ?, ?)",
                    (route_id, time_value, mask, seats),
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError("Не вдалося створити розклад із такими параметрами.") from exc
            return int(cursor.lastrowid)

    def update_schedule(self, schedule_id: int, route_id: int, departure_time: str, weekdays: Iterable[int], total_seats: Any) -> None:
        time_value = _parse_time(departure_time)
        mask = weekdays_to_mask(weekdays)
        seats = _positive_int(total_seats, "Кількість місць")
        with self.db.connection() as con:
            schedule = con.execute("SELECT route_id FROM Schedules WHERE schedule_id=?", (schedule_id,)).fetchone()
            if schedule is None:
                raise NotFoundError("Запис розкладу не знайдено.")
            sold_ticket = con.execute(
                "SELECT 1 FROM Tickets k JOIN Trips t ON t.trip_id=k.trip_id WHERE t.schedule_id=? LIMIT 1",
                (schedule_id,),
            ).fetchone()
            if sold_ticket:
                raise DependencyError("За цим розкладом уже продано квитки. Для збереження історії створіть окремий новий запис розкладу.")
            if con.execute("SELECT 1 FROM Routes WHERE route_id=?", (route_id,)).fetchone() is None:
                raise NotFoundError("Обраний маршрут не знайдено.")
            con.execute("DELETE FROM Trips WHERE schedule_id=?", (schedule_id,))
            con.execute(
                "UPDATE Schedules SET route_id=?, departure_time=?, weekdays_mask=?, total_seats=? WHERE schedule_id=?",
                (route_id, time_value, mask, seats, schedule_id),
            )

    def delete_schedule(self, schedule_id: int) -> None:
        try:
            with self.db.connection() as con:
                exists = con.execute("SELECT 1 FROM Schedules WHERE schedule_id=?", (schedule_id,)).fetchone()
                if not exists:
                    raise NotFoundError("Запис розкладу не знайдено.")
                sold_ticket = con.execute(
                    "SELECT 1 FROM Tickets k JOIN Trips t ON t.trip_id=k.trip_id WHERE t.schedule_id=? LIMIT 1",
                    (schedule_id,),
                ).fetchone()
                if sold_ticket:
                    raise DependencyError("Розклад має продані квитки. Видалення заборонено, щоб зберегти історію.")
                con.execute("DELETE FROM Trips WHERE schedule_id=?", (schedule_id,))
                con.execute("DELETE FROM Schedules WHERE schedule_id=?", (schedule_id,))
        except sqlite3.IntegrityError as exc:
            raise DependencyError("Не вдалося видалити розклад через пов’язані записи.") from exc


class TripService:
    def __init__(self, database: Database):
        self.db = database

    def ensure_trips_for_date(self, service_date: str) -> int:
        day_text = _parse_date(service_date)
        weekday = date.fromisoformat(day_text).isoweekday()
        bit = 1 << (weekday - 1)
        with self.db.connection() as con:
            rows = con.execute(
                """SELECT schedule_id FROM Schedules
                   WHERE is_active=1 AND (weekdays_mask & ?) != 0
                     AND (valid_from IS NULL OR valid_from <= ?)
                     AND (valid_until IS NULL OR valid_until >= ?)""",
                (bit, day_text, day_text),
            ).fetchall()
            created = 0
            for row in rows:
                cur = con.execute(
                    "INSERT OR IGNORE INTO Trips(schedule_id, service_date) VALUES (?, ?)",
                    (row["schedule_id"], day_text),
                )
                created += cur.rowcount
            return created

    def list_trips(self, service_date: str = "", departure_stop: str = "", destination_stop: str = "") -> list[dict[str, Any]]:
        day_text = _parse_date(service_date or date.today().isoformat())
        self.ensure_trips_for_date(day_text)
        sql = """SELECT t.trip_id, t.service_date, s.schedule_id, s.departure_time, s.total_seats,
                        r.route_id, r.route_code,
                        (SELECT settlement_name FROM RouteStops WHERE route_id=r.route_id ORDER BY stop_order LIMIT 1) AS departure_point,
                        (SELECT settlement_name FROM RouteStops WHERE route_id=r.route_id ORDER BY stop_order DESC LIMIT 1) AS destination_point,
                        (SELECT offset_minutes FROM RouteStops WHERE route_id=r.route_id ORDER BY stop_order DESC LIMIT 1) AS duration_minutes,
                        (SELECT stop_id FROM RouteStops WHERE route_id=r.route_id ORDER BY stop_order LIMIT 1) AS first_stop_id,
                        (SELECT stop_id FROM RouteStops WHERE route_id=r.route_id ORDER BY stop_order DESC LIMIT 1) AS last_stop_id
                 FROM Trips t
                 JOIN Schedules s ON s.schedule_id=t.schedule_id
                 JOIN Routes r ON r.route_id=s.route_id
                 WHERE t.service_date=?"""
        params: list[Any] = [day_text]
        if departure_stop.strip() and destination_stop.strip():
            sql += """ AND EXISTS (
                SELECT 1 FROM RouteStops p JOIN RouteStops d
                  ON d.route_id=p.route_id AND p.stop_order < d.stop_order
                WHERE p.route_id=r.route_id AND p.settlement_name LIKE ?
                  AND d.settlement_name LIKE ?
            )"""
            params.extend([f"%{departure_stop.strip()}%", f"%{destination_stop.strip()}%"] )
        elif departure_stop.strip():
            sql += " AND EXISTS (SELECT 1 FROM RouteStops p WHERE p.route_id=r.route_id AND p.settlement_name LIKE ? AND p.stop_order < (SELECT MAX(p2.stop_order) FROM RouteStops p2 WHERE p2.route_id=r.route_id))"
            params.append(f"%{departure_stop.strip()}%")
        elif destination_stop.strip():
            sql += " AND EXISTS (SELECT 1 FROM RouteStops p WHERE p.route_id=r.route_id AND p.settlement_name LIKE ? AND p.stop_order > 1)"
            params.append(f"%{destination_stop.strip()}%")
        sql += " ORDER BY s.departure_time, r.route_code"
        with self.db.connection() as con:
            rows = [dict(row) for row in con.execute(sql, params).fetchall()]
        for row in rows:
            start = datetime.strptime(f"{row['service_date']} {row['departure_time']}", "%Y-%m-%d %H:%M")
            arrival = start + timedelta(minutes=int(row["duration_minutes"]))
            row["departure_at"] = start.strftime("%Y-%m-%d %H:%M")
            row["arrival_at"] = arrival.strftime("%Y-%m-%d %H:%M")
            row["available_seats"] = len(self.available_seats(row["trip_id"], row["first_stop_id"], row["last_stop_id"]))
        return rows

    def get_trip(self, trip_id: int) -> dict[str, Any]:
        with self.db.connection() as con:
            row = con.execute(
                """SELECT t.trip_id, t.service_date, s.schedule_id, s.departure_time, s.total_seats,
                          r.route_id, r.route_code,
                          (SELECT settlement_name FROM RouteStops WHERE route_id=r.route_id ORDER BY stop_order LIMIT 1) AS departure_point,
                          (SELECT settlement_name FROM RouteStops WHERE route_id=r.route_id ORDER BY stop_order DESC LIMIT 1) AS destination_point,
                          (SELECT offset_minutes FROM RouteStops WHERE route_id=r.route_id ORDER BY stop_order DESC LIMIT 1) AS duration_minutes,
                          (SELECT stop_id FROM RouteStops WHERE route_id=r.route_id ORDER BY stop_order LIMIT 1) AS first_stop_id,
                          (SELECT stop_id FROM RouteStops WHERE route_id=r.route_id ORDER BY stop_order DESC LIMIT 1) AS last_stop_id
                   FROM Trips t JOIN Schedules s ON s.schedule_id=t.schedule_id
                   JOIN Routes r ON r.route_id=s.route_id WHERE t.trip_id=?""",
                (trip_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError("Рейс не знайдено.")
            result = dict(row)
        start = datetime.strptime(f"{result['service_date']} {result['departure_time']}", "%Y-%m-%d %H:%M")
        end = start + timedelta(minutes=int(result["duration_minutes"]))
        result["departure_at"] = start.strftime("%Y-%m-%d %H:%M")
        result["arrival_at"] = end.strftime("%Y-%m-%d %H:%M")
        return result

    def available_seats(self, trip_id: int, boarding_stop_id: int | None = None, alighting_stop_id: int | None = None) -> list[int]:
        trip = self.get_trip(trip_id)
        boarding_stop_id = int(boarding_stop_id or trip["first_stop_id"])
        alighting_stop_id = int(alighting_stop_id or trip["last_stop_id"])
        with self.db.connection() as con:
            interval = self._get_interval(con, trip["route_id"], boarding_stop_id, alighting_stop_id)
            occupied = {
                int(row["seat_number"]) for row in con.execute(
                    """SELECT DISTINCT k.seat_number
                       FROM Tickets k
                       JOIN RouteStops old_b ON old_b.stop_id=k.boarding_stop_id
                       JOIN RouteStops old_a ON old_a.stop_id=k.alighting_stop_id
                       WHERE k.trip_id=?
                         AND old_b.stop_order < ?
                         AND ? < old_a.stop_order""",
                    (trip_id, interval["alighting_order"], interval["boarding_order"]),
                ).fetchall()
            }
        return [seat for seat in range(1, int(trip["total_seats"]) + 1) if seat not in occupied]

    @staticmethod
    def _get_interval(con: sqlite3.Connection, route_id: int, boarding_stop_id: int, alighting_stop_id: int) -> dict[str, int]:
        rows = con.execute(
            "SELECT stop_id, stop_order FROM RouteStops WHERE route_id=? AND stop_id IN (?,?)",
            (route_id, boarding_stop_id, alighting_stop_id),
        ).fetchall()
        if len(rows) != 2:
            raise ValidationError("Початкова та кінцева зупинки повинні належати маршруту вибраного рейсу.")
        order_by_id = {int(row["stop_id"]): int(row["stop_order"]) for row in rows}
        start = order_by_id[boarding_stop_id]
        end = order_by_id[alighting_stop_id]
        if start >= end:
            raise ValidationError("Кінцева зупинка повинна розташовуватися після початкової.")
        return {"boarding_order": start, "alighting_order": end}


class TicketService:
    def __init__(self, database: Database):
        self.db = database
        self.trips = TripService(database)

    def calculate_fare(self, trip_id: int, boarding_stop_id: int, alighting_stop_id: int) -> Decimal:
        trip = self.trips.get_trip(trip_id)
        with self.db.connection() as con:
            interval = TripService._get_interval(
                con, int(trip["route_id"]), int(boarding_stop_id), int(alighting_stop_id)
            )
            rows = con.execute(
                "SELECT fare_from_previous FROM RouteStops "
                "WHERE route_id=? AND stop_order>? AND stop_order<=? ORDER BY stop_order",
                (trip["route_id"], interval["boarding_order"], interval["alighting_order"]),
            ).fetchall()
        total = sum((Decimal(str(row["fare_from_previous"])) for row in rows), Decimal("0.00"))
        return _parse_price(total)

    def purchase_ticket(
        self, trip_id: int, passenger_full_name: str,
        passenger_phone: str, seat_number: Any,
        boarding_stop_id: int, alighting_stop_id: int,
    ) -> int:
        full_name = _required_text(passenger_full_name, "ПІБ пасажира", 150)
        phone = (passenger_phone or "").strip()
        if len(phone) > 20:
            raise ValidationError("Номер телефону не може містити більше 20 символів.")
        if phone and any(ch not in "+0123456789 ()-" for ch in phone):
            raise ValidationError("Номер телефону містить неприпустимі символи.")
        seat = _positive_int(seat_number, "Номер місця")

        con = self.db.connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            trip = con.execute(
                """SELECT t.trip_id, s.route_id, s.total_seats, t.service_date, s.departure_time
                   FROM Trips t JOIN Schedules s ON s.schedule_id=t.schedule_id
                   WHERE t.trip_id=?""",
                (trip_id,),
            ).fetchone()
            if trip is None:
                raise NotFoundError("Рейс не знайдено.")
            if seat > int(trip["total_seats"]):
                raise ValidationError(f"У цьому рейсі лише {trip['total_seats']} місць.")
            interval = TripService._get_interval(con, int(trip["route_id"]), int(boarding_stop_id), int(alighting_stop_id))
            occupied = con.execute(
                """SELECT 1 FROM Tickets k
                   JOIN RouteStops old_b ON old_b.stop_id=k.boarding_stop_id
                   JOIN RouteStops old_a ON old_a.stop_id=k.alighting_stop_id
                   WHERE k.trip_id=? AND k.seat_number=?
                     AND old_b.stop_order < ? AND ? < old_a.stop_order
                   LIMIT 1""",
                (trip_id, seat, interval["alighting_order"], interval["boarding_order"]),
            ).fetchone()
            if occupied:
                raise ConflictError("Це місце вже зайняте на вибраній ділянці маршруту. Оновіть список вільних місць.")

            price_rows = con.execute(
                """SELECT fare_from_previous FROM RouteStops
                   WHERE route_id=? AND stop_order>? AND stop_order<=? ORDER BY stop_order""",
                (trip["route_id"], interval["boarding_order"], interval["alighting_order"]),
            ).fetchall()
            total_price = sum((Decimal(str(row["fare_from_previous"])) for row in price_rows), Decimal("0.00"))
            price = _parse_price(total_price)
            try:
                cursor = con.execute(
                    """INSERT INTO Tickets(
                           trip_id, passenger_full_name, passenger_phone, seat_number,
                           boarding_stop_id, alighting_stop_id, price_at_purchase
                       ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (trip_id, full_name, phone or None, seat, boarding_stop_id, alighting_stop_id, str(price)),
                )
            except sqlite3.IntegrityError as exc:
                if "SEAT_SEGMENT_CONFLICT" in str(exc):
                    raise ConflictError("Це місце вже зайняте на вибраній ділянці маршруту.") from exc
                if "INVALID_TICKET_SEGMENT" in str(exc):
                    raise ValidationError("Некоректно вибрано ділянку маршруту.") from exc
                raise ValidationError("Не вдалося оформити квиток. Перевірте введені дані.") from exc
            ticket_id = int(cursor.lastrowid)
            con.commit()
            return ticket_id
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def list_tickets(self, ticket_id: Any | None = None) -> list[dict[str, Any]]:
        sql = """SELECT k.ticket_id, k.trip_id, k.passenger_full_name, k.passenger_phone,
                        k.seat_number, k.purchase_at, k.price_at_purchase,
                        t.service_date, s.departure_time, r.route_code,
                        b.settlement_name AS boarding_point, a.settlement_name AS alighting_point
                 FROM Tickets k
                 JOIN Trips t ON t.trip_id=k.trip_id
                 JOIN Schedules s ON s.schedule_id=t.schedule_id
                 JOIN Routes r ON r.route_id=s.route_id
                 JOIN RouteStops b ON b.stop_id=k.boarding_stop_id
                 JOIN RouteStops a ON a.stop_id=k.alighting_stop_id"""
        params: tuple[Any, ...] = ()
        if ticket_id not in (None, ""):
            try:
                parsed_id = int(ticket_id)
                if parsed_id <= 0:
                    raise ValueError
            except (ValueError, TypeError) as exc:
                raise ValidationError("Номер квитка повинен бути додатним цілим числом.") from exc
            sql += " WHERE k.ticket_id=?"
            params = (parsed_id,)
        sql += " ORDER BY k.purchase_at DESC, k.ticket_id DESC"
        with self.db.connection() as con:
            rows = [dict(row) for row in con.execute(sql, params).fetchall()]
        for row in rows:
            start = datetime.strptime(f"{row['service_date']} {row['departure_time']}", "%Y-%m-%d %H:%M")
            row["departure_at"] = start.strftime("%Y-%m-%d %H:%M")
        return rows

    def get_ticket(self, ticket_id: int) -> dict[str, Any]:
        tickets = self.list_tickets(ticket_id)
        if not tickets:
            raise NotFoundError("Квиток із таким номером не знайдено.")
        ticket = tickets[0]
        trip = self.trips.get_trip(ticket["trip_id"])
        ticket["route"] = f"{trip['departure_point']} → {trip['destination_point']}"
        with self.db.connection() as con:
            offsets = con.execute(
                """SELECT b.offset_minutes AS boarding_offset, a.offset_minutes AS alighting_offset
                   FROM Tickets k JOIN RouteStops b ON b.stop_id=k.boarding_stop_id
                   JOIN RouteStops a ON a.stop_id=k.alighting_stop_id WHERE k.ticket_id=?""",
                (ticket_id,),
            ).fetchone()
        start = datetime.strptime(trip["departure_at"], "%Y-%m-%d %H:%M")
        ticket["boarding_at"] = (start + timedelta(minutes=int(offsets["boarding_offset"]))).strftime("%Y-%m-%d %H:%M")
        ticket["alighting_at"] = (start + timedelta(minutes=int(offsets["alighting_offset"]))).strftime("%Y-%m-%d %H:%M")
        return ticket
