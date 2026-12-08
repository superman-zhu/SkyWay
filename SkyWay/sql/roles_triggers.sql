-- Air Ticket Reservation System - triggers, roles and privileges
-- Run this file THIRD (after schema.sql and sample_data.sql).
-- Works on MySQL 8 (and MariaDB 10.5+). In MySQL Workbench the DELIMITER lines are understood as they are.

use air_ticket;

-- ===========================================================================
-- 1. Triggers: business rules that the database enforces by itself
--    (the Python code checks the same rules first to give a friendly message;
--     the triggers are the last line of defence and also make the seat check race-free)
-- ===========================================================================
drop trigger if exists trg_ticket_before_insert;
drop trigger if exists trg_purchases_before_insert;

delimiter $$

-- A new ticket is accepted only if the flight exists, is still open for booking and has a free seat.
create trigger trg_ticket_before_insert
before insert on ticket
for each row
begin
    declare v_departure datetime;
    declare v_status    varchar(20);
    declare v_seats     int;
    declare v_sold      int;

    -- "for update" locks the flight row, so two customers buying the last seat at the same
    -- moment are handled one after the other instead of both counting a free seat.
    select f.departure_time, f.status, ap.seats
      into v_departure, v_status, v_seats
      from flight as f
      join airplane as ap on ap.airline_name = f.airline_name and ap.id = f.airplane_id
     where f.airline_name = new.airline_name and f.flight_num = new.flight_num
       for update;

    if v_departure is null then
        signal sqlstate '45000' set message_text = 'That flight does not exist.';
    end if;
    if v_departure <= now() or v_status not in ('upcoming', 'on-time', 'delayed') then
        signal sqlstate '45000' set message_text = 'This flight is no longer open for booking.';
    end if;

    select count(*) into v_sold
      from ticket
     where airline_name = new.airline_name and flight_num = new.flight_num;
    if v_sold >= v_seats then
        signal sqlstate '45000' set message_text = 'Sorry, this flight is full.';
    end if;
end$$

-- A purchase is accepted only if the booking agent (when there is one) works for the airline
-- of the flight, and the customer does not already hold a ticket on the same flight.
create trigger trg_purchases_before_insert
before insert on purchases
for each row
begin
    declare v_airline varchar(50);
    declare v_flight  int;

    select airline_name, flight_num into v_airline, v_flight
      from ticket where ticket_id = new.ticket_id;

    if new.booking_agent_email is not null and not exists
        (select 1 from booking_agent_work_for
          where booking_agent_email = new.booking_agent_email and airline_name = v_airline) then
        signal sqlstate '45000'
            set message_text = 'This booking agent is not authorized to sell tickets for this airline.';
    end if;

    if exists (select 1
                 from purchases as p
                 join ticket as t on p.ticket_id = t.ticket_id
                where p.customer_email = new.customer_email
                  and t.airline_name = v_airline and t.flight_num = v_flight) then
        signal sqlstate '45000'
            set message_text = 'This customer already has a ticket on this flight.';
    end if;
end$$

delimiter ;

-- ===========================================================================
-- 2. Roles and privileges
--    The web application connects with ONE database account (atrs_app). After connecting, it
--    activates the role that matches the logged-in user (SET ROLE ...), so MySQL itself refuses
--    anything outside that role, even if the Python code had a bug.
--
--    role_guest                 not logged in (search, status, login, register)
--    role_customer              customer
--    role_agent                 booking agent
--    role_staff                 airline staff without Admin / Operator permission (read only)
--    role_staff_operator        = role_staff + change flight status
--    role_staff_admin           = role_staff + create flights, airplanes, airports, grant permissions ...
--    role_staff_operator_admin  = both of the above
--    (the staff roles form a role hierarchy: a role is granted to another role)
-- ===========================================================================
drop role if exists role_guest;
drop role if exists role_customer;
drop role if exists role_agent;
drop role if exists role_staff;
drop role if exists role_staff_operator;
drop role if exists role_staff_admin;
drop role if exists role_staff_operator_admin;

create role role_guest;
create role role_customer;
create role role_agent;
create role role_staff;
create role role_staff_operator;
create role role_staff_admin;
create role role_staff_operator_admin;

-- ---- guest: public information, login and registration ----------------------
grant select on air_ticket.airline         to role_guest;
grant select on air_ticket.airport         to role_guest;
grant select on air_ticket.flight_overview to role_guest;
-- column privileges: a guest can read only what the login check needs
grant select (email, name, password)                                 on air_ticket.customer      to role_guest;
grant select (email, password, booking_agent_id)                     on air_ticket.booking_agent to role_guest;
grant select (username, password, first_name, last_name, airline_name) on air_ticket.airline_staff to role_guest;
grant insert on air_ticket.customer      to role_guest;
grant insert on air_ticket.booking_agent to role_guest;
grant insert on air_ticket.airline_staff to role_guest;

