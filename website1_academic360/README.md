# Website 1 — KTU Academic360 (Standalone)

KTU Academic360 is a standalone Flask + SQLite web application for KTU student academic transparency: subject-wise attendance, configurable internal marks, correction workflows, and faculty-verified activity points.

> **Disclaimer:** This prototype supports institutional transparency and does **not** replace the official KTU portal or the college ERP. All seeded schemes and rules are clearly labelled **sample demo data**.

---

## Folder Contents

- `app.py` — Main Flask application, dashboards, and admin academic setup routes
- `auth.py` — Login, student registration, logout, and backend role checks (`@roles_required`)
- `academic_logic.py` — Pure configurable attendance % and marks calculation helpers
- `routes_academic.py` — Student profile/attendance/marks, faculty attendance/marks entry, and admin rule/enrollment configuration
- `routes_workflows.py` — Student self-enrollment, correction requests & faculty review, certificate upload & advisor verification, protected downloads, and progress reports
- `config.py` — Configuration settings (`PORT=5001`, upload limit, local secret key handling)
- `database/schema.sql` — All 14 SQLite table definitions
- `database/db.py` — Database connection helpers, schema initialization, audit logging, and demo seeding
- `database/backup.py` — Safe SQLite backup and restore commands
- `templates/` — Jinja2 HTML pages (`base.html`, `home.html`, `login.html`, `register.html`, `student_dashboard.html`, `faculty_dashboard.html`, `admin_dashboard.html`, `admin_manage.html`, `error.html`)
- `static/` — CSS stylesheets
- `uploads/` — Activity evidence uploads (used in upcoming steps)
- `tests/` — Automated `unittest` suite

---

## Demo Login Credentials (Sample Accounts)

| Role | Username | Password |
| :--- | :--- | :--- |
| Student | `KTU24CS001` | `Student@123` |
| Student | `KTU24CS002` | `Student@123` |
| Faculty (Advisor) | `faculty1` | `Faculty@123` |
| Course Faculty | `faculty2` | `Faculty@123` |
| Administrator | `admin1` | `Admin@123` |

---

## Database Tables Explained

- `users` — Stores usernames, hashed passwords, roles (`student`, `faculty`, `admin`), and `is_advisor` flag.
- `schemes` & `attendance_mark_rules` — Configurable regulation rules (minimum attendance %, required activity points, and attendance mark slabs).
- `batches`, `student_profiles`, `subjects`, `enrollments` — Connects students to admission batches, branches, semesters, advisors, and subjects.
- `assessment_components` & `student_marks` — Configurable internal assessment components per subject and faculty-entered marks with publication control.
- `attendance_records` — Session-wise class attendance logs.
- `correction_requests` — Student requests for marks/attendance review by faculty.
- `activity_categories` & `activity_submissions` — Configurable activity groups and student evidence submissions pending advisor verification.
- `audit_logs` — Immutable change history tracking who changed what and why.

---

## How to Run Independently (Port 5001)

```powershell
cd C:\Users\USER\.gemini\antigravity\scratch\EduSphere\website1_academic360
.\.venv\Scripts\python.exe app.py
```

- Open in browser: `http://127.0.0.1:5001`
- Stop the server: press `Ctrl + C` in PowerShell

---

## How to Back Up & Restore the Database

Create a timestamped backup inside `database/backups/`:

```powershell
.\.venv\Scripts\python.exe database\backup.py backup
```

Restore from a backup file (automatically saves a backup of the current DB first):

```powershell
.\.venv\Scripts\python.exe database\backup.py restore database\backups\<backup_filename>.db
```

---

## How to Run Tests

```powershell
cd C:\Users\USER\.gemini\antigravity\scratch\EduSphere\website1_academic360
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## Progress Log

- **Step 1 (Complete):** Minimal Flask project & home page running on port `5001`.
- **Steps 2–5 Core (Complete):** Created 14-table SQLite schema, password-hashed demo seeding, login/register/logout with CSRF protection, backend role guards, Student/Faculty/Admin dashboards, Admin management for schemes/batches/subjects/faculty, and backup/restore utility.
- **Steps 6–11 Attendance & Internal Marks (Complete):** Added `academic_logic.py` and `routes_academic.py` for subject-wise attendance entry, configurable attendance mark calculation, component-wise internal marks entry/publication, student attendance/marks/profile views, and admin rule & enrollment configuration.

- **Steps 12–16 Corrections, Activity Certificates & Reports (Complete):** Seeded the 6 subjects (`MA301` Maths, `CS302` COA, `CS304` OS, `CS303` DBMS, `HU300` Economics, `CS306` SC), added student self-enrollment, correction requests with faculty review & change history, activity-point certificate upload (magic-byte + extension validated, access-controlled download), advisor verification, group-wise/remaining points dashboard, and role-based progress reports.
