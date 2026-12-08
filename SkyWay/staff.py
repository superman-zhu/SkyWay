"""Airline staff use cases: view flights & passengers, create flights, change status, add airplanes and
airports, booking-agent statistics, frequent customers, reports, revenue comparison, top destinations,
grant permissions, add booking agents.
Every action works only on the staff member's own airline, and Admin/Operator permissions are checked
in the database on the server for each request."""
from datetime import date, timedelta
from functools import wraps

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from common import (FLIGHT_SELECT, all_airports, date_range_from_form, has_permission, months_between,
                    parse_date, parse_datetime, place_filter, role_required, staff_airline,
                    staff_permissions, to_float)
from config import COMMISSION_RATE, FLIGHT_STATUSES
from account import profile_view
from db import execute, query_all, query_one

bp = Blueprint("staff", __name__, url_prefix="/staff")


def permission_required(permission):
    """Decorator for actions that need Admin or Operator permission (checked in the database)."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not has_permission(session["user"], permission):
                flash(f"Access denied: this action needs the \"{permission}\" permission.", "error")
                return redirect(url_for("staff.home"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


@bp.context_processor
def staff_context():
    if session.get("role") == "staff" and session.get("user"):
        perms = staff_permissions(session["user"])
        return {"my_perms": perms, "is_admin": "Admin" in perms, "is_operator": "Operator" in perms,
                "my_airline": staff_airline(session["user"])}
    return {}


def airline():
    """The airline of the logged-in staff, read from the database."""
    return staff_airline(session["user"])


def airline_flights(airline_name, start=None, end=None, source="", destination=""):
    where, params = ["f.airline_name = %s"], [airline_name]
    if start:
        where.append("date(f.departure_time) >= %s")
        params.append(start)
    if end:
        where.append("date(f.departure_time) <= %s")
        params.append(end)
    place_filter("f.departure_airport", "f.departure_city", source, where, params)
    place_filter("f.arrival_airport", "f.arrival_city", destination, where, params)
    return query_all(FLIGHT_SELECT + " where " + " and ".join(where) + " order by f.departure_time", params)


def next_30_days(airline_name):
    rows = query_all(FLIGHT_SELECT + """ where f.airline_name = %s and f.departure_time > now()
                                         and f.departure_time <= date_add(now(), interval 30 day)
                                         order by f.departure_time""", (airline_name,))
    return rows


# ------------------------------------------------------------------ home
@bp.route("/")
@role_required("staff")
def home():
    al = airline()
    upcoming = next_30_days(al)
    stats = query_one(
        """select
             (select count(*) from airplane where airline_name = %s) as planes,
             (select count(*) from flight_overview where airline_name = %s and departure_time > now()) as future,
             (select count(*) from purchase_detail
               where airline_name = %s and purchase_date >= date_sub(curdate(), interval 1 month)) as sold_month,
             (select count(*) from booking_agent_work_for where airline_name = %s) as agents""",
        (al, al, al, al))
    return render_template("staff/home.html", upcoming=upcoming[:6], n_upcoming=len(upcoming), stats=stats)


# ------------------------------------------------------------------ 1. view flights / customers of a flight
@bp.route("/flights")
@role_required("staff")
def flights():
    """Use case: View my flights. Default = upcoming flights of my airline in the next 30 days."""
    al = airline()
    source = request.args.get("source", "")
    destination = request.args.get("destination", "")
    try:
        start = parse_date(request.args.get("start"))
        end = parse_date(request.args.get("end"))
    except ValueError:
        flash("Please enter dates in the format YYYY-MM-DD.", "error")
        start = end = None
    filtered = bool(start or end or source.strip() or destination.strip())
    if filtered:
        rows = airline_flights(al, start, end, source, destination)
    else:
        rows = next_30_days(al)
    return render_template("staff/flights.html", flights=rows, start=start, end=end, source=source,
                           destination=destination, filtered=filtered, airports=all_airports())


@bp.route("/flights/<int:flight_num>/customers")
@role_required("staff")
def flight_customers(flight_num):
    """Use case: see all customers of a particular flight of my airline."""
    al = airline()
    flight = query_one(FLIGHT_SELECT + " where f.airline_name = %s and f.flight_num = %s", (al, flight_num))
    if flight is None:
        flash("That flight does not belong to your airline.", "error")
        return redirect(url_for("staff.flights"))
    rows = query_all(
        """select t.ticket_id, c.email, c.name, c.phone_number, c.passport_number, p.purchase_date,
                  p.booking_agent_email
           from ticket as t
           join purchases as p on t.ticket_id = p.ticket_id
           join customer as c on p.customer_email = c.email
           where t.airline_name = %s and t.flight_num = %s
           order by c.name""", (al, flight_num))
    return render_template("staff/flight_customers.html", flight=flight, customers=rows)


# ------------------------------------------------------------------ 2. create flight (Admin)
@bp.route("/flights/create", methods=["GET", "POST"])
@role_required("staff")
@permission_required("Admin")
def create_flight():
    al = airline()
    planes = query_all("select id, seats from airplane where airline_name = %s order by id", (al,))
    form = request.form if request.method == "POST" else {}
    if request.method == "POST":
        error = None
        try:
            num = int(form.get("flight_num", ""))
            price = float(form.get("price", ""))
            plane_id = int(form.get("airplane_id", ""))
            dep_t = parse_datetime(form.get("departure_time"))
            arr_t = parse_datetime(form.get("arrival_time"))
        except ValueError:
            error = "Please fill in every field with a valid value."
        if error is None:
            dep_a, arr_a = form.get("departure_airport", ""), form.get("arrival_airport", "")
            status = form.get("status", "upcoming")
            if num <= 0 or price < 0:
                error = "Flight number must be positive and price cannot be negative."
            elif query_one("select 1 as x from flight_overview where airline_name = %s and flight_num = %s", (al, num)):
                error = f"Flight {num} already exists for {al}."
            elif not query_one("select name from airport where name = %s", (dep_a,)) or \
                    not query_one("select name from airport where name = %s", (arr_a,)):
                error = "Please choose airports that exist in the system."
            elif dep_a == arr_a:
                error = "Departure and arrival airports must be different."
            elif arr_t <= dep_t:
                error = "The arrival time must be after the departure time."
            elif not query_one("select id from airplane where airline_name = %s and id = %s", (al, plane_id)):
                error = "Please choose an airplane owned by your airline."
            elif status not in FLIGHT_STATUSES:
                error = "Invalid status."
        if error:
            flash(error, "error")
        else:
            execute("""insert into flight (airline_name, flight_num, departure_airport, departure_time,
                       arrival_airport, arrival_time, price, status, airplane_id)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (al, num, dep_a, dep_t, arr_a, arr_t, price, status, plane_id))
            flash(f"Flight {al} {num} was created.", "success")
            return redirect(url_for("staff.create_flight"))
    return render_template("staff/create_flight.html", planes=planes, airports=all_airports(),
                           form=form, upcoming=next_30_days(al))