-- ---- customer ---------------------------------------------------------------
grant select on air_ticket.airline         to role_customer;
grant select on air_ticket.airport         to role_customer;
grant select on air_ticket.flight_overview to role_customer;
grant select on air_ticket.purchase_detail to role_customer;
grant select on air_ticket.customer        to role_customer;
grant update (name, password, building_number, street, city, state, phone_number,
              passport_number, passport_expiration, passport_country, date_of_birth)
      on air_ticket.customer to role_customer;
grant insert on air_ticket.ticket          to role_customer;
grant insert on air_ticket.purchases       to role_customer;

-- ---- booking agent ----------------------------------------------------------
grant select on air_ticket.airline                to role_agent;
grant select on air_ticket.airport                to role_agent;
grant select on air_ticket.flight_overview        to role_agent;
grant select on air_ticket.purchase_detail        to role_agent;
grant select on air_ticket.booking_agent_work_for to role_agent;
grant select on air_ticket.booking_agent          to role_agent;
grant update (password) on air_ticket.booking_agent to role_agent;
grant select (email, name) on air_ticket.customer to role_agent;     -- no passport / phone numbers
grant insert on air_ticket.ticket                 to role_agent;
grant insert on air_ticket.purchases              to role_agent;

-- ---- airline staff: base role (read only) -----------------------------------
grant select on air_ticket.airline                to role_staff;
grant select on air_ticket.airport                to role_staff;
grant select on air_ticket.airplane               to role_staff;
grant select on air_ticket.flight_overview        to role_staff;
grant select on air_ticket.purchase_detail        to role_staff;
grant select on air_ticket.ticket                 to role_staff;
grant select on air_ticket.purchases              to role_staff;
grant select on air_ticket.booking_agent_work_for to role_staff;
grant select on air_ticket.permission             to role_staff;
grant select on air_ticket.airline_staff          to role_staff;
grant select (email, booking_agent_id) on air_ticket.booking_agent to role_staff;
grant select (email, name, phone_number, passport_number) on air_ticket.customer to role_staff;
grant update (first_name, last_name, date_of_birth, password) on air_ticket.airline_staff to role_staff;

-- ---- airline staff with the Operator permission -----------------------------
grant role_staff to role_staff_operator;
grant select on air_ticket.flight to role_staff_operator;
grant update (status) on air_ticket.flight to role_staff_operator;

-- ---- airline staff with the Admin permission --------------------------------
grant role_staff to role_staff_admin;
grant insert on air_ticket.flight                 to role_staff_admin;
grant insert on air_ticket.airplane               to role_staff_admin;
grant insert on air_ticket.airport                to role_staff_admin;
grant insert on air_ticket.booking_agent_work_for to role_staff_admin;
grant insert on air_ticket.permission             to role_staff_admin;

-- ---- both permissions -------------------------------------------------------
grant role_staff_operator to role_staff_operator_admin;
grant role_staff_admin    to role_staff_operator_admin;

-- ===========================================================================
-- 3. The account the Flask application logs in with
--    (change the password here and in config.py if you like)
-- ===========================================================================
drop user if exists 'atrs_app'@'localhost';
drop user if exists 'atrs_app'@'127.0.0.1';
create user 'atrs_app'@'localhost'  identified by 'atrs_app_pw';
create user 'atrs_app'@'127.0.0.1' identified by 'atrs_app_pw';

-- one GRANT per role (works on both MySQL and MariaDB)
grant role_guest to 'atrs_app'@'localhost';
grant role_customer to 'atrs_app'@'localhost';
grant role_agent to 'atrs_app'@'localhost';
grant role_staff to 'atrs_app'@'localhost';
grant role_staff_operator to 'atrs_app'@'localhost';
grant role_staff_admin to 'atrs_app'@'localhost';
grant role_staff_operator_admin to 'atrs_app'@'localhost';
grant role_guest to 'atrs_app'@'127.0.0.1';
grant role_customer to 'atrs_app'@'127.0.0.1';
grant role_agent to 'atrs_app'@'127.0.0.1';
grant role_staff to 'atrs_app'@'127.0.0.1';
grant role_staff_operator to 'atrs_app'@'127.0.0.1';
grant role_staff_admin to 'atrs_app'@'127.0.0.1';
grant role_staff_operator_admin to 'atrs_app'@'127.0.0.1';
