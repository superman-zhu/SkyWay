# Use cases and the queries they execute

All queries are run as prepared statements; `%s` marks a parameter that comes from the form or the session.
`now()` / `curdate()` are the current time and date. Commission rate = 10% of the ticket price.

Two views (defined in `sql/schema.sql`) hide the repeated joins:

```sql
-- one row per flight: city names, seats of the airplane, tickets sold so far
create view flight_overview as
select f.airline_name, f.flight_num, f.departure_airport, d.city as departure_city, f.departure_time,
       f.arrival_airport, a.city as arrival_city, f.arrival_time, f.price, f.status, f.airplane_id, ap.seats,
       (select count(*) from ticket t
         where t.airline_name = f.airline_name and t.flight_num = f.flight_num) as sold
from flight f join airport d on f.departure_airport = d.name join airport a on f.arrival_airport = a.name
join airplane ap on ap.airline_name = f.airline_name and ap.id = f.airplane_id;

-- one row per sold ticket: customer, agent, purchase date and the flight (no passwords or passports)
create view purchase_detail as
select p.ticket_id, p.customer_email, c.name as customer_name, p.booking_agent_email, p.purchase_date,
       t.airline_name, t.flight_num, f.departure_airport, d.city as departure_city, f.departure_time,
       f.arrival_airport, a.city as arrival_city, f.arrival_time, f.price, f.status
from purchases p join customer c on p.customer_email = c.email join ticket t on p.ticket_id = t.ticket_id
join flight f on t.airline_name = f.airline_name and t.flight_num = f.flight_num
join airport d on f.departure_airport = d.name join airport a on f.arrival_airport = a.name;
```

`FLIGHT_SELECT` in `common.py` is simply `select ... from flight_overview as f`; it is used by search, status and
the staff pages. Everything below that reads purchases uses `purchase_detail` (alias `p`).

The web application connects as one MySQL account and activates a **role** for each request
(`role_guest`, `role_customer`, `role_agent`, `role_staff`, `role_staff_operator`, `role_staff_admin`,
`role_staff_operator_admin`), so MySQL itself refuses statements outside the role. See `sql/roles_triggers.sql`.

---

## 1. Public use cases (no login needed)

### 1a. Search upcoming flights (`/search`, also used by customers and agents)
Source/destination can be an airport code (exact) or a city (partial match); the date is optional.
```sql
FLIGHT_SELECT
where f.departure_time > now()
  and f.status in ('upcoming', 'on-time', 'delayed')
  and (upper(f.departure_airport) = upper(%s) or upper(f.departure_city) like upper(%s))   -- only if "from" given
  and (upper(f.arrival_airport) = upper(%s) or upper(f.arrival_city) like upper(%s))       -- only if "to" given
  and date(f.departure_time) = %s                                                -- only if date given
order by f.departure_time
```

### 1b. Flight status (`/status`)
By flight number, optionally airline, and a departure **or** arrival date.
```sql
FLIGHT_SELECT
where f.flight_num = %s
  and f.airline_name = %s                 -- optional
  and date(f.departure_time) = %s         -- or date(f.arrival_time) = %s
order by f.departure_time
```

## 2. Register (`/register`)
Checks that the account does not exist, then inserts with the md5 hash of the password.
```sql
-- customer
select email from customer where email = %s;
insert into customer (email, name, password, building_number, street, city, state, phone_number,
                      passport_number, passport_expiration, passport_country, date_of_birth)
values (%s, %s, md5_of_password, %s, %s, %s, %s, %s, %s, %s, %s, %s);
-- booking agent (email and agent id must both be unique)
select email from booking_agent where email = %s;
select email from booking_agent where booking_agent_id = %s;
insert into booking_agent (email, password, booking_agent_id) values (%s, %s, %s);
-- airline staff (airline must exist; new staff get NO permission)
select name from airline where name = %s;
select username from airline_staff where username = %s;
insert into airline_staff (username, password, first_name, last_name, date_of_birth, airline_name)
values (%s, %s, %s, %s, %s, %s);
```

