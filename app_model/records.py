import sqlite3
from pathlib import Path
import pandas as pd

TABLE = "records"

class RecordRepository:
    """Manage earthquake records stored in the SQLite database."""
    def __init__(self, conn):
        self.conn = conn

    def create_record(self, record):
        """Insert a new earthquake record."""
        columns = self.get_columns()

        # Ensure the new record contains exactly the required table columns.
        if not columns or set(record.keys()) != set(columns):
            raise ValueError("The record must contain all table columns.")

        # Generate the column names, placeholders and values for insertion.
        column_names = ", ".join(f'"{column}"' for column in columns)
        placeholders = ", ".join("?" for _ in columns)
        values = tuple(record[column] for column in columns)

        # Insert the new earthquake record and save the database changes.
        self.conn.execute(
            f"""
            INSERT INTO {TABLE} ({column_names})
            VALUES ({placeholders})
            """,
            values
        )
        self.conn.commit()

    def read_records(self):
        """Retrieve all earthquake records with their row IDs."""
        # Include SQLite's rowid to identify individual records.
        return pd.read_sql_query(
            f"SELECT rowid AS row_id, * FROM {TABLE}",
            self.conn
        )

    def update_record(self, row_id, column, value):
        """Update a selected field in an earthquake record."""

        # Validate the column before performing the update.
        column = self._check_column(column)
        # Update only the record matching the supplied row ID.
        cursor = self.conn.execute(
            f"""
            UPDATE {TABLE}
            SET "{column}" = ?
            WHERE rowid = ?
            """,
            (value, row_id)
        )
        self.conn.commit()

        # Return True if a record was updated, otherwise return False.
        return cursor.rowcount > 0

    def delete_record(self, row_id):
        """Delete an earthquake record using its row ID."""
        # Remove only the record matching the supplied row ID.
        cursor = self.conn.execute(
            f"""
            DELETE FROM {TABLE}
            WHERE rowid = ?
            """,
            (row_id,)
        )
        self.conn.commit()
        return cursor.rowcount > 0

    def load_csv(self, csv_path):
        """Load earthquake records from a CSV file into SQLite."""
        path = Path(csv_path)

        if not path.is_file():
            raise FileNotFoundError(f"CSV file not found: {path}")

        dataframe = pd.read_csv(path)

        if dataframe.empty:
            raise ValueError("The CSV file contains no earthquake records.")

        table_exists = self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (TABLE,)
        ).fetchone()

        if table_exists:
            return 0

        try:
            dataframe.to_sql(
                TABLE,
                self.conn,
                if_exists="fail",
                index=False
            )
            return len(dataframe)

        except sqlite3.OperationalError as error:
            table_exists = self.conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (TABLE,)
            ).fetchone()

            if table_exists and "already exists" in str(error).lower():
                return 0

            raise

    def get_columns(self):
        """Retrieve the column names from the table."""
        # PRAGMA table_info retrieves the structure of the specified table.
        cursor = self.conn.execute(f"PRAGMA table_info({TABLE})")
        return [column[1] for column in cursor.fetchall()]

    def _check_column(self, column):
        """Ensure a requested column exists before using it in SQL."""
        # Prevent searches or updates using columns that do not exist.
        if column not in self.get_columns():
            raise ValueError(f"Unknown column: {column}")
        return column

    def count_records(self):
        """Return the total number of earthquake records."""
        cursor = self.conn.execute(
            f"SELECT COUNT(*) FROM {TABLE}"
        )
        return cursor.fetchone()[0]

    def search_records(self, column, value):
        """Search for records containing a value in a selected column."""
        # Validate the selected column before constructing the query..
        column = self._check_column(column)
        query = f"""
            SELECT rowid AS row_id, *
            FROM {TABLE}
            WHERE CAST("{column}" AS TEXT) LIKE ?
        """
        # Use the parameterised query to safely pass the search value.
        return pd.read_sql_query(
            query,
            self.conn,
            params=(f"%{value}%",)
        )


class BookmarkRepository:
    """Manage earthquake bookmarks."""
    def __init__(self, conn):
        self.conn = conn

    def create_bookmark(self, user_id, earthquake_id):
        """Create a bookmark for a specific user."""
        # INSERT OR IGNORE prevents duplicate bookmarks from being added.
        self.conn.execute(
            "INSERT OR IGNORE INTO bookmarks (user_id, earthquake_id) VALUES (?, ?)",
            (user_id, earthquake_id)
        )
        self.conn.commit()

    def read_bookmarks(self, user_id):
        """Retrieve all earthquake bookmarks belonging to a specific user."""
        # Filter the results using the user's ID.
        return self.conn.execute(
            "SELECT * FROM bookmarks WHERE user_id = ?",
            (user_id,)
        ).fetchall()

    def update_bookmark(self, user_id, old_earthquake_id, new_earthquake_id):
        """Update the earthquake linked to the existing bookmark."""
        cursor = self.conn.execute(
            """
            UPDATE bookmarks
            SET earthquake_id = ?
            WHERE user_id = ? AND earthquake_id = ?
            """,
            (new_earthquake_id, user_id, old_earthquake_id)
        )
        self.conn.commit()
        return cursor.rowcount > 0

    def delete_bookmark(self, user_id, earthquake_id):
        """Remove a specific bookmark belonging to a user."""
        # Match both IDs to remove only the selected user's bookmark.
        self.conn.execute(
            "DELETE FROM bookmarks WHERE user_id = ? AND earthquake_id = ?",
            (user_id, earthquake_id)
        )
        self.conn.commit()


class RecentlyViewedRepository:
    """Provide database operations for recently viewed earthquakes."""
    def __init__(self, conn):
        self.conn = conn

    def create_recently_viewed(self, user_id, earthquake_id):
        """Save an earthquake viewing activity for a user."""
        # Insert the user and earthquake IDs into the viewing history.
        self.conn.execute(
            """
            INSERT INTO recently_viewed(user_id, earthquake_id)
            VALUES (?, ?)
            """,
            (user_id, earthquake_id)
        )
        self.conn.commit()

    def read_recently_viewed(self, user_id, limit=10):
        """Retrieve a user's most recently viewed earthquakes, newest first."""
        # Sort by viewing time and limit the number of returned records.
        return self.conn.execute(
            """
            SELECT * FROM recently_viewed
            WHERE user_id = ?
            ORDER BY viewed_at DESC
            LIMIT ?
            """,
            (user_id, limit)
        ).fetchall()
