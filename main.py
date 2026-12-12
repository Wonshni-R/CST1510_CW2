"""
Name :  Wonshni Reedoy
main.py "

Run it:  python main.py
"""

import re
import bcrypt
import secrets
import streamlit as st
import os
import smtplib
import time
import json
import random
import pandas as pd
import plotly.graph_objects as go

from app_model.db import connect_database
from app_model.session import SessionManager, TranslationManager
from email.message import EmailMessage
from dotenv import load_dotenv
from pathlib import Path
from PIL import Image
from app_model.schema import create_tables
from app_model.records import RecordRepository
from app_model.users import DatabaseUserAdapter
from app_model.users import DatabaseUserRepository, SecurityLogRepository


load_dotenv()

st.set_page_config(page_title="PULSE", page_icon="〰️", layout="wide", initial_sidebar_state="expanded")

T = TranslationManager.translate


class PasswordManager:
    """Validate, hash and verify user passwords."""

    ROUNDS = 12
    MIN_LENGTH = 8
    MAX_BYTES = 72

    @staticmethod
    def validate(password):
        """Check whether a password meets the security requirements."""

        # Check the minimum password length.
        if len(password) < PasswordManager.MIN_LENGTH:
            return False, "Password must contain at least 8 characters."

        # Check the UTF-8 byte length to respect bcrypt's 72-byte limit.
        if len(password.encode("utf-8")) > PasswordManager.MAX_BYTES:
            return False, "Password cannot exceed 72 UTF-8 bytes."

        # Require at least one uppercase letter.
        if not re.search(r"[A-Z]", password):
            return False, "Password must contain an uppercase letter."

        # Require at least one numerical digit.
        if not re.search(r"\d", password):
            return False, "Password must contain a number."

        # Require at least one special character.
        if not re.search(r"[^A-Za-z0-9]", password):
            return False, "Password must contain a special character."

        return True, "Password accepted."

    @staticmethod
    def hash_password(password):
        """Generate a secure bcrypt password hash using a random salt."""

        # Generate a random salt using the configured bcrypt cost factor.
        salt = bcrypt.gensalt(rounds=PasswordManager.ROUNDS)

        return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

    @staticmethod
    def verify_password(password, stored_hash):
        """Verify a password against its stored bcrypt hash."""

        try:
            return bcrypt.checkpw(password.encode("utf-8"), stored_hash.encode("utf-8"))
        
        except (ValueError, TypeError):
            return False

    @staticmethod
    def show_password_strength(password):
        """Display a live password strength indicator."""

        # Display an instruction when the password field is empty.
        if not password:
            st.caption(T("Enter a password to check its strength."))
            return

        # Award one point for each satisfied password strength condition.
        score = sum([
            len(password) >= 8,
            any(c.islower() for c in password),
            any(c.isupper() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
            len(password) >= 12
        ])

        if score <= 2:
            strength = "Weak"
        elif score == 3:
            strength = "Fair"
        elif score == 4:
            strength = "Good"
        elif score == 5:
            strength = "Strong"
        else:
            strength = "Very Strong"

        st.caption(f"{T('Password strength')}: {T(strength)}")
        st.progress(score / 6)


class ProfileManager:
    """Manage the user's profile menu and account navigation."""

    def __init__(self, session_manager):
        self.session_manager = session_manager

        self.profile_directory = Path(__file__).parent / "DATA" / "profiles"

    def get_profile_picture(self, user_id):
        """Return the user's profile picture if one exists."""

        picture = self.profile_directory / f"user_{user_id}.png"

        return str(picture) if picture.exists() else None

    def remove_profile_picture(self, user_id):
        """Remove the user's saved profile picture."""

        # Locate the profile picture associated with the user.
        picture = self.profile_directory / f"user_{user_id}.png"

        # Delete the picture if it exists.
        if picture.exists():
            picture.unlink()
            return True

        return False

    def display_menu(self):
        """Display the profile avatar and account menu."""

        # Retrieve the currently authenticated user's details.
        user = self.session_manager.get_current_user()

        if not user:
            return

        # Reserve a small column on the right for the profile menu.
        _, profile_column = st.columns([10, 1])

        with profile_column:
            with st.popover("👤"):
                st.write(f"**{user['username']}**")

                picture = self.get_profile_picture(user.get("user_id"))

                if picture:
                    st.image(picture, width=100)

                if st.button(T("View profile"), use_container_width=True):
                    st.session_state["open_profile"] = True
                    st.switch_page("pages/_Manage.py")

                if st.button(T("Edit profile"), use_container_width=True):
                    st.session_state["open_profile"] = True
                    st.switch_page("pages/_Manage.py")

                if st.button(T("Account settings"), use_container_width=True):
                    st.session_state["open_account_settings"] = True
                    st.switch_page("pages/_Manage.py")

                # Log out the current user and refresh the application.
                if st.button(T("Log out"), use_container_width=True):
                    self.session_manager.log_out()
                    st.rerun()

                # Remove the profile picture when the corresponding button is selected.
                if picture and st.button(T("Remove profile picture")):
                    if self.remove_profile_picture(user["user_id"]):
                        st.success(T("Profile picture removed."))
                        st.rerun()


class AuthenticationManager:
    """Coordinate account registration and credential verification."""

    def __init__(self, conn):
        self.users = DatabaseUserRepository(conn)
        self.user_adapter = DatabaseUserAdapter(conn)
        self.security_logs = SecurityLogRepository(conn)

    def register_hashed(self, username, email, password_hash):
        """Create an account using an already-hashed password."""

        username = username.strip()
        email = email.strip().lower()

        # Validate username length and restrict it to alphanumeric characters.
        if not 3 <= len(username) <= 20 or not username.isalnum():
            return False, "Username must be 3-20 alphanumeric characters."

        # Validate the email address format.
        if not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", email):
            return False, "Please enter a valid email address."

        # Prevent registration with an existing username.
        if self.users.user_exists(username):
            return False, "Username already exists."

        # Prevent registration with an already registered email address.
        if self.users.find_by_email(email):
            return False, "Email address is already registered."

        # Create the account with the default user role.
        self.user_adapter.add_user(username, email, password_hash, role="user")

        # Record the successful registration in the security log.
        self.security_logs.add(username, "Account registered")

        return True, "Account created successfully."

    def register(self, username, email, password):
        """Validate and hash a password before registering an account."""

        # Validate the password before proceeding with account creation.
        valid, message = PasswordManager.validate(password)

        if not valid:
            return False, message

        return self.register_hashed(username, email, PasswordManager.hash_password(password))

    def verify_credentials(self, username, password):
        """Verify credentials and check account status."""

        username = username.strip()

        # Retrieve the corresponding account from the database.
        user = self.users.find_by_username(username)

        # Reject unknown usernames and record the failed login attempt.
        if user is None:
            self.security_logs.add(username, "Failed login")
            return False, "Invalid username or password.", None

        # Prevent inactive accounts from logging in.
        if user[5] != "active":
            self.security_logs.add(username, "Login blocked: inactive account", user[0])
            return False, "This account is inactive.", None

        # Verify the entered password against the stored bcrypt hash.
        if not PasswordManager.verify_password(password, user[3]):
            self.security_logs.add(username, "Failed login", user[0])
            return False, "Invalid username or password.", None

        # Return the authenticated user's essential account details.
        return True, "Credentials verified.", {
            "user_id": user[0],
            "username": user[1],
            "email": user[2],
            "role": user[4]
        }

    def reset_password(self, username, new_password):
        """Update an account password after email verification."""

        # Validate the new password before updating the account.
        valid, message = PasswordManager.validate(new_password)

        if not valid:
            return False, message

        # Retrieve the account that needs its password updated.
        user = self.users.find_by_username(username)

        if user is None or user[5] != "active":
            return False, "This account cannot be updated."

        password_hash = PasswordManager.hash_password(new_password)
        self.users.update_password(username, password_hash)

        # Record the completed password reset in the security log.
        self.security_logs.add(username, "Password reset completed", user[0])

        return True, "Password updated successfully."


class LoginAttemptTracker:
    """Track failed login attempts and temporary lockouts."""

    MAX_ATTEMPTS = 3
    CAPTCHA_THRESHOLD = 2
    LOCKOUT_DURATION = 300

    def __init__(self):
        self.init_tracker()

    def init_tracker(self):
        """Initialise login tracking values."""

        # Create the failed-attempt counter if it does not already exist.
        if "login_attempts" not in st.session_state:
            st.session_state["login_attempts"] = 0

        # Create the lockout timestamp if it does not already exist.
        if "login_locked_until" not in st.session_state:
            st.session_state["login_locked_until"] = 0

    def is_locked(self):
        """Check whether the login is currently locked."""

        # Compare the current time with the stored lockout expiry time.
        return time.time() < st.session_state["login_locked_until"]

    def requires_captcha(self):
        """Check whether the user must complete a captcha."""

        # Require a Captcha once the configured failure threshold is reached.
        return st.session_state["login_attempts"] >= self.CAPTCHA_THRESHOLD

    def record_failure(self):
        """Record a failed login and apply a lockout if necessary."""

        st.session_state["login_attempts"] += 1

        # Apply a temporary lockout when the maximum attempts are reached.
        if st.session_state["login_attempts"] >= self.MAX_ATTEMPTS:
            st.session_state["login_locked_until"] = time.time() + self.LOCKOUT_DURATION

    def reset_attempts(self):
        """Clear failed attempts after a successful login."""

        st.session_state["login_attempts"] = 0
        st.session_state["login_locked_until"] = 0

    def remaining_lockout(self):
        """Return the number of seconds remaining in the lockout."""

        # Calculate the remaining time and prevent negative results.
        remaining = st.session_state["login_locked_until"] - time.time()
        return max(0, int(remaining) + 1)


class OTPManager:
    """Manage time-limited email verification codes."""

    OTP_DURATION = 120
    MAX_ATTEMPTS = 5
    RESEND_COOLDOWN = 30

    def __init__(self):
        if "otp_flows" not in st.session_state:
            st.session_state["otp_flows"] = {}

    def _get_flow(self, purpose):
        """Retrieve or create an OTP record."""

        flows = st.session_state["otp_flows"]

        # Create a new flow with default values when one does not exist.
        if purpose not in flows:
            flows[purpose] = {
                "code": None,
                "expiry": 0,
                "attempts": 0,
                "last_sent": 0
            }

        return flows[purpose]

    def generate_otp(self):
        """Generate a random six-digit code."""

        # Generate a random number and format it as a six-digit string.
        return f"{secrets.randbelow(1_000_000):06d}"

    def create_otp(self, purpose):
        """Create a new OTP after the resend cooldown."""

        flow = self._get_flow(purpose)
        now = time.time()

        # Prevent another code from being generated during the cooldown.
        if now - flow["last_sent"] < self.RESEND_COOLDOWN:
            return None

        # Generate a new code and reset its expiry and attempt counter.
        flow["code"] = self.generate_otp()
        flow["expiry"] = now + self.OTP_DURATION
        flow["attempts"] = 0
        flow["last_sent"] = now

        return flow["code"]

    def verify_otp(self, purpose, entered_code):
        """Verify an OTP and enforce its security limits."""

        flow = self._get_flow(purpose)

        if flow["code"] is None:
            return False, "No verification code has been generated."

        # Invalidate the code when its expiry time has been reached.
        if time.time() >= flow["expiry"]:
            self.clear_otp(purpose)
            return False, "Your verification code has expired."

        # Reject further attempts after the permitted limit is reached.
        if flow["attempts"] >= self.MAX_ATTEMPTS:
            self.clear_otp(purpose)
            return False, "Maximum verification attempts reached."

        flow["attempts"] += 1

        # Compare the submitted code securely with the generated OTP.
        if secrets.compare_digest(str(entered_code).strip(), flow["code"]):
            self.clear_otp(purpose)
            return True, "Email verified successfully."

        return False, "Incorrect verification code."

    def clear_otp(self, purpose):
        """Invalidate a verification code after use or expiry."""

        # Remove the active code and reset its verification details.
        flow = self._get_flow(purpose)
        flow["code"] = None
        flow["expiry"] = 0
        flow["attempts"] = 0

    def resend_remaining(self, purpose):
        """Calculate how many seconds remain before another code can be sent."""

        # Calculate the time elapsed since the previous OTP was sent.
        flow = self._get_flow(purpose)
        elapsed = time.time() - flow["last_sent"]

        # Return the remaining cooldown period without negative values.
        return max(0, int(self.RESEND_COOLDOWN - elapsed) + 1)


class EmailService:
    """Send account verification codes through email."""

    def __init__(self):
        self.smtp_host = os.getenv("SMTP_HOST")
        self.smtp_port = int(os.getenv("SMTP_PORT", 587))
        self.email_address = os.getenv("EMAIL_ADDRESS")
        self.email_password = os.getenv("EMAIL_PASSWORD")

    def send_otp(self, recipient, code, purpose="verification"):
        """Send an OTP email to the specified recipient."""

        # Check that the essential email configuration is available.
        if not all([self.smtp_host, self.email_address, self.email_password]):
            return False, "Email service is not configured."

        message = EmailMessage()
        message["From"] = self.email_address
        message["To"] = recipient
        message["Subject"] = "PULSE - Email Verification"

        message.set_content(f"""Hello,

Welcome to PULSE!

Your verification code is:

{code}

This code expires in 120 seconds and can only be used once.

If you didn't request this code, please disregard this email.

The PULSE Team""")

        try:
            # Connect to the SMTP server and establish a secure connection.
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                server.starttls()

                # Authenticate the email account and send the message.
                server.login(self.email_address, self.email_password)
                server.send_message(message)

            return True, "Verification email sent successfully."

        except (smtplib.SMTPException, OSError) as error:
            return False, f"Unable to send verification email: {error}"


class CaptchaManager:
    """Generate and verify visual object-identification challenges."""

    EXPIRY = 120
    TILE_COUNT = 9
    TARGET_COUNT = 3

    OBJECTS = {
        "vehicles": ["🚗", "🚕", "🚌", "🚲", "🏍️", "🚜", "🚚", "🚙"],
        "animals": ["🦌", "🐑", "🦕", "🐘", "🦓", "🐪", "🦒", "🐖"],
        "fruits": ["🍇", "🍎", "🍒", "🍓", "🥑", "🍋", "🍍", "🥥"],
        "instruments": ["🎸", "🥁", "🎹", "🎻", "🪕", "🎺", "🪇", "🪘"]
    }

    def __init__(self):
        self.challenges = st.session_state.setdefault("captcha_challenges", {})

        self.rng = secrets.SystemRandom()

    def generate(self):
        """Create a shuffled grid containing three matching objects."""

        # Randomly select a category and three objects from that category.
        category = self.rng.choice(list(self.OBJECTS))
        targets = self.rng.sample(self.OBJECTS[category], self.TARGET_COUNT)

        # Collect objects from other categories to use as distractors.
        distractors = [
            emoji
            for other_category, emojis in self.OBJECTS.items()
            if other_category != category
            for emoji in emojis
        ]

        # Combine the target objects with six randomly selected distractors.
        tiles = targets + self.rng.sample(distractors, self.TILE_COUNT - self.TARGET_COUNT)

        # Shuffle the grid so that the target objects appear in random positions.
        self.rng.shuffle(tiles)

        # Record the correct tile positions using one-based numbering.
        answer = {index for index, emoji in enumerate(tiles, start=1) if emoji in targets}

        # Generate a unique identifier and store the challenge with its expiry.
        challenge_id = secrets.token_urlsafe(16)
        self.challenges[challenge_id] = (answer, time.time() + self.EXPIRY)

        # Return the instructions, challenge identifier and shuffled tiles.
        return f"Select all {category}:", challenge_id, tiles

    def verify(self, challenge_id, selected_tiles):
        """Check the selected positions and consume the challenge."""

        # Retrieve and immediately remove the challenge to prevent reuse.
        challenge = self.challenges.pop(challenge_id, None)

        # Reject unknown or previously used challenge identifiers.
        if challenge is None:
            return False

        answer, expiry = challenge

        # Reject challenges that have passed their expiry time.
        if time.time() > expiry:
            return False

        try:
            selected = {int(position) for position in selected_tiles}
        except (TypeError, ValueError):
            return False

        # Accept only when the selected positions exactly match the answer.
        return selected == answer and all(1 <= position <= 9 for position in selected)


class PulseApplication:
    """Control database setup, application managers and PULSE pages."""

    def __init__(self):
        self.conn = self.initialise_database()

        self.session_manager = SessionManager()
        self.session_manager.init_session()

        self.profile_manager = ProfileManager(self.session_manager)
        self.authentication = AuthenticationManager(self.conn)
        self.login_tracker = LoginAttemptTracker()
        self.otp_manager = OTPManager()
        self.email_service = EmailService()

        # Create and retain the Captcha manager in session state.
        if "captcha_manager" not in st.session_state:
            st.session_state["captcha_manager"] = CaptchaManager()

        self.captcha_manager = st.session_state["captcha_manager"]

    def initialise_database(self):
        """Create database tables and load earthquake records when required."""

        with st.spinner("🌍 PULSE is loading..."):
            conn = connect_database()

            # Enable foreign-key enforcement and create the required tables.
            conn.execute("PRAGMA foreign_keys = ON")
            create_tables(conn)

                        # Restore administrator access for the configured account.
            try:
                admin_username = st.secrets.get(
                    "ADMIN_BOOTSTRAP_USERNAME", ""
                ).strip()

                if admin_username:
                    conn.execute(
                        """
                        UPDATE users
                        SET role = 'admin'
                        WHERE username = ? COLLATE NOCASE
                        """,
                        (admin_username,)
                    )
                    conn.commit()

            except Exception:
                pass

            # Retrieve the names of all existing database tables.
            existing_tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }

            # Load earthquake data only when the records table does not exist.
            if "records" not in existing_tables:
                raw_file = Path(__file__).parent / "DATA" / "raw.csv"

                if raw_file.exists():
                    RecordRepository(conn).load_csv(raw_file)

            conn.commit()

        return conn

    def display_landing_page(self):
        """Display PULSE login, registration and password recovery."""

        left_column, right_column = st.columns([1.1, 0.9], gap="large")

        with left_column:
            st.write("")
            st.write("")
            st.caption(T("◈  SEISMIC MONITORING PLATFORM"))
            st.title("🌍 PULSE")
            st.caption(T("PLATFORM FOR UNDERSTANDING AND LOCATING SEISMIC EVENTS"))
            st.divider()
            st.header(T("Beneath the surface."))
            st.header(T("Beyond the ordinary."))

            st.write(T("Explore global seismic activity, understand earthquake patterns and discover what is happening beneath the Earth's surface."))
            st.write("")

            with st.container(border=True):
                st.caption(T("OUR MISSION"))
                st.write(T("Making earthquake information more accessible through data, visualisation and technology."))

            st.write("")
            st.caption(T("◈  GLOBAL MONITORING  •  SEISMIC INSIGHTS"))

        with right_column:
            # Provide separate tabs for existing and new users.
            st.subheader(T("Welcome to PULSE"))
            login_tab, register_tab = st.tabs([T("Log in"), T("Create an account")])

            with login_tab:
                self.display_login()

            with register_tab:
                self.display_registration()

    def display_login(self):
        """Display login, email verification and password recovery."""

        st.subheader(T("Welcome back"))

        # Continue an existing login flow when email verification is pending.
        if "pending_login_user" in st.session_state:
            user = st.session_state["pending_login_user"]
            st.info(T("Enter the verification code sent to your email."))

            # Collect and verify the email OTP through a Streamlit form.
            with st.form("login_otp_form"):
                code = st.text_input(T("Email verification code"), max_chars=6)
                verify = st.form_submit_button(T("Verify and log in"))

            if verify:
                valid, message = self.otp_manager.verify_otp("login", code)

                if valid:
                    # Create the authenticated session and load user preferences.
                    self.session_manager.log_in(user["username"], user["role"], user_id=user["user_id"])
                    self.session_manager.load_preferences(self.conn, user["user_id"])

                    # Reset failed login attempts after successful verification.
                    self.login_tracker.reset_attempts()
                    del st.session_state["pending_login_user"]
                    st.success(T("Login successful!"))
                    st.rerun()
                else:
                    st.error(T(message))

            # Allow the user to request another login verification code.
            if st.button(T("Resend login code"), key="resend_login"):
                new_code = self.otp_manager.create_otp("login")

                if new_code is None:
                    st.warning(T("Please wait") + f" {self.otp_manager.resend_remaining('login')} " + T("seconds."))
                else:
                    sent, message = self.email_service.send_otp(user["email"], new_code, "login verification")

                    if sent:
                        st.success(T("A new code has been sent."))
                    else:
                        self.otp_manager.clear_otp("login")
                        st.error(T(message))

        else:
            username = st.text_input(T("Username"), key="login_username")
            password = st.text_input(T("Password"), type="password", key="login_password")

            # Display a Captcha challenge after the configured number of failures.
            if self.login_tracker.requires_captcha():
                st.warning(T("Please complete the security challenge."))

                # Generate a challenge when the username changes or no challenge exists.
                if st.session_state.get("captcha_username") != username or "captcha_challenge_id" not in st.session_state:
                    prompt, challenge_id, tiles = self.captcha_manager.generate()
                    st.session_state["captcha_username"] = username
                    st.session_state["captcha_prompt"] = prompt
                    st.session_state["captcha_challenge_id"] = challenge_id
                    st.session_state["captcha_tiles"] = tiles

                st.write(T(st.session_state["captcha_prompt"]))
                tiles = st.session_state["captcha_tiles"]
                columns = st.columns(3)

                for index, emoji in enumerate(tiles):
                    with columns[index % 3]:
                        st.subheader(emoji)
                        st.caption(f"{index + 1}")

                # Allow the user to select the matching CAPTCHA objects.
                choices = [f"{index + 1} — {emoji}" for index, emoji in enumerate(tiles)]
                selected = st.multiselect(T("Select all matching objects:"), choices, key="captcha_selection")

            if st.button(T("Log in"), type="primary"):
                # Block login attempts while the temporary lockout is active.
                if self.login_tracker.is_locked():
                    st.error(T("Too many failed attempts. Please try again in") + f" {self.login_tracker.remaining_lockout()} " + T("seconds."))

                elif not username.strip() or not password:
                    st.error(T("Enter your username and password."))

                else:
                    captcha_valid = True

                    # Verify the Captcha when the failure threshold has been reached.
                    if self.login_tracker.requires_captcha():
                        if not selected:
                            st.warning(T("Please select all matching objects."))
                            st.stop()

                        # Extract the selected tile positions from the displayed choices.
                        positions = [int(item.split(" — ")[0]) for item in selected]
                        captcha_valid = self.captcha_manager.verify(st.session_state["captcha_challenge_id"], positions)

                        if captcha_valid:
                            st.session_state.pop("captcha_challenge_id", None)
                            st.session_state.pop("captcha_tiles", None)
                            st.session_state.pop("captcha_prompt", None)
                            st.session_state.pop("captcha_selection", None)

                    if not captcha_valid:
                        # Count an invalid CAPTCHA as a failed login attempt.
                        self.login_tracker.record_failure()
                        st.error(T("Incorrect or expired CAPTCHA. Try again."))
                    else:
                        success, message, user = self.authentication.verify_credentials(username, password)

                        if success:
                            # Generate an email verification code after valid credentials.
                            code = self.otp_manager.create_otp("login")

                            if code is None:
                                st.warning(T("Please wait before requesting another code."))
                            else:
                                # Send the OTP to the user's registered email address.
                                sent, email_message = self.email_service.send_otp(user["email"], code, "login verification")

                                if sent:
                                    st.session_state["pending_login_user"] = user
                                    st.success(T("Verification code sent to your email."))
                                    st.rerun()
                                else:
                                    # Invalidate the code if email delivery fails.
                                    self.otp_manager.clear_otp("login")
                                    st.error(T(email_message))
                        else:
                            # Record failed credentials and display the relevant error.
                            self.login_tracker.record_failure()
                            st.error(T(message))

                            if self.login_tracker.is_locked():
                                st.error(T("Your login is locked for five minutes."))

        self.display_password_recovery()

    def display_password_recovery(self):
        """Display the password recovery workflow."""

        with st.expander(T("Forgot your password?")):
            if "pending_password_reset" not in st.session_state:
                # Collect the registered email and preferred delivery address.
                reset_email = st.text_input(T("Registered email address"), key="reset_email")
                reset_method = st.radio(T("Where would you like to receive your code?"), [T("Primary email"), T("Recovery email")], key="reset_method")

                if st.button(T("Send reset code"), key="send_reset_code"):
                    # Look up the account using the normalised email address.
                    user = self.authentication.users.find_by_email(reset_email.strip().lower())
                    destination_email = None

                    # Only active accounts are eligible for password recovery.
                    if user and user[5] == "active":
                        if reset_method == T("Primary email"):
                            destination_email = user[2]
                        else:
                            preferences = self.conn.execute("SELECT filters_json FROM user_preferences WHERE user_id = ?", (user[0],)).fetchone()

                            if preferences and preferences[0]:
                                try:
                                    filters = json.loads(preferences[0])

                                    if isinstance(filters, dict):
                                        destination_email = filters.get("recovery_email")
                                except (json.JSONDecodeError, TypeError):
                                    destination_email = None

                    if destination_email:
                        code = self.otp_manager.create_otp("password_reset")

                        if code is None:
                            st.warning(T("Please wait before requesting another code."))
                        else:
                            sent, message = self.email_service.send_otp(destination_email, code, "password reset")

                            if sent:
                                # Store the account details needed for the reset process.
                                st.session_state["pending_password_reset"] = {"username": user[1], "email": destination_email}
                                st.success(T("A reset code has been sent if the account is eligible."))
                                st.rerun()
                            else:
                                # Clear the OTP if the email could not be sent.
                                self.otp_manager.clear_otp("password_reset")
                                st.error(T(message))
                    else:
                        st.info(T("If the account is eligible, a reset code will be sent."))

            else:
                # Collect the OTP and replacement password for an existing reset flow.
                st.write(T("Enter your email code and choose a new password."))
                reset_code = st.text_input(T("Email verification code"), max_chars=6, key="reset_code")
                new_password = st.text_input(T("New password"), type="password", key="reset_new_password")

                # Show password strength while the user enters a replacement password.
                PasswordManager.show_password_strength(new_password)
                confirm_new_password = st.text_input(T("Confirm new password"), type="password", key="reset_confirm_password")

                if st.button(T("Reset password"), key="reset_password_submit"):
                    # Require both password fields to be completed.
                    if not new_password or not confirm_new_password:
                        st.error(T("Complete all fields."))

                    # Ensure that the new password and confirmation match.
                    elif new_password != confirm_new_password:
                        st.error(T("Your passwords do not match."))

                    else:
                        # Validate the replacement password before verifying the OTP.
                        valid_password, password_message = PasswordManager.validate(new_password)

                        if not valid_password:
                            st.error(T(password_message))
                        else:
                            # Verify the email code before updating the account password.
                            valid, message = self.otp_manager.verify_otp("password_reset", reset_code)

                            if valid:
                                details = st.session_state["pending_password_reset"]
                                success, message = self.authentication.reset_password(details["username"], new_password)

                                if success:
                                    # Clear the pending reset state after a successful update.
                                    del st.session_state["pending_password_reset"]
                                    st.success(T("Password updated. You can now log in."))
                                    st.rerun()
                                else:
                                    st.error(T(message))
                            else:
                                st.error(T(message))

                # Allow the user to request another password reset code.
                if st.button(T("Resend reset code"), key="resend_reset"):
                    details = st.session_state["pending_password_reset"]
                    code = self.otp_manager.create_otp("password_reset")

                    if code is None:
                        st.warning(T("Please wait") + f" {self.otp_manager.resend_remaining('password_reset')} " + T("seconds."))
                    else:
                        sent, message = self.email_service.send_otp(details["email"], code, "password reset")

                        if sent:
                            st.success(T("A new reset code has been sent."))
                        else:
                            self.otp_manager.clear_otp("password_reset")
                            st.error(T(message))

    def display_registration(self):
        """Display account registration and email verification."""

        st.subheader(T("Join PULSE"))

        # Display the registration form when no registration is pending.
        if "pending_registration" not in st.session_state:
            first_name = st.text_input(T("First name"), key="register_first_name")
            last_name = st.text_input(T("Last name"), key="register_last_name")
            new_username = st.text_input(T("Username"), key="register_username")
            new_email = st.text_input(T("Email address"), key="register_email")
            recovery_email = st.text_input(T("Recovery email address"), key="register_recovery_email")
            new_password = st.text_input(T("Password"), type="password", key="register_password")

            PasswordManager.show_password_strength(new_password)
            confirm_password = st.text_input(T("Confirm password"), type="password", key="register_confirm_password")

            if st.button(T("Create account"), key="register_submit"):
                # Normalise the entered account details before validation.
                first = first_name.strip()
                last = last_name.strip()
                username = new_username.strip()
                email = new_email.strip().lower()
                recovery = recovery_email.strip().lower()

                email_pattern = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"

                if not first or not last or not username or not email or not recovery or not new_password:
                    st.error(T("Complete all fields."))

                elif new_password != confirm_password:
                    st.error(T("Your passwords do not match."))

                else:
                    # Validate the password before continuing with registration.
                    valid, message = PasswordManager.validate(new_password)

                    if not valid:
                        st.error(T(message))

                    # Validate the username length and allowed characters.
                    elif not 3 <= len(username) <= 20 or not username.isalnum():
                        st.error(T("Username must be 3–20 alphanumeric characters."))

                    # Validate the primary and recovery email addresses.
                    elif not re.fullmatch(email_pattern, email):
                        st.error(T("Enter a valid email address."))

                    elif not re.fullmatch(email_pattern, recovery):
                        st.error(T("Enter a valid recovery email address."))

                    # Prevent the same address from being used for both email fields.
                    elif email == recovery:
                        st.error(T("Recovery email must be different from your primary email."))

                    # Prevent registration with an existing username or email.
                    elif self.authentication.users.user_exists(username):
                        st.error(T("Username already exists."))

                    elif self.authentication.users.find_by_email(email):
                        st.error(T("Email address is already registered."))

                    else:
                        code = self.otp_manager.create_otp("registration")

                        if code is None:
                            st.warning(T("Please wait before requesting another code."))
                        else:
                            sent, message = self.email_service.send_otp(email, code, "registration verification")

                            if sent:
                                # Store validated registration details and the password hash.
                                st.session_state["pending_registration"] = {
                                    "first_name": first,
                                    "last_name": last,
                                    "username": username,
                                    "email": email,
                                    "recovery_email": recovery,
                                    "password_hash": PasswordManager.hash_password(new_password)
                                }

                                st.success(T("Verification code sent to your primary email."))
                                st.rerun()
                            else:
                                # Invalidate the OTP if the email could not be delivered.
                                self.otp_manager.clear_otp("registration")
                                st.error(T(message))

        else:
            # Continue registration when an email verification code is pending.
            st.info(T("Enter the verification code sent to your primary email."))

            with st.form("registration_otp_form"):
                registration_code = st.text_input(T("Email verification code"), max_chars=6)
                verify_registration = st.form_submit_button(T("Verify email and create account"))

            if verify_registration:
                # Verify the submitted code before creating the account.
                valid, message = self.otp_manager.verify_otp("registration", registration_code)

                if valid:
                    details = st.session_state["pending_registration"]

                    # Register the account using the previously generated password hash.
                    success, message = self.authentication.register_hashed(details["username"], details["email"], details["password_hash"])

                    if success:
                        # Retrieve the newly created account to obtain its user ID.
                        registered_user = self.authentication.users.find_by_username(details["username"])

                        if registered_user:
                            user_id = registered_user[0]

                            self.session_manager.save_profile_names(self.conn, user_id, details["first_name"], details["last_name"])

                            # Retrieve existing preferences before saving the recovery email.
                            preferences = self.conn.execute("SELECT filters_json FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone()
                            filters = {}

                            if preferences and preferences[0]:
                                try:
                                    filters = json.loads(preferences[0])
                                except (json.JSONDecodeError, TypeError):
                                    filters = {}

                            # Store the recovery email as unverified in the user's preferences.
                            filters["recovery_email"] = details["recovery_email"]
                            filters["recovery_email_verified"] = False

                            self.conn.execute(
                                """
                                UPDATE user_preferences
                                SET filters_json = ?,
                                    updated_at = CURRENT_TIMESTAMP
                                WHERE user_id = ?
                                """,
                                (json.dumps(filters), user_id)
                            )

                            self.conn.commit()

                        # Clear the pending registration after successful account creation.
                        del st.session_state["pending_registration"]
                        st.success(T("Your PULSE account has been created!"))
                        st.info(T("Your recovery email has been added to your account."))
                        st.rerun()
                    else:
                        st.error(T(message))
                else:
                    st.error(T(message))

            # Allow another registration verification code to be requested.
            if st.button(T("Resend registration code"), key="resend_registration"):
                details = st.session_state["pending_registration"]
                code = self.otp_manager.create_otp("registration")

                if code is None:
                    st.warning(T("Please wait") + f" {self.otp_manager.resend_remaining('registration')} " + T("seconds."))
                else:
                    sent, message = self.email_service.send_otp(details["email"], code, "registration verification")

                    if sent:
                        st.success(T("A new verification code has been sent."))
                    else:
                        self.otp_manager.clear_otp("registration")
                        st.error(T(message))

    def display_navigation(self):
        """Display navigation links for authenticated users."""

        st.sidebar.title("PULSE")
        st.sidebar.page_link("main.py", label=T("Home"))
        st.sidebar.page_link("pages/_Manage.py", label=T("Account Centre"), icon="⚙️")

    def display_home_page(self, user):
        """Display the personalised PULSE home page."""

        user_id = user["user_id"]

        # Retrieve the user's saved profile information from their preferences.
        preference = self.conn.execute(
            "SELECT filters_json FROM user_preferences WHERE user_id = ?",
            (user_id,)
        ).fetchone()

        first_name = user["username"]

        if preference and preference[0]:
            try:
                profile = json.loads(preference[0])
                first_name = profile.get("first_name") or user["username"]
            except (json.JSONDecodeError, TypeError):
                pass

        st.title(f"{T('Welcome back')}, {first_name}!")
        st.caption(T("Your PULSE overview"))

        # Retrieve the strongest recorded earthquake from the database.
        strongest_earthquake = self.conn.execute(
            """
            SELECT magnitude, place, depth_km, time
            FROM records
            WHERE magnitude IS NOT NULL
            ORDER BY CAST(magnitude AS REAL) DESC
            LIMIT 1
            """
        ).fetchone()

        spotlight_key = f"spotlight_dismissed_{user_id}"

        # Show the spotlight only when an event exists and has not been dismissed.
        if strongest_earthquake is not None and not st.session_state.get(spotlight_key, False):

            try:
                magnitude, place, depth, recorded_time = strongest_earthquake

                magnitude = pd.to_numeric(magnitude, errors="coerce")
                depth = pd.to_numeric(depth, errors="coerce")

                if pd.notna(magnitude):

                    @st.dialog(T("Featured Event"), width="small", dismissible=False)
                    def show_earthquake_spotlight():
                        """Display the strongest recorded earthquake."""

                        title_column, close_column = st.columns([5, 1])

                        with title_column:
                            st.caption(T("EARTHQUAKE SPOTLIGHT"))

                        with close_column:
                            # Allow the user to dismiss the spotlight for this session.
                            if st.button("×", key=f"close_spotlight_{user_id}", help=T("Close"), type="tertiary"):
                                st.session_state[spotlight_key] = True
                                st.rerun()

                        with st.container(border=True):
                            st.caption(T("STRONGEST RECORDED EARTHQUAKE"))
                            st.title(f"{magnitude:.2f}")
                            st.caption(T("Magnitude"))

                            st.divider()

                            st.write(f"**📍 {T('Location')}**")
                            st.write(place if pd.notna(place) and str(place).strip() else T("Location unavailable"))

                            details = st.columns(2)

                            with details[0]:
                                st.caption("🌊 " + T("DEPTH"))

                                if pd.notna(depth):
                                    st.markdown(f"**{depth:.1f} km**")
                                else:
                                    st.write(T("Unavailable"))

                            with details[1]:
                                st.caption(T("RECORDED ON"))

                                # Convert the stored timestamp into a readable date.
                                parsed_time = pd.to_datetime(recorded_time, errors="coerce", utc=True)

                                if pd.notna(parsed_time):
                                    st.markdown(f"**{parsed_time.strftime('%d %b %Y')}**")
                                else:
                                    st.write(T("Unavailable"))

                        st.info("💡 " + T("This earthquake is highlighted because it has the highest recorded magnitude in the current dataset."))

                    show_earthquake_spotlight()

            except (TypeError, ValueError):
                # Handle invalid earthquake values without interrupting the home page.
                st.warning(T("The earthquake spotlight could not be displayed because its data is invalid."))

        # Retrieve the user's bookmark, review and feedback totals.
        bookmarks = self.conn.execute("SELECT COUNT(*) FROM bookmarks WHERE user_id = ?", (user_id,)).fetchone()[0]
        reviews = self.conn.execute("SELECT COUNT(*) FROM feedback WHERE user_id = ? AND category = 'review'", (user_id,)).fetchone()[0]
        feedback = self.conn.execute("SELECT COUNT(*) FROM feedback WHERE user_id = ? AND category != 'review'", (user_id,)).fetchone()[0]

        # Retrieve the user's most recent recorded activity.
        activity = self.conn.execute(
            """
            SELECT action, recorded_at
            FROM activity_logs
            WHERE user_id = ?
            ORDER BY recorded_at DESC
            LIMIT 1
            """,
            (user_id,)
        ).fetchone()

        st.markdown(f"#### {T('Your PULSE activity')}")
        columns = st.columns(2)

        # Display the number of saved earthquake bookmarks.
        with columns[0]:
            with st.container(border=True):
                st.metric("🔖 " + T("Bookmarks"), bookmarks)
                st.caption(T("Saved earthquakes"))

        # Display the number of submitted reviews.
        with columns[1]:
            with st.container(border=True):
                st.metric("⭐ " + T("Reviews"), reviews)
                st.caption(T("Reviews submitted"))

        columns = st.columns(2)

        # Display the number of feedback submissions.
        with columns[0]:
            with st.container(border=True):
                st.metric("💬 " + T("Feedback"), feedback)
                st.caption(T("Your contributions"))

        # Display the date and description of the most recent activity.
        with columns[1]:
            with st.container(border=True):
                if activity:
                    parsed_activity_time = pd.to_datetime(activity[1], errors="coerce")
                    activity_time = parsed_activity_time.strftime("%d/%m/%Y %I:%M %p") if pd.notna(parsed_activity_time) else T("Unavailable")
                    st.caption("📊 " + T("Recent Activity"))
                    st.subheader(activity_time)
                    st.caption(T(activity[0]))
                else:
                    # Display a placeholder when the user has no recorded activity.
                    st.caption("📊 " + T("Recent Activity"))
                    st.subheader(T("None yet"))
                    st.caption(T("No activity recorded yet"))

        st.subheader(T("Your activity at a glance"))

        # Prepare the user's activity totals for the chart.
        activity_data = pd.DataFrame({
            "Activity": [T("Bookmarks"), T("Reviews"), T("Feedback")],
            "Count": [int(bookmarks), int(reviews), int(feedback)]
        })

        if activity_data["Count"].sum() == 0:
            st.info("📈 " + T("Your journey starts here! As you explore PULSE, save earthquakes, share reviews and provide feedback, your activity chart will gradually take shape here."))

        else:
            # Visualise the user's activity totals as a horizontal bar chart.
            st.bar_chart(activity_data, x="Activity", y="Count", color="#D69AB0", horizontal=True)

    def display_cookie_notice(self):
        """Display PULSE's session-based cookie consent notice."""

        if "pulse_cookie_consent" not in st.session_state:
            st.session_state["pulse_cookie_consent"] = None

        # Hide the notice once the user has made a choice.
        if st.session_state["pulse_cookie_consent"] is not None:
            return

        with st.container(border=True):
            st.subheader("🍪 This website uses cookies to protect your privacy.")

            st.write("PULSE uses essential technologies to maintain secure sessions and support core website functionality. With your permission, optional preference and analytics technologies may also be used to improve your experience.")

            st.caption("Essential technologies are always active. You can choose whether to allow optional categories.")

            # Allow the user to customise optional preference and analytics technologies.
            with st.expander("Customise cookie preferences"):
                preferences = st.checkbox("Preference technologies", value=False, key="pulse_preference_choice")
                st.caption("Allow PULSE to remember optional display and browsing preferences.")
                analytics = st.checkbox("Analytics technologies", value=False, key="pulse_analytics_choice")
                st.caption("Allow anonymous usage measurements to help improve PULSE.")

                if st.button("Save my preferences", key="save_cookie_preferences", use_container_width=True):
                    st.session_state["pulse_preferences_allowed"] = preferences
                    st.session_state["pulse_analytics_allowed"] = analytics
                    st.session_state["pulse_cookie_consent"] = "custom"
                    st.rerun()

            st.divider()
            col1, col2 = st.columns(2)

            # Accepting all cookies enables both optional categories.
            with col1:
                if st.button("Accept all", key="accept_all_cookies", use_container_width=True):
                    st.session_state["pulse_preferences_allowed"] = True
                    st.session_state["pulse_analytics_allowed"] = True
                    st.session_state["pulse_cookie_consent"] = "accepted"
                    st.rerun()

            # Rejecting optional cookies disables both optional categories.
            with col2:
                if st.button("Reject optional", key="reject_optional_cookies", use_container_width=True):
                    st.session_state["pulse_preferences_allowed"] = False
                    st.session_state["pulse_analytics_allowed"] = False
                    st.session_state["pulse_cookie_consent"] = "rejected"
                    st.rerun()

    def run(self):
        """Run the main PULSE application."""

        self.display_cookie_notice()

        # Direct authenticated users to the home page and others to the landing page.
        if self.session_manager.is_authenticated():
            self.display_navigation()
            self.profile_manager.display_menu()
            user = self.session_manager.get_current_user()
            self.display_home_page(user)
        else:
            self.display_landing_page()


if __name__ == "__main__":
    app = PulseApplication()
    app.run()