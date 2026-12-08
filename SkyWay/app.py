"""Air Ticket Reservation System - main Flask application.
Public pages (home, flight search, flight status), registration, login and logout.
The customer / booking agent / airline staff use cases live in customer.py, agent.py and staff.py."""
from datetime import date, datetime

from flask import Flask, flash, redirect, render_template, request, session, url_for

import config
from common import all_airports, md5, parse_date, search_upcoming_flights, FLIGHT_SELECT
from account import avatar_url
from db import close_db, execute, query_all, query_one

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
app.teardown_appcontext(close_db)
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024   # upper limit for any upload (profile photos are limited to 2 MB)

from customer import bp as customer_bp  # noqa: E402
from agent import bp as agent_bp        # noqa: E402
from staff import bp as staff_bp        # noqa: E402
from ai_chat import bp as assistant_bp  # noqa: E402

app.register_blueprint(customer_bp)
app.register_blueprint(agent_bp)
app.register_blueprint(staff_bp)
app.register_blueprint(assistant_bp)


# ------------------------------------------------------------------ template helpers
@app.template_filter("money")
def money(value):
    try:
        return f"¥{float(value):,.2f}"
    except (TypeError, ValueError):
        return "¥0.00"


@app.template_filter("dt")
def fmt_dt(value):
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    return value or ""


@app.template_filter("hm")
def fmt_hm(value):
    return value.strftime("%H:%M") if isinstance(value, datetime) else ""


@app.template_filter("dmy")
def fmt_dmy(value):
    return value.strftime("%a, %d %b %Y") if isinstance(value, (datetime, date)) else ""