# ------------------------------------------------------------------ 3. change status (Operator)
@bp.route("/flights/status", methods=["POST"])
@role_required("staff")
@permission_required("Operator")
def change_status():
    al = airline()
    num = request.form.get("flight_num", "")
    status = request.form.get("status", "")
    back = request.referrer or url_for("staff.flights")
    if not num.isdigit() or status not in FLIGHT_STATUSES:
        flash("Invalid flight or status.", "error")
        return redirect(back)
    n = execute("update flight set status = %s where airline_name = %s and flight_num = %s",
                (status, al, int(num)))
    exists = query_one("select 1 as x from flight_overview where airline_name = %s and flight_num = %s", (al, int(num)))
    if not exists:
        flash("That flight does not belong to your airline.", "error")
    else:
        flash(f"Status of {al} {num} is now \"{status}\"." if n else "The status was already set.", "success")
    return redirect(back)


# ------------------------------------------------------------------ 4. add airplane (Admin)
@bp.route("/airplanes", methods=["GET", "POST"])
@role_required("staff")
def airplanes():
    al = airline()
    if request.method == "POST":
        if not has_permission(session["user"], "Admin"):
            flash("Access denied: adding airplanes needs the \"Admin\" permission.", "error")
            return redirect(url_for("staff.airplanes"))
        pid, seats = request.form.get("id", "").strip(), request.form.get("seats", "").strip()
        if not pid.isdigit() or not seats.isdigit() or int(seats) <= 0:
            flash("Airplane ID and number of seats must be positive whole numbers.", "error")
        elif query_one("select id from airplane where airline_name = %s and id = %s", (al, int(pid))):
            flash(f"Airplane {pid} already exists for {al}.", "error")
        else:
            execute("insert into airplane (airline_name, id, seats) values (%s, %s, %s)", (al, int(pid), int(seats)))
            flash(f"Airplane {pid} with {seats} seats was added. All airplanes of {al} are listed below.", "success")
            return redirect(url_for("staff.airplanes"))
    planes = query_all(
        """select ap.id, ap.seats,
                  (select count(*) from flight_overview as f where f.airline_name = ap.airline_name
                    and f.airplane_id = ap.id) as flights
           from airplane as ap where ap.airline_name = %s order by ap.id""", (al,))
    next_id = (max([p["id"] for p in planes]) + 1) if planes else 1
    return render_template("staff/airplanes.html", planes=planes, next_id=next_id)


