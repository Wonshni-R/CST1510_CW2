from pathlib import Path
from app_model.db import connect_database
from app_model.schema import create_tables
from app_model.users import DatabaseUserRepository
from app_model.records import RecordRepository

DATA_FOLDER = Path(__file__).parent / "DATA"
CSV_FILE = DATA_FOLDER / "raw.csv"
USERS_FILE = DATA_FOLDER / "users.txt"


def main():
    """Initialise the database and load the project's data."""

    # Establish a connection to the SQLite database.
    conn = connect_database()  

    try:
        create_tables(conn)
        records = RecordRepository(conn)
        if CSV_FILE.is_file():
            record_count = records.load_csv(CSV_FILE)
            print(f"Earthquake records loaded: {record_count}")
        else:
            print(f"Earthquake CSV file was not found.")

        # Migrate existing user accounts from the text file into SQLite.
        users = DatabaseUserRepository(conn)
        migrated_count = users.migrate_users_file(USERS_FILE)
        print(f"User accounts migrated: {migrated_count}")

        print(f"Total earthquake records: {records.count_records()}")
        print(f"Total user accounts: {len(users.read_users())}")

        print("\nDatabase initialisation completed.")
        
    except Exception as error:
        print(f"Database initialisation failed: {error}")

    finally:
        conn.close() # Close the database connection, even if an error occurs.


if __name__ == "__main__":
    main()