@app.template_filter("duration")
def fmt_duration(flight):
    try:
        mins = int((flight["arrival_time"] - flight["departure_time"]).total_seconds() // 60)
        return f"{mins // 60}h {mins % 60:02d}m"
    except Exception:
        return ""


@app.context_processor
def inject_globals():
    return {"current_role": session.get("role"), "current_user": session.get("user"),
            "display_name": session.get("display_name"), "statuses": config.FLIGHT_STATUSES,
            "today": date.today(), "my_avatar": avatar_url(session.get("role"), session.get("user"))}


@app.errorhandler(413)
def too_large(_error):
    flash("The file is too large. Profile photos can be at most 2 MB.", "error")
    return redirect(request.referrer or url_for("index"))


HOME_ENDPOINT = {"customer": "customer.home", "agent": "agent.home", "staff": "staff.home"}


# ------------------------------------------------------------------ public use cases
@app.route("/")
def index():
    # a logged-in user's "home" is their own dashboard, not the public landing page
    if session.get("role") in HOME_ENDPOINT:
        return redirect(url_for(HOME_ENDPOINT[session["role"]]))
    return render_template("index.html", airports=all_airports())


@app.route("/search")
def public_search():
    """Use case: View public info (a) - search upcoming flights."""
    role = session.get("role")
    if role in ("customer", "agent") and session.get("user"):
        return redirect(url_for(f"{role}.search", **request.args))
    source = request.args.get("source", "")
    destination = request.args.get("destination", "")
    try:
        day = parse_date(request.args.get("date"))
    except ValueError:
        flash("Please enter the date as YYYY-MM-DD.", "error")
        return redirect(url_for("index"))
    flights = search_upcoming_flights(source, destination, day)
    return render_template("search_results.html", flights=flights, source=source,
                           destination=destination, day=day, airports=all_airports(),
                           buy_mode=None)


@app.route("/status")
def flight_status():
    """Use case: View public info (b) - flight status by flight number and departure/arrival date."""
    num_text = (request.args.get("flight_num") or "").strip()
    airline = (request.args.get("airline") or "").strip()
    date_type = request.args.get("date_type", "departure")
    flights, searched = [], False
    try:
        day = parse_date(request.args.get("date"))
    except ValueError:
        flash("Please enter the date as YYYY-MM-DD.", "error")
        day = None
    if num_text:
        searched = True
        if not num_text.isdigit():
            flash("The flight number must be a number, e.g. 585.", "error")
        else:
            where, params = ["f.flight_num = %s"], [int(num_text)]
            if airline:
                where.append("f.airline_name = %s")
                params.append(airline)
            if day:
                col = "f.arrival_time" if date_type == "arrival" else "f.departure_time"
                where.append(f"date({col}) = %s")
                params.append(day)
            flights = query_all(FLIGHT_SELECT + " where " + " and ".join(where) +
                                " order by f.departure_time", params)
    airlines = query_all("select name from airline order by name")
    return render_template("status.html", flights=flights, searched=searched, num=num_text,
                           airline=airline, day=day, date_type=date_type, airlines=airlines)


# ------------------------------------------------------------------ register
@app.route("/register", methods=["GET", "POST"])
def register():
    role = request.values.get("role", "customer")
    if role not in ("customer", "agent", "staff"):
        role = "customer"
    airlines = query_all("select name from airline order by name")
    if request.method == "GET":
        return render_template("register.html", role=role, airlines=airlines, form={})

    f = request.form
    error = None
    password = f.get("password", "")
    if len(password) < 6:
        error = "The password must have at least 6 characters."
    elif password != f.get("confirm", ""):
        error = "The two passwords do not match."

    try:
        if error is None and role == "customer":
            email = f.get("email", "").strip().lower()
            name = f.get("name", "").strip()
            if not email or "@" not in email or not name:
                error = "Please enter a valid email and your name."
            elif query_one("select email from customer where email = %s", (email,)):
                error = "An account with this email already exists."
            else:
                exp = parse_date(f.get("passport_expiration"))
                dob = parse_date(f.get("date_of_birth"))
                execute(
                    """insert into customer (email, name, password, building_number, street, city, state,
                       phone_number, passport_number, passport_expiration, passport_country, date_of_birth)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (email, name, md5(password), f.get("building_number", "").strip(),
                     f.get("street", "").strip(), f.get("city", "").strip(), f.get("state", "").strip(),
                     f.get("phone_number", "").strip(), f.get("passport_number", "").strip(), exp,
                     f.get("passport_country", "").strip(), dob))
        elif error is None and role == "agent":
            email = f.get("email", "").strip().lower()
            agent_id = f.get("booking_agent_id", "").strip()
            if not email or "@" not in email:
                error = "Please enter a valid email."
            elif not agent_id.isdigit():
                error = "The booking agent ID must be a number."
            elif query_one("select email from booking_agent where email = %s", (email,)):
                error = "A booking agent with this email already exists."
            elif query_one("select email from booking_agent where booking_agent_id = %s", (int(agent_id),)):
                error = "This booking agent ID is already taken."
            else:
                execute("insert into booking_agent (email, password, booking_agent_id) values (%s, %s, %s)",
                        (email, md5(password), int(agent_id)))
        elif error is None and role == "staff":
            username = f.get("username", "").strip()
            first, last = f.get("first_name", "").strip(), f.get("last_name", "").strip()
            airline = f.get("airline_name", "")
            if not username or not first or not last:
                error = "Please fill in username, first name and last name."
            elif not query_one("select name from airline where name = %s", (airline,)):
                error = "Please choose an existing airline."
            elif query_one("select username from airline_staff where username = %s", (username,)):
                error = "This username is already taken."
            else:
                # new staff start with NO permissions; an Admin of the airline must grant them
                execute("""insert into airline_staff (username, password, first_name, last_name,
                           date_of_birth, airline_name) values (%s, %s, %s, %s, %s, %s)""",
                        (username, md5(password), first, last, parse_date(f.get("date_of_birth")), airline))
    except ValueError:
        error = "Please enter dates in the format YYYY-MM-DD."

    if error:
        flash(error, "error")
        return render_template("register.html", role=role, airlines=airlines, form=f)
    flash("Registration successful. Please log in.", "success")
    return redirect(url_for("login", role=role))


# ------------------------------------------------------------------ login / logout
@app.route("/login", methods=["GET", "POST"])
def login():
    role = request.values.get("role", "customer")
    if role not in ("customer", "agent", "staff"):
        role = "customer"
    if request.method == "GET":
        if session.get("role") in HOME_ENDPOINT:
            return redirect(url_for(HOME_ENDPOINT[session["role"]]))
        return render_template("login.html", role=role)

    username = request.form.get("username", "").strip()
    password = md5(request.form.get("password", ""))
    user = None
    if role == "customer":
        user = query_one("select email as id, name from customer where email = %s and password = %s",
                         (username.lower(), password))
    elif role == "agent":
        agent_id = request.form.get("booking_agent_id", "").strip()
        if agent_id.isdigit():
            user = query_one("""select email as id, email as name from booking_agent
                                where email = %s and password = %s and booking_agent_id = %s""",
                             (username.lower(), password, int(agent_id)))
    else:
        user = query_one("""select username as id, concat(first_name, ' ', last_name) as name, airline_name
                            from airline_staff where username = %s and password = %s""",
                         (username, password))
    if user is None:
        flash("Login failed: the account information or password is incorrect.", "error")
        return render_template("login.html", role=role, username=username)

    session.clear()
    session["user"] = user["id"]
    session["role"] = role
    session["display_name"] = user["name"]
    if role == "staff":
        session["airline"] = user["airline_name"]
    flash(f"Welcome back, {user['name']}!", "success")
    return redirect(url_for(HOME_ENDPOINT[role]))


@app.route("/logout")
def logout():
    name = session.get("display_name")
    session.clear()
    return render_template("goodbye.html", name=name)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
