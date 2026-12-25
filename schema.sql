PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('organizer', 'visitor'))
);
CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    capacity INTEGER NOT NULL CHECK(capacity > 0),
    lab INTEGER NOT NULL CHECK(lab IN (0, 1)),
    opens TEXT NOT NULL,
    closes TEXT NOT NULL CHECK(closes > opens)
);
CREATE TABLE IF NOT EXISTS kits (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    opens TEXT NOT NULL,
    closes TEXT NOT NULL CHECK(closes > opens)
);
CREATE TABLE IF NOT EXISTS protocols (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    checklist TEXT NOT NULL,
    approved INTEGER NOT NULL CHECK(approved IN (0, 1))
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    day TEXT NOT NULL,
    duration INTEGER NOT NULL CHECK(duration BETWEEN 15 AND 480 AND duration % 15 = 0),
    seats INTEGER NOT NULL CHECK(seats > 0),
    kind TEXT NOT NULL CHECK(kind IN ('talk', 'lab')),
    protocol_id INTEGER REFERENCES protocols(id),
    kit_id INTEGER REFERENCES kits(id),
    status TEXT NOT NULL CHECK(status IN ('draft', 'scheduled', 'cancelled')),
    room_id INTEGER REFERENCES rooms(id),
    start TEXT,
    CHECK(kind <> 'lab' OR (protocol_id IS NOT NULL AND kit_id IS NOT NULL)),
    CHECK((status = 'scheduled' AND room_id IS NOT NULL AND start IS NOT NULL)
       OR (status <> 'scheduled' AND room_id IS NULL AND start IS NULL))
);
CREATE TABLE IF NOT EXISTS bookings (
    event_id INTEGER NOT NULL REFERENCES events(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    PRIMARY KEY(event_id, user_id)
);
CREATE INDEX IF NOT EXISTS bookings_by_user ON bookings(user_id);
