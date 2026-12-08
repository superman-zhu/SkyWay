# List of files

## Python (application code)

| File | What is in it |
|---|---|
| `app.py` | Creates the Flask app, registers the three blueprints and template filters. Public use cases: public home page (`/`; a logged-in user is redirected to their own dashboard home), search upcoming flights (`/search`; a logged-in customer or booking agent is redirected to their own search page, which has the Buy / Book buttons), flight status (`/status`). Registration for the 3 user types (`/register`), login (`/login`) and logout (`/logout`). |
| `account.py` | "My profile" for all three user types: personal information, change password, and the profile photo (upload / remove; the picture is stored as a file in `static/avatars/`, the file type is checked from its first bytes, max 2 MB). |
| `ai_chat.py` | AI flight assistant for customers (`/customer/assistant`): DeepSeek call that only returns search parameters, checks of those parameters, rule-based fallback, search and answer text. See `AI_ASSISTANT.md`. |
| `customer.py` | Customer use cases (`/customer/...`): home page, view my flights, search & purchase tickets, track my spending. |
| `agent.py` | Booking agent use cases (`/agent/...`): home page, view my flights, search & purchase tickets for customers, view my commission, view top customers. |
| `staff.py` | Airline staff use cases (`/staff/...`): view flights and passengers, create flights, change flight status, add airplanes, add airports, booking agent rankings and adding agents, frequent customers, ticket reports, revenue comparison, top destinations, grant permissions. |
| `common.py` | Code shared by several components: md5 hashing, `role_required` login check, permission check, date parsing, flight search query (on the `flight_overview` view), ticket purchase transaction (friendly checks; the triggers repeat them in the database). |
| `db.py` | Database connection (one per request) that activates the database role of the logged-in user (`SET ROLE`), and helpers `query_all`, `query_one`, `execute`, all using prepared statements. |
| `config.py` | MySQL connection settings (the `atrs_app` account created by `roles_triggers.sql`), secret key, commission rate (10%), list of flight statuses. |
| `requirements.txt` | Python packages: Flask, mysql-connector-python, python-dotenv (reads `.env` for the AI assistant key). |

## SQL

| File | What is in it |
|---|---|
| `sql/schema.sql` | `create table` statements (Part 2 schema with small changes: auto-increment ticket id, unique agent id, longer password columns), CHECK constraints, secondary indexes, and the views `flight_overview` and `purchase_detail`. Run first. |
| `sql/sample_data.sql` | Test data: airlines, airports, airplanes, customers, agents, staff with permissions, flights and tickets. Run second. |
| `sql/roles_triggers.sql` | Triggers (open flight / free seat / authorized agent / no duplicate ticket), the database roles with their `grant` statements, and the `atrs_app` account used by the web app. Run third. |

## Templates (HTML, Jinja2)

| File | What is in it |
|---|---|
| `templates/base.html` | Page frame: top navigation bar (Home goes to the user's dashboard after login, Find flights opens the customer's or agent's own search page, profile photo in the user chip), flash messages, footer, scripts. |
| `templates/icons.html` | Line icons (SVG) used everywhere instead of emoji: `{{ icon('ticket') }}`. |
| `templates/dash.html` | Dashboard frame with the left menu for customers, agents and staff. |
| `templates/macros.html` | Reusable pieces: boarding-pass style flight card with buy button, search form, date range form, chart, status badge, empty state. |
| `templates/index.html` | Public home page with flight search and flight status forms. |
| `templates/search_results.html` | Flight search results (public, customer "Buy", agent "Book for customer"). |
| `templates/status.html` | Flight status lookup page. |
| `templates/login.html`, `register.html`, `goodbye.html` | Login (3 roles), registration (3 roles) and logout pages. The three role tabs slide the form sideways inside the right panel. |
| `templates/profile.html` | My profile page (profile photo, account details, personal information, change password); shared by the 3 roles. |
| `templates/customer/assistant.html`, `_chat_flights.html` | AI assistant chat page and the flight cards shown inside it. |
| `templates/customer/home.html` | Customer home page (upcoming trips, spending summary, quick search). |
| `templates/customer/flights.html` | View my flights with filters (upcoming / past / all, dates, source, destination). |
| `templates/customer/spending.html` | Track my spending: past-year total and month-wise bar chart. |
| `templates/agent/home.html` | Agent home page (30-day commission, upcoming bookings). |
| `templates/agent/flights.html` | Flights the agent booked, with filters. |
| `templates/agent/commission.html` | Commission of the past 30 days and of a chosen range. |
| `templates/agent/top_customers.html` | Top 5 customers by tickets and by commission, with bar charts. |
| `templates/staff/home.html` | Staff home page (permissions, stats, next 30 days flights). |
| `templates/staff/flights.html` | Airline flights (default next 30 days, filters) and status change. |
| `templates/staff/flight_customers.html` | Passengers of one flight. |
| `templates/staff/create_flight.html` | Create flight form + upcoming flights. |
| `templates/staff/airplanes.html` | Add airplane + all airplanes of the airline. |
| `templates/staff/airports.html` | Add airport + all airports. |
| `templates/staff/agents.html` | Top booking agents and adding an agent to the airline. |
| `templates/staff/customers.html` | Most frequent customer and flights of one customer on this airline. |
| `templates/staff/reports.html` | Tickets sold (last month / year / range) and month-wise bar chart. |
| `templates/staff/revenue.html` | Pie charts of direct vs indirect revenue (last month, last year). |
| `templates/staff/destinations.html` | Top 3 destinations (last 3 months, last year). |
| `templates/staff/permissions.html` | Grant Admin / Operator permission to staff of the same airline. |

## Static files

| File | What is in it |
|---|---|
| `static/css/style.css` | All page styles, including the page-transition and hover animations (switched off when the system asks for reduced motion). |
| `static/js/app.js` | Charts, swap button on search forms, page transitions, count-up numbers, departure board, sliding login/register tabs, profile photo preview. |
| `static/avatars/` | Uploaded profile photos (created by the app; empty at the start). |
| `static/js/chat.js`, `static/css/chat.css` | Behaviour and styles of the AI assistant chat. |
| `static/js/chart.umd.min.js` | Chart.js library (bar and pie charts), included so the app works offline. |

## Documents

| File | What is in it |
|---|---|
| `README.md` | How to install, run and log in with the test accounts. |
| `AI_ASSISTANT.md` | Setup, design, security notes and file list of the AI assistant. |
| `docs/file_list.md` | This file. |
| `docs/use_cases_and_queries.md` | Every use case and the SQL queries it runs. |
| `.env` | Current environment. |
| `.env.example` | Template for `.env` (DeepSeek key placeholder). Copy it to `.env` and fill in your key; do not hand in `.env`. |
| `.gitignore` | Keeps `.env`, `__pycache__/` and uploaded photos out of version control. |