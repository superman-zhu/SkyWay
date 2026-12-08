"""Booking agent use cases: home page, view my flights, search & purchase for customers,
view my commission, view top customers."""
from datetime import date, timedelta

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from common import (all_airports, date_range_from_form, parse_date, place_filter, purchase_ticket,
                    role_required, search_upcoming_flights, to_float)
from config import COMMISSION_RATE
from account import profile_view
from db import query_all, query_one

bp = Blueprint("agent", __name__, url_prefix="/agent")


def agent_airlines(email):
    rows = query_all("""select airline_name from booking_agent_work_for
                        where booking_agent_email = %s order by airline_name""", (email,))
    return [r["airline_name"] for r in rows]


def commission_summary(email, start, end):
    """Total commission, number of tickets and average commission per ticket for purchases in [start, end]."""
    row = query_one(
        """select coalesce(sum(p.price), 0) * %s as commission, count(*) as tickets
           from purchase_detail as p
           where p.booking_agent_email = %s and p.purchase_date between %s and %s""",
        (COMMISSION_RATE, email, start, end))
    total = to_float(row["commission"])
    tickets = row["tickets"]
    return total, tickets, (total / tickets if tickets else 0.0)


@bp.route("/")
@role_required("agent")
def home():
    email = session["user"]
    total, tickets, avg = commission_summary(email, date.today() - timedelta(days=30), date.today())
    upcoming = query_all(
        """select p.ticket_id, p.customer_email, p.customer_name, p.airline_name, p.flight_num,
                  p.departure_airport, p.arrival_airport, p.departure_time, p.status
           from purchase_detail as p
           where p.booking_agent_email = %s and p.departure_time > now()
           order by p.departure_time limit 5""", (email,))
    agent = query_one("select booking_agent_id from booking_agent where email = %s", (email,))
    return render_template("agent/home.html", total=total, tickets=tickets, avg=avg, upcoming=upcoming,
                           airlines=agent_airlines(email), agent=agent, airports=all_airports())


@bp.route("/flights")
@role_required("agent")
def flights():
    """Use case: View my flights - flights the agent bought tickets for (default = upcoming)."""
    email = session["user"]
    when = request.args.get("when", "upcoming")
    if when not in ("upcoming", "past", "all"):
        when = "upcoming"
    source = request.args.get("source", "")
    destination = request.args.get("destination", "")
    customer = request.args.get("customer", "").strip()
    try:
        start = parse_date(request.args.get("start"))
        end = parse_date(request.args.get("end"))
    except ValueError:
        flash("Please enter dates in the format YYYY-MM-DD.", "error")
        start = end = None
    where, params = ["p.booking_agent_email = %s"], [email]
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
    if customer:
        where.append("(p.customer_email like %s or p.customer_name like %s)")
        params.extend([f"%{customer}%", f"%{customer}%"])
    place_filter("p.departure_airport", "p.departure_city", source, where, params)
    place_filter("p.arrival_airport", "p.arrival_city", destination, where, params)
    order = "asc" if when == "upcoming" else "desc"
    rows = query_all(
        """select p.ticket_id, p.purchase_date, p.customer_email, p.customer_name,
                  p.airline_name, p.flight_num, p.departure_airport, p.departure_city,
                  p.departure_time, p.arrival_airport, p.arrival_city, p.arrival_time,
                  p.price, p.status, p.price * %s as commission
           from purchase_detail as p
           where """ + " and ".join(where) + f" order by p.departure_time {order}",
        [COMMISSION_RATE] + params)
    return render_template("agent/flights.html", flights=rows, when=when, start=start, end=end,
                           source=source, destination=destination, customer=customer,
                           airports=all_airports())


