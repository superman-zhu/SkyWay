# SkyWay · Air Ticket Reservation System (CSCI-SHU 213 Project Part 3)

Author: Jiaqi Zhu (individual project)

A Flask + MySQL web application with three kinds of users: customers, booking agents and airline staff.

## 1. Requirements

- Python 3.9 or newer
- MySQL 8 (MySQL Workbench / MAMP / any MySQL server)

## 2. Set up the database

Run the three SQL files in this order (in MySQL Workbench: File → Open SQL Script → run with the lightning-bolt button):

1. `sql/schema.sql`: creates the database `air_ticket`, all tables, CHECK constraints, indexes and two views
2. `sql/sample_data.sql`: inserts test data (3 airlines, 11 airports, about 450 flights and 1,370 tickets)
3. `sql/roles_triggers.sql`: creates the triggers, the database roles with their privileges, and the account `atrs_app`

Run them with an account that may create databases and users (for example `root`). The sample data uses dates
relative to the day you load it, so there are always past, in-progress and upcoming flights. Run all three files
again whenever you want fresh data.

## 3. Configure and run

The web app logs in as `atrs_app` (password `atrs_app_pw`, created in step 3), so you normally only need to check the
host and port in `config.py` (MAMP usually uses port 8889). You can also set `DB_HOST`, `DB_PORT`, `DB_USER`,
`DB_PASSWORD`, `DB_NAME` as environment variables.

```bash
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000 in your browser. If the connection is refused for `atrs_app`, check that step 3
ran without errors and that `DB_HOST` is `127.0.0.1` or `localhost`.

## 4. Test accounts (password for all: `123456`)

| Role | Login | Notes |
|---|---|---|
| Customer | `alice@example.com`, `bob@example.com`, … `jack@example.com` | 10 customers |
| Booking agent | `agent1@trip.com` + agent ID `1001` | works for China Eastern and Air China |
| Booking agent | `agent2@trip.com` + ID `1002` | works for China Eastern |
| Booking agent | `agent3@fly.com` + ID `1003` | works for Emirates and Air China |
| Booking agent | `newagent@trip.com` + ID `1004` | works for no airline (cannot buy until an Admin adds him) |
| Airline staff | `ce_admin` | China Eastern, Admin + Operator |
| Airline staff | `ce_operator` | China Eastern, Operator only |
| Airline staff | `ce_staff` | China Eastern, no permission |
| Airline staff | `ac_admin` / `ek_admin` | Admin + Operator of Air China / Emirates |

Useful test cases: China Eastern flight `999` (PVG→HKG) is full (2 seats, 2 tickets);
China Eastern `998` and Air China `1999` are in progress (they do not appear in flight search and cannot be bought; the application and the trigger both refuse them).

## 5. Database design and security

- **Roles and privileges** (`sql/roles_triggers.sql`): the app connects with one account and activates a role after
  login (`SET ROLE`): `role_guest`, `role_customer`, `role_agent`, `role_staff`, `role_staff_operator`,
  `role_staff_admin`, `role_staff_operator_admin` (the staff roles are built on each other). Each role gets only the
  `grant`s it needs, some of them on single columns. For example a customer cannot update `flight`, and an agent
  cannot read passport numbers. Admin / Operator permissions are still checked in Python on every action as well.
- **Views**: `flight_overview` (flight + cities + seats + tickets sold) and `purchase_detail` (ticket + customer +
  agent + flight) replace the long repeated joins. They contain no passwords.
- **Triggers**: a ticket is accepted only for an open flight with a free seat (the flight row is locked first, so the
  last seat cannot be sold twice); a purchase is accepted only from an authorized booking agent and only once per
  customer and flight.
- **CHECK constraints**: price >= 0, valid flight status, arrival after departure, different airports, seats > 0,
  valid permission names.
- **Indexes**: five secondary B+-tree indexes for flight search and for the date-range queries of customers, agents
  and staff (see `docs/use_cases_and_queries.md`).
- Passwords are stored as `md5(password)`; login compares `md5` of the input with the stored hash.
- Every SQL statement uses prepared statements (`cursor(prepared=True)`), so form input is never pasted into SQL.
- Every page after login checks the session and looks the user up in the database again.
- Admin / Operator permissions, the staff member's airline, and the airlines a booking agent works for are
  checked in the database on the server for every action, not only hidden in the interface.
- MySQL has no row-level security, so "a customer sees only their own tickets" is still enforced by the `where`
  clauses in the Python code.

## Profile photo and sliding login tabs

- **Profile photo**: open *My profile*, click *Choose photo*, preview it and click *Save photo*. PNG, JPG, GIF or WebP, up to 2 MB.
  The picture is saved as a file in `static/avatars/` (named after a hash of the role and user), so no SQL change is needed.
  The file type is checked from the first bytes of the file, not only from its name. It is shown in the top bar.
- **Home after login**: *Home* and the logo take a logged-in user to their own dashboard; the public landing page is only for visitors.
- **Find flights**: for a logged-in customer or booking agent the *Find flights* menu opens their own search page (with Buy / Book buttons). Only visitors who are not logged in see the public search page with "Log in to book".
- **Login / register tabs**: switching between Customer, Booking agent and Airline staff slides only the form inside the right panel
  (the page does not reload); the address bar still updates to `?role=...`.

## AI flight assistant (optional)

Customers have an extra menu item, **AI assistant**: a chat page that turns a sentence such as "明天上海到香港有没有空位？"
into a flight search. It uses the DeepSeek API when `DEEPSEEK_API_KEY` is set and a simple rule-based parser otherwise.
The model only extracts search settings; the flights always come from the database through the normal parameterised
query. Setup, design and security notes are in `AI_ASSISTANT.md`.