## 3. Login (`/login`) and Logout (`/logout`)
```sql
select email as id, name from customer where email = %s and password = %s;              -- password = md5(input)
select email as id, email as name from booking_agent
 where email = %s and password = %s and booking_agent_id = %s;
select username as id, concat(first_name, ' ', last_name) as name, airline_name
  from airline_staff where username = %s and password = %s;
```
On success the username, role and display name are stored in the session and the user is sent to their home page.
On failure an error message is shown. Every later page re-checks the session user in the database, e.g.
`select email from customer where email = %s`. Logout clears the session and shows a goodbye page.

---

## 4. Customer use cases (`customer.py`)

### Home page
Next 5 upcoming flights (query of 4.1), spending of the past year (query of 4.4) and
```sql
select count(*) as n from purchase_detail where customer_email = %s;
select count(*) as n from purchase_detail where customer_email = %s and departure_time > now();
```

### 4.1 View my flights (`/customer/flights`)
Default: upcoming flights. Filters: past / all, departure date range, source, destination.
```sql
select p.ticket_id, p.purchase_date, p.booking_agent_email, p.airline_name, p.flight_num,
       p.departure_airport, p.departure_city, p.departure_time,
       p.arrival_airport, p.arrival_city, p.arrival_time, p.price, p.status
from purchase_detail p
where p.customer_email = %s
  and p.departure_time > now()                 -- "upcoming" (or <= now() for "past")
  and date(p.departure_time) >= %s and date(p.departure_time) <= %s     -- optional
  and (... source / destination filters as in 1a, on p.departure_city / p.arrival_city ...)
order by p.departure_time
```

### 4.2 Purchase tickets (`/customer/purchase`) and 4.3 Search for flights (`/customer/search`)
Search uses query 1a. Buying runs one transaction (`purchase_ticket` in `common.py`):
```sql
select departure_time, status, price, seats, sold from flight_overview
where airline_name = %s and flight_num = %s;                                     -- open for booking? seats left?
select count(*) as n from purchase_detail
 where customer_email = %s and airline_name = %s and flight_num = %s;           -- already has a ticket?
insert into ticket (airline_name, flight_num) values (%s, %s);                  -- ticket_id auto-increment
insert into purchases (ticket_id, customer_email, booking_agent_email, purchase_date)
values (%s, %s, null, curdate());
commit;
```
The purchase is refused if the flight does not exist, has departed or is not bookable, is full
(`sold >= seats`), or the customer already holds a ticket on it.
The same rules are enforced again inside the database by two triggers (`sql/roles_triggers.sql`):
`trg_ticket_before_insert` locks the flight row (`for update`), then rejects a departed / closed / full flight, and
`trg_purchases_before_insert` rejects an unauthorized booking agent or a duplicate ticket. A trigger error
(SQLSTATE 45000) is caught in `purchase_ticket` and its message is shown to the user.

### 4.4 Track my spending (`/customer/spending`)
Default: total of the past year and a month-wise bar chart of the last 6 months; the user can choose a range.
```sql
select coalesce(sum(p.price), 0) as total, count(*) as tickets
from purchase_detail p
where p.customer_email = %s and p.purchase_date between %s and %s;

select year(p.purchase_date) as y, month(p.purchase_date) as m, sum(p.price) as spent
from purchase_detail p
where p.customer_email = %s and p.purchase_date between %s and %s
group by year(p.purchase_date), month(p.purchase_date);
```
Months with no purchase are filled with 0 in Python so the chart shows every month.

### 4.5 Logout: see 3.

---

## 5. Booking agent use cases (`agent.py`)

Airlines the agent works for:
```sql
select airline_name from booking_agent_work_for where booking_agent_email = %s order by airline_name;
```

### Home page
30-day commission (query 5.4), next 5 bookings, and the agent's id:
```sql
select p.ticket_id, p.customer_email, p.customer_name, p.airline_name, p.flight_num,
       p.departure_airport, p.arrival_airport, p.departure_time, p.status
from purchase_detail p
where p.booking_agent_email = %s and p.departure_time > now()
order by p.departure_time limit 5;
```

