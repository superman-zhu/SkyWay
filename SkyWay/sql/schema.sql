-- Air Ticket Reservation System - table definitions
-- Based on the Part 2 relational schema. Small changes for Part 3:
--   * ticket.ticket_id is AUTO_INCREMENT so new tickets get a unique id
--   * booking_agent.booking_agent_id is UNIQUE
--   * password columns are varchar(64) to hold md5 hashes
--   * flight.status keeps one of: upcoming / on-time / delayed / in-progress / landed / cancelled
--   * CHECK constraints, indexes and two views were added (see the end of this file)
--
-- Run order:  1. schema.sql   2. sample_data.sql   3. roles_triggers.sql
--   (the triggers must be created after the sample data, because the sample data contains
--    tickets of flights that have already departed)

drop database if exists air_ticket;
create database air_ticket;
use air_ticket;

create table airline (
    name        varchar(50),
    primary key (name)
);

create table airport (
    name        varchar(50),
    city        varchar(50) not null,
    primary key (name)
);

-- weak entity set, identified by airline through owned_by
create table airplane (
    airline_name    varchar(50),
    id              int,
    seats           int not null check (seats > 0),
    primary key (airline_name, id),
    foreign key (airline_name) references airline(name)
);

-- weak entity set, identified by airline through operated_by
create table flight (
    airline_name        varchar(50),
    flight_num          int,
    departure_airport   varchar(50) not null,
    departure_time      datetime not null,
    arrival_airport     varchar(50) not null,
    arrival_time        datetime not null,
    price               numeric(10,2) not null check (price >= 0),
    status              varchar(20) not null,
    airplane_id         int not null,
    primary key (airline_name, flight_num),
    constraint chk_flight_status check (status in
        ('upcoming', 'on-time', 'delayed', 'in-progress', 'landed', 'cancelled')),
    constraint chk_flight_times check (arrival_time > departure_time),
    constraint chk_flight_airports check (departure_airport <> arrival_airport),
    foreign key (airline_name) references airline(name),
    foreign key (departure_airport) references airport(name),
    foreign key (arrival_airport) references airport(name),
    foreign key (airline_name, airplane_id) references airplane(airline_name, id)
);

create table ticket (
    ticket_id       int auto_increment,
    airline_name    varchar(50) not null,
    flight_num      int not null,
    primary key (ticket_id),
    foreign key (airline_name, flight_num) references flight(airline_name, flight_num)
);

create table customer (
    email               varchar(50),
    name                varchar(50) not null,
    password            varchar(64) not null,
    building_number     varchar(30),
    street              varchar(50),
    city                varchar(50),
    state               varchar(50),
    phone_number        varchar(20),
    passport_number     varchar(30),
    passport_expiration date,
    passport_country    varchar(50),
    date_of_birth       date,
    primary key (email)
);

create table booking_agent (
    email               varchar(50),
    password            varchar(64) not null,
    booking_agent_id    int not null check (booking_agent_id > 0),
    primary key (email),
    unique (booking_agent_id)
);

-- booking_agent_email is null when a customer buys directly,
-- so it cannot be part of the primary key
create table purchases (
    ticket_id           int,
    customer_email      varchar(50),
    booking_agent_email varchar(50),
    purchase_date       date not null,
    primary key (ticket_id, customer_email),
    foreign key (ticket_id) references ticket(ticket_id),
    foreign key (customer_email) references customer(email),
    foreign key (booking_agent_email) references booking_agent(email)
);

create table booking_agent_work_for (
    booking_agent_email varchar(50),
    airline_name        varchar(50),
    primary key (booking_agent_email, airline_name),
    foreign key (booking_agent_email) references booking_agent(email),
    foreign key (airline_name) references airline(name)
);

create table airline_staff (
    username        varchar(50),
    password        varchar(64) not null,
    first_name      varchar(50) not null,
    last_name       varchar(50) not null,
    date_of_birth   date,
    airline_name    varchar(50) not null,
    primary key (username),
    foreign key (airline_name) references airline(name)
);

-- multivalued attribute {permission}: 'Admin' or 'Operator'
create table permission (
    airline_staff_username  varchar(50),
    permission              varchar(20) check (permission in ('Admin', 'Operator')),
    primary key (airline_staff_username, permission),
    foreign key (airline_staff_username) references airline_staff(username)
);


-- ---------------------------------------------------------------------------
-- Indexes (index design)
-- InnoDB already builds an index for every primary key (clustering index) and every
-- foreign key. The indexes below are secondary B+-tree indexes for the queries the
-- application runs most often.
-- ---------------------------------------------------------------------------

-- Flight search: "from X to Y on a date". Equality columns first, the range column (time) last.
create index idx_flight_route on flight (departure_airport, arrival_airport, departure_time);

-- Airline staff pages: "my airline's flights in the next 30 days" (equality on airline, range on time).
create index idx_flight_airline_time on flight (airline_name, departure_time);

-- Booking agent pages: commission and top customers filter by agent, then by purchase date range.
create index idx_purchases_agent_date on purchases (booking_agent_email, purchase_date);

-- Customer pages: my spending / my flights filter by customer, then by purchase date range.
create index idx_purchases_customer_date on purchases (customer_email, purchase_date);

-- Staff reports: tickets sold between two dates for the whole airline.
create index idx_purchases_date on purchases (purchase_date);

-- ---------------------------------------------------------------------------
-- Views
-- ---------------------------------------------------------------------------

-- One row per flight with the city names, the seat count of the airplane and the number of
-- tickets sold. Used by flight search, flight status, purchase and the staff flight lists.
create view flight_overview as
select f.airline_name, f.flight_num,
       f.departure_airport, d.city as departure_city, f.departure_time,
       f.arrival_airport,   a.city as arrival_city,   f.arrival_time,
       f.price, f.status, f.airplane_id, ap.seats,
       (select count(*) from ticket as t
         where t.airline_name = f.airline_name and t.flight_num = f.flight_num) as sold
from flight as f
join airport  as d  on f.departure_airport = d.name
join airport  as a  on f.arrival_airport   = a.name
join airplane as ap on ap.airline_name = f.airline_name and ap.id = f.airplane_id;

-- One row per sold ticket: who bought it, through which agent, and the flight it is for.
-- Used by every "my flights", spending, commission, report and revenue query.
-- It leaves out passwords, passports and phone numbers.
create view purchase_detail as
select p.ticket_id, p.customer_email, c.name as customer_name, p.booking_agent_email, p.purchase_date,
       t.airline_name, t.flight_num,
       f.departure_airport, d.city as departure_city, f.departure_time,
       f.arrival_airport,   a.city as arrival_city,   f.arrival_time,
       f.price, f.status
from purchases as p
join customer as c on p.customer_email = c.email
join ticket   as t on p.ticket_id = t.ticket_id
join flight   as f on t.airline_name = f.airline_name and t.flight_num = f.flight_num
join airport  as d on f.departure_airport = d.name
join airport  as a on f.arrival_airport   = a.name;
