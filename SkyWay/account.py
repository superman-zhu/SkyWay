"""My profile: every logged-in user can view their account and edit their personal information
and password. The same code serves customers, booking agents and airline staff."""
import glob
import hashlib
import os

from flask import current_app, flash, redirect, render_template, request, session, url_for

from common import md5, parse_date, staff_permissions
from db import execute, query_all, query_one

CUSTOMER_FIELDS = ["name", "building_number", "street", "city", "state", "phone_number",
                   "passport_number", "passport_expiration", "passport_country", "date_of_birth"]


# ---------------------------------------------------------------------------
# Profile photo. The picture is stored as a file in static/avatars/ (not in the database), named
# after a hash of "role:user", so no table has to change.
# ---------------------------------------------------------------------------
AVATAR_MAX_BYTES = 2 * 1024 * 1024
AVATAR_TYPES = {"png": b"\x89PNG\r\n\x1a\n", "jpg": b"\xff\xd8\xff", "gif": b"GIF8"}


def _avatar_dir():
    path = os.path.join(current_app.static_folder, "avatars")
    os.makedirs(path, exist_ok=True)
    return path


def _avatar_stem(role, user):
    return hashlib.md5(f"{role}:{user}".encode()).hexdigest()[:16]


def _image_type(data):
    """Look at the first bytes of the file, so a renamed non-image is rejected."""
    for ext, magic in AVATAR_TYPES.items():
        if data.startswith(magic):
            return ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def avatar_url(role, user):
    """URL of the user's photo (with a version number so a new upload shows at once), or None."""
    if not role or not user:
        return None
    found = glob.glob(os.path.join(_avatar_dir(), _avatar_stem(role, user) + ".*"))
    if not found:
        return None
    return url_for("static", filename="avatars/" + os.path.basename(found[0]), v=int(os.path.getmtime(found[0])))


def remove_avatar(role, user):
    for path in glob.glob(os.path.join(_avatar_dir(), _avatar_stem(role, user) + ".*")):
        os.remove(path)


def save_avatar(role, user, file):
    """Store an uploaded picture. Returns an error message or None."""
    if file is None or not file.filename:
        return "Please choose a picture first."
    data = file.read(AVATAR_MAX_BYTES + 1)
    if len(data) > AVATAR_MAX_BYTES:
        return "The picture is larger than 2 MB."
    ext = _image_type(data)
    if ext is None:
        return "Please upload a PNG, JPG, GIF or WebP picture."
    remove_avatar(role, user)
    with open(os.path.join(_avatar_dir(), f"{_avatar_stem(role, user)}.{ext}"), "wb") as out:
        out.write(data)
    return None


def load_user(role, user):
    if role == "customer":
        return query_one(f"select email, {', '.join(CUSTOMER_FIELDS)} from customer where email = %s", (user,))
    if role == "agent":
        return query_one("select email, booking_agent_id from booking_agent where email = %s", (user,))
    return query_one("""select username, first_name, last_name, date_of_birth, airline_name
                        from airline_staff where username = %s""", (user,))


def update_info(role, user, f):
    """Save the personal information form. Returns an error message or None."""
    try:
        if role == "customer":
            name = f.get("name", "").strip()
            if not name:
                return "Your name cannot be empty."
            values = [name] + [f.get(k, "").strip() for k in CUSTOMER_FIELDS[1:7]]
            values += [parse_date(f.get("passport_expiration")), f.get("passport_country", "").strip(),
                       parse_date(f.get("date_of_birth"))]
            sets = ", ".join(f"{k} = %s" for k in CUSTOMER_FIELDS)
            execute(f"update customer set {sets} where email = %s", values + [user])
            session["display_name"] = name
        elif role == "staff":
            first, last = f.get("first_name", "").strip(), f.get("last_name", "").strip()
            if not first or not last:
                return "First name and last name cannot be empty."
            execute("update airline_staff set first_name = %s, last_name = %s, date_of_birth = %s where username = %s",
                    (first, last, parse_date(f.get("date_of_birth")), user))
            session["display_name"] = f"{first} {last}"
    except ValueError:
        return "Please enter dates in the format YYYY-MM-DD."
    return None


def change_password(role, user, f):
    """Change the password after checking the current one. Returns an error message or None."""
    table, key = {"customer": ("customer", "email"), "agent": ("booking_agent", "email"),
                  "staff": ("airline_staff", "username")}[role]
    if not query_one(f"select 1 as ok from {table} where {key} = %s and password = %s",
                     (user, md5(f.get("current_password", "")))):
        return "Your current password is incorrect."
    new = f.get("new_password", "")
    if len(new) < 6:
        return "The new password must have at least 6 characters."
    if new != f.get("confirm_password", ""):
        return "The two new passwords do not match."
    execute(f"update {table} set password = %s where {key} = %s", (md5(new), user))
    return None


def profile_view(role):
    user = session["user"]
    if request.method == "POST":
        action = request.form.get("action")
        if action == "info" and role != "agent":
            error = update_info(role, user, request.form)
            flash(error or "Your information has been updated.", "error" if error else "success")
        elif action == "avatar":
            error = save_avatar(role, user, request.files.get("avatar"))
            flash(error or "Your profile photo has been updated.", "error" if error else "success")
        elif action == "avatar_remove":
            remove_avatar(role, user)
            flash("Your profile photo has been removed.", "success")
        elif action == "password":
            error = change_password(role, user, request.form)
            flash(error or "Your password has been changed.", "error" if error else "success")
        return redirect(url_for(f"{role}.profile"))

    extra = {}
    if role == "agent":
        extra["airlines"] = [r["airline_name"] for r in query_all(
            "select airline_name from booking_agent_work_for where booking_agent_email = %s order by airline_name",
            (user,))]
    elif role == "staff":
        extra["perms"] = staff_permissions(user)
    return render_template("profile.html", role=role, u=load_user(role, user), **extra)
