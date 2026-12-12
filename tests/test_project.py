"""
Name:  Wonshni Reedoy
test_project.py

Run it: python test_project.py
"""

import unittest
import sqlite3
from unittest.mock import patch
import json
import main
import time
import pytest
import requests
import fetch_data
import pandas as pd
import streamlit as st
import argostranslate.translate

from fetch_data import EarthquakeAPI, EarthquakeProcessor

from app_model.session import SessionManager
from app_model.session import TranslationManager

from app_model.records import BookmarkRepository
from app_model.schema import create_tables

from app_model.users import SecurityLogRepository
from app_model.users import ActivityLogRepository
from app_model.users import FeedbackRepository

from app_model.ai import build_data_summary, ask_ai, make_client

from main import AuthenticationManager, PasswordManager

from pages._Manage import (ProfileOTPManager, ProfileEmailService, ProfileInformationManager)


"""
TEST 1 - EARTHQUAKE DATA HANDLING

OBJECTIVE:
Verify that earthquake records are retrieved, processed, cleaned, validated and saved correctly.

TESTING APPROACH:
Test API retrieval and request failures, JSON parsing, timestamp conversion, missing values, text cleaning, 
geographical validation, duplicate removal, anomaly detection, quality reporting and CSV saving.

PASS CRITERIA:
Valid records are processed correctly, incomplete and invalid records are removed, duplicates are eliminated, 
anomalies are identified without deleting records, and the final dataset is saved successfully.

FAILURE CRITERIA:
Incorrect data processing, failure to reject invalid records, retention of duplicates, incorrect anomaly detection 
or unsuccessful data saving.
"""

class Test_EarthquakeData:

    def setup_method(self):
        self.processor = EarthquakeProcessor()

    def test_api_retrieves_earthquake_data(self, monkeypatch):
        class FakeResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {"features": [{"id": "us123"}]}

        monkeypatch.setattr(
            fetch_data.requests,
            "get",
            lambda *args, **kwargs: FakeResponse()
        )

        data = EarthquakeAPI().get_data()

        assert "features" in data
        assert len(data["features"]) == 1

    def test_api_handles_request_failure(self, monkeypatch):
        def failed_request(*args, **kwargs):
            raise requests.ConnectionError("Connection failed")

        monkeypatch.setattr(
            fetch_data.requests,
            "get",
            failed_request
        )

        with pytest.raises(requests.RequestException):
            EarthquakeAPI().get_data()

    def test_parse_data_flattens_json(self):
        data = {
            "features": [{
                "id": "us123",
                "properties": {
                    "mag": 4.2,
                    "place": "Mauritius",
                    "time": 1700000000000
                },
                "geometry": {
                    "coordinates": [57.5, -20.2, 10]
                }
            }]
        }

        table = self.processor.parse_data(data)

        assert table.loc[0, "id"] == "us123"
        assert table.loc[0, "properties_mag"] == 4.2
        assert table.loc[0, "geometry_coordinates"] == [57.5, -20.2, 10]

    def test_tidy_data_renames_columns_and_formats_time(self):
        table = pd.DataFrame({
            "id": ["us123"],
            "properties_mag": [4.2],
            "properties_place": ["Mauritius"],
            "properties_magType": ["mb"],
            "properties_sig": [100],
            "properties_tsunami": [0],
            "properties_time": [1700000000000],
            "geometry_coordinates": [[57.5, -20.2, 10]]
        })

        result = self.processor.tidy_data(table)

        assert "event_id" in result.columns
        assert result.loc[0, "depth_km"] == 10
        assert result.loc[0, "time"] == "2023-11-14 22:13:20"

    def test_tidy_data_removes_incomplete_records(self):
        table = pd.DataFrame({
            "id": ["us123", "us456"],
            "properties_mag": [4.2, 3.1],
            "properties_place": ["Mauritius", None],
            "properties_magType": ["mb", "mb"],
            "properties_sig": [100, 50],
            "properties_tsunami": [0, 0],
            "properties_time": [1700000000000, 1700000000000],
            "geometry_coordinates": [
                [57.5, -20.2, 10],
                [58.0, -21.0, 15]
            ]
        })

        result = self.processor.tidy_data(table)

        assert len(result) == 1
        assert result.iloc[0]["event_id"] == "us123"

    def test_clean_text_standardises_place_names(self):
        table = pd.DataFrame({
            "place": ["  10 km   south ,  Mauritius  "]
        })

        result = self.processor.clean_text(table)

        assert result.loc[0, "place"] == "10 km south, Mauritius"

    def test_validate_data_removes_invalid_records(self):
        table = pd.DataFrame({
            "event_id": ["us123", "us456", "us789"],
            "magnitude": ["4.2", "invalid", "3.5"],
            "coordinates": [
                [57.5, -20.2, 10],
                [58.0, -21.0, 15],
                [200, -21.0, 15]
            ]
        })

        result = self.processor.validate_data(table)

        assert len(result) == 1
        assert result.iloc[0]["event_id"] == "us123"
        assert result.iloc[0]["magnitude"] == 4.2

    def test_remove_duplicates_keeps_first_event(self):
        table = pd.DataFrame({
            "event_id": ["us123", "us123", "us456"],
            "magnitude": [4.2, 5.1, 3.5]
        })

        result = self.processor.remove_duplicates(table)

        assert len(result) == 2
        assert result.iloc[0]["magnitude"] == 4.2

    def test_detect_anomalies_flags_high_magnitudes(self):
        table = pd.DataFrame({
            "magnitude": [2, 2, 2, 2, 10]
        })

        result = self.processor.detect_anomalies(table)

        assert len(result) == 1
        assert result.iloc[0]["magnitude"] == 10
        assert len(table) == 5

    def test_generate_quality_report(self):
        raw = pd.DataFrame({"id": [1, 2, 3]})
        tidied = pd.DataFrame({"id": [1, 2]})
        validated = pd.DataFrame({"id": [1, 2]})
        final = pd.DataFrame({"id": [1]})
        anomalies = pd.DataFrame({"magnitude": [8.0]})

        report = self.processor.generate_quality_report(
            raw, tidied, validated, final, anomalies
        )

        assert report["Records retrieved:"] == 3
        assert report["Incomplete records removed:"] == 1
        assert report["Duplicate records removed:"] == 1
        assert report["Anomalies detected:"] == 1
        assert report["Final records:"] == 1
        assert report["Missing values remaining:"] == 0

    def test_save_data_creates_csv(self, monkeypatch, tmp_path):
        output_file = tmp_path / "raw.csv"

        monkeypatch.setattr(
            fetch_data,
            "RAW_FILE",
            output_file
        )

        table = pd.DataFrame({
            "event_id": ["us123"],
            "magnitude": [4.2]
        })

        self.processor.save_data(table)

        assert output_file.exists()

        saved = pd.read_csv(output_file)

        assert len(saved) == 1
        assert saved.loc[0, "event_id"] == "us123"


