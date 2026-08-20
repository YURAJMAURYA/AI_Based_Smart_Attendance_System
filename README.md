# CampusGate — Smart Attendance (Web Version)

Two-part app: **HTML/CSS/JS frontend** + **Python (Flask/OpenCV/face_recognition) backend**.
Same face-recognition pipeline as your original desktop app (`core.py` is reused as-is);
only the interface changed from Tkinter to a browser UI.

## Project structure

```
attendance_web/
├── backend/
│   ├── app.py            # Flask app: serves the frontend + JSON API
│   ├── auth.py            # Student/teacher accounts, login sessions
│   ├── core.py            # Your original recognition/encoding/CSV logic (unchanged)
│   ├── web_helpers.py     # Bridges browser frames <-> core.py functions
│   ├── requirements.txt
│   ├── data/               # Created on first run — users.json (accounts)
│   ├── dataset/           # Created on first run — one folder per registered person
│   └── attendance/        # Created on first run — one CSV per day
└── frontend/
    ├── login.html          # Student/Teacher sign in + sign up
    ├── auth.js             # Login/signup page logic
    ├── student.html        # Student's own attendance history
    ├── index.html          # Teacher dashboard (register / scan / manifest)
    ├── style.css
    └── script.js
```

## Setup

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

**Note on dlib** (same as before — it's the one dependency that needs extra
setup on some systems):
- **Windows:** install CMake + "Desktop development with C++" (Visual Studio
  Build Tools) first. If it still fails: `conda install -c conda-forge dlib`.
- **macOS:** `brew install cmake` first.
- **Linux:** `sudo apt install cmake build-essential` first.

## Run

```bash
cd backend
python app.py
```

Open **http://localhost:5000** in a browser — you'll land on the sign-in
page. That's it — Flask serves both the frontend and the API from one
process, so there's no separate frontend server and no CORS setup needed.

## Logging in

`/login` has a **Student / Teacher** toggle and a **Log In / Create Account**
toggle. There are no seeded accounts — the first thing to do is create one
of each:

- **Teacher account** — full access: register faces, generate encodings,
  run live recognition, view/export the manifest.
- **Student account** — read-only: a personal dashboard (`/student`) showing
  their own attendance history. **The full name used at signup should match
  the name they're registered under in `dataset/<name>/`** (the Teacher's
  Register tab) — that's how the dashboard finds their rows in the CSVs.

Accounts are stored (password-hashed) in `backend/data/users.json`, created
automatically on first run. Sessions use a signed cookie; set a real
`SECRET_KEY` environment variable before deploying anywhere beyond your own
machine (`app.secret_key` in `app.py` defaults to a dev-only placeholder).

Teacher-only pages/APIs (`/`, register, encode, recognize, manifest,
export) redirect to `/login` — or return 401/403 for API calls — if you're
not signed in as a teacher. `/student` and its attendance API work the same
way for the student role.

## How it works

1. **Register** — a signed-in teacher starts the webcam, types a name,
   clicks **Capture Shot**
   a handful of times (different angles/lighting). Each shot is sent to
   `POST /api/register`, which detects the face server-side and saves it to
   `backend/dataset/<name>/`.
2. **Generate Encodings** — click the button on the Register tab. Calls
   `POST /api/encode`, which runs your original `core.encode_faces()` over
   everyone in `dataset/` and rebuilds `encodings.pickle`.
3. **Take Attendance** — start the camera, click **Start Recognizing**. The
   frontend sends a frame to `POST /api/recognize` about once a second; the
   backend runs real `face_recognition` matching and returns bounding boxes
   + names, which the frontend draws on a `<canvas>` overlay. A recognized
   person is marked present once per day in `attendance/<date>.csv` (same
   format as before: Name, Date, Time).
4. **Today's Manifest** — reads `attendance/<date>.csv` via
   `GET /api/attendance/today`, and can export it via
   `GET /api/attendance/export`.

## Presence tracking ("Left Early" flag)

A single scan only proves someone was there at that moment — it doesn't
prove they stayed. So attendance now tracks **Time_In** and **Last_Seen**
per student, not just one timestamp:

- Every time a registered face is recognized again, `Last_Seen` updates.
- If a marked student isn't seen for more than `ABSENCE_THRESHOLD_MINUTES`
  (default 15, set in `core.py`), their status flips to **"Left Early"**.
- They are **not removed** from the attendance sheet — they did attend —
  this only flags the gap for a teacher to review (e.g. washroom for too
  long, or left after the first scan).
- If they come back in front of the camera, the status resets to
  **"Present"** automatically.

This check runs continuously while recognition is active, and also
re-checks on demand whenever the manifest is viewed or exported — so the
flag is accurate even if the camera isn't running at that exact moment.

## API summary

| Method | Route | Auth | Purpose |
|---|---|---|---|
| POST | `/api/auth/signup` | — | `{username, password, role, full_name, id_number}` → create an account |
| POST | `/api/auth/login` | — | `{username, password, role}` → starts a session |
| POST | `/api/auth/logout` | — | ends the session |
| GET | `/api/auth/session` | — | current logged-in user, if any |
| POST | `/api/register` | Teacher | `{name, image}` → saves a face shot |
| GET | `/api/roster` | Teacher | list registered people + shot counts |
| DELETE | `/api/roster/<name>` | Teacher | remove a person from the dataset |
| POST | `/api/encode` | Teacher | rebuild `encodings.pickle` |
| POST | `/api/recognize` | Teacher | `{image}` → detected faces + names, marks/refreshes attendance |
| GET | `/api/attendance/today` | Teacher | today's attendance rows (Name, Time_In, Last_Seen, Status) |
| GET | `/api/attendance/export` | Teacher | download today's CSV |
| GET | `/api/student/attendance` | Student | the logged-in student's own attendance history, all days |

## Notes

- All face detection/recognition still runs in Python via OpenCV + dlib —
  the browser only captures JPEG frames and draws the returned boxes. No ML
  runs client-side.
- `TOLERANCE`, `FRAME_RESIZE_SCALE`, and paths are all still controlled in
  `core.py`, exactly as in the original project.
- The old Tkinter files (`gui.py`, `add_faces.py`, etc.) aren't touched —
  this is a separate `attendance_web/` folder you can develop alongside or
  instead of the desktop version.
