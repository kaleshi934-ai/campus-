PRAGMA foreign_keys = ON;

-- 1. School Users (teachers, principal/HOD, school administrators)
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('teacher', 'admin')),
    is_hod INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 2. Configurable School Workload & Substitution Rules (never hardcoded)
CREATE TABLE IF NOT EXISTS school_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_name TEXT NOT NULL UNIQUE,
    max_periods_per_day INTEGER NOT NULL DEFAULT 5,
    max_substitutions_per_week INTEGER NOT NULL DEFAULT 4,
    prefer_same_subject_bonus INTEGER NOT NULL DEFAULT 30,
    allow_admin_override INTEGER NOT NULL DEFAULT 1,
    allow_volunteer_withdraw INTEGER NOT NULL DEFAULT 1,
    is_sample INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 3. School Subjects
CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);

-- 4. Teacher Profiles
CREATE TABLE IF NOT EXISTS teacher_profiles (
    user_id INTEGER PRIMARY KEY,
    employee_code TEXT NOT NULL UNIQUE,
    department TEXT NOT NULL,
    max_periods_per_day_override INTEGER NULL,
    availability_note TEXT DEFAULT 'Regular school hours',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- 5. Teacher Subject Eligibility / Competencies
CREATE TABLE IF NOT EXISTS teacher_competencies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_id INTEGER NOT NULL,
    subject_id INTEGER NOT NULL,
    expertise_level TEXT NOT NULL DEFAULT 'primary' CHECK (expertise_level IN ('primary', 'secondary')),
    UNIQUE (teacher_id, subject_id),
    FOREIGN KEY (teacher_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
);

-- 6. School Classes / Sections
CREATE TABLE IF NOT EXISTS school_classes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

-- 7. Regular Weekly Timetable Slots (preventing double-booking a teacher or class)
CREATE TABLE IF NOT EXISTS timetable_slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 1 AND 5),
    period_number INTEGER NOT NULL CHECK (period_number BETWEEN 1 AND 8),
    class_id INTEGER NOT NULL,
    subject_id INTEGER NOT NULL,
    teacher_id INTEGER NOT NULL,
    UNIQUE (day_of_week, period_number, class_id),
    UNIQUE (day_of_week, period_number, teacher_id),
    FOREIGN KEY (class_id) REFERENCES school_classes(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE RESTRICT,
    FOREIGN KEY (teacher_id) REFERENCES users(id) ON DELETE CASCADE
);

-- 8. Daily & Period-wise Teacher Attendance / Absence Submissions
CREATE TABLE IF NOT EXISTS teacher_attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_id INTEGER NOT NULL,
    attendance_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('present', 'full_day_absent', 'period_absent')),
    absent_periods TEXT DEFAULT '',
    reason TEXT DEFAULT '',
    submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (teacher_id, attendance_date),
    FOREIGN KEY (teacher_id) REFERENCES users(id) ON DELETE CASCADE
);

-- 9. Vacant Periods Identified from Teacher Absences
CREATE TABLE IF NOT EXISTS vacant_periods (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    absence_id INTEGER NOT NULL,
    vacancy_date TEXT NOT NULL,
    day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 1 AND 5),
    period_number INTEGER NOT NULL,
    class_id INTEGER NOT NULL,
    subject_id INTEGER NOT NULL,
    absent_teacher_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'assigned', 'cancelled')),
    UNIQUE (vacancy_date, period_number, class_id),
    FOREIGN KEY (absence_id) REFERENCES teacher_attendance(id) ON DELETE CASCADE,
    FOREIGN KEY (class_id) REFERENCES school_classes(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE RESTRICT,
    FOREIGN KEY (absent_teacher_id) REFERENCES users(id) ON DELETE CASCADE
);

-- 10. Teacher Volunteer Requests for Vacant Periods
CREATE TABLE IF NOT EXISTS substitute_volunteers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vacancy_id INTEGER NOT NULL,
    teacher_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'volunteered' CHECK (status IN ('volunteered', 'withdrawn')),
    note TEXT DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (vacancy_id, teacher_id),
    FOREIGN KEY (vacancy_id) REFERENCES vacant_periods(id) ON DELETE CASCADE,
    FOREIGN KEY (teacher_id) REFERENCES users(id) ON DELETE CASCADE
);

-- 11. Approved Substitute Assignments (Admin approval required; never double-booked)
CREATE TABLE IF NOT EXISTS substitute_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vacancy_id INTEGER NOT NULL UNIQUE,
    substitute_teacher_id INTEGER NOT NULL,
    assigned_by INTEGER NOT NULL,
    is_override INTEGER NOT NULL DEFAULT 0,
    override_reason TEXT DEFAULT '',
    recommendation_score REAL DEFAULT 0.0,
    assigned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (vacancy_id) REFERENCES vacant_periods(id) ON DELETE CASCADE,
    FOREIGN KEY (substitute_teacher_id) REFERENCES users(id) ON DELETE RESTRICT,
    FOREIGN KEY (assigned_by) REFERENCES users(id) ON DELETE RESTRICT
);

-- 12. Audit Trail for Absences, Approvals, Overrides & Rules
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    old_value TEXT DEFAULT '',
    new_value TEXT DEFAULT '',
    reason TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (actor_id) REFERENCES users(id) ON DELETE RESTRICT
);