# ------------------------------------------------------------------ 5. add airport (Admin)
@bp.route("/airports", methods=["GET", "POST"])
@role_required("staff")
def airports():
    if request.method == "POST":
        if not has_permission(session["user"], "Admin"):
            flash("Access denied: adding airports needs the \"Admin\" permission.", "error")
            return redirect(url_for("staff.airports"))
        name = request.form.get("name", "").strip().upper()
        city = request.form.get("city", "").strip()
        if not name or not city or len(name) > 50 or len(city) > 50:
            flash("Please enter the airport name/code and its city.", "error")
        elif query_one("select name from airport where name = %s", (name,)):
            flash(f"Airport {name} already exists.", "error")
        else:
            execute("insert into airport (name, city) values (%s, %s)", (name, city))
            flash(f"Airport {name} ({city}) was added.", "success")
            return redirect(url_for("staff.airports"))
    return render_template("staff/airports.html", airports=all_airports())


# ------------------------------------------------------------------ 6 + 12. booking agents
def top_agents_by_tickets(al, interval):
    return query_all(
        f"""select p.booking_agent_email as email, b.booking_agent_id, count(*) as tickets
            from purchase_detail as p
            join booking_agent as b on p.booking_agent_email = b.email
            where p.airline_name = %s and p.purchase_date >= date_sub(curdate(), interval 1 {interval})
            group by p.booking_agent_email, b.booking_agent_id
            order by tickets desc, email limit 5""", (al,))


@bp.route("/agents", methods=["GET", "POST"])
@role_required("staff")
def agents():
    """Use cases: View all the booking agents (top 5) and Add booking agents (Admin)."""
    al = airline()
    if request.method == "POST":
        if not has_permission(session["user"], "Admin"):
            flash("Access denied: adding booking agents needs the \"Admin\" permission.", "error")
            return redirect(url_for("staff.agents"))
        email = request.form.get("email", "").strip().lower()
        if not query_one("select email from booking_agent where email = %s", (email,)):
            flash("No booking agent is registered with that email.", "error")
        elif query_one("""select 1 as x from booking_agent_work_for
                          where booking_agent_email = %s and airline_name = %s""", (email, al)):
            flash(f"{email} already works for {al}.", "error")
        else:
            execute("insert into booking_agent_work_for (booking_agent_email, airline_name) values (%s, %s)",
                    (email, al))
            flash(f"{email} can now sell tickets for {al}.", "success")
            return redirect(url_for("staff.agents"))
    month = top_agents_by_tickets(al, "month")
    year = top_agents_by_tickets(al, "year")
    commission = query_all(
        """select p.booking_agent_email as email, b.booking_agent_id, sum(p.price) * %s as commission,
                  count(*) as tickets
           from purchase_detail as p
           join booking_agent as b on p.booking_agent_email = b.email
           where p.airline_name = %s and p.purchase_date >= date_sub(curdate(), interval 1 year)
           group by p.booking_agent_email, b.booking_agent_id
           order by commission desc, email limit 5""", (COMMISSION_RATE, al))
    working = query_all(
        """select b.email, b.booking_agent_id from booking_agent_work_for as w
           join booking_agent as b on w.booking_agent_email = b.email
           where w.airline_name = %s order by b.email""", (al,))
    others = query_all(
        """select email from booking_agent where email not in
             (select booking_agent_email from booking_agent_work_for where airline_name = %s)
           order by email""", (al,))
    return render_template("staff/agents.html", month=month, year=year, commission=commission,
                           working=working, others=others)


# ------------------------------------------------------------------ 7. frequent customers
@bp.route("/customers")
@role_required("staff")
def customers():
    al = airline()
    top = query_all(
        """select p.customer_email as email, p.customer_name as name, count(*) as tickets
           from purchase_detail as p
           where p.airline_name = %s and p.purchase_date >= date_sub(curdate(), interval 1 year)
           group by p.customer_email, p.customer_name
           order by tickets desc, p.customer_name limit 5""", (al,))
    best = [r for r in top if top and r["tickets"] == top[0]["tickets"]]
    email = request.args.get("email", "").strip().lower()
    taken, person = [], None
    if email:
        person = query_one("select email, name from customer where email = %s", (email,))
        if person is None:
            flash("No customer with that email.", "error")
        else:
            taken = query_all(
                """select p.ticket_id, p.purchase_date, p.airline_name, p.flight_num, p.departure_airport,
                          p.departure_city, p.departure_time, p.arrival_airport, p.arrival_city,
                          p.arrival_time, p.price, p.status
                   from purchase_detail as p
                   where p.airline_name = %s and p.customer_email = %s order by p.departure_time desc""",
                (al, email))
    all_customers = query_all("select email, name from customer order by name")
    return render_template("staff/customers.html", top=top, best=best, email=email, person=person,
                           taken=taken, all_customers=all_customers)


