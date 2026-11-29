def create_user_table(conn):
    """Create the users table if it is not there yet."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            role TEXT DEFAULT 'user'
                CHECK(role IN ('admin', 'user')),
            account_status TEXT NOT NULL DEFAULT 'active'
                CHECK(account_status IN ('active', 'inactive')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

def create_consent_table(conn):
    """Store user's privacy and consent decisions."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS consent_records (
            consent_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            consent_type TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            accepted INTEGER NOT NULL CHECK (accepted IN (0, 1)),
            recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
                ON DELETE SET NULL
            )
    """)

def create_preferences_table(conn):
    """Store user preferences and earthquake alert settings."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS user_preferences (
            user_id INTEGER NOT NULL UNIQUE,
            preferred_language TEXT NOT NULL DEFAULT 'English',
            minimum_magnitude REAL NOT NULL DEFAULT 4.0
                CHECK(minimum_magnitude BETWEEN 0 AND 10),
            preferred_regions TEXT,
            filters_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
                ON DELETE CASCADE
        )
    """)

    # Create an index to support faster searches by user ID.
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_preferences_user
        ON user_preferences(user_id)
    """)

def create_bookmarks_table(conn):
    """Store earthquakes bookmarked by users."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS bookmarks (
            bookmark_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            earthquake_id TEXT NOT NULL,
            saved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (user_id, earthquake_id),
            FOREIGN KEY (user_id) REFERENCES users(user_id)
                ON DELETE CASCADE
        )
    """)

def create_recently_viewed_table(conn):
    """Record earthquakes viewed by users."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS recently_viewed (
            view_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            earthquake_id TEXT NOT NULL,
            viewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
                ON DELETE CASCADE
        )
    """)

def create_feedback_table(conn):
    """Store ratings, reviews and user suggestions."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS feedback (
            feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            category TEXT NOT NULL
                CHECK (category IN (
                    'review', 'suggestion', 'bug_report', 'other'
                )),
            rating INTEGER
                CHECK (rating BETWEEN 1 AND 5 OR rating IS NULL),
            message TEXT NOT NULL,
            submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
                ON DELETE SET NULL
            )
    """)

def create_activity_logs_table(conn):
    """Maintain a history of important user activities."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS activity_logs (
        activity_id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        action TEXT NOT NULL,
        details TEXT,
        recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(user_id)
            ON DELETE SET NULL
        )
    """)

def create_security_logs_table(conn):
    """Persist security events and their hash-chain information."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS security_logs(
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            event TEXT NOT NULL,
            username TEXT,
            recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            previous_hash TEXT,
            event_hash TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
                ON DELETE SET NULL
        )
    """)

def create_indexes(conn):
    """Improve the performance of frequently used database queries."""
    # Index user ID and security log fields to speed up lookups.
    indexes = [
        "CREATE INDEX IF NOT EXISTS idx_consent_user ON consent_records(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_bookmarks_user ON bookmarks(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_recently_viewed_user ON recently_viewed(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_feedback_user ON feedback(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_activity_user ON activity_logs(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_security_username ON security_logs(username)",
        "CREATE INDEX IF NOT EXISTS idx_security_time ON security_logs(recorded_at)"
    ]
    # Execute each index creation statement.
    for index in indexes:
        conn.execute(index)

def create_tables(conn):
    """Create all application tables and performance indexes."""
    # Create the tables before creating indexes that reference them.
    create_user_table(conn)
    create_consent_table(conn)
    create_preferences_table(conn)
    create_bookmarks_table(conn)
    create_recently_viewed_table(conn)
    create_feedback_table(conn)
    create_activity_logs_table(conn)
    create_security_logs_table(conn)
    create_indexes(conn)

    conn.commit()