"""
TEST 2 - AUTHENTICATION TESTING: registration, credential verification and account access restrictions.

OBJECTIVE:
Evaluate the account registration and login functionality of PULSE.
Verify that valid users can create accounts and authenticate, while invalid registration details and unauthorised login attempts
are correctly rejected.

TESTING APPROACH:
The tests use Python's unittest framework and execute the actual AuthenticationManager and database repository methods. 
An isolated SQLite in-memory database is created for each test using setUp() and closed using tearDown(). 
This prevents the tests from changing the application's existing database or user accounts.
Real password hashing and verification are used when testing registration and login. 

PASS CRITERIA:
Each test passes when the actual application behaviour matches the expected result. Assertions verify returned values, messages and 
database records.

FAILURE CRITERIA:
A test fails if invalid information is accepted, valid credentials are rejected, duplicate accounts are created, or inactive/unknown 
accounts are authenticated.
"""

class Test_Authentication(unittest.TestCase):
    """Test account registration and login using an isolated in-memory database."""

    def setUp(self):
        """Create a fresh in-memory database and authentication manager."""
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("PRAGMA foreign_keys = ON")
        create_tables(self.conn)
        self.auth = AuthenticationManager(self.conn)

    def tearDown(self):
        """Close the in-memory database after each test."""
        self.conn.close()

    def test_successful_registration(self):
        """Test that valid registration details create a database account."""
        result, message = self.auth.register("testuser", "test@example.com", "StrongPass123!")

        self.assertTrue(result)
        self.assertEqual(message, "Account created successfully.")
        self.assertIsNotNone(self.auth.users.find_by_username("testuser"))

    def test_invalid_username(self):
        """Test that usernames shorter than three characters are rejected."""
        result, message = self.auth.register_hashed("ab", "test@example.com", "test_hash")

        self.assertFalse(result)
        self.assertEqual(message, "Username must be 3-20 alphanumeric characters.")

    def test_invalid_email(self):
        """Test that incorrectly formatted email addresses are rejected."""
        result, message = self.auth.register_hashed("testuser", "invalid-email", "test_hash")

        self.assertFalse(result)
        self.assertEqual(message, "Please enter a valid email address.")

    def test_duplicate_username(self):
        """Test that an existing username cannot be registered again."""
        self.auth.register_hashed("testuser", "first@example.com", "test_hash")
        result, message = self.auth.register_hashed("testuser", "second@example.com", "test_hash")

        self.assertFalse(result)
        self.assertEqual(message, "Username already exists.")

    def test_duplicate_email(self):
        """Test that an existing email address cannot be registered again."""
        self.auth.register_hashed("firstuser", "test@example.com", "test_hash")
        result, message = self.auth.register_hashed("seconduser", "test@example.com", "test_hash")

        self.assertFalse(result)
        self.assertEqual(message, "Email address is already registered.")

    def test_successful_login(self):
        """Test that a registered user can authenticate with the correct password."""
        self.auth.register("testuser", "test@example.com", "StrongPass123!")
        result, message, user = self.auth.verify_credentials("testuser", "StrongPass123!")

        self.assertTrue(result)
        self.assertEqual(message, "Credentials verified.")
        self.assertEqual(user["username"], "testuser")
        self.assertEqual(user["email"], "test@example.com")
        self.assertEqual(user["role"], "user")

    def test_incorrect_password(self):
        """Test that an incorrect password is rejected during authentication."""
        self.auth.register("testuser", "test@example.com", "StrongPass123!")
        result, message, user = self.auth.verify_credentials("testuser", "WrongPass123!")

        self.assertFalse(result)
        self.assertEqual(message, "Invalid username or password.")
        self.assertIsNone(user)

    def test_unknown_username(self):
        """Test that an unregistered username cannot authenticate."""
        result, message, user = self.auth.verify_credentials("unknownuser", "StrongPass123!")

        self.assertFalse(result)
        self.assertEqual(message, "Invalid username or password.")
        self.assertIsNone(user)

    def test_inactive_account(self):
        """Test that an account marked inactive cannot authenticate."""
        self.auth.register("testuser", "test@example.com", "StrongPass123!")
        self.auth.users.update_account_status("testuser", "inactive")
        result, message, user = self.auth.verify_credentials("testuser", "StrongPass123!")

        self.assertFalse(result)
        self.assertEqual(message, "This account is inactive.")
        self.assertIsNone(user)


"""
TEST 3 - PASSWORD SECURITY TESTING

OBJECTIVE:
Evaluate password validation, bcrypt hashing and password verification.

TESTING APPROACH:
Tests use the actual PasswordManager class. 
Mocking is used only for Streamlit interface functions involved in password strength display.

PASS CRITERIA:
Invalid passwords are rejected, valid passwords are accepted, bcrypt hashes are generated and password verification works correctly.

FAILURE CRITERIA:
Failure to enforce password requirements, incorrect hashing/verification, or inaccurate strength indicator.
"""