# ------------------------------------------------------------------ 8. reports
def tickets_sold(al, start, end):
    return query_one(
        """select count(*) as n from purchase_detail as p
           where p.airline_name = %s and p.purchase_date between %s and %s""", (al, start, end))["n"]


@bp.route("/reports", methods=["GET", "POST"])
@role_required("staff")
def reports():
    al = airline()
    today = date.today()
    last_month = tickets_sold(al, today - timedelta(days=30), today)
    last_year = tickets_sold(al, today - timedelta(days=365), today)
    form = request.form if request.method == "POST" else request.args
    start, end, err = date_range_from_form(form, today - timedelta(days=365), today)
    if err:
        flash(err, "error")
    total = tickets_sold(al, start, end)
    rows = query_all(
        """select year(p.purchase_date) as y, month(p.purchase_date) as m, count(*) as n
           from purchase_detail as p
           where p.airline_name = %s and p.purchase_date between %s and %s
           group by year(p.purchase_date), month(p.purchase_date)""", (al, start, end))
    by_month = {f"{r['y']:04d}-{r['m']:02d}": r["n"] for r in rows}
    labels = months_between(start, end)
    return render_template("staff/reports.html", last_month=last_month, last_year=last_year, total=total,
                           start=start, end=end, labels=labels, values=[by_month.get(l, 0) for l in labels])


# ------------------------------------------------------------------ 9. revenue comparison
def revenue_split(al, interval):
    row = query_one(
        f"""select
              coalesce(sum(case when p.booking_agent_email is null then p.price else 0 end), 0) as direct,
              coalesce(sum(case when p.booking_agent_email is not null then p.price else 0 end), 0) as indirect
            from purchase_detail as p
            where p.airline_name = %s and p.purchase_date >= date_sub(curdate(), interval 1 {interval})""",
        (al,))
    return to_float(row["direct"]), to_float(row["indirect"])


@bp.route("/revenue")
@role_required("staff")
def revenue():
    al = airline()
    m_direct, m_indirect = revenue_split(al, "month")
    y_direct, y_indirect = revenue_split(al, "year")
    return render_template("staff/revenue.html", m_direct=m_direct, m_indirect=m_indirect,
                           y_direct=y_direct, y_indirect=y_indirect)


# ------------------------------------------------------------------ 10. top destinations
def top_destinations(al, interval):
    return query_all(
        f"""select p.arrival_city as city, count(*) as tickets
            from purchase_detail as p
            where p.airline_name = %s
              and p.departure_time >= date_sub(now(), interval {interval})
              and p.departure_time <= now()
            group by p.arrival_city
            order by tickets desc, p.arrival_city limit 3""", (al,))


@bp.route("/destinations")
@role_required("staff")
def destinations():
    al = airline()
    return render_template("staff/destinations.html", three=top_destinations(al, "3 month"),
                           year=top_destinations(al, "1 year"))


# ------------------------------------------------------------------ 11. grant permissions (Admin)
@bp.route("/permissions", methods=["GET", "POST"])
@role_required("staff")
def permissions():
    al = airline()
    if request.method == "POST":
        if not has_permission(session["user"], "Admin"):
            flash("Access denied: granting permissions needs the \"Admin\" permission.", "error")
            return redirect(url_for("staff.permissions"))
        target = request.form.get("username", "")
        perm = request.form.get("permission", "")
        if perm not in ("Admin", "Operator"):
            flash("Invalid permission.", "error")
        elif staff_airline(target) != al:
            flash("You can only grant permissions to staff of your own airline.", "error")
        elif has_permission(target, perm):
            flash(f"{target} already has the {perm} permission.", "error")
        else:
            execute("insert into permission (airline_staff_username, permission) values (%s, %s)", (target, perm))
            flash(f"{target} was granted the {perm} permission.", "success")
            return redirect(url_for("staff.permissions"))
    members = query_all(
        """select s.username, s.first_name, s.last_name,
                  group_concat(p.permission order by p.permission separator ', ') as perms
           from airline_staff as s
           left outer join permission as p on s.username = p.airline_staff_username
           where s.airline_name = %s
           group by s.username, s.first_name, s.last_name
           order by s.username""", (al,))
    return render_template("staff/permissions.html", members=members)


@bp.route("/profile", methods=["GET", "POST"])
@role_required("staff")
def profile():
    return profile_view("staff")