### 5.1 View my flights (`/agent/flights`)
Default: upcoming. Filters: past / all, dates, source, destination, customer name/email.
```sql
select p.ticket_id, p.purchase_date, p.customer_email, p.customer_name, p.airline_name, p.flight_num,
       p.departure_airport, p.departure_city, p.departure_time, p.arrival_airport,
       p.arrival_city, p.arrival_time, p.price, p.status, p.price * 0.10 as commission
from purchase_detail p
where p.booking_agent_email = %s
  and p.departure_time > now()                                   -- or <= now() / no condition
  and (p.customer_email like %s or p.customer_name like %s)      -- optional
  and (... date, source and destination filters ...)
order by p.departure_time
```

### 5.2 Purchase tickets for a customer (`/agent/purchase`) and 5.3 Search for flights (`/agent/search`)
Search uses query 1a; flights of airlines the agent does not work for show no Book button.
Before buying, the server checks:
```sql
select 1 as ok from booking_agent_work_for where booking_agent_email = %s and airline_name = %s;
select email from customer where email = %s;
```
Then the same transaction as 4.2, with `booking_agent_email` = the agent's email.

### 5.4 View my commission (`/agent/commission`)
Default: past 30 days; a date range can be chosen.
```sql
select coalesce(sum(p.price), 0) * 0.10 as commission, count(*) as tickets
from purchase_detail p
where p.booking_agent_email = %s and p.purchase_date between %s and %s;
```
Average commission per ticket = commission / tickets.

### 5.5 View top customers (`/agent/top-customers`)
```sql
-- top 5 by number of tickets, past 6 months
select p.customer_email as email, p.customer_name as name, count(*) as tickets
from purchase_detail p
where p.booking_agent_email = %s and p.purchase_date >= date_sub(curdate(), interval 6 month)
group by p.customer_email, p.customer_name order by tickets desc, p.customer_name limit 5;

-- top 5 by commission, past year
select p.customer_email as email, p.customer_name as name, sum(p.price) * 0.10 as commission
from purchase_detail p
where p.booking_agent_email = %s and p.purchase_date >= date_sub(curdate(), interval 1 year)
group by p.customer_email, p.customer_name order by commission desc, p.customer_name limit 5;
```
Each list is shown as a bar chart (customers on the x-axis).

---

## 6. Airline staff use cases (`staff.py`)

The staff member's airline and permissions are always read from the database:
```sql
select airline_name from airline_staff where username = %s;
select 1 as ok from permission where airline_staff_username = %s and permission = %s;   -- 'Admin' / 'Operator'
```
Every query below is limited to that airline (`airline_name = %s`).

### Home page
Next 30 days flights (query 6.1) and counts:
```sql
select (select count(*) from airplane where airline_name = %s) as planes,
       (select count(*) from flight_overview where airline_name = %s and departure_time > now()) as future,
       (select count(*) from purchase_detail
         where airline_name = %s and purchase_date >= date_sub(curdate(), interval 1 month)) as sold_month,
       (select count(*) from booking_agent_work_for where airline_name = %s) as agents;
```

### 6.1 View my flights (`/staff/flights`) and customers of a flight (`/staff/flights/<num>/customers`)
```sql
-- default: next 30 days
FLIGHT_SELECT where f.airline_name = %s and f.departure_time > now()
              and f.departure_time <= date_add(now(), interval 30 day) order by f.departure_time;
-- with filters: past / current / future by date range, source, destination
FLIGHT_SELECT where f.airline_name = %s and date(f.departure_time) >= %s and date(f.departure_time) <= %s
              and (... source / destination filters ...) order by f.departure_time;
-- passengers of one flight
select t.ticket_id, c.email, c.name, c.phone_number, c.passport_number, p.purchase_date, p.booking_agent_email
from ticket t join purchases p on t.ticket_id = p.ticket_id join customer c on p.customer_email = c.email
where t.airline_name = %s and t.flight_num = %s order by c.name;
```

