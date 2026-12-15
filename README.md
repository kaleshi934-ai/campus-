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

## Progress Log

- **2026-12-15 — Stage 0 Complete:** Created the `EduSphere` project directory structure inside `C:\Users\USER\.gemini\antigravity\scratch\EduSphere` and added this root `README.md`. Next step: confirm Python setup and begin Stage 1 (KTU Academic360).
