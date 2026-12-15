# Website 3 — SyllabusSync (Standalone)

SyllabusSync is a standalone Flask + SQLite web application for Subject -> Module -> Topic syllabus coverage tracking, topic-specific lecture notes, and separate student revision checklists.

> **Core Principle:** Teacher teaching progress and personal student revision checklists remain completely separate. Pending topics use neutral phrasing (*"Pending (Not Yet Confirmed)"*).

---

## Demo Login Credentials (Sample Accounts)

| Role | Username | Password |
| :--- | :--- | :--- |
| Academic Admin / HOD | `hod_admin` | `Admin@123` |
| Teacher (Operating Systems) | `syl_teacher1` | `Teacher@123` |
| Teacher (DBMS) | `syl_teacher2` | `Teacher@123` |
| Student | `syl_student1` | `Student@123` |
| Student | `syl_student2` | `Student@123` |

---

## Database Tables Explained (`database/syllabussync.db`)

- `users` — Students, teachers, and academic admins/HODs with hashed passwords.
- `subjects` & `enrollments` — Subjects, assigned teachers, and student enrollments.
- `syllabus_versions`, `modules`, `topics` — Official Subject -> Module -> Topic hierarchy and teacher-confirmed status (`not_started`, `in_progress`, `completed`).
- `student_revision_progress` — Private per-student revision checklist & notes (never auto-marked by teacher coverage updates).
- `topic_notes` — Validated PDF/PPT/PPTX/TXT notes attached to topics with protected download access.
- `coverage_history` & `audit_logs` — History of coverage status changes, versions, and administrative actions.

---

## How to Run Independently (Port 5003)

```powershell
cd C:\Users\USER\.gemini\antigravity\scratch\EduSphere\website3_syllabussync
.\.venv\Scripts\python.exe app.py
```

- Open in browser: `http://127.0.0.1:5003`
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
cd C:\Users\USER\.gemini\antigravity\scratch\EduSphere\website3_syllabussync
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## Progress Log

- **Stage 3 (Complete):** Built standalone SyllabusSync with `.venv`, 10-table SQLite schema (`syllabussync.db`), hashed demo seeding, role guards, Subject -> Module -> Topic management, syllabus versions, teacher coverage updates & history, magic-byte validated PDF/PPT/PPTX/TXT notes upload with protected download, separate student revision checklist, and completion/missing-notes reports.
