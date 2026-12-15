# EduSphere — Multi-Website Build Plan

Welcome to **EduSphere**! We are building three separate educational web applications first, testing each one on its own, and only combining them into a single unified portal at the very end.

---

## Development Order (Strict Stages)

1. **Stage 0 — Inspect and Prepare** *(Current)*
   - Set up the project folder structure and root documentation.
2. **Stage 1 — Website 1: KTU Academic360** (`website1_academic360/`)
   - Standalone KTU-focused student academic transparency and progress app (attendance, internal marks, correction requests, activity points).
3. **Stage 2 — Website 2: TeachMate** (`website2_teachmate/`)
   - Standalone school teacher attendance and fair substitute allocation app.
4. **Stage 3 — Website 3: SyllabusSync** (`website3_syllabussync/`)
   - Standalone syllabus coverage, lecture notes, and student revision tracking app.
5. **Stage 4 — Separate Testing**
   - Test all three websites independently with a verification checklist before touching integration.
6. **Stage 5 — Integration into EduSphere** (`integration/`)
   - Combine access behind a shared EduSphere portal, navigation, and carefully scoped authentication/role rules without mixing unrelated domain records.

---

## Folder Structure

```text
EduSphere/
├── website1_academic360/     # Standalone App 1: KTU Academic360 (port 5001)
│   ├── database/             # SQLite database file and schema/backup scripts
│   ├── templates/            # HTML pages (Jinja templates)
│   ├── static/               # CSS, JavaScript, and images
│   ├── uploads/              # Student activity certificates/evidence (validated)
│   └── tests/                # Standalone tests for Academic360
│
├── website2_teachmate/       # Standalone App 2: TeachMate (port 5002)
│   ├── database/             # SQLite database file and schema/backup scripts
│   ├── templates/            # HTML pages (Jinja templates)
│   ├── static/               # CSS, JavaScript, and images
│   ├── uploads/              # Supporting files if needed
│   └── tests/                # Standalone tests for TeachMate
│
├── website3_syllabussync/    # Standalone App 3: SyllabusSync (port 5003)
│   ├── database/             # SQLite database file and schema/backup scripts
│   ├── templates/            # HTML pages (Jinja templates)
│   ├── static/               # CSS, JavaScript, and images
│   ├── uploads/              # Teacher lecture notes (PDF/PPT, access-controlled)
│   └── tests/                # Standalone tests for SyllabusSync
│
├── integration/              # Stage 5 only: combined EduSphere portal
│   ├── portal/               # Common landing page & workspace switcher
│   ├── shared_components/    # Shared UI layout/styles
│   └── integration_tests/    # Cross-module & permission isolation tests
│
└── README.md                 # This overall guide and progress log
```

---

## Technology Stack (Same Across All Three Websites)

- **Backend:** Python + Flask
- **Database:** SQLite (each standalone app gets its own `.db` file)
- **Frontend:** HTML, CSS, JavaScript, Bootstrap, Jinja templates
- **Version Control:** Git / GitHub

---

## How Each Standalone Website Will Run Separately (Later Stages)

During Stages 1–4, each website runs in its own terminal window on its own port so none of them depend on each other:

| Website | Folder | Local URL |
| :--- | :--- | :--- |
| **KTU Academic360** | `website1_academic360/` | `http://127.0.0.1:5001` |
| **TeachMate** | `website2_teachmate/` | `http://127.0.0.1:5002` |
| **SyllabusSync** | `website3_syllabussync/` | `http://127.0.0.1:5003` |

When we build each website, it will include:
- Its own `app.py`
- Its own `requirements.txt` (or shared Python virtual environment)
- Its own `README.md` with exact start/stop, demo login, and database backup/restore commands

---

## How to Run the Integrated EduSphere Platform (Port 5000)

After all three standalone apps are built and tested, you can run the entire platform in one process from the root folder (same entrypoint used on Vercel):

```powershell
cd C:\Users\USER\.gemini\antigravity\scratch\EduSphere
.\integration\portal\.venv\Scripts\python.exe app.py
```

Or run the multi-process launcher inside `integration/`:

```powershell
cd C:\Users\USER\.gemini\antigravity\scratch\EduSphere\integration
.\portal\.venv\Scripts\python.exe run_edusphere.py
```

- Open in browser: `http://127.0.0.1:5000`
- Press `Ctrl + C` to stop. See [integration/README.md](integration/README.md) for EduSphere demo credentials and architecture details.

---

## Vercel Deployment Guide

- **Entrypoint & Config:** Root [app.py](app.py) (exports `app` and `application`), [vercel.json](vercel.json), and [requirements.txt](requirements.txt).
- **Required Vercel Environment Variables:**
  - `SECRET_KEY` — long random string for Flask session cookies across serverless cold starts
  - `EDUSPHERE_SSO_SECRET` — long random string for short-lived SSO tokens between the Portal and modules
- **Storage Note:** On Vercel (`VERCEL=1`), read-only filesystem protections automatically route SQLite databases and uploads to `/tmp/`. Because `/tmp/` on Vercel serverless is ephemeral, connect a hosted database (e.g., PostgreSQL) and cloud object storage before relying on Vercel for permanent production records.

---

## Known Limitations & Future Improvements

- **Local SQLite Prototype:** Uses local SQLite databases (`*.db`), which are ideal for local/single-server prototypes. Deploying to stateless serverless hosts (such as Vercel) would require migrating to a hosted database (e.g., PostgreSQL) and cloud object storage for uploaded PDFs/certificates.
- **Official Institutional Data:** Seeded schemes, rules, subjects, timetables, and syllabi are clearly labelled **sample demo data** and should be replaced with verified college/school records before production use.
- **Notifications:** Substitution approvals and correction status updates appear in-app; email/SMS notifications can be added in a future release.

---

## Progress Log

- **2026-12-15 — Stage 0 Complete:** Created the `EduSphere` project directory structure inside `C:\Users\USER\.gemini\antigravity\scratch\EduSphere` and added this root `README.md`.
- **2026-12-15 — Stage 1 Complete (Website 1: KTU Academic360):** Built, tested (`13/13` tests passing), and verified independently on port `5001` (6 subjects, attendance & configurable rules, internal marks & publication, correction requests, activity certificate upload & advisor verification, reports & audit logs).
- **2026-12-15 — Stage 2 Complete (Website 2: TeachMate):** Built, tested (`5/5` tests passing), and verified independently on port `5002` (teacher/admin auth, timetable & workload rules, absence reporting & automatic vacancy detection, rule-based eligibility & fairness ranking, volunteer board, admin approval/override with anti-double-booking, substitution history & workload reports).
- **2026-12-15 — Stage 3 Complete (Website 3: SyllabusSync):** Built, tested (`4/4` tests passing), and verified independently on port `5003` (Subject -> Module -> Topic hierarchy, syllabus versions, teacher coverage tracking & history, validated PDF/PPT/PPTX/TXT notes upload & protected downloads, separate student revision checklist, and completion/missing-notes reports).
- **2026-12-15 — Stage 4 Complete:** Verified all three standalone applications separately (`22/22` tests passing); documented in `STAGE4_TEST_REPORT.md`.
- **2026-12-15 — Stage 5 Complete (EduSphere Integration):** Built `integration/portal/` (`http://127.0.0.1:5000`), `shared_components/sso_helper.py`, `run_edusphere.py`, and `integration_tests/test_integration.py` with scoped module access, signed SSO tokens, reverse-proxy prefix support, and preserved standalone apps.
