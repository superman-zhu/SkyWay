"""Database helpers. Every query goes through a prepared statement (cursor(prepared=True)),
so user input is always sent as a parameter and never pasted into the SQL text.

Roles: the app logs in to MySQL with one account and then activates the database role that matches
the logged-in user (SET ROLE). The roles and their privileges are defined in sql/roles_triggers.sql,
so MySQL itself refuses any statement outside the role."""
import mysql.connector
from flask import g, session

from config import DB_CONFIG

# fixed role names (never built from user input)
ROLE_FOR_USER_TYPE = {"customer": "role_customer", "agent": "role_agent"}


def staff_role(conn, username):
    """Pick the staff role from the permission table. First act as the read-only staff role
    (enough to read the permission table), then switch to the role that fits the permissions."""
    cur = conn.cursor()
    cur.execute("set role role_staff")
    cur.close()
    conn.database = DB_CONFIG["database"]
    cur = conn.cursor(prepared=True)
    try:
        cur.execute("select permission from permission where airline_staff_username = %s", (username,))
        perms = {row[0] for row in cur.fetchall()}
    finally:
        cur.close()
    if conn.in_transaction:
        conn.commit()                                   # end the read-only transaction
    if {"Admin", "Operator"} <= perms:
        return "role_staff_operator_admin"
    if "Admin" in perms:
        return "role_staff_admin"
    if "Operator" in perms:
        return "role_staff_operator"
    return "role_staff"


def activate_role(conn):
    """Activate the database role for this request and select the database."""
    user_type, user = session.get("role"), session.get("user")
    if user_type == "staff" and user:
        role = staff_role(conn, user)
    else:
        role = ROLE_FOR_USER_TYPE.get(user_type, "role_guest") if user else "role_guest"
    cur = conn.cursor()
    cur.execute(f"set role {role}")
    cur.close()
    conn.database = DB_CONFIG["database"]


def get_db():
    """One connection per request, stored on flask.g."""
    if "db" not in g:
        config = {k: v for k, v in DB_CONFIG.items() if k != "database"}
        conn = mysql.connector.connect(**config, autocommit=False)
        try:
            activate_role(conn)
        except Exception:
            conn.close()
            raise
        g.db = conn
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        try:
            db.close()
        except Exception:
            pass


def query_all(sql, params=()):
    cur = get_db().cursor(prepared=True, dictionary=True)
    try:
        cur.execute(sql, tuple(params))
        return cur.fetchall()
    finally:
        cur.close()


def query_one(sql, params=()):
    rows = query_all(sql, params)
    return rows[0] if rows else None


def execute(sql, params=(), commit=True):
    """Run an insert / update / delete. Returns the number of affected rows."""
    db = get_db()
    cur = db.cursor(prepared=True)
    try:
        cur.execute(sql, tuple(params))
        n = cur.rowcount
        if commit:
            db.commit()
        return n
    except Exception:
        db.rollback()
        raise
    finally:
        cur.close()
