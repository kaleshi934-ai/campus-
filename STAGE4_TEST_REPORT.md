# Stage 4 — Separate Verification & Test Report

**Date:** 2026-12-15  
**Scope:** Independent verification of Website 1 (`KTU Academic360`), Website 2 (`TeachMate`), and Website 3 (`SyllabusSync`) before Stage 5 EduSphere integration.

---

## Automated Test Results (Observed)

| Website | Folder | Command | Tests Run | Result | Duration |
| :--- | :--- | :--- | :---: | :---: | :---: |
| **1. KTU Academic360** | `website1_academic360/` | `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` | 13 | **PASS (`OK`)** | 14.291s |
| **2. TeachMate** | `website2_teachmate/` | `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` | 5 | **PASS (`OK`)** | 5.827s |
| **3. SyllabusSync** | `website3_syllabussync/` | `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` | 4 | **PASS (`OK`)** | 4.684s |
| **Total** | — | — | **22** | **22 / 22 PASS** | — |

---

## Standalone Verification Checklist

### Website 1 — KTU Academic360 (`http://127.0.0.1:5001`)
- [x] Starts independently with its own `.venv` and `database/academic360.db`.
- [x] Seeded with demo accounts (hashed passwords) and 6 enrolled subjects (`MA301` Maths, `CS302` COA, `CS304` OS, `CS303` DBMS, `HU300` Economics, `CS306` SC).
- [x] Role-based backend guards block unauthorized access (`403` for student accessing faculty/admin routes; `403` for faculty accessing another faculty's subject).
- [x] Configurable schemes, attendance mark slabs, and assessment components work without hardcoded rules.
- [x] Unpublished draft marks are hidden from students (`Pending publication`); published marks are visible.
- [x] Activity certificate upload validates extensions and magic bytes, stores securely, blocks unauthorized downloads (`403`), and requires advisor verification.
- [x] Correction requests, faculty review, progress reports, audit trail, and database backup (`database/backup.py`) verified.

### Website 2 — TeachMate (`http://127.0.0.1:5002`)
- [x] Starts independently with its own `.venv` and `database/teachmate.db`.
- [x] Role-based backend guards block teachers from admin routes (`403`).
- [x] Timetable slots prevent double-booking a class or teacher in the same day/period.
- [x] Full-day and period-wise absences automatically generate open `vacant_periods`.
- [x] Rule-based eligibility & fairness ranking checks presence, conflicts, subject competency, and daily/weekly workload limits.
- [x] Volunteers cannot self-confirm; admin approval is required, overrides require documented reasons, and simultaneous absences cannot double-book a teacher (`Conflict blocked`).
- [x] Substitution history and date-range workload reports verified.

### Website 3 — SyllabusSync (`http://127.0.0.1:5003`)
- [x] Starts independently with its own `.venv` and `database/syllabussync.db`.
- [x] Role-based backend guards block students from teacher/admin/report routes (`403`) and isolate teachers to assigned subjects (`403`).
- [x] Teacher marking a topic `Completed` updates coverage % and `coverage_history` without auto-marking students' separate personal revision checklists.
- [x] Lecture notes upload validates extensions (`.pdf`, `.ppt`, `.pptx`, `.txt`) and file signatures, and download access is restricted to authorized users (`403` for non-enrolled students).
- [x] Reports highlight `"Pending (Not Yet Confirmed)"` topics, `"Topics Without Notes"`, and syllabus version history.

**Stage 4 Verdict:** All three standalone websites passed separate testing and are ready for Stage 5 integration into **EduSphere**.
