"""
core.py
-------
Shared logic for the AI-Based Smart Attendance System.

Every other file (add_faces.py, encode_faces.py, attendance.py, gui.py)
imports from here instead of re-implementing the same code. This keeps
behaviour consistent and means a bug fix only needs to happen once.

Config values (paths, tolerance, etc.) live at the top so you only
need to change them in one place.
"""

import os
import csv
import pickle
from datetime import datetime

import cv2

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

DATASET_DIR = "dataset"
ENCODINGS_FILE = "encodings.pickle"
ATTENDANCE_DIR = "attendance"

# Lower = stricter match (fewer false positives, more "Unknown" results).
# 0.5-0.6 is the usual sane range for face_recognition.
TOLERANCE = 0.5

# Attendance camera loop processes a downscaled frame for speed, then scales
# the detected box back up. 0.25 = process at 1/4 resolution.
FRAME_RESIZE_SCALE = 0.25

# If a student who was marked present isn't seen by the camera again for
# this many minutes, they get flagged "Left Early" (e.g. bunked after the
# first scan, or gone for an extended period). They still count as present
# for the day - this only flags the gap for a teacher to review.
# Tune this to roughly one class period for real classroom use; a short
# value (e.g. 1) is useful for testing/demoing the flag live.
ABSENCE_THRESHOLD_MINUTES = 15

VALID_IMAGE_EXTS = (".jpg", ".jpeg", ".png")


# ---------------------------------------------------------------------------
# Step 1: Register a new face (webcam capture)
# ---------------------------------------------------------------------------

def register_face(name, count=20, status_callback=print, show_window=True):
    """
    Capture `count` face images for `name` from the webcam and save them
    under dataset/<name>/. Returns the number of images actually captured.
    """
    if not name:
        status_callback("Error: name cannot be empty.")
        return 0

    person_dir = os.path.join(DATASET_DIR, name)
    os.makedirs(person_dir, exist_ok=True)

    face_detector = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        status_callback("Error: could not access the webcam.")
        return 0

    img_count = 0
    status_callback(f"Capturing images for '{name}'... Press 'q' in the camera window to stop early.")

    try:
        while img_count < count:
            ret, frame = cap.read()
            if not ret:
                status_callback("Error: failed to grab frame from webcam.")
                break

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = face_detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5)

            for (x, y, w, h) in faces:
                cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 2)
                face_img = frame[y:y + h, x:x + w]

                img_path = os.path.join(person_dir, f"{name}_{img_count}.jpg")
                cv2.imwrite(img_path, face_img)
                img_count += 1
                status_callback(f"Saved {img_count}/{count} images for '{name}'")
                break  # only save one face per frame, even if several are visible

            if show_window:
                cv2.putText(frame, f"Images: {img_count}/{count}", (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 0, 0), 2)
                cv2.imshow("Registering Face - Press q to quit", frame)

                if cv2.waitKey(1) & 0xFF == ord('q'):
                    break
    finally:
        cap.release()
        if show_window:
            cv2.destroyAllWindows()

    status_callback(f"Done. Captured {img_count} image(s) for '{name}'.")
    return img_count


# ---------------------------------------------------------------------------
# Step 2: Build face encodings from dataset/
# ---------------------------------------------------------------------------

def encode_faces(status_callback=print):
    """
    Scan dataset/<person>/*.jpg for every registered person, compute a
    128-d face encoding per image, and save all of them to
    encodings.pickle. Returns (num_encodings, num_people).
    """
    # Imported lazily so the rest of the app (GUI, registration) still
    # works even if face_recognition/dlib isn't installed yet.
    import face_recognition

    known_encodings = []
    known_names = []

    if not os.path.isdir(DATASET_DIR):
        status_callback(f"Error: '{DATASET_DIR}' folder not found. Register a face first.")
        return 0, 0

    people = sorted(
        p for p in os.listdir(DATASET_DIR)
        if os.path.isdir(os.path.join(DATASET_DIR, p)) and p.lower() != "test"
    )

    if not people:
        status_callback("No registered people found in dataset/. Register a face first.")
        return 0, 0

    for person in people:
        person_dir = os.path.join(DATASET_DIR, person)
        image_files = [f for f in os.listdir(person_dir) if f.lower().endswith(VALID_IMAGE_EXTS)]

        status_callback(f"Encoding '{person}' ({len(image_files)} images)...")
        found_for_person = 0

        for image_file in image_files:
            image_path = os.path.join(person_dir, image_file)
            image = face_recognition.load_image_file(image_path)

            boxes = face_recognition.face_locations(image, model="hog")
            encodings = face_recognition.face_encodings(image, boxes)

            for encoding in encodings:
                known_encodings.append(encoding)
                known_names.append(person)
                found_for_person += 1

        if found_for_person == 0:
            status_callback(f"Warning: no face detected in any image for '{person}' - skipped.")

    with open(ENCODINGS_FILE, "wb") as f:
        pickle.dump({"encodings": known_encodings, "names": known_names}, f)

    status_callback(f"Done. Encoded {len(known_encodings)} face(s) for {len(people)} person(s).")
    return len(known_encodings), len(people)


