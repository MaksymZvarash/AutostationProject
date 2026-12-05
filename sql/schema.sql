CREATE TABLE IF NOT EXISTS Routes (
        route_id INTEGER PRIMARY KEY AUTOINCREMENT,
        route_code VARCHAR(20) NOT NULL UNIQUE
    )
CREATE TABLE IF NOT EXISTS RouteStops (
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
    )
CREATE TABLE IF NOT EXISTS Schedules (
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
    )
CREATE TABLE IF NOT EXISTS Trips (
        trip_id INTEGER PRIMARY KEY AUTOINCREMENT,
        schedule_id INTEGER NOT NULL,
        service_date TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (schedule_id) REFERENCES Schedules(schedule_id)
            ON UPDATE CASCADE ON DELETE RESTRICT,
        UNIQUE (schedule_id, service_date)
    )
CREATE TABLE IF NOT EXISTS Tickets (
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
    )
CREATE INDEX IF NOT EXISTS idx_route_stops_route_order ON RouteStops(route_id, stop_order)
CREATE INDEX IF NOT EXISTS idx_schedules_route ON Schedules(route_id, is_active)
CREATE INDEX IF NOT EXISTS idx_trips_schedule_date ON Trips(schedule_id, service_date)
CREATE INDEX IF NOT EXISTS idx_tickets_trip_seat ON Tickets(trip_id, seat_number)
CREATE INDEX IF NOT EXISTS idx_tickets_boarding ON Tickets(boarding_stop_id)
CREATE INDEX IF NOT EXISTS idx_tickets_alighting ON Tickets(alighting_stop_id)
CREATE TRIGGER IF NOT EXISTS trg_ticket_validate_segment_insert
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
    END
CREATE TRIGGER IF NOT EXISTS trg_ticket_validate_segment_update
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
    END
