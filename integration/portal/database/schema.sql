PRAGMA foreign_keys = ON;

-- EduSphere Portal Identity & Explicit Module Membership Tables
-- Domain records stay strictly inside their own module databases!

CREATE TABLE IF NOT EXISTS portal_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    institution_type TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS module_memberships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    portal_user_id INTEGER NOT NULL,
    module_key TEXT NOT NULL CHECK (module_key IN ('academic360', 'teachmate', 'syllabussync')),
    module_role TEXT NOT NULL,
    target_username TEXT NOT NULL,
    institution_label TEXT NOT NULL,
    UNIQUE (portal_user_id, module_key),
    FOREIGN KEY (portal_user_id) REFERENCES portal_users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS portal_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    portal_user_id INTEGER NULL,
    action TEXT NOT NULL,
    details TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (portal_user_id) REFERENCES portal_users(id) ON DELETE SET NULL
);
