"""Code shared by the customer, booking-agent and airline-staff components:
login checks, permission checks, input parsing, flight search and ticket purchase."""
import hashlib
from datetime import date, datetime, timedelta
from functools import wraps

import mysql.connector
from flask import flash, redirect, session, url_for

from db import get_db, query_all, query_one


# ------------------------------------------------------------------ passwords
def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ sessions
ROLE_TABLE = {
    "customer": ("customer", "email"),
    "agent": ("booking_agent", "email"),
    "staff": ("airline_staff", "username"),
}


def role_required(role):
    """Decorator: the request must come from a logged-in user of this role.
    The user is looked up in the database again, so a forged or stale session is rejected."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if session.get("role") != role or not session.get("user"):
                flash("Please log in to continue.", "error")
                return redirect(url_for("login", role=role))
            table, key = ROLE_TABLE[role]
            row = query_one(f"select {key} from {table} where {key} = %s", (session["user"],))
            if row is None:
                session.clear()
                flash("Your session is no longer valid. Please log in again.", "error")
                return redirect(url_for("login", role=role))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def staff_airline(username):
    row = query_one("select airline_name from airline_staff where username = %s", (username,))
    return row["airline_name"] if row else None


def has_permission(username, permission):
    """Checked against the database on every protected action (never trusted from the client)."""
    row = query_one(
        "select 1 as ok from permission where airline_staff_username = %s and permission = %s",
        (username, permission),
    )
    return row is not None


def staff_permissions(username):
    rows = query_all(
        "select permission from permission where airline_staff_username = %s order by permission",
        (username,),
    )
    return [r["permission"] for r in rows]


# ------------------------------------------------------------------ input parsing
def parse_date(text):
    """'YYYY-MM-DD' -> date, '' -> None, anything else -> ValueError."""
    text = (text or "").strip()
    if not text:
        return None
    return datetime.strptime(text, "%Y-%m-%d").date()


def parse_datetime(text):
    """Value of an <input type="datetime-local"> -> datetime."""
    text = (text or "").strip()
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    raise ValueError("invalid date/time")


def date_range_from_form(form, default_start, default_end):
    """Read start/end dates from a form. Returns (start, end, error_message)."""
    try:
        start = parse_date(form.get("start")) or default_start
        end = parse_date(form.get("end")) or default_end
    except ValueError:
        return default_start, default_end, "Please enter dates in the format YYYY-MM-DD."
    if start > end:
        return default_start, default_end, "The start date must be before the end date."
    return start, end, None


def months_between(start, end):
    """List of 'YYYY-MM' labels covering start..end (inclusive)."""
    labels = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        labels.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return labels


def first_day_months_ago(n, today=None):
    """First day of the month n-1 months before this month (n=6 -> the last 6 months incl. this one)."""
    today = today or date.today()
    y, m = today.year, today.month - (n - 1)
    while m <= 0:
        y, m = y - 1, m + 12
    return date(y, m, 1)


# ------------------------------------------------------------------ flights
# flight_overview is a view (see sql/schema.sql): flight + city names + seats + tickets sold
FLIGHT_SELECT = """
    select f.airline_name, f.flight_num, f.departure_airport, f.departure_city,
           f.departure_time, f.arrival_airport, f.arrival_city, f.arrival_time,
           f.price, f.status, f.airplane_id, f.seats, f.sold
    from flight_overview as f
"""

BOOKABLE_STATUSES = ("upcoming", "on-time", "delayed")


def place_filter(column_airport, column_city, text, where, params):
    """Match an airport code/name exactly or a city name partially (case-insensitive)."""
    text = (text or "").strip()
    if text:
        where.append(f"(upper({column_airport}) = upper(%s) or upper({column_city}) like upper(%s))")
        params.extend([text, f"%{text}%"])


def search_upcoming_flights(source="", destination="", day=None, airlines=None):
    """Upcoming flights (departure in the future) matching the search form.
    airlines: optional list that limits the result (used for booking agents)."""
    where = ["f.departure_time > now()", "f.status in ('upcoming', 'on-time', 'delayed')"]
    params = []
    place_filter("f.departure_airport", "f.departure_city", source, where, params)
    place_filter("f.arrival_airport", "f.arrival_city", destination, where, params)
    if day:
        where.append("date(f.departure_time) = %s")
        params.append(day)
    if airlines is not None:
        if not airlines:
            return []
        where.append("f.airline_name in (" + ", ".join(["%s"] * len(airlines)) + ")")
        params.extend(airlines)
    sql = FLIGHT_SELECT + " where " + " and ".join(where) + " order by f.departure_time"
    return query_all(sql, params)


def all_airports():
    return query_all("select name, city from airport order by city, name")


def purchase_ticket(airline, flight_num, customer_email, agent_email=None):
    """Buy one ticket inside a single transaction. Returns (ok, message).
    The checks below give friendly messages; the triggers in sql/roles_triggers.sql repeat them
    inside the database (flight open for booking, free seat, agent authorized, no duplicate ticket)."""
    db = get_db()
    cur = db.cursor(prepared=True, dictionary=True)
    try:
        if db.in_transaction:          # earlier read-only queries of this request opened a transaction
            db.commit()
        db.start_transaction()
        cur.execute(
            """select departure_time, status, price, seats, sold from flight_overview
               where airline_name = %s and flight_num = %s""",
            (airline, flight_num),
        )
        flight = cur.fetchone()
        cur.fetchall()
        if flight is None:
            db.rollback()
            return False, "That flight does not exist."
        if flight["departure_time"] <= datetime.now() or flight["status"] not in BOOKABLE_STATUSES:
            db.rollback()
            return False, "This flight is no longer open for booking."
        if flight["sold"] >= flight["seats"]:
            db.rollback()
            return False, "Sorry, this flight is full."
        cur.execute(
            """select count(*) as n from purchase_detail
               where customer_email = %s and airline_name = %s and flight_num = %s""",
            (customer_email, airline, flight_num),
        )
        dup = cur.fetchone()["n"]
        cur.fetchall()
        if dup:
            db.rollback()
            return False, f"{customer_email} already has a ticket on this flight."
        cur.execute("insert into ticket (airline_name, flight_num) values (%s, %s)", (airline, flight_num))
        ticket_id = cur.lastrowid
        cur.execute(
            """insert into purchases (ticket_id, customer_email, booking_agent_email, purchase_date)
               values (%s, %s, %s, curdate())""",
            (ticket_id, customer_email, agent_email),
        )
        db.commit()
        return True, f"Ticket #{ticket_id} purchased for {airline} {flight_num} (¥{flight['price']:,.2f})."
    except mysql.connector.Error as exc:
        db.rollback()
        # errors raised by the triggers (SQLSTATE 45000) already carry a readable message
        return False, getattr(exc, "msg", None) or f"Purchase failed: {exc}"
    except Exception as exc:
        db.rollback()
        return False, f"Purchase failed: {exc}"
    finally:
        cur.close()


def to_float(value):
    return float(value) if value is not None else 0.0


def today():
    return date.today()


def days_ago(n):
    return date.today() - timedelta(days=n)
