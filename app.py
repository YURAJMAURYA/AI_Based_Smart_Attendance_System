"""
app.py
------
Flask backend for the AI-Based Smart Attendance System (web version).

Serves the static frontend (../frontend) AND a small JSON API the frontend
calls with fetch(). Same-origin, so no CORS setup is needed.

Run:
    pip install -r requirements.txt
    python app.py
Then open http://localhost:5000 in a browser.
"""

import csv
import os

from flask import Flask, jsonify, request, send_from_directory, Response

import auth
import core
import web_helpers

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")

app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="")

# Needed to sign the session cookie used for login. Override with a real
# secret via the SECRET_KEY env var in production.
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")


# ---------------------------------------------------------------------------
# Serve the frontend
# ---------------------------------------------------------------------------

@app.route("/")
@auth.login_required_page(role="teacher")
def index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/login")
def login_page():
    return send_from_directory(FRONTEND_DIR, "login.html")


@app.route("/student")
@auth.login_required_page(role="student")
def student_page():
    return send_from_directory(FRONTEND_DIR, "student.html")


# ---------------------------------------------------------------------------
# API: authentication
# ---------------------------------------------------------------------------

@app.route("/api/auth/signup", methods=["POST"])
def api_signup():
    body = request.get_json(silent=True) or {}
    ok, message = auth.create_user(
        username=body.get("username"),
        password=body.get("password"),
        role=body.get("role"),
        full_name=body.get("full_name"),
        id_number=body.get("id_number"),
    )
    if not ok:
        return jsonify({"ok": False, "error": message}), 400
    return jsonify({"ok": True, "message": message})


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    body = request.get_json(silent=True) or {}
    user, error = auth.verify_login(
        username=body.get("username"),
        password=body.get("password"),
        role=body.get("role"),
    )
    if not user:
        return jsonify({"ok": False, "error": error}), 401
    auth.log_in_user(user)
    redirect_to = "/" if user["role"] == "teacher" else "/student"
    return jsonify({"ok": True, "user": auth.public_user(user), "redirect": redirect_to})


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    auth.log_out_user()
    return jsonify({"ok": True})


@app.route("/api/auth/session", methods=["GET"])
def api_session():
    user = auth.current_user()
    return jsonify({"authenticated": user is not None, "user": user})


# ---------------------------------------------------------------------------
# API: registration
# ---------------------------------------------------------------------------

@app.route("/api/register", methods=["POST"])
@auth.login_required_api(role="teacher")
def api_register():
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    image_data = body.get("image")

    if not name:
        return jsonify({"ok": False, "error": "Name is required."}), 400
    if not image_data:
        return jsonify({"ok": False, "error": "No image data received."}), 400

    frame = web_helpers.decode_base64_image(image_data)
    if frame is None:
        return jsonify({"ok": False, "error": "Could not decode image."}), 400

    success, message, box = web_helpers.save_registration_frame(name, frame)
    return jsonify({"ok": success, "message": message, "box": box})


@app.route("/api/roster", methods=["GET"])
@auth.login_required_api(role="teacher")
def api_roster():
    return jsonify({"roster": web_helpers.get_roster()})


@app.route("/api/roster/<name>", methods=["DELETE"])
@auth.login_required_api(role="teacher")
def api_delete_person(name):
    import shutil
    person_dir = os.path.join(core.DATASET_DIR, name)
    if os.path.isdir(person_dir):
        shutil.rmtree(person_dir)
        return jsonify({"ok": True, "message": f"Removed '{name}' from dataset."})
    return jsonify({"ok": False, "error": "Person not found."}), 404


# ---------------------------------------------------------------------------
# API: encoding
# ---------------------------------------------------------------------------

@app.route("/api/encode", methods=["POST"])
@auth.login_required_api(role="teacher")
def api_encode():
    messages = []
    num_encodings, num_people = core.encode_faces(status_callback=messages.append)
    web_helpers.invalidate_encodings_cache()
    return jsonify({
        "ok": num_encodings > 0,
        "num_encodings": num_encodings,
        "num_people": num_people,
        "log": messages,
    })


# ---------------------------------------------------------------------------
# API: live recognition / attendance
# ---------------------------------------------------------------------------

@app.route("/api/recognize", methods=["POST"])
@auth.login_required_api(role="teacher")
def api_recognize():
    body = request.get_json(silent=True) or {}
    image_data = body.get("image")
    if not image_data:
        return jsonify({"ok": False, "error": "No image data received."}), 400

    frame = web_helpers.decode_base64_image(image_data)
    if frame is None:
        return jsonify({"ok": False, "error": "Could not decode image."}), 400

    data = web_helpers.load_encodings_cached()
    if not data["encodings"]:
        return jsonify({"ok": False, "error": "No encodings yet - register someone and run Generate Encodings first."}), 400

    detections = web_helpers.recognize_frame(frame)
    return jsonify({"ok": True, "detections": detections})


@app.route("/api/attendance/today", methods=["GET"])
@auth.login_required_api(role="teacher")
def api_attendance_today():
    csv_path = core.get_today_csv_path()
    # Re-check for anyone gone quiet every time the manifest is viewed, so
    # the "Left Early" flag is accurate even if recognition isn't actively
    # running right now.
    core.refresh_left_early(csv_path, status_callback=lambda *_: None)
    rows_dict = core.load_attendance_rows(csv_path)

    rows = [
        {
            "name": name,
            "date": r["date"],
            "time_in": r["time_in"].strftime("%H:%M:%S"),
            "last_seen": r["last_seen"].strftime("%H:%M:%S"),
            "status": r["status"],
        }
        for name, r in sorted(rows_dict.items(), key=lambda kv: kv[1]["time_in"])
    ]
    return jsonify({"rows": rows, "csv_path": os.path.abspath(csv_path)})


@app.route("/api/attendance/export", methods=["GET"])
@auth.login_required_api(role="teacher")
def api_attendance_export():
    csv_path = core.get_today_csv_path()
    if not os.path.exists(csv_path):
        return jsonify({"ok": False, "error": "No attendance recorded today yet."}), 404
    core.refresh_left_early(csv_path, status_callback=lambda *_: None)
    with open(csv_path, "r", newline="") as f:
        content = f.read()
    filename = os.path.basename(csv_path)
    return Response(
        content,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ---------------------------------------------------------------------------
# API: student's own attendance history
# ---------------------------------------------------------------------------

@app.route("/api/student/attendance", methods=["GET"])
@auth.login_required_api(role="student")
def api_student_attendance():
    full_name = auth.current_user()["full_name"]
    os.makedirs(core.ATTENDANCE_DIR, exist_ok=True)

    history = []
    for filename in sorted(os.listdir(core.ATTENDANCE_DIR), reverse=True):
        if not filename.endswith(".csv"):
            continue
        csv_path = os.path.join(core.ATTENDANCE_DIR, filename)
        if filename == os.path.basename(core.get_today_csv_path()):
            # Keep today's "Left Early" flag current, same as the teacher view.
            core.refresh_left_early(csv_path, status_callback=lambda *_: None)
        rows = core.load_attendance_rows(csv_path)
        row = rows.get(full_name)
        if row:
            history.append({
                "date": row["date"],
                "time_in": row["time_in"].strftime("%H:%M:%S"),
                "last_seen": row["last_seen"].strftime("%H:%M:%S"),
                "status": row["status"],
            })

    return jsonify({"full_name": full_name, "history": history})


if __name__ == "__main__":
    os.makedirs(core.DATASET_DIR, exist_ok=True)
    os.makedirs(core.ATTENDANCE_DIR, exist_ok=True)
    app.run(debug=True, port=5000)