### 6.2 Create new flights (`/staff/flights/create`, Admin only)
Checks, then insert:
```sql
select 1 from flight_overview where airline_name = %s and flight_num = %s;  -- number must be new
select name from airport where name = %s;                                   -- both airports exist
select id from airplane where airline_name = %s and id = %s;                -- plane belongs to the airline
insert into flight (airline_name, flight_num, departure_airport, departure_time, arrival_airport,
                    arrival_time, price, status, airplane_id)
values (%s, %s, %s, %s, %s, %s, %s, %s, %s);
```
Also checked in Python: airports differ, arrival is after departure, price ≥ 0, valid status.
The database repeats these rules as CHECK constraints (`price >= 0`, valid `status`, `arrival_time > departure_time`,
`departure_airport <> arrival_airport`; `seats > 0` for airplanes).
The page then lists the airline's flights of the next 30 days (6.1).

### 6.3 Change status of flights (`/staff/flights/status`, Operator only)
```sql
update flight set status = %s where airline_name = %s and flight_num = %s;
```
Status must be one of upcoming / on-time / delayed / in-progress / landed / cancelled.

### 6.4 Add airplane (`/staff/airplanes`, Admin only)
```sql
select id from airplane where airline_name = %s and id = %s;               -- id must be new
insert into airplane (airline_name, id, seats) values (%s, %s, %s);
-- confirmation page: all airplanes of the airline
select ap.id, ap.seats, (select count(*) from flight_overview f where f.airline_name = ap.airline_name
                         and f.airplane_id = ap.id) as flights
from airplane ap where ap.airline_name = %s order by ap.id;
```

### 6.5 Add new airport (`/staff/airports`, Admin only)
```sql
select name from airport where name = %s;
insert into airport (name, city) values (%s, %s);
select name, city from airport order by city, name;
```

### 6.6 View all the booking agents (`/staff/agents`)
```sql
-- top 5 by tickets sold, past month (and the same with interval 1 year)
select p.booking_agent_email as email, b.booking_agent_id, count(*) as tickets
from purchase_detail p
join booking_agent b on p.booking_agent_email = b.email
where p.airline_name = %s and p.purchase_date >= date_sub(curdate(), interval 1 month)
group by p.booking_agent_email, b.booking_agent_id order by tickets desc, email limit 5;

-- top 5 by commission, past year
select p.booking_agent_email as email, b.booking_agent_id, sum(p.price) * 0.10 as commission, count(*) as tickets
from purchase_detail p
join booking_agent b on p.booking_agent_email = b.email
where p.airline_name = %s and p.purchase_date >= date_sub(curdate(), interval 1 year)
group by p.booking_agent_email, b.booking_agent_id order by commission desc, email limit 5;
```

### 6.7 View frequent customers (`/staff/customers`)
```sql
-- customers with the most tickets on this airline in the past year (the first one, plus ties, is "most frequent")
select p.customer_email as email, p.customer_name as name, count(*) as tickets
from purchase_detail p
where p.airline_name = %s and p.purchase_date >= date_sub(curdate(), interval 1 year)
group by p.customer_email, p.customer_name order by tickets desc, p.customer_name limit 5;

-- all flights a particular customer has taken on this airline
select p.ticket_id, p.purchase_date, p.airline_name, p.flight_num, p.departure_airport, p.departure_city,
       p.departure_time, p.arrival_airport, p.arrival_city, p.arrival_time, p.price, p.status
from purchase_detail p
where p.airline_name = %s and p.customer_email = %s order by p.departure_time desc;
```

### 6.8 View reports (`/staff/reports`)
```sql
-- total tickets sold (last 30 days, last 365 days, or a chosen range)
select count(*) as n from purchase_detail p
where p.airline_name = %s and p.purchase_date between %s and %s;
-- month-wise tickets sold for the bar chart
select year(p.purchase_date) as y, month(p.purchase_date) as m, count(*) as n
from purchase_detail p
where p.airline_name = %s and p.purchase_date between %s and %s
group by year(p.purchase_date), month(p.purchase_date);
```

