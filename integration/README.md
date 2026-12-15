# Stage 5 — EduSphere Integrated Platform

**EduSphere** brings **KTU Academic360**, **TeachMate**, and **SyllabusSync** together under one unified entry portal (`http://127.0.0.1:5000`), while keeping all three domain applications and their SQLite databases cleanly isolated.

---

## Architecture & Database Trade-Offs

We intentionally kept **separate module databases** behind the EduSphere portal instead of merging all records into one database:

- `integration/portal/database/edusphere_portal.db` — Stores portal identities (`portal_users`) and explicit institution-scoped workspace permissions (`module_memberships`).
- `website1_academic360/database/academic360.db` — KTU college attendance, internal marks, corrections, activity points.
- `website2_teachmate/database/teachmate.db` — School teacher attendance, timetables, vacant periods, substitute approvals.
- `website3_syllabussync/database/syllabussync.db` — Official syllabi, teacher coverage, topic notes, student revision checklists.

**Why this trade-off was chosen:**
1. **Zero data mixing:** School teacher attendance cannot accidentally leak into KTU student attendance, and KTU `faculty` roles stay distinct from school `teacher` roles.
2. **Standalone preservation:** All three websites still run 100% independently on ports `5001`, `5002`, and `5003`.
3. **Gateway + Short-Lived Signed SSO:** The EduSphere Portal verifies `module_memberships` on the backend (`403` for unauthorized modules), issues a 60-second HMAC-signed token via `shared_components/sso_helper.py`, and proxies `/academic360/*`, `/teachmate/*`, and `/syllabussync/*` with `X-Forwarded-Prefix` so every link and redirect stays inside `http://127.0.0.1:5000`.

---

## EduSphere Demo Login Credentials

| Portal Username | Password | Institution Scope | Authorized Modules |
| :--- | :--- | :--- | :--- |
| `edusphere_admin` | `EduSphere@123` | Multi-Campus Demo | Academic360 (Admin), TeachMate (Admin), SyllabusSync (Admin) |
| `aarav_ktu` | `Student@123` | KTU Engineering College | Academic360 (Student), SyllabusSync (Student) |
| `anitha_ktu` | `Faculty@123` | KTU Engineering College | Academic360 (Faculty), SyllabusSync (Teacher) |
| `priya_school` | `Teacher@123` | Partner High School | TeachMate (Teacher) only |
| `principal_school` | `Admin@123` | Partner High School | TeachMate (School Admin) only |

---

## How to Run the Integrated EduSphere Platform (One Command)

```powershell
cd C:\Users\USER\.gemini\antigravity\scratch\EduSphere\integration
..\website1_academic360\.venv\Scripts\python.exe run_edusphere.py
```

*(Or using `portal\.venv\Scripts\python.exe run_edusphere.py` from `integration/`.)*

- **Open in browser:** `http://127.0.0.1:5000`
- **Stop everything:** Press `Ctrl + C` in PowerShell.

---

## How to Run Integration Tests

```powershell
cd C:\Users\USER\.gemini\antigravity\scratch\EduSphere\integration
.\portal\.venv\Scripts\python.exe -m unittest discover -s integration_tests -v
```
