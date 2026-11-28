import sqlite3
from pathlib import Path
import pandas as pd

TABLE = "records"

class RecordRepository:
    """Manage earthquake records stored in the SQLite database."""
    def __init__(self, conn):
        self.conn = conn
    
    def load_csv(self, csv_path):
        """Load earthquake records from a CSV file into SQLite."""
        path = Path(csv_path)

        if not path.is_file():
            raise FileNotFoundError(f"CSV file not found: {path}")
        dataframe = pd.read_csv(path)

        if dataframe.empty:
            raise ValueError("The CSV file contains no earthquake records.")
        
        dataframe.to_sql(
            TABLE,
            self.conn,
            if_exists="replace",
            index=False
        )
        return len(dataframe)

    def get_columns(self):
        """Retrieve the column names from the table."""
        cursor = self.conn.execute(f"PRAGMA table_info({TABLE})")
        return [column[1] for column in cursor.fetchall()]


    def get_all_records(self):
        """Retrieve all earthquake records with their row IDs."""
        return pd.read_sql_query(
            f"SELECT rowid AS row_id, * FROM {TABLE}",
            self.conn
        )

    def count_records(self):
        """Return the total number of earthquake records."""
        cursor = self.conn.execute(
            f"SELECT COUNT(*) FROM {TABLE}"
        )
        return cursor.fetchone()[0]

    def _check_column(self, column):
        """Ensure a requested column exists before using it in SQL."""
        if column not in self.get_columns():
            raise ValueError(f"Unknown column: {column}")
        return column

    def search_records(self, column, value):
        """Search for records containing a value in a selected column."""
        column = self._check_column(column)
        query = f"""
            SELECT rowid AS row_id, *
            FROM {TABLE}
            WHERE CAST("{column}" AS TEXT) LIKE ?
        """
        return pd.read_sql_query(
            query,
            self.conn,
            params=(f"%{value}%",)
        )

    def add_record(self, record):
        """Insert a new earthquake record."""
        columns = self.get_columns()
        
        if not columns or set(record.keys()) != set(columns):
            raise ValueError("The record must contain all table columns.")

        column_names = ", ".join(f'"{column}"' for column in columns)
        placeholders = ", ".join("?" for _ in columns)
        values = tuple(record[column] for column in columns)

        self.conn.execute(
            f"""
            INSERT INTO {TABLE} ({column_names})
            VALUES ({placeholders})
            """,
            values
        )
        self.conn.commit()
        
    def update_record(self, row_id, column, value):
        """Update a selected field in an earthquake record."""
        column = self._check_column(column)
        cursor = self.conn.execute(
            f"""
            UPDATE {TABLE}
            SET "{column}" = ?
            WHERE rowid = ?
            """,
            (value, row_id)
        )
        self.conn.commit()
        return cursor.rowcount > 0

    def delete_record(self, row_id):
        """Delete an earthquake record using its row ID."""
        cursor = self.conn.execute(
            f"""
            DELETE FROM {TABLE}
            WHERE rowid = ?
            """,
            (row_id,)
        )
        self.conn.commit()
        return cursor.rowcount > 0


class BookmarkRepository:
    """Manage earthquake bookmarks."""
    def __init__(self, conn):
        self.conn = conn

    def add(self, user_id, earthquake_id):
        self.conn.execute(
            "INSERT OR IGNORE INTO bookmarks (user_id, earthquake_id) VALUES (?, ?)",
            (user_id, earthquake_id)
        )
        self.conn.commit()

    def get_all(self, user_id):
        return self.conn.execute(
            "SELECT * FROM bookmarks WHERE user_id = ?",
            (user_id,)
        ).fetchall()

    def remove(self, user_id, earthquake_id):
        self.conn.execute(
            "DELETE FROM bookmarks WHERE user_id = ? AND earthquake_id = ?",
            (user_id, earthquake_id)
        )
        self.conn.commit()


class RecentlyViewedRepository:
    """Manage recently viewed earthquakes."""
    def __init__(self, conn):
        self.conn = conn

    def add(self, user_id, earthquake_id):
        """Record an earthquake viewed by a user."""
        self.conn.execute(
            """
            INSERT INTO recently_viewed(user_id, earthquake_id)
            VALUES (?, ?)
            """,
            (user_id, earthquake_id)
        )
        self.conn.commit()

    def get_all(self, user_id, limit=10):
        """Retrieve a user's most recently viewed earthquakes."""
        return self.conn.execute(
            """
            SELECT * FROM recently_viewed
            WHERE user_id = ?
            ORDER BY viewed_at DESC
            LIMIT ?
            """,
            (user_id, limit)
        ).fetchall()
