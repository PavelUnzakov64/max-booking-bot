import sqlite3
import json
from datetime import datetime

DB_NAME = "booking.db"

def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db() -> None:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS services (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                price INTEGER NOT NULL DEFAULT 0
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                phone TEXT NOT NULL,
                service_id INTEGER NOT NULL,
                date TEXT NOT NULL,
                time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                FOREIGN KEY (service_id) REFERENCES services(id)
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS fsm_states (
                user_id INTEGER PRIMARY KEY,
                state TEXT NOT NULL,
                data TEXT NOT NULL DEFAULT '{}'
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_bookings_date ON bookings(date)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_bookings_user ON bookings(user_id)")
        cur.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_slot
            ON bookings(date, time) WHERE status IN ('pending', 'confirmed')
        """)
        cur.execute("SELECT COUNT(*) AS cnt FROM services")
        if cur.fetchone()["cnt"] == 0:
            cur.executemany(
                "INSERT INTO services (title, price) VALUES (?, ?)",
                [("Стрижка", 1500), ("Борода", 800), ("Окрашивание", 3500)],
            )
        conn.commit()

# --- Услуги ---
def get_services() -> list[dict]:
    with get_connection() as conn:
        return [dict(r) for r in conn.execute("SELECT id, title, price FROM services ORDER BY id")]

def get_service_by_id(service_id: int) -> dict | None:
    with get_connection() as conn:
        row = conn.execute("SELECT id, title, price FROM services WHERE id = ?", (service_id,)).fetchone()
        return dict(row) if row else None

def create_service(title: str, price: int) -> int:
    with get_connection() as conn:
        cur = conn.execute("INSERT INTO services (title, price) VALUES (?, ?)", (title, price))
        conn.commit()
        return cur.lastrowid

def search_services(query: str) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, title, price FROM services WHERE title LIKE ? ORDER BY title",
            (f"%{query.strip()}%",),
        ).fetchall()
        return [dict(r) for r in rows]

# --- Записи ---
def get_busy_slots(date_str: str) -> list[str]:
    with get_connection() as conn:
        return [r["time"] for r in conn.execute(
            "SELECT time FROM bookings WHERE date = ? AND status IN ('pending', 'confirmed')",
            (date_str,),
        )]

def is_slot_taken(date_str: str, time_str: str) -> bool:
    with get_connection() as conn:
        return conn.execute(
            "SELECT 1 FROM bookings WHERE date = ? AND time = ? AND status IN ('pending', 'confirmed') LIMIT 1",
            (date_str, time_str),
        ).fetchone() is not None

def create_booking(user_id: int, username: str | None, phone: str,
                   service_id: int, date_str: str, time_str: str) -> int | None:
    try:
        with get_connection() as conn:
            cur = conn.execute(
                """INSERT INTO bookings
                   (user_id, username, phone, service_id, date, time, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)""",
                (user_id, username, phone, service_id, date_str, time_str,
                 datetime.now().isoformat(timespec="seconds")),
            )
            conn.commit()
            return cur.lastrowid
    except sqlite3.IntegrityError:
        return None

def get_booking_by_id(booking_id: int) -> dict | None:
    with get_connection() as conn:
        row = conn.execute(
            """SELECT b.*, s.title AS service_title
               FROM bookings b JOIN services s ON s.id = b.service_id
               WHERE b.id = ?""",
            (booking_id,),
        ).fetchone()
        return dict(row) if row else None

def get_user_bookings(user_id: int) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT b.id, b.date, b.time, b.status, s.title AS service
               FROM bookings b JOIN services s ON s.id = b.service_id
               WHERE b.user_id = ? AND b.status IN ('pending', 'confirmed')
               ORDER BY b.date, b.time""",
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]

def update_booking_status(booking_id: int, status: str) -> None:
    with get_connection() as conn:
        conn.execute("UPDATE bookings SET status = ? WHERE id = ?", (status, booking_id))
        conn.commit()

def cancel_booking(booking_id: int, user_id: int) -> bool:
    with get_connection() as conn:
        cur = conn.execute(
            """UPDATE bookings SET status = 'cancelled'
               WHERE id = ? AND user_id = ? AND status IN ('pending', 'confirmed')""",
            (booking_id, user_id),
        )
        conn.commit()
        return cur.rowcount > 0

# --- Отчёты для админа ---
def get_bookings_by_date(date_str: str) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT b.id, b.phone, b.time, b.status, s.title AS service
               FROM bookings b JOIN services s ON s.id = b.service_id
               WHERE b.date = ? AND b.status IN ('pending', 'confirmed')
               ORDER BY b.time ASC""",
            (date_str,),
        ).fetchall()
        return [dict(r) for r in rows]

def get_bookings_for_week(start_date: str, end_date: str) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT b.id, b.date, b.time, b.phone, b.status, s.title AS service
               FROM bookings b JOIN services s ON s.id = b.service_id
               WHERE b.date BETWEEN ? AND ? AND b.status IN ('pending', 'confirmed')
               ORDER BY b.date ASC, b.time ASC""",
            (start_date, end_date),
        ).fetchall()
        return [dict(r) for r in rows]

# --- FSM ---
def get_user_state(user_id: int) -> tuple[str | None, dict]:
    with get_connection() as conn:
        row = conn.execute("SELECT state, data FROM fsm_states WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            return None, {}
        try:
            return row["state"], json.loads(row["data"])
        except json.JSONDecodeError:
            return row["state"], {}

def set_user_state(user_id: int, state: str, data: dict | None = None) -> None:
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO fsm_states (user_id, state, data) VALUES (?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET state = excluded.state, data = excluded.data""",
            (user_id, state, json.dumps(data or {}, ensure_ascii=False)),
        )
        conn.commit()

def clear_user_state(user_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM fsm_states WHERE user_id = ?", (user_id,))
        conn.commit()