def load_encodings(status_callback=print):
    if not os.path.exists(ENCODINGS_FILE):
        status_callback(f"Error: {ENCODINGS_FILE} not found. Run 'Generate Encodings' first.")
        return None
    with open(ENCODINGS_FILE, "rb") as f:
        return pickle.load(f)


# ---------------------------------------------------------------------------
# Step 3: Attendance CSV helpers
# ---------------------------------------------------------------------------

def get_today_csv_path():
    os.makedirs(ATTENDANCE_DIR, exist_ok=True)
    today_str = datetime.now().strftime("%Y-%m-%d")
    return os.path.join(ATTENDANCE_DIR, f"{today_str}.csv")


ATTENDANCE_HEADER = ["Name", "Date", "Time_In", "Last_Seen", "Status"]
TIME_FMT = "%H:%M:%S"


def load_attendance_rows(csv_path):
    """
    Returns {name: {"date": str, "time_in": datetime, "last_seen": datetime,
    "status": str}} for every row in today's CSV. Datetimes are combined
    with the row's date so comparisons against datetime.now() are simple.
    """
    rows = {}
    if not os.path.exists(csv_path):
        return rows
    with open(csv_path, "r", newline="") as f:
        reader = csv.reader(f)
        next(reader, None)  # header
        for row in reader:
            if not row:
                continue
            name, date_str, time_in_str, last_seen_str, status = row
            rows[name] = {
                "date": date_str,
                "time_in": datetime.strptime(f"{date_str} {time_in_str}", f"%Y-%m-%d {TIME_FMT}"),
                "last_seen": datetime.strptime(f"{date_str} {last_seen_str}", f"%Y-%m-%d {TIME_FMT}"),
                "status": status,
            }
    return rows