class Test_PasswordSecurity(unittest.TestCase):
    """Test password validation, bcrypt hashing and password verification."""

    def test_minimum_length(self):
        """Test that passwords shorter than eight characters are rejected."""
        result, message = PasswordManager.validate("Ab1!")

        self.assertFalse(result)
        self.assertEqual(message, "Password must contain at least 8 characters.")

    def test_missing_uppercase(self):
        """Test that passwords without an uppercase letter are rejected."""
        result, message = PasswordManager.validate("password123!")

        self.assertFalse(result)
        self.assertEqual(message, "Password must contain an uppercase letter.")

    def test_missing_number(self):
        """Test that passwords without a number are rejected."""
        result, message = PasswordManager.validate("Password!")

        self.assertFalse(result)
        self.assertEqual(message, "Password must contain a number.")

    def test_missing_special_character(self):
        """Test that passwords without a special character are rejected."""
        result, message = PasswordManager.validate("Password123")

        self.assertFalse(result)
        self.assertEqual(message, "Password must contain a special character.")

    def test_maximum_utf8_length(self):
        """Test that passwords exceeding 72 UTF-8 bytes are rejected."""
        password = "A1!" + ("é" * 35)
        result, message = PasswordManager.validate(password)

        self.assertFalse(result)
        self.assertEqual(message, "Password cannot exceed 72 UTF-8 bytes.")

    def test_valid_password(self):
        """Test that a password meeting all security requirements is accepted."""
        result, message = PasswordManager.validate("StrongPass123!")

        self.assertTrue(result)
        self.assertEqual(message, "Password accepted.")

    def test_unicode_byte_length(self):
        """Test that multibyte Unicode characters are counted correctly during validation."""
        password = "A1!" + ("é" * 34)
        result, message = PasswordManager.validate(password)

        self.assertTrue(result)
        self.assertEqual(message, "Password accepted.")
        self.assertEqual(len(password.encode("utf-8")), 71)

    def test_password_hashing(self):
        """Test that passwords are stored as bcrypt hashes instead of plaintext."""
        password = "StrongPass123!"
        password_hash = PasswordManager.hash_password(password)

        self.assertNotEqual(password_hash, password)
        self.assertTrue(password_hash.startswith("$2b$"))
        self.assertEqual(len(password_hash), 60)

    def test_correct_password_verification(self):
        """Test that the original password matches its generated bcrypt hash."""
        password = "StrongPass123!"
        password_hash = PasswordManager.hash_password(password)

        self.assertTrue(PasswordManager.verify_password(password, password_hash))

    def test_incorrect_password_verification(self):
        """Test that an incorrect password does not match the stored bcrypt hash."""
        password_hash = PasswordManager.hash_password("StrongPass123!")

        self.assertFalse(PasswordManager.verify_password("WrongPass123!", password_hash))

    def test_invalid_stored_hash(self):
        """Test that malformed stored password hashes are rejected safely."""
        self.assertFalse(PasswordManager.verify_password("StrongPass123!", "invalid_hash"))

    @patch("main.st.progress")
    @patch("main.st.caption")
    @patch("main.T", side_effect=lambda text: text)
    
    def test_password_strength_display(self, mock_translation, mock_caption, mock_progress):
        """Test that the password strength indicator displays the correct strength."""
        PasswordManager.show_password_strength("StrongPassword123!")

        mock_caption.assert_called_once_with("Password strength: Very Strong")
        mock_progress.assert_called_once_with(1.0) 


"""
TEST 4 - LOGIN PROTECTION TESTING

OBJECTIVE:
Verify that repeated failed login attempts trigger Captcha protection and temporary account lockouts.

TESTING APPROACH:
Use the actual LoginAttemptTracker class with isolated Streamlit session state. 
Mock time to test lockout activation, expiry and remaining duration without waiting.

PASS CRITERIA:
Tracking values initialise correctly, Captcha is required after two failed attempts, a lockout is applied after three failed attempts, 
expired lockouts are recognised and successful authentication resets the counters.

FAILURE CRITERIA:
Incorrect CAPTCHA thresholds, failure to apply or expire lockouts, inaccurate remaining lockout duration or 
failure to reset tracking values.
"""

class Test_LoginProtection(unittest.TestCase):
    """Test failed login tracking, CAPTCHA thresholds and lockouts."""

    def setUp(self):
        self.patcher = patch("main.st.session_state", {})
        self.state = self.patcher.start()
        self.tracker = main.LoginAttemptTracker()

    def tearDown(self):
        self.patcher.stop()

    def test_tracker_initialisation(self):
        self.assertEqual(self.state["login_attempts"], 0)
        self.assertEqual(self.state["login_locked_until"], 0)

    def test_captcha_not_required_initially(self):
        self.assertFalse(self.tracker.requires_captcha())

    def test_captcha_required_after_two_failures(self):
        self.tracker.record_failure()
        self.tracker.record_failure()

        self.assertTrue(self.tracker.requires_captcha())

    def test_lockout_after_three_failures(self):
        with patch("main.time.time", return_value=1000):
            for _ in range(3):
                self.tracker.record_failure()

        self.assertEqual(self.state["login_attempts"], 3)
        self.assertEqual(self.state["login_locked_until"], 1300)

    def test_active_lockout(self):
        self.state["login_locked_until"] = 1300

        with patch("main.time.time", return_value=1000):
            self.assertTrue(self.tracker.is_locked())

    def test_expired_lockout(self):
        self.state["login_locked_until"] = 1300

        with patch("main.time.time", return_value=1300):
            self.assertFalse(self.tracker.is_locked())

    def test_remaining_lockout_time(self):
        self.state["login_locked_until"] = 1300

        with patch("main.time.time", return_value=1000):
            self.assertEqual(self.tracker.remaining_lockout(), 301)

    def test_reset_attempts(self):
        self.state["login_attempts"] = 3
        self.state["login_locked_until"] = 1300

        self.tracker.reset_attempts()

        self.assertEqual(self.state["login_attempts"], 0)
        self.assertEqual(self.state["login_locked_until"], 0)
        self.assertFalse(self.tracker.requires_captcha())


"""
TEST 5 - CAPTCHA TESTING

OBJECTIVE:
Verify that visual Captcha challenges are generated and validated securely.

TESTING APPROACH:
Test challenge generation, correct and incorrect selections, expiry and challenge reuse.

PASS CRITERIA:
Challenges contain nine tiles and three targets, correct selections are accepted, and invalid, expired or reused challenges are rejected.

FAILURE CRITERIA:
Incorrect challenge generation, acceptance of invalid selections or failure to enforce expiry and one-time use.
"""

class Test_Captcha(unittest.TestCase):
    """Test CAPTCHA generation and verification."""

    def setUp(self):
        self.patcher = patch("main.st.session_state", {})
        self.state = self.patcher.start()
        self.captcha = main.CaptchaManager()

    def tearDown(self):
        self.patcher.stop()

    def test_challenge_generation(self):
        instruction, challenge_id, tiles = self.captcha.generate()
        answer, expiry = self.captcha.challenges[challenge_id]
        self.assertTrue(instruction.startswith("Select all"))
        self.assertEqual(len(tiles), 9)
        self.assertEqual(len(answer), 3)
        self.assertEqual(len(set(tiles)), 9)
        self.assertGreater(expiry, time.time())

    def test_correct_answer(self):
        _, challenge_id, _ = self.captcha.generate()
        answer = self.captcha.challenges[challenge_id][0]
        self.assertTrue(self.captcha.verify(challenge_id, answer))

    def test_incorrect_answer(self):
        _, challenge_id, _ = self.captcha.generate()
        answer = self.captcha.challenges[challenge_id][0]
        incorrect = list(answer - {next(iter(answer))})
        incorrect.append(next(
            position for position in range(1, 10) if position not in answer))
        self.assertFalse(self.captcha.verify(challenge_id, incorrect))

    def test_expired_challenge(self):
        with patch("main.time.time", return_value=100):
            _, challenge_id, _ = self.captcha.generate()
        with patch("main.time.time", return_value=221):
            self.assertFalse(self.captcha.verify(challenge_id, [1, 2, 3]))

    def test_challenge_cannot_be_reused(self):
        _, challenge_id, _ = self.captcha.generate()
        answer = self.captcha.challenges[challenge_id][0]
        self.assertTrue(self.captcha.verify(challenge_id, answer))
        self.assertFalse(self.captcha.verify(challenge_id, answer))

    def test_invalid_selection_rejected(self):
        _, challenge_id, _ = self.captcha.generate()
        self.assertFalse(self.captcha.verify(challenge_id, ["invalid"]))


