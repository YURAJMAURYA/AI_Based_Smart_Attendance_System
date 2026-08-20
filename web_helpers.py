"""
web_helpers.py
--------------
Bridges the browser (single JPEG frames sent over HTTP) with the existing
desktop-oriented logic in core.py (which expects an open cv2.VideoCapture).

Nothing here duplicates recognition/encoding logic - it only handles:
  - decoding a base64 frame the browser sent
  - detecting/cropping a face for registration
  - loading known encodings once and reusing them per recognize() call
"""

import base64
import os

import cv2
import numpy as np

import core

_face_detector = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
)

# Simple in-memory cache so we don't re-read encodings.pickle off disk on
# every single /api/recognize call. Cleared whenever /api/encode runs.
_encodings_cache = None


def decode_base64_image(data_url):
    """
    Accepts either a raw base64 string or a full 'data:image/jpeg;base64,...'
    data URL (what a <canvas>.toDataURL() call produces in the browser).
    Returns a BGR numpy array (OpenCV's native format), or None if decoding fails.
    """
    if "," in data_url:
        data_url = data_url.split(",", 1)[1]
    try:
        img_bytes = base64.b64decode(data_url)
        arr = np.frombuffer(img_bytes, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        return frame
    except Exception:
        return None


def crop_largest_face(frame):
    """
    Runs Haar-cascade detection on a frame and returns (cropped_face_bgr, box)
    for the largest detected face, or (None, None) if no face is found.
    box = (x, y, w, h) in the original frame's coordinates.
    """
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = _face_detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5)
    if len(faces) == 0:
        return None, None
    # Pick the largest face box (closest to camera) in case of multiple faces
    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
    return frame[y:y + h, x:x + w], (int(x), int(y), int(w), int(h))


def next_image_index(person_dir):
    """Finds the next free image index for a person, so repeated registration
    sessions don't overwrite earlier shots."""
    if not os.path.isdir(person_dir):
        return 0
    existing = [f for f in os.listdir(person_dir) if f.lower().endswith(core.VALID_IMAGE_EXTS)]
    return len(existing)


def save_registration_frame(name, frame):
    """
    Detects a face in `frame`, crops it, and saves it under dataset/<name>/.
    Returns (success: bool, message: str, box or None).
    """
    if not name:
        return False, "Name cannot be empty.", None

    face_img, box = crop_largest_face(frame)
    if face_img is None:
        return False, "No face detected in frame - move closer / improve lighting.", None

    person_dir = os.path.join(core.DATASET_DIR, name)
    os.makedirs(person_dir, exist_ok=True)
    idx = next_image_index(person_dir)
    img_path = os.path.join(person_dir, f"{name}_{idx}.jpg")
    cv2.imwrite(img_path, face_img)

    return True, f"Saved shot {idx + 1} for '{name}'.", box


def get_roster():
    """Returns [{name, shot_count}] for everyone currently in dataset/."""
    if not os.path.isdir(core.DATASET_DIR):
        return []
    people = []
    for p in sorted(os.listdir(core.DATASET_DIR)):
        person_dir = os.path.join(core.DATASET_DIR, p)
        if os.path.isdir(person_dir) and p.lower() != "test":
            count = len([f for f in os.listdir(person_dir) if f.lower().endswith(core.VALID_IMAGE_EXTS)])
            people.append({"name": p, "shot_count": count})
    return people


def load_encodings_cached(force_reload=False):
    global _encodings_cache
    if _encodings_cache is None or force_reload:
        data = core.load_encodings(status_callback=lambda *_: None)
        _encodings_cache = data if data else {"encodings": [], "names": []}
    return _encodings_cache


def invalidate_encodings_cache():
    global _encodings_cache
    _encodings_cache = None


def recognize_frame(frame):
    """
    Runs detection+recognition on a single browser-sent frame using the
    cached encodings, marks/refreshes attendance for anyone recognized, and
    returns a list of dicts describing each detected face - ready to be
    JSON-serialized and drawn on a <canvas> overlay in the browser.
    """
    data = load_encodings_cached()
    known_encodings = data["encodings"]
    known_names = data["names"]

    results = core.identify_faces(frame, known_encodings, known_names)

    csv_path = core.get_today_csv_path()
    # Flag anyone who's been out of frame too long BEFORE processing this
    # frame's detections, so a returning student's status flips back below.
    core.refresh_left_early(csv_path, status_callback=lambda *_: None)
    rows_before = core.load_attendance_rows(csv_path)

    detections = []
    for (top, right, bottom, left, name) in results:
        was_marked = name in rows_before
        was_left_early = rows_before.get(name, {}).get("status") == "Left Early"

        if name != "Unknown":
            core.mark_or_refresh_attendance(name, csv_path, status_callback=lambda *_: None)

        detections.append({
            "name": name,
            "box": {"top": top, "right": right, "bottom": bottom, "left": left},
            "marked_now": name != "Unknown" and not was_marked,
            "returned_from_break": name != "Unknown" and was_left_early,
            "status": "Present" if name != "Unknown" else "Unknown",
        })

    return detections