### 6.9 Comparison of revenue earned (`/staff/revenue`)
Run for `interval 1 month` and `interval 1 year`; drawn as two pie charts.
```sql
select coalesce(sum(case when p.booking_agent_email is null then p.price else 0 end), 0) as direct,
       coalesce(sum(case when p.booking_agent_email is not null then p.price else 0 end), 0) as indirect
from purchase_detail p
where p.airline_name = %s and p.purchase_date >= date_sub(curdate(), interval 1 month);
```

### 6.10 View top destinations (`/staff/destinations`)
Run for `interval 3 month` and `interval 1 year`: arrival cities of flights that departed in the period,
ranked by tickets sold.
```sql
select p.arrival_city as city, count(*) as tickets
from purchase_detail p
where p.airline_name = %s and p.departure_time >= date_sub(now(), interval 3 month) and p.departure_time <= now()
group by p.arrival_city order by tickets desc, p.arrival_city limit 3;
```

### 6.11 Grant new permissions (`/staff/permissions`, Admin only)
```sql
select airline_name from airline_staff where username = %s;     -- target must be in the same airline
select 1 from permission where airline_staff_username = %s and permission = %s;   -- not already granted
insert into permission (airline_staff_username, permission) values (%s, %s);
-- list of staff of the airline with their permissions
select s.username, s.first_name, s.last_name,
       group_concat(p.permission order by p.permission separator ', ') as perms
from airline_staff s left outer join permission p on s.username = p.airline_staff_username
where s.airline_name = %s group by s.username, s.first_name, s.last_name order by s.username;
```

### 6.12 Add booking agents (`/staff/agents`, Admin only)
```sql
select email from booking_agent where email = %s;                                  -- agent must be registered
select 1 from booking_agent_work_for where booking_agent_email = %s and airline_name = %s;   -- not yet added
insert into booking_agent_work_for (booking_agent_email, airline_name) values (%s, %s);
```
After this the agent can buy tickets of this airline (checked in 5.2).

### 6.13 Logout: see 3.

---

## How unauthorized actions are prevented
- `role_required(role)` (common.py): every customer / agent / staff page requires a session of that role and
  re-checks the user in the database; otherwise the user is sent to the login page.
- `permission_required('Admin' / 'Operator')` and `has_permission` (staff.py / common.py): query the
  `permission` table on every protected request, so a staff member without the permission gets
  "Access denied" even if they send the HTTP request directly.
- Staff can only see and change data of their own airline (airline read from the database, not from the form).
- Agents can only buy for airlines listed in `booking_agent_work_for`; this is checked on the server.
- All user input goes through prepared statements, so it cannot change the SQL.
- **Database roles** (`sql/roles_triggers.sql`): after connecting, `db.py` runs `SET ROLE` for the logged-in user
  (guest, customer, agent, or one of four staff roles chosen from the `permission` table). Each role holds only the
  privileges it needs: for example `role_customer` can insert into `ticket` / `purchases` but cannot update `flight`,
  and an agent can read only `email` and `name` of customers (column privileges), never passports.
- **Triggers** enforce the booking rules (open flight, free seat, authorized agent, no duplicate ticket) and
  **CHECK constraints** enforce valid prices, statuses and times, even if a statement bypasses the Python checks.

## Index design
InnoDB builds a clustering index on every primary key and an index on every foreign key. Extra B+-tree indexes
(see the end of `sql/schema.sql`):

| Index | Query it serves |
|---|---|
| `flight (departure_airport, arrival_airport, departure_time)` | flight search: equality on the airports, range on the time (also covers the foreign key on `departure_airport`) |
| `flight (airline_name, departure_time)` | staff pages: one airline's flights in a time range |
| `purchases (booking_agent_email, purchase_date)` | agent commission, top customers, staff agent rankings |
| `purchases (customer_email, purchase_date)` | customer spending and "my flights" |
| `purchases (purchase_date)` | staff reports over a date range |

Equality columns come first and the range column last, so one index serves "column = value and date in range".