"""
TEST 6 - SESSION MANAGEMENT TESTING

OBJECTIVE:
Evaluate session initialisation, authentication state, user access and automatic session expiry.

TESTING APPROACH:
Tests use the actual SessionManager class with an isolated Streamlit session state. 
Time is mocked to test session expiry without waiting.

PASS CRITERIA:
Sessions initialise correctly, login stores user details, logout restores defaults, expired sessions terminate 
and access checks return the correct results.

FAILURE CRITERIA:
Incorrect session values, failure to expire inactive sessions, failure to clear session data or incorrect access permissions.
"""

class Test_SessionManagement(unittest.TestCase):
    """Test session initialisation, authentication and expiry."""

    def setUp(self):
        self.patcher = patch("app_model.session.st.session_state", {})
        self.state = self.patcher.start()
        self.session = SessionManager()

    def tearDown(self):
        self.patcher.stop()

    def test_session_initialisation(self):
        self.session.init_session()
        self.assertFalse(self.state["logged_in"])
        self.assertEqual(self.state["preferred_language"], "English")
        self.assertEqual(self.state["theme"], "Light")

    def test_successful_login(self):
        self.session.log_in("testuser", "user", 1)
        self.assertTrue(self.state["logged_in"])
        self.assertEqual(self.state["username"], "testuser")
        self.assertEqual(self.state["user_id"], 1)
        self.assertIsNotNone(self.state["login_time"])

    def test_successful_logout(self):
        self.session.log_in("testuser", "user", 1)
        self.session.log_out()
        self.assertFalse(self.state["logged_in"])
        self.assertEqual(self.state["username"], "")
        self.assertIsNone(self.state["user_id"])

    @patch("app_model.session.st.warning")
    @patch("app_model.session.time.time", return_value=8200)
    def test_session_expiry(self, mock_time, mock_warning):
        self.state.update({"logged_in": True, "login_time": 1000})
        self.session.init_session()
        self.assertFalse(self.state["logged_in"])
        mock_warning.assert_called_once()

    def test_get_current_user(self):
        self.session.log_in("testuser", "user", 1)
        user = self.session.get_current_user()
        self.assertEqual(user["username"], "testuser")
        self.assertEqual(user["role"], "user")
        self.assertEqual(user["user_id"], 1)

    def test_admin_access(self):
        self.session.log_in("adminuser", "admin", 2)
        self.assertTrue(self.session.is_admin())
        self.session.log_in("testuser", "user", 1)
        self.assertFalse(self.session.is_admin())


"""
TEST 7 - DATABASE INTEGRITY TESTING

OBJECTIVE:
Verify that database tables maintain valid relationships and enforce data integrity.

TESTING APPROACH:
Use an isolated SQLite database, enable foreign key constraints and test invalid references.

PASS CRITERIA:
Valid relationships are accepted and invalid foreign key references are rejected.

FAILURE CRITERIA:
The database accepts invalid references or fails to preserve valid relationships.
"""

class Test_DatabaseIntegrity(unittest.TestCase):
    """Test database constraints and relationships."""

    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("PRAGMA foreign_keys = ON")
        create_tables(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_foreign_keys_enabled(self):
        result = self.conn.execute("PRAGMA foreign_keys").fetchone()[0]
        self.assertEqual(result, 1)


    def test_invalid_user_reference_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO bookmarks (user_id, earthquake_id) VALUES (?, ?)",
                (9999, "TEST-EVENT")
            )


"""
TEST 8 - USER PREFERENCES TESTING

OBJECTIVE:
Verify that user preferences and profile information are saved and retrieved correctly.

TESTING APPROACH:
Use an isolated SQLite database and mocked Streamlit session state to test saving, loading and updating preferences.

PASS CRITERIA:
Preferences are stored and restored correctly, profile names are preserved and updates do not overwrite unrelated settings.

FAILURE CRITERIA:
Incorrect preference values, missing profile information or unintended loss of existing settings.
"""

class Test_UserPreferences(unittest.TestCase):
    """Test saving, loading and updating user preferences."""

    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("PRAGMA foreign_keys = ON")
        create_tables(self.conn)
        self.conn.execute(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            ("testuser", "test@example.com", "testhash"))
        self.user_id = self.conn.execute(
            "SELECT user_id FROM users WHERE username = ?", ("testuser",)
        ).fetchone()[0]
        self.patcher = patch("app_model.session.st.session_state", {})
        self.state = self.patcher.start()
        self.session = SessionManager()

    def tearDown(self):
        self.conn.close()
        self.patcher.stop()

    def test_save_preferences(self):
        self.session.save_preferences(
            self.conn, self.user_id, "French", 4.5, ["Asia"], "Dark")
        self.assertEqual(self.state["preferred_language"], "French")
        self.assertEqual(self.state["minimum_magnitude"], 4.5)
        self.assertEqual(self.state["preferred_regions"], ["Asia"])
        self.assertEqual(self.state["theme"], "Dark")

    def test_load_preferences(self):
        self.session.save_preferences(
            self.conn, self.user_id, "French", 4.5, ["Asia"], "Dark")
        self.state.clear()
        self.session.load_preferences(self.conn, self.user_id)
        self.assertEqual(self.state["preferred_language"], "French")
        self.assertEqual(self.state["minimum_magnitude"], 4.5)
        self.assertEqual(self.state["preferred_regions"], ["Asia"])
        self.assertEqual(self.state["theme"], "Dark")

    def test_update_preferences(self):
        self.session.save_preferences(
            self.conn, self.user_id, "English", 3.0, ["Europe"], "Light")
        self.session.save_preferences(
            self.conn, self.user_id, "French", 5.0, ["Asia"], "Dark")
        row = self.conn.execute(
            "SELECT preferred_language, minimum_magnitude, preferred_regions, filters_json FROM user_preferences WHERE user_id = ?",
            (self.user_id,)).fetchone()
        self.assertEqual(row[:3], ("French", 5.0, '["Asia"]'))
        self.assertEqual(json.loads(row[3])["theme"], "Dark")

    def test_save_profile_names(self):
        self.session.save_profile_names(
            self.conn, self.user_id, "Alex", "Smith")
        self.assertEqual(self.state["first_name"], "Alex")
        self.assertEqual(self.state["last_name"], "Smith")
        self.session.load_preferences(self.conn, self.user_id)
        self.assertEqual(self.state["first_name"], "Alex")
        self.assertEqual(self.state["last_name"], "Smith")

    def test_preserve_profile_names(self):
        self.session.save_profile_names(
            self.conn, self.user_id, "Alex", "Smith")
        self.session.save_preferences(
            self.conn, self.user_id, "French", 4.0, ["Africa"], "Dark")
        self.session.load_preferences(self.conn, self.user_id)
        self.assertEqual(self.state["first_name"], "Alex")
        self.assertEqual(self.state["last_name"], "Smith")


