"""Customer use cases: home page, view my flights, search & purchase tickets, track my spending."""
from datetime import date, timedelta

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from common import (all_airports, date_range_from_form, first_day_months_ago, months_between,
                    parse_date, place_filter, purchase_ticket, role_required, search_upcoming_flights,
                    to_float)
from account import profile_view
from db import query_all, query_one

bp = Blueprint("customer", __name__, url_prefix="/customer")

# purchase_detail is a view (see sql/schema.sql): purchases + ticket + flight + the two airports' cities
MY_FLIGHTS_SQL = """
    select p.ticket_id, p.purchase_date, p.booking_agent_email,
           p.airline_name, p.flight_num, p.departure_airport, p.departure_city, p.departure_time,
           p.arrival_airport, p.arrival_city, p.arrival_time, p.price, p.status
    from purchase_detail as p
"""


def my_flights(email, when="upcoming", start=None, end=None, source="", destination="", limit=None):
    where, params = ["p.customer_email = %s"], [email]
    if when == "upcoming":
        where.append("p.departure_time > now()")
    elif when == "past":
        where.append("p.departure_time <= now()")
    if start:
        where.append("date(p.departure_time) >= %s")
        params.append(start)
    if end:
        where.append("date(p.departure_time) <= %s")
        params.append(end)
    place_filter("p.departure_airport", "p.departure_city", source, where, params)
    place_filter("p.arrival_airport", "p.arrival_city", destination, where, params)
    order = "asc" if when == "upcoming" else "desc"
    sql = MY_FLIGHTS_SQL + " where " + " and ".join(where) + f" order by p.departure_time {order}"
    if limit:
        sql += f" limit {int(limit)}"
    return query_all(sql, params)


def spending(email, start, end):
    """Total money spent and month-wise spending between two purchase dates."""
    total = query_one(
        """select coalesce(sum(p.price), 0) as total, count(*) as tickets
           from purchase_detail as p
           where p.customer_email = %s and p.purchase_date between %s and %s""",
        (email, start, end))
    rows = query_all(
        """select year(p.purchase_date) as y, month(p.purchase_date) as m, sum(p.price) as spent
           from purchase_detail as p
           where p.customer_email = %s and p.purchase_date between %s and %s
           group by year(p.purchase_date), month(p.purchase_date)""",
        (email, start, end))
    by_month = {f"{r['y']:04d}-{r['m']:02d}": to_float(r["spent"]) for r in rows}
    labels = months_between(start, end)
    return to_float(total["total"]), total["tickets"], labels, [by_month.get(l, 0.0) for l in labels]


@bp.route("/")
@role_required("customer")
def home():
    email = session["user"]
    upcoming = my_flights(email, "upcoming", limit=5)
    year_total, year_tickets, _, _ = spending(email, date.today() - timedelta(days=365), date.today())
    count_all = query_one("select count(*) as n from purchase_detail where customer_email = %s", (email,))["n"]
    n_upcoming = query_one(
        """select count(*) as n from purchase_detail as p
           where p.customer_email = %s and p.departure_time > now()""", (email,))["n"]
    return render_template("customer/home.html", upcoming=upcoming, n_upcoming=n_upcoming, year_total=year_total,
                           year_tickets=year_tickets, count_all=count_all, airports=all_airports())


@bp.route("/flights")
@role_required("customer")
def flights():
    """Use case: View my flights (default = upcoming)."""
    when = request.args.get("when", "upcoming")
    if when not in ("upcoming", "past", "all"):
        when = "upcoming"
    source = request.args.get("source", "")
    destination = request.args.get("destination", "")
    try:
        start = parse_date(request.args.get("start"))
        end = parse_date(request.args.get("end"))
    except ValueError:
        flash("Please enter dates in the format YYYY-MM-DD.", "error")
        start = end = None
    rows = my_flights(session["user"], when, start, end, source, destination)
    return render_template("customer/flights.html", flights=rows, when=when, start=start, end=end,
                           source=source, destination=destination, airports=all_airports())


@bp.route("/search")
@role_required("customer")
def search():
    """Use case: Search for flights (results have a Buy button)."""
    source = request.args.get("source", "")
    destination = request.args.get("destination", "")
    try:
        day = parse_date(request.args.get("date"))
    except ValueError:
        flash("Please enter the date as YYYY-MM-DD.", "error")
        day = None
    searched = any(k in request.args for k in ("source", "destination", "date"))
    flights = search_upcoming_flights(source, destination, day) if searched else []
    return render_template("search_results.html", flights=flights, source=source,
                           destination=destination, day=day, airports=all_airports(),
                           buy_mode="customer", searched=searched)


@bp.route("/purchase", methods=["POST"])
@role_required("customer")
def purchase():
    """Use case: Purchase tickets."""
    airline = request.form.get("airline_name", "")
    num = request.form.get("flight_num", "")
    if not num.isdigit():
        flash("Invalid flight.", "error")
        return redirect(url_for("customer.search"))
    ok, msg = purchase_ticket(airline, int(num), session["user"])
    flash(msg, "success" if ok else "error")
    return redirect(url_for("customer.flights") if ok else request.referrer or url_for("customer.search"))


@bp.route("/spending", methods=["GET", "POST"])
@role_required("customer")
def track_spending():
    """Use case: Track my spending. Default: total of the past year + month-wise bar chart of the last 6 months."""
    email = session["user"]
    today = date.today()
    year_total, year_tickets, _, _ = spending(email, today - timedelta(days=365), today)
    default_start = first_day_months_ago(6, today)
    start, end, err = date_range_from_form(request.form if request.method == "POST" else request.args,
                                           default_start, today)
    if err:
        flash(err, "error")
    range_total, range_tickets, labels, values = spending(email, start, end)
    custom = (start, end) != (default_start, today)
    return render_template("customer/spending.html", year_total=year_total, year_tickets=year_tickets,
                           range_total=range_total, range_tickets=range_tickets, labels=labels,
                           values=values, start=start, end=end, custom=custom)


@bp.route("/profile", methods=["GET", "POST"])
@role_required("customer")
def profile():
    return profile_view("customer")
