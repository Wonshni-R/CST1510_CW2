import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "DATA" / "app.db"

def connect_database(path=DB_PATH):
    """Open the SQLite database and return its connection."""
    path.parent.mkdir(parents=True, exist_ok=True)

    # Establish a connection to the SQLite database.
    conn = sqlite3.connect(path)

    # Check the existing users table columns before applying migration.
    columns = [col[1] for col in conn.execute("PRAGMA table_info(users)")]

    # Rename the old ID column if the database still uses the previous structure.
    if "id" in columns and "user_id" not in columns:
        conn.execute("ALTER TABLE users RENAME COLUMN id TO user_id")
        conn.execute("PRAGMA foreign_keys = ON")

    return conn

