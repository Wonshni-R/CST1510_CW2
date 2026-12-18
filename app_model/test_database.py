from app_model.db import connect_database
from app_model.schema import create_tables
from app_model.records import RecordRepository, BookmarkRepository, RecentlyViewedRepository
from app_model.users import (
    DatabaseUserRepository,
    DatabaseUserAdapter,
    FeedbackRepository,
    ConsentRepository,
    ActivityLogRepository,
    SecurityLogRepository
)
from pathlib import Path

conn = connect_database(Path("/tmp/PULSE_CW2_CRUD_DEMO.db"))
create_tables(conn)

record_repository = RecordRepository(conn)
record_repository.load_csv("DATA/raw.csv")

try:
    conn.execute("""
        INSERT OR IGNORE INTO users
        (username, email, password_hash)
        VALUES (?, ?, ?)
    """, ("demo_user", "demo@pulse.test", "test_hash"))

    conn.commit()

    user_id = conn.execute(
        "SELECT user_id FROM users WHERE username = ?",
        ("demo_user",)
    ).fetchone()[0]

    print("\nREPOSITORY TESTS")

    # 1. Bookmarks
    bookmarks = BookmarkRepository(conn)

    bookmarks.create_bookmark(user_id, "TEST-001")
    print("1. Create bookmark:", len(bookmarks.read_bookmarks(user_id)) > 0)
    updated = bookmarks.update_bookmark(user_id, "TEST-001", "TEST-003")
    print("2. Update bookmark:", updated)
    bookmarks.delete_bookmark(user_id, "TEST-003")
    print("3. Delete bookmark: completed")


    # 2. Recently viewed
    recent = RecentlyViewedRepository(conn)

    recent.create_recently_viewed(user_id, "TEST-002")
    print("4. Recently viewed:",len(recent.read_recently_viewed(user_id)) > 0)
    conn.execute("DELETE FROM recently_viewed WHERE user_id = ?",(user_id,))

    conn.commit()


    # 3. Feedback
    feedback = FeedbackRepository(conn)
    feedback.add(user_id, "suggestion", "TEST-FEEDBACK", 5)
    print("3. Feedback:", len(feedback.get_by_user(user_id)) > 0)
    joined_feedback = feedback.get_feedback_with_users()

    expected_username = conn.execute(
        "SELECT username FROM users WHERE user_id = ?",
        (user_id,)
    ).fetchone()[0]

    join_passed = any(
        row[1] == expected_username and row[4] == "TEST-FEEDBACK"
        for row in joined_feedback
    )

    print("SQL JOIN retrieves correct user:", join_passed)

    conn.execute(
        "DELETE FROM feedback WHERE user_id = ? AND message = ?",
        (user_id, "TEST-FEEDBACK")
    )
    conn.commit()


    # 4. Consent
    consent = ConsentRepository(conn)
    consent.save(user_id, "privacy", "1.0", True)
    print("4. Consent:", len(consent.get_by_user(user_id)) > 0)
    conn.execute(
        "DELETE FROM consent_records WHERE user_id = ? AND policy_version = ?",
        (user_id, "1.0")
    )
    conn.commit()


    # 5. Activity logs
    activity = ActivityLogRepository(conn)
    activity.add(user_id, "test", "TEST-ACTIVITY")
    print("5. Activity log:", len(activity.get_by_user(user_id)) > 0)
    conn.execute(
        "DELETE FROM activity_logs WHERE user_id = ? AND details = ?",
        (user_id, "TEST-ACTIVITY")
    )
    conn.commit()


    # 6. Security log and hash verification
    security = SecurityLogRepository(conn)
    security.add("database_test", "TEST_EVENT", user_id)
    print("6. Security log:", security.verify_chain())


    # 7. User preferences
    users = DatabaseUserRepository(conn)

    users.save_preferences(
        user_id,
        language="English",
        minimum_magnitude=3.0,
        regions=["Mauritius"],
        filters={"status": "reviewed"}
    )

    preferences = users.get_preferences(user_id)
    print("7. User preferences:", preferences is not None)


    # 8. Migrated accounts
    accounts = conn.execute(
        "SELECT username, role FROM users ORDER BY username"
    ).fetchall()

    print("\n8. Migrated accounts:")
    for account in accounts:
        print(account)

    repository = DatabaseUserRepository(conn)
    adapter = DatabaseUserAdapter(conn)

    account = repository.find_by_username("demo_user")

    if account:
        username = account[1]
        email = account[2]

        adapted_account = adapter.find_by_username(username)

        print("9. Adapter returns four fields:",
              adapted_account is not None and len(adapted_account) == 4)

        print("10. Adapter email lookup:",
              adapter.find_by_email(email) is not None)

        repository.update_account_status(username, "inactive")
        inactive_account = adapter.find_by_username(username)

        print("11. Inactive account blocked:",
              inactive_account is None)

    records = RecordRepository(conn)

    columns = records.get_columns()
    sample = conn.execute(
        "SELECT * FROM records LIMIT 1"
    ).fetchone()
    test_record = dict(zip(columns, sample))

    # Remove the temporary copy left by the previous test.
    last_row = conn.execute(
        "SELECT * FROM records ORDER BY rowid DESC LIMIT 1"
    ).fetchone()

    if tuple(last_row) == tuple(sample):
        conn.execute(
            "DELETE FROM records WHERE rowid = "
            "(SELECT MAX(rowid) FROM records)"
        )
        conn.commit()

    records.create_record(test_record)

    test_row_id = conn.execute(
        "SELECT last_insert_rowid()"
    ).fetchone()[0]
    print("12. Add earthquake record:", test_row_id is not None)


    numeric_column = next(
        column for column in columns
        if isinstance(test_record[column], (int, float))
        and test_record[column] is not None
    )

    original_value = test_record[numeric_column]
    new_value = original_value + 0.1

    records.update_record(test_row_id, numeric_column, new_value)

    updated_value = conn.execute(
        f'SELECT "{numeric_column}" FROM records WHERE rowid = ?',
        (test_row_id,)
    ).fetchone()[0]
    print("13. Update earthquake record:", updated_value == new_value)


    deleted = records.delete_record(test_row_id)
    print("14. Delete earthquake record:", deleted)


    print("\nREPOSITORY TESTS COMPLETED")





    print("\nFINAL DATABASE CHECKS")

    foreign_keys = conn.execute("PRAGMA foreign_key_check").fetchall()
    print("1. Foreign key violations:", len(foreign_keys))

    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    print("2. Database integrity:", integrity)

    print("3. Total users:", conn.execute(
        "SELECT COUNT(*) FROM users"
    ).fetchone()[0])

    print("4. Total earthquake records:", conn.execute(
        "SELECT COUNT(*) FROM records"
    ).fetchone()[0])


finally:
    conn.close()

