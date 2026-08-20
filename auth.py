"""
auth.py
-------
Student / Teacher account storage + session helpers.

Accounts are kept in a small JSON file (backend/data/users.json) instead of
a full database, matching the "no extra services required" spirit of the
rest of this project (encodings.pickle, CSV attendance, etc. are all
flat files too).

A student account's `full_name` should match the name that person was
registered under in `dataset/<name>/` (see core.py / web_helpers.py) -
that's how a student's own attendance history is looked up later.
"""

import json
import os
from functools import wraps

from flask import jsonify, redirect, session
from werkzeug.security import check_password_hash, generate_password_hash

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
USERS_FILE = os.path.join(DATA_DIR, "users.json")

ROLES = ("student", "teacher")


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

def _ensure_store():
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(USERS_FILE):
        with open(USERS_FILE, "w") as f:
            json.dump({"users": []}, f, indent=2)


def load_users():
    _ensure_store()
    with open(USERS_FILE, "r") as f:
        return json.load(f).get("users", [])


def save_users(users):
    _ensure_store()
    with open(USERS_FILE, "w") as f:
        json.dump({"users": users}, f, indent=2)


def find_user(username):
    username = (username or "").strip().lower()
    for u in load_users():
        if u["username"] == username:
            return u
    return None


def create_user(username, password, role, full_name, id_number=""):
    """
    Registers a new student or teacher account.
    Returns (success: bool, message: str).
    """
    username = (username or "").strip().lower()
    full_name = (full_name or "").strip()

    if not username or not password or not full_name:
        return False, "Username, password, and full name are all required."
    if role not in ROLES:
        return False, "Role must be 'student' or 'teacher'."
    if len(password) < 4:
        return False, "Password must be at least 4 characters."
    if find_user(username):
        return False, "That username is already taken."

    users = load_users()
    users.append({
        "username": username,
        "password_hash": generate_password_hash(password),
        "role": role,
        "full_name": full_name,
        "id_number": (id_number or "").strip(),
    })
    save_users(users)
    return True, "Account created."


def verify_login(username, password, role=None):
    """
    Returns (user_dict, error_message). user_dict is None on failure.
    """
    user = find_user(username)
    if not user or not check_password_hash(user["password_hash"], password):
        return None, "Incorrect username or password."
    if role and user["role"] != role:
        return None, f"That account isn't registered as a {role}."
    return user, None


def public_user(user):
    """Strips the password hash before sending a user object to the browser."""
    if not user:
        return None
    return {
        "username": user["username"],
        "role": user["role"],
        "full_name": user["full_name"],
        "id_number": user.get("id_number", ""),
    }


# ---------------------------------------------------------------------------
# Session helpers
# ---------------------------------------------------------------------------

def log_in_user(user):
    session["username"] = user["username"]
    session["role"] = user["role"]
    session["full_name"] = user["full_name"]


def log_out_user():
    session.clear()


def current_user():
    if "username" not in session:
        return None
    return {
        "username": session["username"],
        "role": session["role"],
        "full_name": session["full_name"],
    }


def login_required_api(role=None):
    """Decorator for JSON API routes: 401 JSON response if not authenticated."""
    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            user = current_user()
            if not user:
                return jsonify({"ok": False, "error": "Login required."}), 401
            if role and user["role"] != role:
                return jsonify({"ok": False, "error": f"{role.capitalize()} account required."}), 403
            return fn(*args, **kwargs)
        return wrapped
    return decorator


def login_required_page(role=None):
    """Decorator for page routes: redirects to /login if not authenticated."""
    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            user = current_user()
            if not user or (role and user["role"] != role):
                return redirect("/login")
            return fn(*args, **kwargs)
        return wrapped
    return decorator