def save_attendance_rows(csv_path, rows):
    """Rewrites the whole CSV from the in-memory rows dict, sorted by time_in."""
    ordered = sorted(rows.items(), key=lambda kv: kv[1]["time_in"])
    with open(csv_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(ATTENDANCE_HEADER)
        for name, r in ordered:
            writer.writerow([
                name, r["date"],
                r["time_in"].strftime(TIME_FMT),
                r["last_seen"].strftime(TIME_FMT),
                r["status"],
            ])


def load_already_marked(csv_path):
    """Kept for compatibility: just the set of names already logged today."""
    return set(load_attendance_rows(csv_path).keys())


def mark_or_refresh_attendance(name, csv_path, status_callback=print):
    """
    Call this every time `name` is recognized in a frame (not just the
    first time). First sighting of the day -> new row, status "Present".
    Later sightings -> updates last_seen and clears a "Left Early" flag
    if the student is back in frame.
    """
    if name == "Unknown":
        return

    rows = load_attendance_rows(csv_path)
    now = datetime.now()

    if name not in rows:
        rows[name] = {
            "date": now.strftime("%Y-%m-%d"),
            "time_in": now,
            "last_seen": now,
            "status": "Present",
        }
        status_callback(f"Marked present: {name} at {now.strftime(TIME_FMT)}")
    else:
        was_left_early = rows[name]["status"] == "Left Early"
        rows[name]["last_seen"] = now
        rows[name]["status"] = "Present"
        if was_left_early:
            status_callback(f"{name} is back in frame - status reset to Present.")

    save_attendance_rows(csv_path, rows)


def refresh_left_early(csv_path, absence_threshold_min=ABSENCE_THRESHOLD_MINUTES, status_callback=print):
    """
    Flags anyone marked present who hasn't been seen in `absence_threshold_min`
    minutes as "Left Early". They remain on the attendance sheet (they DID
    attend) - this only surfaces the gap for a teacher to look into.
    Call this periodically during a live session, and also on-demand when
    the attendance log is viewed, so the flag is accurate even if the
    camera isn't actively running.
    """
    rows = load_attendance_rows(csv_path)
    now = datetime.now()
    changed = False

    for name, r in rows.items():
        gap_minutes = (now - r["last_seen"]).total_seconds() / 60
        if gap_minutes > absence_threshold_min and r["status"] != "Left Early":
            r["status"] = "Left Early"
            changed = True
            status_callback(f"{name} not seen for {int(gap_minutes)} min - flagged Left Early.")

    if changed:
        save_attendance_rows(csv_path, rows)
    return rows


# ---------------------------------------------------------------------------
# Step 4: Live recognition + attendance loop
# ---------------------------------------------------------------------------

def identify_faces(frame, known_encodings, known_names):
    """
    Run face detection + recognition on a single BGR frame.
    Returns a list of (top, right, bottom, left, name) in the ORIGINAL
    frame's coordinate space.
    """
    import face_recognition

    small_frame = cv2.resize(frame, (0, 0), fx=FRAME_RESIZE_SCALE, fy=FRAME_RESIZE_SCALE)
    rgb_small_frame = cv2.cvtColor(small_frame, cv2.COLOR_BGR2RGB)

    face_locations = face_recognition.face_locations(rgb_small_frame, model="hog")
    face_encodings = face_recognition.face_encodings(rgb_small_frame, face_locations)

    scale = int(1 / FRAME_RESIZE_SCALE)
    results = []

    for (top, right, bottom, left), face_encoding in zip(face_locations, face_encodings):
        name = "Unknown"

        if known_encodings:
            matches = face_recognition.compare_faces(known_encodings, face_encoding, tolerance=TOLERANCE)
            face_distances = face_recognition.face_distance(known_encodings, face_encoding)
            best_match_index = face_distances.argmin()
            if matches[best_match_index]:
                name = known_names[best_match_index]

        results.append((top * scale, right * scale, bottom * scale, left * scale, name))

    return results


def draw_face_box(frame, top, right, bottom, left, name):
    color = (0, 255, 0) if name != "Unknown" else (0, 0, 255)
    cv2.rectangle(frame, (left, top), (right, bottom), color, 2)
    cv2.rectangle(frame, (left, bottom - 25), (right, bottom), color, cv2.FILLED)
    cv2.putText(frame, name, (left + 6, bottom - 6),
                cv2.FONT_HERSHEY_DUPLEX, 0.6, (255, 255, 255), 1)


def run_attendance(status_callback=print, show_window=True, stop_flag=None):
    """
    Open the webcam, recognize faces in real time, mark attendance once
    per person per day. `stop_flag` is an optional callable: if provided,
    the loop stops when stop_flag() returns True (used by the GUI to stop
    the camera without relying only on the 'q' key).
    """
    data = load_encodings(status_callback)
    if data is None:
        return

    known_encodings = data["encodings"]
    known_names = data["names"]

    if not known_encodings:
        status_callback("Warning: encodings.pickle has no faces in it. Register + encode someone first.")

    csv_path = get_today_csv_path()

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        status_callback("Error: could not access the webcam.")
        return

    status_callback("Attendance running. Press 'q' in the camera window to stop.")

    frame_count = 0
    try:
        while True:
            if stop_flag is not None and stop_flag():
                break

            ret, frame = cap.read()
            if not ret:
                status_callback("Error: failed to grab frame from webcam.")
                break

            for (top, right, bottom, left, name) in identify_faces(frame, known_encodings, known_names):
                draw_face_box(frame, top, right, bottom, left, name)
                if name != "Unknown":
                    mark_or_refresh_attendance(name, csv_path, status_callback)

            # Check for anyone who's gone quiet (washroom break, left early,
            # etc.) every ~150 frames rather than every single frame.
            frame_count += 1
            if frame_count % 150 == 0:
                refresh_left_early(csv_path, status_callback=status_callback)

            if show_window:
                cv2.imshow("Smart Attendance System - Press q to quit", frame)
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    break
    finally:
        cap.release()
        if show_window:
            cv2.destroyAllWindows()

    status_callback(f"Attendance session ended. Records saved to '{csv_path}'.")
