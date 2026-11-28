import csv
import json
import sqlite3
import hashlib
from pathlib import Path

class DatabaseUserRepository:
    """Manage user accounts stored in SQLite."""
    def __init__(self, conn):
        self.conn = conn

    def add_user(self, username, email, password_hash, role="user"):
        """Save a new user account."""
        self.conn.execute(
            """
            INSERT INTO users (username, email, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            (username, email, password_hash, role)
        )
        self.conn.commit()

    def find_by_username(self, username):
        """Find an account using its username."""
        return self.conn.execute(
            """
            SELECT user_id, username, email, password_hash, role, account_status, created_at
            FROM users
            WHERE username = ? COLLATE NOCASE
            """,
            (username.strip(), )
        ).fetchone()

    def find_by_email(self, email):
        """Find an account using its email address."""
        return self.conn.execute(
            """
            SELECT user_id, username, email, password_hash, role, account_status, created_at
            FROM users
            WHERE email = ? COLLATE NOCASE
            """,
            (email.strip(),)
        ).fetchone()

    def find_user(self, username):
        """Retrieve a user's stored password hash."""
        row = self.find_by_username(username)
        return row[3] if row else None

    def find_email(self, username):
        """Retrieve the email associated with a username."""
        row = self.find_by_username(username)
        return row[2] if row else None    

    def find_username_by_email(self, email):
        """Retrieve the username associated with the email."""
        row = self.find_by_email(email)
        return row[1] if row else None

    def read_users(self):
        """Retrieve all user accounts."""
        return self.conn.execute(
            """
            SELECT user_id, username, email, password_hash, role, account_status, created_at
            FROM users
            ORDER BY user_id
            """
        ).fetchall()

    def update_field(self, username, field_index, value):
        """Update an approved field in a user account."""
        columns = {
            1: "email",
            2: "password_hash",
            3: "role",
            4: "account_status"
        }
        column = columns.get(field_index)
        if column is None:
            return False
        if column == "role" and value not in ("admin", "user"):
            return False
        if column == "account_status" and value not in ("active", "inactive"):
            return False
        cursor = self.conn.execute(
            f"""
            UPDATE users
            SET {column} = ?
            WHERE username = ? COLLATE NOCASE
            """,
            (value, username.strip())
        )
        self.conn.commit()
        return cursor.rowcount > 0

    def update_password(self, username, new_hash):
        """Replace a user's stored password hash."""
        return self.update_field(username, 2, new_hash)

    def update_role(self, username, role):
        """Change a user's account role."""
        return self.update_field(username, 3, role)

    def update_account_status(self, username, status):
        """Activate or deactivate a user account."""
        return self.update_field(username, 4, status)

    def user_exists(self, username):
        """Check whether a username is already registered."""
        return self.find_by_username(username) is not None

    def delete_user(self, username):
        """Delete a user account."""
        cursor = self.conn.execute(
            """
            DELETE FROM users
            WHERE username = ? COLLATE NOCASE
            """,
            (username.strip(),)
        )
        self.conn.commit()
        return cursor.rowcount > 0

    def save_preferences(self, user_id, language="English", minimum_magnitude=4.0, regions=None, filters=None):
        """Save or update a user's application preferences."""
        self.conn.execute(
            """
            INSERT INTO user_preferences (
                user_id, preferred_language, minimum_magnitude, preferred_regions, filters_json
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id)DO UPDATE SET
                preferred_language = excluded.preferred_language,
                minimum_magnitude = excluded.minimum_magnitude,
                preferred_regions = excluded.preferred_regions,
                filters_json = excluded.filters_json,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                user_id,
                language,
                minimum_magnitude,
                json.dumps(regions or []),
                json.dumps(filters or {})
            )
        )
        self.conn.commit()

    def get_preferences(self, user_id):
        """Retrieve a user's saved preferences."""
        row = self.conn.execute(
            """
            SELECT preferred_language, minimum_magnitude, preferred_regions, filters_json, updated_at
            FROM user_preferences
            WHERE user_id = ?
            """,
            (user_id,)
        ).fetchone()

        if row is None:
            return None

        return {
            "language": row[0],
            "minimum_magnitude": row[1],
            "regions": json.loads(row[2]),
            "filters": json.loads(row[3]),
            "updated_at": row[4]
        }

    def migrate_users_file(self, file_path):
        """Transfer existing four-field CSV accounts into SQLite."""
        path = Path(file_path)
        if not path.is_file():
            return 0
        migrated = 0
        with path.open("r", newline="", encoding="utf-8") as file:
            reader = csv.reader(file)
            with self.conn:
                for row in reader:
                    if len(row) != 4:
                        continue
                    username, email, password_hash, role = row

                    if not username or not email or not password_hash:
                        continue
                    if role not in ("admin", "user"):
                        continue

                    try:
                        self.conn.execute(
                            """
                            INSERT INTO users
                                (username, email, password_hash, role)
                            VALUES (?, ?, ?, ?)
                            """,
                            (username, email, password_hash, role)
                        )
                        migrated += 1 

                    except sqlite3.IntegrityError:
                        continue

        return migrated


class FeedbackRepository:
    """"Manage user feedback and ratings."""

    def __init__(self, conn):
        self.conn = conn

    def add(self, user_id, category, message, rating=None):
        """Save feedback submitted by a user."""
        self.conn.execute(
            """
            INSERT INTO feedback(user_id, category, message, rating)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, category, message, rating)
        )
        self.conn.commit()

    def get_all(self):
        """Retrieve all submitted feedback."""
        return self.conn.execute(
            """
            SELECT * FROM feedback
            ORDER BY submitted_at DESC
            """
        ).fetchall()

    def get_by_user(self, user_id):
        """Retrieve feedback submitted by one user."""
        return self.conn.execute(
            """
            SELECT * FROM feedback
            WHERE user_id = ?
            ORDER BY submitted_at DESC
            """,
            (user_id,)
        ).fetchall()

    def get_feedback_with_users(self):
        """Retrieve feedback together with the usernames of its authors."""
        return self.conn.execute("""
            SELECT
                feedback.feedback_id,
                users.username,
                feedback.category,
                feedback.rating,
                feedback.message,
                feedback.submitted_at
            FROM feedback
            LEFT JOIN users
                ON feedback.user_id = users.user_id
            ORDER BY feedback.submitted_at DESC
        """).fetchall()


class ConsentRepository:
    """Manage user privacy and consent records."""
    def __init__(self, conn):
        self.conn= conn

    def save(self, user_id, consent_type, policy_version, accepted):
        """Record a user's consent decision."""
        self.conn.execute(
            """
            INSERT INTO consent_records
                (user_id, consent_type, policy_version, accepted)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, consent_type, policy_version, int(accepted))
        )
        self.conn.commit()

    def get_by_user(self, user_id):
        """Retrieve a user's consent history."""
        return self.conn.execute(
            """
            SELECT *  FROM consent_records
            WHERE user_id = ?
            ORDER BY recorded_at DESC
            """,
            (user_id,)
        ).fetchall()


class ActivityLogRepository:
    """Manage user activity records."""

    def __init__(self, conn):
        self.conn = conn

    def add(self, user_id, action, details=""):
        """Record an action performed by a user."""
        self.conn.execute(
            """
            INSERT INTO activity_logs (user_id, action, details)
            VALUES (?, ?, ?)
            """,
            (user_id, action, details)
        )
        self.conn.commit()

    def get_by_user(self, user_id):
        """Retrieve a user's activity history."""
        return self.conn.execute(
            """
            SELECT * FROM activity_logs
            WHERE user_id = ?
            ORDER BY recorded_at DESC
            """,
            (user_id,)
        ).fetchall()

    def get_user_activity(self):
        """Retrieve activity logs together with the associated usernames."""
        return self.conn.execute("""
            SELECT
                activity_logs.activity_id,
                users.username,
                activity_logs.action,
                activity_logs.details,
                activity_logs.recorded_at
            FROM activity_logs
            LEFT JOIN users
                ON activity_logs.user_id = users.user_id
            ORDER BY activity_logs.recorded_at DESC
        """).fetchall()


class SecurityLogRepository:
    """Store security events with a verifiable hash chain."""
    def __init__(self, conn):
        self.conn = conn

    def add(self, username, event, user_id=None):
        """Save a security event and link it to the previous event."""
        previous = self.conn.execute(
            """
            SELECT event_hash FROM security_logs
            ORDER BY log_id DESC LIMIT 1
            """
        ).fetchone()
        previous_hash = previous[0] if previous else ""
        recorded_at = self.conn.execute(
            "SELECT CURRENT_TIMESTAMP"
        ).fetchone()[0]
        content = json.dumps(
            [username, event, recorded_at, previous_hash],
            separators=(",", ":")
        )
        event_hash = hashlib.sha256(content.encode()).hexdigest()
        self.conn.execute(
            """
            INSERT INTO security_logs
                (user_id, username, event, recorded_at, previous_hash, event_hash)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, username, event, recorded_at, previous_hash, event_hash)
        )
        self.conn.commit()

    def get_all(self):
        """Retrieve security events in chronological order."""
        return self.conn.execute(
            """
            SELECT * FROM security_logs
            ORDER BY log_id
            """
        ).fetchall()

    def verify_chain(self):
        """Check whether security log entries have been altered."""
        logs = self.conn.execute(
            """
            SELECT username, event, recorded_at,
                previous_hash, event_hash
            FROM security_logs
            ORDER BY log_id
            """
        ).fetchall()

        expected_previous = ""

        for username, event, recorded_at, previous_hash, event_hash in logs:
            if previous_hash != expected_previous:
                return False

            content = json.dumps(
                [username, event, recorded_at, previous_hash],
                separators=(",", ":")
            )

            calculated_hash = hashlib.sha256(
                content.encode()
            ).hexdigest()

            if calculated_hash != event_hash:
                return False

            expected_previous = event_hash

        return True


class DatabaseUserAdapter:
    """Provide the four-field account format expected by auth.py."""

    def __init__(self, conn):
        self.repository = DatabaseUserRepository(conn)

    def find_by_username(self, username):
        row = self.repository.find_by_username(username)

        if row is None or row[5] != "active":
            return None

        return [row[1], row[2], row[3], row[4]]

    def find_by_email(self, email):
        row = self.repository.find_by_email(email)

        if row is None:
            return None

        return [row[1], row[2], row[3], row[4]]

    def find_user(self, username):
        row = self.find_by_username(username)
        return row[2] if row else None

    def find_email(self, username):
        row = self.find_by_username(username)
        return row[1] if row else None

    def find_username_by_email(self, email):
        row = self.find_by_email(email)
        return row[0] if row else None

    def user_exists(self, username):
        return self.repository.user_exists(username)

    def add_user(self, username, email, password_hash, role="user"):
        self.repository.add_user(username, email, password_hash, role)

    def update_password(self, username, new_hash):
        return self.repository.update_password(username, new_hash)

    def update_field(self, username, field_index, value):
        return self.repository.update_field(username, field_index, value)

    def read_users(self):
        return [
            [row[1], row[2], row[3], row[4]]
            for row in self.repository.read_users()
        ]