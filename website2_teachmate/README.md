# Website 2 — TeachMate (Standalone)

TeachMate is a standalone Flask + SQLite web application for school teacher attendance and fair substitute allocation.

> **Design Rules:** Rule-based transparent ranking only. No paid AI, no face recognition, and no GPS tracking. Teacher volunteering never self-confirms an assignment — administrator approval is always required.

---

## Demo Login Credentials (Sample School Accounts)

| Role | Username | Password |
| :--- | :--- | :--- |
| School Admin / Principal | `school_admin` | `Admin@123` |
| Teacher (Math / Science) | `teacher1` | `Teacher@123` |
| Teacher (Science / CS) | `teacher2` | `Teacher@123` |
| Teacher (English / Social) | `teacher3` | `Teacher@123` |
| Teacher (Math / CS) | `teacher4` | `Teacher@123` |

---

## Database Tables Explained (`database/teachmate.db`)

- `users` & `teacher_profiles` — School accounts, hashed passwords, roles (`teacher`, `admin`), employee codes, and departments.
- `school_rules` — Configurable workload fairness limits (`max_periods_per_day`, `max_substitutions_per_week`, subject bonus, override/withdraw permissions).
- `subjects` & `teacher_competencies` — Subjects and teacher eligibility (`primary` / `secondary`).
- `school_classes` & `timetable_slots` — Weekly school timetable with uniqueness guards preventing class or teacher double-booking.
- `teacher_attendance` & `vacant_periods` — Daily/period-wise attendance & absences plus affected vacant periods (Phase 2).
- `substitute_volunteers` & `substitute_assignments` — Teacher volunteer requests and admin-approved substitute assignments (Phase 2).
- `audit_logs` — Change history for approvals, overrides, and rule changes.

---

## How to Run Independently (Port 5002)

```powershell
cd C:\Users\USER\.gemini\antigravity\scratch\EduSphere\website2_teachmate
.\.venv\Scripts\python.exe app.py
```

- Open in browser: `http://127.0.0.1:5002`
- Stop the server: press `Ctrl + C`

---

## Database Backup & Restore

```powershell
.\.venv\Scripts\python.exe database\backup.py backup
.\.venv\Scripts\python.exe database\backup.py restore database\backups\<backup_filename>.db
```

---

## How to Run Tests

```powershell
cd C:\Users\USER\.gemini\antigravity\scratch\EduSphere\website2_teachmate
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## Progress Log

- **Phase 1 (Steps 1–5 Complete):** Created isolated `.venv`, 12-table SQLite schema (`teachmate.db`), hashed demo seeding, login/logout, role guards, Teacher Dashboard & Timetable, School Admin setup for teachers, subjects, competencies, classes, conflict-free timetable slots, and configurable school workload rules.

- **Phase 2 (Steps 6–15 Complete):** Added `allocation_engine.py` and `routes_substitutions.py` for daily & period-wise attendance/absence submission, automatic vacant-period detection, rule-based eligibility & fairness ranking, teacher volunteer board (volunteer/withdraw), administrator approval & documented override with strict anti-double-booking checks, substitution history, and date-range workload reports.