@bp.route("/search")
@role_required("agent")
def search():
    """Use case: Search for flights (only airlines the agent works for can be bought)."""
    email = session["user"]
    airlines = agent_airlines(email)
    source = request.args.get("source", "")
    destination = request.args.get("destination", "")
    try:
        day = parse_date(request.args.get("date"))
    except ValueError:
        flash("Please enter the date as YYYY-MM-DD.", "error")
        day = None
    searched = any(k in request.args for k in ("source", "destination", "date"))
    flights = search_upcoming_flights(source, destination, day) if searched else []
    customers = query_all("select email, name from customer order by name")
    return render_template("search_results.html", flights=flights, source=source, destination=destination,
                           day=day, airports=all_airports(), buy_mode="agent", searched=searched,
                           agent_airlines=airlines, customers=customers)


@bp.route("/purchase", methods=["POST"])
@role_required("agent")
def purchase():
    """Use case: Purchase tickets for a customer (only for airlines the agent works for)."""
    email = session["user"]
    airline = request.form.get("airline_name", "")
    num = request.form.get("flight_num", "")
    customer_email = request.form.get("customer_email", "").strip().lower()
    back = request.referrer or url_for("agent.search")
    if not num.isdigit():
        flash("Invalid flight.", "error")
        return redirect(back)
    # constraint checked on the server: the agent must work for this airline
    works = query_one("""select 1 as ok from booking_agent_work_for
                         where booking_agent_email = %s and airline_name = %s""", (email, airline))
    if works is None:
        flash(f"You are not authorized to sell tickets for {airline}.", "error")
        return redirect(back)
    if not query_one("select email from customer where email = %s", (customer_email,)):
        flash("No customer is registered with that email. The customer must register first.", "error")
        return redirect(back)
    ok, msg = purchase_ticket(airline, int(num), customer_email, email)
    flash(msg + (f" Customer: {customer_email}." if ok else ""), "success" if ok else "error")
    return redirect(url_for("agent.flights") if ok else back)


@bp.route("/commission", methods=["GET", "POST"])
@role_required("agent")
def commission():
    """Use case: View my commission. Default = past 30 days; optional date range."""
    email = session["user"]
    today = date.today()
    d_total, d_tickets, d_avg = commission_summary(email, today - timedelta(days=30), today)
    form = request.form if request.method == "POST" else request.args
    start, end, err = date_range_from_form(form, today - timedelta(days=30), today)
    if err:
        flash(err, "error")
    r_total, r_tickets, r_avg = commission_summary(email, start, end)
    custom = bool(form.get("start") or form.get("end"))
    return render_template("agent/commission.html", d_total=d_total, d_tickets=d_tickets, d_avg=d_avg,
                           r_total=r_total, r_tickets=r_tickets, r_avg=r_avg, start=start, end=end,
                           custom=custom)


@bp.route("/top-customers")
@role_required("agent")
def top_customers():
    """Use case: View top customers (top 5 by tickets in the past 6 months, top 5 by commission in the past year)."""
    email = session["user"]
    by_tickets = query_all(
        """select p.customer_email as email, p.customer_name as name, count(*) as tickets
           from purchase_detail as p
           where p.booking_agent_email = %s
             and p.purchase_date >= date_sub(curdate(), interval 6 month)
           group by p.customer_email, p.customer_name
           order by tickets desc, p.customer_name
           limit 5""", (email,))
    by_commission = query_all(
        """select p.customer_email as email, p.customer_name as name, sum(p.price) * %s as commission
           from purchase_detail as p
           where p.booking_agent_email = %s
             and p.purchase_date >= date_sub(curdate(), interval 1 year)
           group by p.customer_email, p.customer_name
           order by commission desc, p.customer_name
           limit 5""", (COMMISSION_RATE, email))
    return render_template("agent/top_customers.html", by_tickets=by_tickets, by_commission=by_commission,
                           t_labels=[r["name"] for r in by_tickets], t_values=[r["tickets"] for r in by_tickets],
                           c_labels=[r["name"] for r in by_commission],
                           c_values=[round(to_float(r["commission"]), 2) for r in by_commission])


@bp.route("/profile", methods=["GET", "POST"])
@role_required("agent")
def profile():
    return profile_view("agent")