"""
TEST 9 - BOOKMARK MANAGEMENT TESTING

OBJECTIVE:
Verify that users can create, read, update and delete earthquake bookmarks.

TESTING APPROACH:
Use an isolated SQLite database and the actual BookmarkRepository class to test CRUD operations, duplicate prevention and user separation.

PASS CRITERIA:
Bookmarks are created, retrieved, updated and deleted correctly. 
Duplicate bookmarks are prevented and users can only access their own bookmarks.

FAILURE CRITERIA:
Incorrect CRUD operations, duplicate records or access to another user's bookmarks.
"""

class Test_BookmarkManagement(unittest.TestCase):
    """Test bookmark CRUD operations."""

    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("PRAGMA foreign_keys = ON")
        create_tables(self.conn)

        self.conn.execute(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            ("testuser", "test@example.com", "testhash")
        )
        self.user_id = self.conn.execute(
            "SELECT user_id FROM users WHERE username = ?",
            ("testuser",)
        ).fetchone()[0]

        self.repository = BookmarkRepository(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_create_bookmark(self):
        self.repository.create_bookmark(self.user_id, "EVENT-001")
        bookmarks = self.repository.read_bookmarks(self.user_id)

        self.assertEqual(len(bookmarks), 1)
        self.assertEqual(bookmarks[0][2], "EVENT-001")

    def test_read_bookmarks(self):
        self.repository.create_bookmark(self.user_id, "EVENT-001")
        self.repository.create_bookmark(self.user_id, "EVENT-002")

        bookmarks = self.repository.read_bookmarks(self.user_id)

        self.assertEqual(len(bookmarks), 2)

    def test_prevent_duplicate_bookmarks(self):
        self.repository.create_bookmark(self.user_id, "EVENT-001")
        self.repository.create_bookmark(self.user_id, "EVENT-001")

        self.assertEqual(
            len(self.repository.read_bookmarks(self.user_id)), 1
        )

    def test_update_bookmark(self):
        self.repository.create_bookmark(self.user_id, "EVENT-001")

        updated = self.repository.update_bookmark(
            self.user_id, "EVENT-001", "EVENT-002"
        )

        self.assertTrue(updated)
        bookmarks = self.repository.read_bookmarks(self.user_id)
        self.assertEqual(bookmarks[0][2], "EVENT-002")

    def test_delete_bookmark(self):
        self.repository.create_bookmark(self.user_id, "EVENT-001")
        self.repository.delete_bookmark(self.user_id, "EVENT-001")

        self.assertEqual(
            self.repository.read_bookmarks(self.user_id), []
        )

    def test_user_bookmark_separation(self):
        self.repository.create_bookmark(self.user_id, "EVENT-001")

        self.conn.execute(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            ("seconduser", "second@example.com", "testhash")
        )
        second_user_id = self.conn.execute(
            "SELECT user_id FROM users WHERE username = ?",
            ("seconduser",)
        ).fetchone()[0]

        self.assertEqual(
            self.repository.read_bookmarks(second_user_id), []
        )


"""
TEST 10 - FEEDBACK MANAGEMENT TESTING

OBJECTIVE:
Verify that user feedback is stored and retrieved correctly.

TESTING APPROACH:
Use an isolated SQLite database to test feedback submission, retrieval, user filtering and JOIN operations.

PASS CRITERIA:
Feedback is saved correctly, retrieved in descending submission order and associated with the correct username.

FAILURE CRITERIA:
Missing feedback, incorrect user filtering or incorrect username associations.
"""

class Test_FeedbackManagement(unittest.TestCase):
    """Test feedback submission and retrieval."""

    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("PRAGMA foreign_keys = ON")
        create_tables(self.conn)

        self.conn.execute(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            ("testuser", "test@example.com", "testhash")
        )
        self.user_id = self.conn.execute(
            "SELECT user_id FROM users WHERE username = ?",
            ("testuser",)
        ).fetchone()[0]

        self.repository = FeedbackRepository(self.conn)

    def tearDown(self):
        self.conn.close()


    def test_add_feedback(self):
        self.repository.add(
            self.user_id, "suggestion", "Improve the dashboard.", 5
        )
        feedback = self.repository.get_by_user(self.user_id)

        self.assertEqual(len(feedback), 1)
        self.assertEqual(feedback[0][2], "suggestion")
        self.assertEqual(feedback[0][3], 5)
        self.assertEqual(feedback[0][4], "Improve the dashboard.")


    def test_get_all_feedback(self):
        self.repository.add(
            self.user_id, "bug_report", "Map is not loading.", 2
        )
        self.repository.add(
            self.user_id, "suggestion", "Add filters.", 4
        )

        self.assertEqual(len(self.repository.get_all()), 2)

    def test_get_feedback_by_user(self):
        self.repository.add(
            self.user_id, "suggestion", "My feedback.", 5
        )

        self.conn.execute(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            ("seconduser", "second@example.com", "testhash")
        )
        second_user_id = self.conn.execute(
            "SELECT user_id FROM users WHERE username = ?",
            ("seconduser",)
        ).fetchone()[0]

        self.repository.add(
            second_user_id, "bug_report", "Another user's feedback.", 1
        )

        feedback = self.repository.get_by_user(self.user_id)

        self.assertEqual(len(feedback), 1)
        self.assertEqual(feedback[0][2], "suggestion")

    def test_feedback_with_usernames(self):
        self.repository.add(
            self.user_id, "suggestion", "Improve the dashboard.", 5
        )

        feedback = self.repository.get_feedback_with_users()

        self.assertEqual(len(feedback), 1)
        self.assertEqual(feedback[0][1], "testuser")
        self.assertEqual(feedback[0][2], "suggestion")
        self.assertEqual(feedback[0][3], 5)


"""
TEST 11 - PULSE AI TESTING

OBJECTIVE:
Verify that PULSE AI accurately summarises earthquake records and generates responses based on the supplied USGS dataset.

TESTING APPROACH:
Use a fake Groq-compatible client to test earthquake data summaries, numerical statistics, categorical distributions, 
question submission and AI response handling without API access.

PASS CRITERIA:
Earthquake records and relevant columns are correctly summarised, questions and dataset context are sent to the AI client, 
and the generated response is returned correctly.

FAILURE CRITERIA:
Incorrect earthquake summaries, missing dataset context, incorrect question handling or failure to return AI responses.
"""

class FakeClient:
    """Simulate the Groq AI client without making an API request."""

    def __init__(self):
        self.sent = None
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        self.request = kwargs
        self.sent = kwargs["messages"]

        message = type("Message", (), {"content": "fake answer"})()
        choice = type("Choice", (), {"message": message})()

        return type("Response", (), {"choices": [choice]})()


class TestPulseAI:
    """Test PULSE AI functionality using a fake client."""

    def test_summary_mentions_rows_and_columns(self):
        dataframe = pd.DataFrame({"magnitude": [3.2, 4.1, 2.8]})
        text = build_data_summary(dataframe)

        assert "Total earthquake records: 3" in text
        assert "magnitude" in text

    def test_summary_handles_empty_dataframe(self):
        text = build_data_summary(pd.DataFrame())

        assert text == "No earthquake records are currently available."

    def test_ask_ai_sends_question_and_returns_answer(self):
        client = FakeClient()
        dataframe = pd.DataFrame({"magnitude": [3.2, 4.1]})

        answer = ask_ai(
            "How many earthquakes are recorded?",
            dataframe,
            client=client
        )

        assert answer == "fake answer"
        assert client.sent[-1] == {
            "role": "user",
            "content": "How many earthquakes are recorded?"
        }

    def test_ask_ai_rejects_empty_question(self):
        dataframe = pd.DataFrame({"magnitude": [3.2]})

        with pytest.raises(ValueError, match="Please enter a question."):
            ask_ai("   ", dataframe, client=FakeClient())

    def test_ask_ai_includes_dataset_context(self):
        client = FakeClient()
        dataframe = pd.DataFrame({"magnitude": [3.2, 4.1]})

        ask_ai("Summarise the data.", dataframe, client=client)

        assert "Total earthquake records: 2" in client.sent[1]["content"]

    def test_ask_ai_includes_conversation_history(self):
        client = FakeClient()
        dataframe = pd.DataFrame({"magnitude": [3.2]})

        history = [
            {"role": "user", "content": "Tell me about Mauritius."},
            {"role": "assistant", "content": "There is one record."}
        ]

        ask_ai(
            "What is its magnitude?",
            dataframe,
            history=history,
            client=client
        )

        assert client.sent[2:4] == history

    def test_ask_ai_rejects_empty_dataframe(self):
        with pytest.raises(ValueError, match="No earthquake data is available."):
            ask_ai(
                "Summarise the data.",
                pd.DataFrame(),
                client=FakeClient()
            )

    def test_ask_ai_handles_service_error(self):
        from openai import OpenAIError

        class FailingClient(FakeClient):
            def create(self, **kwargs):
                raise OpenAIError("Service unavailable")

        dataframe = pd.DataFrame({"magnitude": [3.2]})

        with pytest.raises(
            RuntimeError,
            match="The AI service could not generate a response."
        ):
            ask_ai("Summarise the data.", dataframe, client=FailingClient())

    def test_make_client_rejects_missing_api_key(self):
        with pytest.raises(ValueError, match="The AI API key is missing."):
            make_client(None)


"""
TEST 12 - TRANSLATION TESTING

OBJECTIVE:
Verify that PULSE interface translations work correctly using the Argos Translate library.

TESTING APPROACH:
Test English text, French translation, invalid input, missing translation models, translation errors and the user's saved language preference.

PASS CRITERIA:
English text remains unchanged, French text is translated when the model is available, and failures safely return the original text.

FAILURE CRITERIA:
English text is altered, French translation fails without a fallback, or the saved language preference is ignored.
"""

class Test_Translation(unittest.TestCase):

    def test_english_text_remains_unchanged(self):
        result = TranslationManager.translate_text(
            "Welcome to PULSE", "English"
        )
        self.assertEqual(result, "Welcome to PULSE")

    def test_invalid_input_returns_original_value(self):
        result = TranslationManager.translate_text("", "French")
        self.assertEqual(result, "")

    def test_french_translation(self):
        with patch.object(
            TranslationManager,
            "install_french_model",
            return_value=True
        ), patch(
            "app_model.session.argostranslate.translate.translate",
            return_value="Bienvenue sur PULSE"
        ) as mock_translate:

            result = TranslationManager.translate_text(
                "Welcome to PULSE", "French"
            )

            self.assertEqual(result, "Bienvenue sur PULSE")
            mock_translate.assert_called_once_with(
                "Welcome to PULSE", "en", "fr"
            )

    def test_missing_translation_model_returns_original(self):
        with patch.object(
            TranslationManager,
            "install_french_model",
            return_value=False
        ):
            result = TranslationManager.translate_text(
                "Dashboard", "French"
            )

        self.assertEqual(result, "Dashboard")

    def test_translation_error_returns_original(self):
        with patch.object(
            TranslationManager,
            "install_french_model",
            return_value=True
        ), patch(
            "app_model.session.argostranslate.translate.translate",
            side_effect=Exception("Translation failed")
        ):
            result = TranslationManager.translate_text(
                "Earthquake insights", "French"
            )

        self.assertEqual(result, "Earthquake insights")

    def test_saved_english_preference(self):
        with patch(
            "app_model.session.st.session_state",
            {"preferred_language": "English"}
        ):
            with patch.object(
                TranslationManager,
                "translate_text",
                return_value="Dashboard"
            ) as mock_translate:

                TranslationManager.translate("Dashboard")

                mock_translate.assert_called_once_with(
                    "Dashboard", "English"
                )

    def test_saved_french_preference(self):
        with patch(
            "app_model.session.st.session_state",
            {"preferred_language": "French"}
        ):
            with patch.object(
                TranslationManager,
                "translate_text",
                return_value="Tableau de bord"
            ) as mock_translate:

                result = TranslationManager.translate("Dashboard")

                self.assertEqual(result, "Tableau de bord")
                mock_translate.assert_called_once_with(
                    "Dashboard", "French"
                )


"""
TEST 13 - ERROR HANDLING

OBJECTIVE:
Verify that PULSE handles expected errors and invalid input without producing incorrect results or continuing with failed operations.

TESTING APPROACH:
Test USGS API request failures, email configuration and delivery failures, malformed stored profile information, invalid email
addresses and OTP verification errors.

PASS CRITERIA:
API request errors are logged and propagated, email failures return clear failure responses, corrupted profile information falls back
to safe defaults, invalid email addresses are rejected and invalid or expired OTPs cannot be accepted.

FAILURE CRITERIA:
Errors are silently ignored when they should be reported, corrupted information causes unexpected failures, email failures are reported
as successful or invalid OTPs are accepted.
"""

class Test_ErrorHandling:
    """Test how PULSE handles API, email, profile and OTP errors."""

    def test_api_connection_error(self):
        """Verify that a failed USGS connection is propagated."""

        api = EarthquakeAPI()

        with patch(
            "fetch_data.requests.get",
            side_effect=requests.ConnectionError("Connection failed")
        ):
            with pytest.raises(requests.ConnectionError):
                api.get_data()

    def test_api_timeout(self):
        """Verify that an API timeout is propagated."""

        api = EarthquakeAPI()

        with patch(
            "fetch_data.requests.get",
            side_effect=requests.Timeout("Request timed out")
        ):
            with pytest.raises(requests.Timeout):
                api.get_data()

    def test_missing_email_configuration(self):
        """Verify that email delivery stops without SMTP credentials."""

        service = ProfileEmailService()
        service.smtp_host = None
        service.email_address = None
        service.email_password = None

        success, message = service.send_otp(
            "user@example.com", "123456"
        )

        assert not success
        assert message

    def test_smtp_delivery_failure(self):
        """Verify that SMTP connection failures return an error response."""

        service = ProfileEmailService()
        service.smtp_host = "smtp.example.com"
        service.smtp_port = 587
        service.email_address = "pulse@example.com"
        service.email_password = "test-password"

        with patch(
            "pages._Manage.smtplib.SMTP",
            side_effect=OSError("SMTP unavailable")
        ):
            success, message = service.send_otp(
                "user@example.com", "123456"
            )

        assert not success
        assert message

    def test_corrupted_profile_information(self):
        """Verify that malformed profile JSON falls back to an empty dictionary."""

        conn = sqlite3.connect(":memory:")
        conn.execute("""
            CREATE TABLE user_preferences (
                user_id INTEGER,
                filters_json TEXT
            )
        """)
        conn.execute(
            "INSERT INTO user_preferences VALUES (?, ?)",
            (1, "{invalid json")
        )

        result = ProfileInformationManager.load(conn, 1)

        assert result == {}
        conn.close()

    def test_invalid_profile_json_type(self):
        """Verify that non-dictionary JSON is rejected as profile information."""

        conn = sqlite3.connect(":memory:")
        conn.execute("""
            CREATE TABLE user_preferences (
                user_id INTEGER,
                filters_json TEXT
            )
        """)
        conn.execute(
            "INSERT INTO user_preferences VALUES (?, ?)",
            (1, '["first_name", "last_name"]')
        )

        result = ProfileInformationManager.load(conn, 1)

        assert result == {}
        conn.close()

    def test_invalid_email_address(self):
        """Verify that incorrectly formatted email addresses are rejected."""

        invalid_addresses = [
            "",
            "invalid-email",
            "user@",
            "@example.com",
            "user example.com"
        ]

        for address in invalid_addresses:
            assert not ProfileInformationManager.valid_email(address)

    def test_valid_email_address(self):
        """Verify that correctly formatted email addresses are accepted."""

        assert ProfileInformationManager.valid_email(
            "user@example.com"
        )

    def test_otp_without_generated_code(self):
        """Verify that an OTP cannot be accepted before generation."""

        with patch("pages._Manage.st.session_state", {}):
            manager = ProfileOTPManager()

            success, message = manager.verify_otp(
                "profile", "123456"
            )

            assert not success
            assert message

    def test_expired_otp(self):
        """Verify that expired OTPs are rejected and cleared."""

        with patch("pages._Manage.st.session_state", {}):
            manager = ProfileOTPManager()
            manager.create_otp("profile")

            flow = manager.get_flow("profile")
            flow["expiry"] = time.time() - 1

            success, message = manager.verify_otp(
                "profile", flow["code"]
            )

            assert not success
            assert flow["code"] is None
            assert message

    def test_maximum_otp_attempts(self):
        """Verify that OTP verification stops after the attempt limit."""

        with patch("pages._Manage.st.session_state", {}):
            manager = ProfileOTPManager()
            manager.create_otp("profile")

            flow = manager.get_flow("profile")
            flow["attempts"] = manager.MAX_ATTEMPTS

            success, message = manager.verify_otp(
                "profile", flow["code"]
            )

            assert not success
            assert flow["code"] is None
            assert message


"""
TEST 14 - ACTIVITY AND SECURITY LOGGING

OBJECTIVE:
Verify that PULSE records, retrieves and protects user activity and security events through its logging repositories.

TESTING APPROACH:
Test security event creation, database storage, chronological retrieval, SHA-256 hash generation, hash-chain linking, chain
verification and detection of modified log entries.

PASS CRITERIA:
Security events are stored with the correct user and event details, each event receives a valid hash, consecutive events are correctly
linked, unchanged logs pass verification and modified logs are detected.

FAILURE CRITERIA:
Security events are incorrectly stored, hash links are invalid, valid logs fail verification or modified log entries go undetected.
"""

class Test_SecurityLogRepository:
    """Test security event storage and hash-chain integrity."""

    def setup_method(self):
        """Create an isolated database for each test."""

        self.conn = sqlite3.connect(":memory:")

        self.conn.execute("""
            CREATE TABLE security_logs (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                username TEXT,
                event TEXT,
                recorded_at TEXT,
                previous_hash TEXT,
                event_hash TEXT
            )
        """)

        self.repository = SecurityLogRepository(self.conn)

    def teardown_method(self):
        """Close the temporary database."""

        self.conn.close()

    def test_add_security_event(self):
        """Verify that a security event is stored correctly."""

        self.repository.add(
            "testuser", "Successful login", user_id=1
        )

        logs = self.repository.get_all()

        assert len(logs) == 1
        assert logs[0][1] == 1
        assert logs[0][2] == "testuser"
        assert logs[0][3] == "Successful login"

    def test_security_event_hash_generation(self):
        """Verify that each security event receives a SHA-256 hash."""

        self.repository.add(
            "testuser", "Successful login", user_id=1
        )

        log = self.repository.get_all()[0]

        assert len(log[6]) == 64
        assert log[6] != ""

    def test_hash_chain_linking(self):
        """Verify that each event links to the previous event hash."""

        self.repository.add("testuser", "Login", user_id=1)
        self.repository.add("testuser", "Logout", user_id=1)

        logs = self.repository.get_all()

        assert logs[0][5] == ""
        assert logs[1][5] == logs[0][6]

    def test_valid_hash_chain(self):
        """Verify that an unchanged security log chain passes validation."""

        self.repository.add("testuser", "Login", user_id=1)
        self.repository.add("testuser", "Logout", user_id=1)

        assert self.repository.verify_chain()

    def test_tampered_security_event(self):
        """Verify that modifying a stored event invalidates the hash chain."""

        self.repository.add("testuser", "Login", user_id=1)

        self.conn.execute("""
            UPDATE security_logs
            SET event = 'Modified event'
            WHERE log_id = 1
        """)
        self.conn.commit()

        assert not self.repository.verify_chain()

    def test_empty_hash_chain(self):
        """Verify that an empty security log chain is valid."""

        assert self.repository.verify_chain()

class TestActivityLogRepository:

    def setup_method(self):
        """Create an isolated database for activity log testing."""
        self.conn = sqlite3.connect(":memory:")

        self.conn.execute("""
            CREATE TABLE users (
                user_id INTEGER PRIMARY KEY,
                username TEXT NOT NULL
            )
        """)

        self.conn.execute("""
            CREATE TABLE activity_logs (
                activity_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                action TEXT NOT NULL,
                details TEXT DEFAULT '',
                recorded_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        """)

        self.conn.execute(
            "INSERT INTO users (user_id, username) VALUES (1, 'testuser')"
        )

        self.repository = ActivityLogRepository(self.conn)

    def teardown_method(self):
        self.conn.close()

    def test_add_activity(self):
        """Verify that user activity is recorded correctly."""
        self.repository.add(1, "Login", "User logged in")

        logs = self.repository.get_by_user(1)

        assert len(logs) == 1
        assert logs[0][1] == 1
        assert logs[0][2] == "Login"
        assert logs[0][3] == "User logged in"

    def test_default_details(self):
        """Verify that activity can be recorded without details."""
        self.repository.add(1, "Logout")

        logs = self.repository.get_by_user(1)

        assert len(logs) == 1
        assert logs[0][3] == ""

    def test_get_by_user(self):
        """Verify that activity history is specific to each user."""
        self.repository.add(1, "Login")
        self.repository.add(1, "Bookmark")
        self.repository.add(2, "Login")

        logs = self.repository.get_by_user(1)

        assert len(logs) == 2
        assert all(log[1] == 1 for log in logs)

    def test_get_user_activity(self):
        """Verify that activity records include associated usernames."""
        self.repository.add(1, "Login", "Successful login")

        logs = self.repository.get_user_activity()

        assert len(logs) == 1
        assert logs[0][1] == "testuser"
        assert logs[0][2] == "Login"
        assert logs[0][3] == "Successful login"

    def test_activity_without_associated_user(self):
        """Verify that LEFT JOIN retains activity without a matching user."""
        self.conn.execute("""
            INSERT INTO activity_logs (user_id, action, details)
            VALUES (999, 'System event', 'Unknown user')
        """)
        self.conn.commit()

        logs = self.repository.get_user_activity()

        assert len(logs) == 1
        assert logs[0][1] is None
        assert logs[0][2] == "System event"

    def test_empty_activity_history(self):
        """Verify that empty activity histories return no records."""
        assert self.repository.get_by_user(1) == []
        assert self.repository.get_user_activity() == []


"""
TEST 15 - APPLICATION INTEGRATION

OBJECTIVE:
Verify that the main PULSE components work together correctly as part of an integrated earthquake monitoring workflow.

TESTING APPROACH:
Simulate earthquake data retrieval, process and save the records, register and authenticate a user, create an earthquake bookmark and 
submit the processed dataset to PULSE AI.
External services are mocked to ensure offline execution.

PASS CRITERIA:
Earthquake data is successfully processed and saved, valid users can authenticate, bookmarks are associated with the correct user
and PULSE AI receives the processed dataset and returns a response.

FAILURE CRITERIA:
Data processing or saving fails, authentication produces unexpected results, bookmarks are incorrectly associated or the AI assistant 
cannot use the processed dataset.
"""

class Test_ApplicationIntegration:
    """Test interactions between the main PULSE application components."""

    def setup_method(self):
        """Create an isolated database and application components."""

        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("PRAGMA foreign_keys = ON")
        create_tables(self.conn)

        self.auth = AuthenticationManager(self.conn)
        self.bookmarks = BookmarkRepository(self.conn)
        self.processor = EarthquakeProcessor()

    def teardown_method(self):
        """Close the temporary database."""

        self.conn.close()

    def test_end_to_end_pulse_workflow(
        self, monkeypatch, tmp_path
    ):
        """Verify the integrated earthquake monitoring workflow."""

        # Simulate a USGS response without making an API request.
        class FakeResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "features": [{
                        "id": "us123",
                        "properties": {
                            "mag": 4.2,
                            "place": "Mauritius",
                            "magType": "mb",
                            "sig": 100,
                            "tsunami": 0,
                            "time": 1700000000000
                        },
                        "geometry": {
                            "coordinates": [57.5, -20.2, 10]
                        }
                    }]
                }

        monkeypatch.setattr(
            fetch_data.requests,
            "get",
            lambda *args, **kwargs: FakeResponse()
        )

        # Retrieve and process the earthquake records.
        raw_data = EarthquakeAPI().get_data()
        parsed = self.processor.parse_data(raw_data)
        tidied = self.processor.tidy_data(parsed)
        cleaned = self.processor.clean_text(tidied)
        validated = self.processor.validate_data(cleaned)
        final_data = self.processor.remove_duplicates(validated)

        # Verify that the earthquake record is valid.
        assert len(final_data) == 1
        assert final_data.iloc[0]["event_id"] == "us123"
        assert final_data.iloc[0]["magnitude"] == 4.2

        # Save the processed dataset in a temporary location.
        output_file = tmp_path / "raw.csv"

        monkeypatch.setattr(
            fetch_data,
            "RAW_FILE",
            output_file
        )

        self.processor.save_data(final_data)

        assert output_file.exists()

        saved_data = pd.read_csv(output_file)

        assert len(saved_data) == 1
        assert saved_data.iloc[0]["event_id"] == "us123"

        # Register and authenticate a PULSE user.
        registered, message = self.auth.register(
            "testuser",
            "test@example.com",
            "StrongPass123!"
        )

        assert registered
        assert message == "Account created successfully."

        authenticated, message, user = self.auth.verify_credentials(
            "testuser",
            "StrongPass123!"
        )

        assert authenticated
        assert user["username"] == "testuser"

        # Associate the processed earthquake with the authenticated user.
        user_id = user["user_id"]

        self.bookmarks.create_bookmark(
            user_id,
            final_data.iloc[0]["event_id"]
        )

        bookmarks = self.bookmarks.read_bookmarks(user_id)

        assert len(bookmarks) == 1
        assert bookmarks[0][2] == "us123"

        # Simulate PULSE AI using the processed earthquake dataset.
        client = FakeClient()

        answer = ask_ai(
            "Summarise the earthquake records.",
            final_data,
            client=client
        )

        assert answer == "fake answer"
        assert "Total earthquake records: 1" in client.sent[1]["content"]
        assert client.sent[-1]["content"] == (
            "Summarise the earthquake records."
        )



if __name__ == "__main__":
    unittest.main()  