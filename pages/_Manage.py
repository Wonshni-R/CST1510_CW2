"""
Name :  Wonshni Reedoy
_Manage.py "

Run it:  python _Manage.py
"""

import json
import bcrypt
import re
import streamlit as st
import pandas as pd
import os
import secrets
import smtplib
import time

from email.message import EmailMessage
from dotenv import load_dotenv
from pathlib import Path

from app_model.db import connect_database
from app_model.session import SessionManager, TranslationManager


# Load environment variables containing email configuration.
# These variables allow the application to access SMTP credentials without hardcoding sensitive information directly into the source code.
load_dotenv()
load_dotenv(Path(__file__).parent.parent / ".env")

st.set_page_config(page_title="PULSE | Account Centre", page_icon="〰️", layout="wide")


class ProfileOTPManager:
    """Manage OTP verification for profile changes."""

    OTP_DURATION = 120
    MAX_ATTEMPTS = 5
    RESEND_COOLDOWN = 30

    def __init__(self):
        if "otp_flows" not in st.session_state:
            st.session_state["otp_flows"] = {}

    def get_flow(self, purpose):
        """Retrieve or initialise an OTP verification flow."""

        # Each verification purpose has its own OTP flow.
        # This prevents a recovery-email code from being used for a password-change request, or vice versa.
        flows = st.session_state["otp_flows"]

        if purpose not in flows:

            flows[purpose] = {"code": None, "expiry": 0, "attempts": 0, "last_sent": 0}

        return flows[purpose]

    def create_otp(self, purpose):
        """Generate a new six-digit verification code."""

        flow = self.get_flow(purpose)
        now = time.time()


        # The cooldown is checked using the previous sending timestamp for the selected verification purpose.
        if now - flow["last_sent"] < self.RESEND_COOLDOWN:
            return None

        # secrets.randbelow() generates a cryptographically secure random number. 
        # Zero-padding ensures that the OTP always contains six digits.
        code = f"{secrets.randbelow(1_000_000):06d}"

        flow.update({"code": code, "expiry": now + self.OTP_DURATION, "attempts": 0, "last_sent": now})

        return code

    def verify_otp(self, purpose, entered_code):
        """Validate a verification code and enforce its security limits."""

        flow = self.get_flow(purpose)

        if flow["code"] is None:
            return False, "No verification code has been generated."

        # Reject expired codes and immediately invalidate their stored values.
        if time.time() >= flow["expiry"]:
            self.clear_otp(purpose)
            return False, "Your verification code has expired."

        # Prevent further attempts once the maximum number of failed attempts has already been reached. 
        if flow["attempts"] >= self.MAX_ATTEMPTS:
            self.clear_otp(purpose)
            return False, "Maximum verification attempts reached."

        flow["attempts"] += 1

        # compare_digest() compares the submitted value with the stored OTP using a comparison designed to reduce timing-based information leaks.
        # Converting the submitted value to a string also handles non-string input.
        if secrets.compare_digest(str(entered_code).strip(), flow["code"]):
            self.clear_otp(purpose)
            return True, "Email verified successfully."

        return False, "Incorrect verification code."

    def clear_otp(self, purpose):
        """Invalidate a verification code and reset its attempts."""

        flow = self.get_flow(purpose)

        # Remove the active code and reset its expiry and failed-attempt count.
        # last_sent is deliberately retained so that clearing a code does not automatically bypass the resend cooldown.
        flow["code"] = None
        flow["expiry"] = 0
        flow["attempts"] = 0

    def resend_remaining(self, purpose):
        """Calculate the remaining time before another code can be sent."""

        flow = self.get_flow(purpose)
        elapsed = time.time() - flow["last_sent"]

        # Calculate the remaining cooldown in seconds.
        # max() prevents a negative value from being displayed.
        return max(0, int(self.RESEND_COOLDOWN - elapsed) + 1)


class ProfileEmailService:
    """Handle verification emails sent by the Account Centre."""

    def __init__(self):
        # Retrieve SMTP configuration from environment variables.
        # The default SMTP port is 587, commonly used for STARTTLS connections.
        self.smtp_host = os.getenv("SMTP_HOST")
        self.smtp_port = int(os.getenv("SMTP_PORT", 587))
        self.email_address = os.getenv("EMAIL_ADDRESS")
        self.email_password = os.getenv("EMAIL_PASSWORD")

    def send_otp(self, recipient, code):
        """Send a password-change verification code."""

        # Reuse the common email-sending method while supplying a subject and description specific to password changes.
        return self.send_email(recipient, code, "PULSE - Password Change Verification", "A password change was requested for your PULSE account.")

    def send_recovery_otp(self, recipient, code):
        """Send a recovery-email verification code."""

        # Use the same email infrastructure for recovery-email verification, while keeping the message specific to the requested account change.
        return self.send_email(recipient, code, "PULSE - Recovery Email Verification", "A recovery email was added or changed for your PULSE account.")

    def send_email(self, recipient, code, subject, description):
        """Compose and send an email containing a verification code."""

        # Check that the essential SMTP configuration is available.
        # If credentials or the server address are missing, stop before attempting to establish an email connection.
        if not all([self.smtp_host, self.email_address, self.email_password]):
            return False, "Email service is not configured."

        message = EmailMessage()
        message["From"] = self.email_address
        message["To"] = recipient
        message["Subject"] = subject

        message.set_content(f"""Hello,

{description}

Your verification code is:

{code}

This code expires in 120 seconds and can only be used once.

If you did not request this change, please disregard this email.

The PULSE Team""")

        try:
            # Establish an SMTP connection using the configured server.
            # STARTTLS encrypts the connection before credentials and email content are transmitted.
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                server.starttls()

                # Authenticate with the configured email account.
                server.login(self.email_address, self.email_password)
                server.send_message(message)

            return True, "Verification email sent successfully."

        except (smtplib.SMTPException, OSError) as error:
            return False, str(error)


class ProfileInformationManager:
    """Manage profile information stored in the user preferences record."""

    @staticmethod
    def show_password_strength(password):
        """Display the password strength indicator."""

        if not password:
            st.caption(TranslationManager.translate("Enter a password to check its strength."))
            return

        # Calculate a strength score using six characteristics:
        # minimum length, lowercase, uppercase, number, special character, and a length of at least twelve characters.
        score = sum([len(password) >= 8, any(c.islower() for c in password), any(c.isupper() for c in password), any(c.isdigit() for c in password), any(not c.isalnum() for c in password), len(password) >= 12])

        strengths = {0: "Weak", 1: "Weak", 2: "Weak", 3: "Fair", 4: "Good", 5: "Strong", 6: "Very Strong"}

        # Translate and display the appropriate strength label.
        st.caption(TranslationManager.translate("Password strength") + ": " + TranslationManager.translate(strengths[score]))

        st.progress(score / 6)

    @staticmethod
    def load(conn, user_id):
        """Load personal information from the existing preferences record."""

        preferences = conn.execute("SELECT filters_json FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone()

        if preferences and preferences[0]:
            try:
                information = json.loads(preferences[0])

                # Only return dictionaries because profile information is expected to be stored as key-value pairs.
                if isinstance(information, dict):
                    return information

            except (ValueError, TypeError):
                pass

        return {}

    @staticmethod
    def save(conn, user_id, information):
        """Save personal information without replacing existing preferences."""

        # Retrieve the existing application preferences before updating the profile information stored in the same database record.
        preferences = conn.execute("SELECT preferred_language, minimum_magnitude, preferred_regions, filters_json FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone()

        # Preserve the user's existing preferences.
        # Use default values if no preferences record exists yet.
        language = preferences[0] if preferences else "English"
        magnitude = preferences[1] if preferences else 0.0
        regions = preferences[2] if preferences else "[]"

        try:
            # Load the existing JSON information so that saving profile details does not overwrite previously stored information.
            existing_filters = json.loads(preferences[3] or "{}") if preferences else {}

            if not isinstance(existing_filters, dict):
                existing_filters = {}

        except (ValueError, TypeError):
            existing_filters = {}

        existing_filters.update(information)

        # ON CONFLICT(user_id) ensures that an existing user's preferences are updated instead of creating a duplicate record.
        # Only filters_json and updated_at are changed during an update.
        conn.execute("""
            INSERT INTO user_preferences (
                user_id, preferred_language, minimum_magnitude,
                preferred_regions, filters_json, updated_at
            )
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                filters_json = excluded.filters_json,
                updated_at = CURRENT_TIMESTAMP
        """, (user_id, language, magnitude, regions, json.dumps(existing_filters)))

        conn.commit()

    @staticmethod
    def valid_email(address):
        """Check the basic format of an email address."""

        # Remove surrounding whitespace and use a regular expression to check for a basic email structure.
        # This is a format check, not proof that the address exists.
        return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address.strip()))


class AccountCentrePage:
    """Display and manage the authenticated user's account centre."""

    def __init__(self):
        self.session = SessionManager()
        self.session.init_session()
        self.session.require_login()

        # Create the managers responsible for OTP verification and email delivery.
        self.otp_manager = ProfileOTPManager()
        self.email_service = ProfileEmailService()

        self.user = self.session.get_current_user()

        self.conn = connect_database()

        # Enable SQLite foreign-key enforcement for this connection.
        self.conn.execute("PRAGMA foreign_keys = ON")

        # Retrieve the account associated with the authenticated username.
        # COLLATE NOCASE makes the username comparison case-insensitive.
        self.account = self.conn.execute("""
            SELECT user_id, username, email, password_hash, role, account_status
            FROM users
            WHERE username = ? COLLATE NOCASE
        """, (self.user["username"],)).fetchone()

        if self.account is None:
            # Stop the page if the authenticated account cannot be found.
            st.error("Account not found.")
            self.conn.close()
            st.stop()

        # Unpack the retrieved database record into individual attributes.
        # These values are reused by the Account Centre's different sections.
        self.user_id, self.username, self.email, self.password_hash, self.role, self.status = self.account

        # Load the user's saved application preferences and additional profile information from the database.
        self.session.load_preferences(self.conn, self.user_id)
        self.profile_information = ProfileInformationManager.load(self.conn, self.user_id)

    def run(self):
        """Create the Account Centre tabs and display their contents."""

        st.title("PULSE " + TranslationManager.translate("Account Centre"))

        tab_names = [
            TranslationManager.translate("Profile"),
            TranslationManager.translate("Preferences"),
            TranslationManager.translate("Bookmarks"),
            TranslationManager.translate("Public Reviews"),
            TranslationManager.translate("FAQ"),
            TranslationManager.translate("Glossary"),
            TranslationManager.translate("Help Centre"),
            TranslationManager.translate("About Us")
        ]

        # Only administrators receive access to the Administration tab.
        if self.role == "admin":
            tab_names.append(TranslationManager.translate("Administration"))

        tabs = st.tabs(tab_names)

        with tabs[0]:
            self.display_profile()

        with tabs[1]:
            self.display_preferences()

        with tabs[2]:
            self.display_bookmarks()

        with tabs[3]:
            self.display_reviews()

        with tabs[4]:
            self.display_faq()

        with tabs[5]:
            self.display_glossary()

        with tabs[6]:
            self.display_help_centre()

        with tabs[7]:
            self.display_about()

        if self.role == "admin":
            with tabs[8]:
                AdminPanel(self.conn, self.user_id).display()

    def display_profile(self):
        """Display profile details and account security settings."""

        tr = TranslationManager.translate
        st.header(tr("My Profile"))

        # Define the directory and filename used for the user's profile picture.
        # Each account receives a separate image filename based on its user ID.
        profile_dir = Path(__file__).parent.parent / "DATA" / "profiles"
        profile_dir.mkdir(parents=True, exist_ok=True)
        profile_path = profile_dir / f"user_{self.user_id}.png"

        if profile_path.exists():
            st.image(str(profile_path), width=150)

        # Allow the user to select an image from their device.
        # Only the specified image file formats are accepted by the uploader.
        uploaded_picture = st.file_uploader(tr("Upload profile picture"), type=["png", "jpg", "jpeg"])

        if uploaded_picture is not None:
            from PIL import Image

            # Convert the uploaded image to RGB so that it can be saved consistently in PNG format.
            image = Image.open(uploaded_picture).convert("RGB")

            # Resize the image to fit within the maximum permitted dimensions while preserving its aspect ratio.
            image.thumbnail((500, 500))

            image.save(profile_path, format="PNG")

            st.success(tr("Profile picture updated."))
            st.rerun()

        st.write(f"**{tr('Username')}:** {self.username}")
        st.write(f"**{tr('Email')}:** {self.email}")
        st.write(f"**{tr('Role')}:** {self.role.title()}")
        st.write(f"**{tr('Status')}:** {self.status.title()}")

        st.divider()
        st.subheader(tr("Personal Information"))

        first_name = self.profile_information.get("first_name", "")
        last_name = self.profile_information.get("last_name", "")

        if first_name and last_name:
            st.write(f"**{tr('First name')}:** {first_name}")
            st.write(f"**{tr('Last name')}:** {last_name}")
            st.caption(tr("Your registered names cannot be changed."))

        else:
            st.info(tr("Add your first and last name to complete your profile."))

            with st.form("profile_names_form"):
                new_first_name = st.text_input(tr("First name"))
                new_last_name = st.text_input(tr("Last name"))
                save_names = st.form_submit_button(tr("Save personal information"))

            if save_names:
                first = new_first_name.strip()
                last = new_last_name.strip()

                if not first or not last:
                    st.error(tr("Please complete both fields."))

                # Limit the length of each name to prevent excessively long input.
                elif len(first) > 100 or len(last) > 100:
                    st.error(tr("Names cannot exceed 100 characters."))

                else:
                    ProfileInformationManager.save(self.conn, self.user_id, {"first_name": first, "last_name": last})
                    st.success(tr("Your personal information has been saved."))
                    st.rerun()

        self.display_recovery_email()
        self.display_email_update()
        self.display_password_update()

    def display_recovery_email(self):
        """Display recovery-email registration and verification controls."""

        tr = TranslationManager.translate
        st.divider()
        st.subheader(tr("Recovery Email"))

        recovery_email = self.profile_information.get("recovery_email", "")
        recovery_verified = self.profile_information.get("recovery_email_verified", False)

        # Display a different message depending on whether the recovery email exists and whether its verification has been completed.
        if recovery_email and recovery_verified:
            st.write(f"**{tr('Verified recovery email')}:** {recovery_email}")

        elif recovery_email:
            st.warning(tr("Your recovery email has not been verified."))
            st.write(f"**{tr('Recovery email')}:** {recovery_email}")

        else:
            st.info(tr("Add a recovery email to help recover access to your account."))

        # Initialise the pending recovery-email request if necessary.
        # This information is retained in session state between page reruns.
        if "pending_recovery_email" not in st.session_state:
            st.session_state["pending_recovery_email"] = None

        pending_recovery = st.session_state["pending_recovery_email"]

        # Check that a pending recovery-email request belongs to the currently authenticated user.
        if pending_recovery and pending_recovery["user_id"] != self.user_id:
            st.session_state["pending_recovery_email"] = None

            self.otp_manager.clear_otp("recovery_email")
            pending_recovery = None

        if pending_recovery is None:
            with st.form("recovery_email_form"):
                new_recovery_email = st.text_input(tr("New recovery email"), value=recovery_email)
                request_recovery_otp = st.form_submit_button(tr("Verify recovery email"))

            if request_recovery_otp:
                new_address = new_recovery_email.strip()

                # Validate the email format before generating a verification code.
                if not ProfileInformationManager.valid_email(new_address):
                    st.error(tr("Enter a valid email address."))

                # Prevent the primary account email from also being used as the recovery email.
                elif new_address.lower() == self.email.lower():
                    st.error(tr("Your recovery email must be different from your primary email."))

                else:
                    code = self.otp_manager.create_otp("recovery_email")

                    if code is None:
                        # Inform the user if the resend cooldown has not expired.
                        st.warning(tr("Please wait") + f" {self.otp_manager.resend_remaining('recovery_email')} " + tr("seconds before requesting another code."))

                    else:
                        sent, message = self.email_service.send_recovery_otp(new_address, code)

                        if sent:
                            # Retain the pending address and account ID.
                            # The recovery email is not saved as verified yet.
                            st.session_state["pending_recovery_email"] = {"user_id": self.user_id, "email": new_address}
                            st.success(tr("A verification code has been sent to your new recovery email."))
                            st.rerun()

                        else:
                            # Invalidate the generated code if email delivery fails.
                            self.otp_manager.clear_otp("recovery_email")
                            st.error(tr(message))

        else:
            st.info(tr("Enter the verification code sent to:") + f" {pending_recovery['email']}")
            recovery_code = st.text_input(tr("Recovery email verification code"), max_chars=6, key="recovery_email_otp")

            if st.button(tr("Confirm recovery email"), key="confirm_recovery_email"):
                # Verify the code entered by the user.
                valid, message = self.otp_manager.verify_otp("recovery_email", recovery_code)

                if valid:
                    ProfileInformationManager.save(self.conn, self.user_id, {"recovery_email": pending_recovery["email"], "recovery_email_verified": True})

                    # Remove the pending request after successful verification.
                    st.session_state["pending_recovery_email"] = None
                    st.success(tr("Your recovery email has been verified and saved."))
                    st.rerun()

                else:
                    st.error(tr(message))

            if st.button(tr("Resend recovery verification code"), key="resend_recovery_email"):
                code = self.otp_manager.create_otp("recovery_email")

                if code is None:
                    st.warning(tr("Please wait") + f" {self.otp_manager.resend_remaining('recovery_email')} " + tr("seconds."))

                else:
                    # Send the replacement code to the pending recovery address.
                    sent, message = self.email_service.send_recovery_otp(pending_recovery["email"], code)

                    if sent:
                        st.success(tr("A new verification code has been sent."))

                    else:
                        self.otp_manager.clear_otp("recovery_email")
                        st.error(tr(message))

            if st.button(tr("Cancel recovery email change"), key="cancel_recovery_email"):
                # Cancel the pending request and invalidate its OTP.
                self.otp_manager.clear_otp("recovery_email")
                st.session_state["pending_recovery_email"] = None
                st.rerun()

    def display_email_update(self):
        """Allow the user to update their primary email address."""

        tr = TranslationManager.translate
        st.divider()

        # Use a form to collect the replacement primary email address.
        with st.form("email_update"):
            new_email = st.text_input(tr("Change email"), value=self.email)
            submitted = st.form_submit_button(tr("Save email"))

            if submitted:
                # Validate the email format before accessing the database.
                if not ProfileInformationManager.valid_email(new_email):
                    st.error(tr("Enter a valid email address."))

                else:
                    # Check whether another account already uses this email.
                    # The current user's own record is excluded from the search.
                    existing = self.conn.execute("SELECT user_id FROM users WHERE email = ? COLLATE NOCASE AND user_id != ?", (new_email.strip(), self.user_id)).fetchone()

                    if existing:
                        st.error(tr("Email already registered."))

                    else:
                        self.conn.execute("UPDATE users SET email = ? WHERE user_id = ?", (new_email.strip(), self.user_id))
                        self.conn.commit()

                        st.success(tr("Email updated."))
                        st.rerun()

    def display_password_update(self):
        """Handle password changes with email verification."""

        tr = TranslationManager.translate
        st.divider()

        if "show_password_form" not in st.session_state:
            st.session_state["show_password_form"] = False

        if st.button(tr("Change password")):
            # Toggle the password form when the user presses the button.
            if st.session_state["show_password_form"]:
                st.session_state["show_password_form"] = False

                # If a password change is pending, cancel it and invalidate its OTP before closing the form.
                if "pending_profile_password_change" in st.session_state:
                    self.otp_manager.clear_otp("profile_password_change")
                    del st.session_state["pending_profile_password_change"]

            else:
                st.session_state["show_password_form"] = True

            st.rerun()

        if not st.session_state["show_password_form"]:
            return

        if "pending_profile_password_change" in st.session_state:
            pending = st.session_state["pending_profile_password_change"]

            st.info(tr("Enter the verification code sent to your registered email."))
            st.caption(self.email)
            verification_code = st.text_input(tr("Email verification code"), max_chars=6, key="profile_password_otp")

            if st.button(tr("Verify and update password"), key="verify_profile_password"):
                # Ensure the pending password-change request belongs to this account.
                if pending["user_id"] != self.user_id:
                    self.otp_manager.clear_otp("profile_password_change")
                    del st.session_state["pending_profile_password_change"]
                    st.error(tr("Password change request is invalid."))

                else:
                    valid, message = self.otp_manager.verify_otp("profile_password_change", verification_code)

                    if valid:
                        # Update the database with the previously generated bcrypt hash.
                        self.conn.execute("UPDATE users SET password_hash = ? WHERE user_id = ?", (pending["password_hash"], self.user_id))
                        self.conn.commit()

                        # Remove the pending request and close the password form.
                        del st.session_state["pending_profile_password_change"]
                        st.session_state["show_password_form"] = False

                        st.success(tr("Your password has been updated successfully."))
                        st.rerun()

                    else:
                        st.error(tr(message))

            if st.button(tr("Resend verification code"), key="resend_profile_password"):
                # Generate a replacement OTP for the pending password change.
                code = self.otp_manager.create_otp("profile_password_change")

                if code is None:
                    st.warning(tr("Please wait") + f" {self.otp_manager.resend_remaining('profile_password_change')} " + tr("seconds before requesting another code."))

                else:
                    # Send the replacement OTP to the account's registered email.
                    sent, message = self.email_service.send_otp(pending["email"], code)

                    if sent:
                        st.success(tr("A new verification code has been sent."))

                    else:
                        self.otp_manager.clear_otp("profile_password_change")
                        st.error(tr(message))

        else:
            # Collect the current password and the proposed replacement password.
            current_password = st.text_input(tr("Current password"), type="password", key="profile_current_password")
            new_password = st.text_input(tr("New password"), type="password", key="profile_new_password")

            # Display the password strength indicator as the new password is entered.
            ProfileInformationManager.show_password_strength(new_password)

            confirm_password = st.text_input(tr("Confirm new password"), type="password", key="profile_confirm_password")

            if st.button(tr("Send verification code"), key="send_profile_password_otp"):
                # Require all three password fields to be completed.
                if not current_password or not new_password or not confirm_password:
                    st.error(tr("Please complete all password fields."))

                # Ensure the confirmation matches the proposed new password.
                elif new_password != confirm_password:
                    st.error(tr("New passwords do not match."))

                else:
                    stored_hash = self.password_hash.encode("utf-8") if isinstance(self.password_hash, str) else self.password_hash

                    try:
                        # Verify the current password against its stored bcrypt hash.
                        current_password_valid = bcrypt.checkpw(current_password.encode("utf-8"), stored_hash)

                    except (ValueError, TypeError):
                        # Treat malformed hashes or invalid input as failed verification.
                        current_password_valid = False

                    if not current_password_valid:
                        st.error(tr("Current password is incorrect."))

                    # Prevent the user from selecting the same password again.
                    elif new_password == current_password:
                        st.error(tr("Your new password must be different."))

                    # Enforce the minimum password length.
                    elif len(new_password) < 8:
                        st.error(tr("Password must contain at least 8 characters."))

                    # bcrypt only supports passwords up to 72 UTF-8 bytes.
                    elif len(new_password.encode("utf-8")) > 72:
                        st.error(tr("Password cannot exceed 72 UTF-8 bytes."))

                    # Require at least one uppercase character.
                    elif not re.search(r"[A-Z]", new_password):
                        st.error(tr("Password must contain an uppercase letter."))

                    # Require at least one numerical digit.
                    elif not re.search(r"\d", new_password):
                        st.error(tr("Password must contain a number."))

                    # Require at least one special character.
                    elif not re.search(r"[^A-Za-z0-9]", new_password):
                        st.error(tr("Password must contain a special character."))

                    else:
                        code = self.otp_manager.create_otp("profile_password_change")

                        if code is None:
                            st.warning(tr("Please wait before requesting another code."))

                        else:
                            sent, message = self.email_service.send_otp(self.email, code)

                            if sent:
                                # Hash the new password using bcrypt before storing it in session state. 
                                # The plaintext password is not retained in the pending request.
                                new_hash = bcrypt.hashpw(new_password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")

                                # Store the pending request with its account ID, email address and already-hashed replacement password.
                                st.session_state["pending_profile_password_change"] = {"user_id": self.user_id, "email": self.email, "password_hash": new_hash}

                                st.success(tr("Verification code sent to your email."))
                                st.rerun()

                            else:
                                # Invalidate the OTP if the email could not be sent.
                                self.otp_manager.clear_otp("profile_password_change")
                                st.error(tr(message))

    def display_preferences(self):
        """Display and save the user's application preferences."""

        tr = TranslationManager.translate
        st.header(tr("Personalise PULSE"))

        # Retrieve the user's saved language, magnitude threshold, preferred regions and additional filter settings.
        preferences = self.conn.execute("SELECT preferred_language, minimum_magnitude, preferred_regions, filters_json FROM user_preferences WHERE user_id = ?", (self.user_id,)).fetchone()

        # Apply defaults if the user has not saved preferences yet.
        language = preferences[0] if preferences else "English"
        minimum = preferences[1] if preferences else 0.0

        try:
            # Convert the stored region list from JSON into a Python list.
            regions = json.loads(preferences[2] or "[]") if preferences else []

        except (ValueError, TypeError):
            regions = []

        try:
            filters = json.loads(preferences[3] or "{}") if preferences else {}

        except (ValueError, TypeError):
            filters = {}

        language_options = ["English", "French"]

        selected_language = st.selectbox(tr("Application language"), language_options, index=language_options.index(language) if language in language_options else 0)
        selected_minimum = st.slider(tr("Minimum earthquake magnitude"), 0.0, 9.0, float(minimum), 0.5)
        selected_regions = st.text_input(tr("Preferred regions"), ", ".join(regions))

        if st.button(tr("Save preferences")):
            # Convert the comma-separated region input into a clean list.
            # Empty entries are excluded and surrounding whitespace is removed.
            region_list = [item.strip() for item in selected_regions.split(",") if item.strip()]

            # Save the updated preferences while retaining the existing theme.
            self.session.save_preferences(self.conn, self.user_id, selected_language, selected_minimum, region_list, filters.get("theme", "Light"))

            st.success(tr("Preferences saved successfully."))
            st.rerun()

    def display_bookmarks(self):
        """Display the user's saved earthquake bookmarks."""

        tr = TranslationManager.translate
        st.header(tr("My Bookmarks"))

        # Retrieve only the bookmarks belonging to the authenticated user.
        # The newest saved bookmarks are displayed first.
        bookmarks = pd.read_sql_query("SELECT earthquake_id, saved_at FROM bookmarks WHERE user_id = ? ORDER BY saved_at DESC", self.conn, params=(self.user_id,))

        if bookmarks.empty:
            st.info(tr("You have no saved bookmarks."))

        else:
            st.dataframe(bookmarks, use_container_width=True, hide_index=True)

            # Allow the user to select one of their bookmarks for removal.
            selected = st.selectbox(tr("Select bookmark to remove"), bookmarks["earthquake_id"].tolist())

            if st.button(tr("Remove bookmark")):
                # Delete only the selected bookmark belonging to this user.
                # This prevents removal of another user's saved bookmark.
                self.conn.execute("DELETE FROM bookmarks WHERE user_id = ? AND earthquake_id = ?", (self.user_id, selected))
                self.conn.commit()

                st.success(tr("Bookmark removed."))
                st.rerun()

    def display_reviews(self):
        """Display, filter, publish and moderate community reviews."""

        tr = TranslationManager.translate
        st.header(tr("Community Reviews"))

        # Calculate the average rating and total number of public reviews.
        # Only entries categorised as reviews with a valid rating are included.
        average = self.conn.execute("""
            SELECT AVG(rating), COUNT(*)
            FROM feedback
            WHERE category = 'review' AND rating IS NOT NULL
        """).fetchone()

        col1, col2 = st.columns(2)

        with col1:
            st.metric(tr("Average rating"), f"{average[0]:.1f}/5" if average[0] is not None else "N/A")

        with col2:
            st.metric(tr("Total ratings"), average[1])

        st.divider()
        st.subheader(tr("Share your experience"))

        # Collect a rating and written review from the current user.
        with st.form("public_review"):
            rating = st.slider(tr("Your rating"), 1, 5, 5)
            message = st.text_area(tr("Write a public review"))
            submitted = st.form_submit_button(tr("Publish review"))

            if submitted:
                # Reject empty reviews so that published entries contain feedback.
                if not message.strip():
                    st.error(tr("Please write a review."))

                else:
                    # Store the review using its own feedback category.
                    # The rating and message are linked to the authenticated user.
                    self.conn.execute("INSERT INTO feedback (user_id, category, rating, message) VALUES (?, 'review', ?, ?)", (self.user_id, rating, message.strip()))
                    self.conn.commit()

                    st.success(tr("Your review was submitted."))
                    st.rerun()

        st.divider()
        st.subheader(tr("What the community thinks"))

        # Retrieve public reviews together with the usernames of their authors.
        # LEFT JOIN ensures reviews remain available even if a user record is no longer present.
        reviews = pd.read_sql_query("""
            SELECT f.feedback_id, f.user_id, u.username, f.rating, f.message, f.submitted_at
            FROM feedback f
            LEFT JOIN users u ON f.user_id = u.user_id
            WHERE f.category = 'review' AND f.rating IS NOT NULL
        """, self.conn)

        if reviews.empty:
            st.info(tr("No community reviews have been submitted yet."))
            return

        # Provide a search field and filters for narrowing down public reviews.
        search_query = st.text_input(tr("Search reviews"), placeholder=tr("Search by username or review content..."), key="review_search")

        # Allow users to filter reviews by rating.
        # All five ratings are selected by default.
        selected_ratings = st.multiselect(tr("Filter by rating"), options=[1, 2, 3, 4, 5], default=[1, 2, 3, 4, 5], format_func=lambda value: f"{'⭐' * value} ({value}/5)", key="review_rating_filter")

        # Allow users to choose how reviews should be ordered.
        sort_option = st.selectbox(tr("Sort reviews by"), [tr("Newest first"), tr("Oldest first"), tr("Highest rating first"), tr("Lowest rating first")], key="review_sort_option")

        # Reset the review filters to their original values.
        if st.button(tr("Reset filters"), key="reset_review_filters"):
            st.session_state["review_search"] = ""
            st.session_state["review_rating_filter"] = [1, 2, 3, 4, 5]
            st.session_state["review_sort_option"] = tr("Newest first")
            st.rerun()

        filtered_reviews = reviews.copy()

        if search_query.strip():
            # Search both usernames and review messages without case sensitivity.
            # regex=False treats the input as literal text rather than a pattern.
            search_text = search_query.strip()

            username_matches = filtered_reviews["username"].fillna("PULSE user").astype(str).str.contains(search_text, case=False, regex=False)
            message_matches = filtered_reviews["message"].fillna("").astype(str).str.contains(search_text, case=False, regex=False)

            # Keep reviews matching either the username or the review content.
            filtered_reviews = filtered_reviews[username_matches | message_matches]

        # Keep only reviews whose ratings are included in the selected filter.
        filtered_reviews = filtered_reviews[filtered_reviews["rating"].isin(selected_ratings)]

        # Apply the selected sorting method.
        if sort_option == tr("Newest first"):
            filtered_reviews = filtered_reviews.sort_values("submitted_at", ascending=False)

        elif sort_option == tr("Oldest first"):
            filtered_reviews = filtered_reviews.sort_values("submitted_at", ascending=True)

        elif sort_option == tr("Highest rating first"):
            filtered_reviews = filtered_reviews.sort_values(["rating", "submitted_at"], ascending=[False, False])

        elif sort_option == tr("Lowest rating first"):
            filtered_reviews = filtered_reviews.sort_values(["rating", "submitted_at"], ascending=[True, False])

        st.caption(tr(f"Showing {len(filtered_reviews)} of {len(reviews)} reviews"))
        st.divider()

        if filtered_reviews.empty:
            st.info(tr("No reviews match your search or selected filters."))
            return

        for _, review in filtered_reviews.iterrows():
            feedback_id = int(review["feedback_id"])

            # Determine whether the current user owns the review and whether the current account has administrator privileges.
            is_admin = self.role == "admin"
            is_owner = review["user_id"] == self.user_id

            with st.container(border=True):
                st.write(f"**{review['username'] or 'PULSE user'}**")
                st.write("⭐" * int(review["rating"]))
                st.write(review["message"])
                st.caption(str(review["submitted_at"]))

                # Adminis who own a review receive separate controls for deleting their own review and moderating public reviews.
                action_columns = st.columns(2 if is_admin and is_owner else 1)

                if is_owner:
                    with action_columns[0]:
                        if st.button(tr("Delete review"), key=f"delete_review_{feedback_id}"):
                            st.session_state["pending_review_action"] = {"feedback_id": feedback_id, "action": "delete"}
                            st.rerun()

                if is_admin:
                    admin_column = action_columns[1] if is_owner else action_columns[0]

                    with admin_column:
                        if st.button(tr("Remove review"), key=f"remove_review_{feedback_id}"):
                            st.session_state["pending_review_action"] = {"feedback_id": feedback_id, "action": "remove"}
                            st.rerun()

            # Check whether the current review has a pending deletion or removal.
            pending_action = st.session_state.get("pending_review_action")

            if pending_action and pending_action["feedback_id"] == feedback_id:
                action = pending_action["action"]

                # Use different confirmation messages depending on the action.
                confirmation_text = "Are you sure you want to remove this review?" if action == "remove" else "Are you sure you want to delete your review?"
                st.warning(tr(confirmation_text))

                confirm_col, cancel_col = st.columns(2)

                with confirm_col:
                    confirm_label = "Confirm removal" if action == "remove" else "Confirm deletion"

                    if st.button(tr(confirm_label), key=f"confirm_review_{feedback_id}_{action}"):

                        # Administrator removal is allowed only when the current account has the administrator role.
                        if action == "remove" and self.role == "admin":
                            self.conn.execute("DELETE FROM feedback WHERE feedback_id = ? AND category = 'review'", (feedback_id,))

                        # A normal user can delete only their own review.
                        # The user ID and feedback category are both checked.
                        elif action == "delete" and is_owner:
                            self.conn.execute("DELETE FROM feedback WHERE feedback_id = ? AND user_id = ? AND category = 'review'", (feedback_id, self.user_id))

                        else:
                            st.error(tr("You are not authorised to perform this action."))
                            st.stop()

                        self.conn.commit()
                        del st.session_state["pending_review_action"]

                        st.success(tr("Review removed successfully." if action == "remove" else "Your review has been deleted."))
                        st.rerun()

                with cancel_col:
                    if st.button(tr("Cancel"), key=f"cancel_review_{feedback_id}_{action}"):
                        # Discard the pending action without changing the database.
                        del st.session_state["pending_review_action"]
                        st.rerun()

    def display_faq(self):
        """Display searchable frequently asked questions."""

        tr = TranslationManager.translate
        st.header(tr("Frequently Asked Questions"))

        # Store FAQ content in a dictionary organised by category.
        # Each category contains questions and their corresponding explanations.
        faq_data = {
            "About PULSE": [
                {
                    "question": "What is PULSE and who can use it?",
                    "answer": """
PULSE is an earthquake monitoring and information platform designed
to help users explore, understand and monitor seismic activity around
the world.

PULSE is designed for anyone interested in earthquake activity
and seismic information.

This includes students, researchers, educators and members of
the public who want to explore earthquake records, understand
seismic trends or learn more about earthquake activity.

No specialist knowledge of seismology is required to use the
main features of the platform.
"""
                }
            ],
            "Earthquake Data": [
                {
                    "question": "Where does PULSE obtain its earthquake data?",
                    "answer": """
PULSE retrieves earthquake information from the United States
Geological Survey (USGS), a scientific organisation that
monitors and provides information about earthquakes worldwide.

The USGS provides earthquake records containing information
such as magnitude, geographical coordinates, depth, location,
event time and other available event details.

You can consult the original data through the official USGS
Earthquake Hazards Program:

https://earthquake.usgs.gov/
"""
                }
            ],
            "Dashboard and Data Exploration": [
                {
                    "question": "How do I interpret the earthquake map?",
                    "answer": """
The earthquake map displays the geographical distribution
of recorded earthquake events.

Each plotted marker represents an earthquake location.
The map allows you to examine where events occurred and
identify areas with clusters of seismic activity.

Selecting a marker may provide additional information
about the corresponding earthquake, depending on the
map's available interactions.
"""
                }
            ],
            "Account and Security": [
                {
                    "question": "What should I do if I forget my password?",
                    "answer": """
If you forget your password:

1. Open the Forgot Password section.
2. Enter your registered primary email address.
3. Choose whether to receive the reset code at your
   primary email or recovery email.
4. Enter the verification code received.
5. Choose a new password.
6. Confirm your new password.
7. Submit the password reset form.

After a successful reset, you should be able to log in using your
new password.

The recovery option is available only if a recovery
email has been saved to your account.
"""
                },
                {
                    "question": "Why am I being asked to complete a CAPTCHA?",
                    "answer": """
CAPTCHA is a security measure designed to distinguish
genuine users from automated login attempts.

PULSE may display a visual object-identification challenge
after repeated unsuccessful login attempts.

You must select the requested objects correctly to
continue with authentication.

This helps reduce automated attempts to access user
accounts.
"""
                },
                {
                    "question": "Why has my account temporarily been locked?",
                    "answer": """
PULSE uses temporary login restrictions to help protect
accounts against repeated unsuccessful login attempts.

If too many failed attempts occur, access may be temporarily
restricted.

If this happens, wait until the lockout period expires
before trying again.

Make sure you are entering the correct username and
password. If you have forgotten your password, use
the Forgot Password feature instead.
"""
                }
            ],
            "Personalisation and Community": [
                {
                    "question": "Can I customise my PULSE experience?",
                    "answer": """
Yes. PULSE provides personalisation options through
the Account Centre.

Depending on the available settings, you can customise
preferences such as language, earthquake magnitude
thresholds, geographical regions and other display
preferences.

These settings help tailor the information presented
by the application to your interests.
"""
                },
                {
                    "question": "How can I submit feedback or suggestions?",
                    "answer": """
You can submit feedback through the feedback functionality
available in PULSE.

You may use it to share suggestions, report bugs,
provide general comments or submit reviews.

When submitting feedback, provide enough detail to
explain your experience or describe the issue.

Clear and constructive feedback helps identify areas
where PULSE can be improved.
"""
                }
            ],
            "Troubleshooting": [
                {
                    "question": "Why is the earthquake dashboard not displaying any data?",
                    "answer": """
An empty dashboard may occur for several reasons.

For example:

• The selected timeframe may not contain matching events.
• Active filters may exclude all available records.
• The earthquake data service may be temporarily unavailable.
• The application may have encountered a data-loading error.

Try changing the selected timeframe, adjusting your
filters or refreshing the application.

If the problem continues, report it through the
feedback functionality.
"""
                },
                {
                    "question": "What should I do if a feature is not working correctly?",
                    "answer": """
If you experience a problem while using PULSE:

1. Refresh the application.
2. Check that your internet connection is working.
3. Repeat the action carefully.
4. Check whether the problem continues.

If the issue persists, submit a bug report through
the feedback functionality.

Include a description of what you were doing,
what you expected to happen and what actually happened.

This information makes it easier to investigate
and resolve the issue.
"""
                }
            ]
        }

        # Provide a search field for finding relevant questions.
        query = st.text_input(tr("Search FAQs"), key="faq_search")

        for category, questions in faq_data.items():
            matching_questions = []

            for item in questions:
                # Combine the category, question and answer into one searchable string.
                searchable_text = category + " " + item["question"] + " " + item["answer"]

                # Match the query against the complete FAQ content.
                # Lowercase conversion makes the search case-insensitive.
                if query.strip().lower() in searchable_text.lower():
                    matching_questions.append(item)

            if matching_questions:
                st.subheader(tr(category))

                for item in matching_questions:
                    # Place each matching answer inside an expandable section.
                    with st.expander(tr(item["question"])):
                        st.markdown(tr(item["answer"]))

    def display_glossary(self):
        """Display definitions of earthquake-related terminology."""

        tr = TranslationManager.translate
        st.header(tr("Earthquake Data Glossary"))

        glossary = {
            "Seismic activity": "The frequency, type, and size of earthquakes and ground vibrations in a region over a given time.",
            "Seismology": "The scientific study of earthquakes and the propagation of elastic waves through the Earth.",
            "Seismic waves": "Waves of energy that travel through the Earth, produced by earthquakes or other sources of vibration.",
            "Epicentre": "The point on Earth's surface directly above the hypocentre where an earthquake originates.",
            "Hypocentre": "The underground location where an earthquake begins.",
            "Magnitude": "A single number that measures the size or strength of an earthquake -specifically the energy released at its source.",
            "Latitude": "The angular measurement of how far north or south a location is from the equator.",
            "Longitude": "The angular measurement of how far east or west a location is from the prime meridian (0° longitude), which runs through Greenwich, England.",
            "Tectonic plates": "Large sections of Earth's lithosphere that move and interact, causing geological activity such as earthquakes.",
            "Depth": "The vertical distance below Earth's surface where the earthquake originates.",
            "Tsunami": "A series of long-wavelength ocean waves caused by sudden displacement of a large volume of water, most commonly triggered by underwater earthquakes."
        }

        for term, definition in glossary.items():
            with st.expander(tr(term)):
                st.write(tr(definition))
    
    def display_help_centre(self):
        """Display guidance for using the main PULSE features."""

        tr = TranslationManager.translate
        st.header(tr("PULSE Help Centre"))
        st.write(tr("Need help using PULSE?"))

        # Organise application guidance into sections.
        help_sections = {
"Using the Dashboard": """
The Earthquake Dashboard presents an overview of recorded seismic activity through interactive maps, charts and statistical summaries.

Use the time horizon filter to explore different periods, examine the magnitude and depth distributions, and follow earthquake activity through the timelines. The written interpretations beneath the visualisations provide additional context to help you understand the displayed patterns.
""",
        "Exploring Earthquake Data": """
The Earthquake Data page allows you to examine individual earthquake records and explore the available information in more detail.

Use the search field to find specific records, apply magnitude filters to narrow your results, and sort the displayed information according to your preferred column. You can also download filtered records as a CSV file or bookmark earthquakes for future reference.
""",
        "Managing Your Account": """
The Account Centre brings together your personal information, application preferences and account-related features.

Use the Profile section to manage your account details and security settings. The Preferences section allows you to customise your language, minimum earthquake magnitude and preferred regions. You can also manage bookmarks, submit public reviews and access additional information through the FAQ and Glossary.
""",
"Reporting a Problem": """
If you encounter a problem while using PULSE, try refreshing the application and checking your internet connection or selected filters.

If the issue continues, submit an issue report below. Include a description of the problem and the steps that led to it so that it can be investigated more effectively.
"""
        }

        for heading, description in help_sections.items():
            with st.expander(tr(heading)):
                st.write(tr(description))

        # Allow users to submit technical issues to the administration team.
        st.divider()
        st.subheader(tr("Report an Issue"))
        st.write(tr("Encountered a problem? Let us know so we can investigate it."))

        with st.form("report_issue_form", clear_on_submit=True):
            issue_type = st.selectbox(
                tr("Issue category"),
                [
                    "Bug / Technical issue",
                    "Incorrect earthquake data",
                    "AI feature issue",
                    "Login / Account issue",
                    "Other"
                ]
            )
            description = st.text_area(
                tr("Describe the issue"),
                placeholder=tr("Explain what happened and what you expected...")
            )
            submitted = st.form_submit_button(tr("Submit issue report"))

        if submitted:
            if not description.strip():
                st.error(tr("Please describe the issue."))
            elif len(description.strip()) > 3000:
                st.error(tr("Your description cannot exceed 3000 characters."))
            else:
                self.conn.execute(
                    """
                    INSERT INTO feedback (user_id, category, rating, message)
                    VALUES (?, 'bug_report', NULL, ?)
                    """,
                    (self.user_id, f"{issue_type}: {description.strip()}")
                )
                self.conn.commit()
                st.success(tr("Your issue report has been submitted successfully."))

    def display_about(self):
        """Display information about PULSE and its mission."""

        tr = TranslationManager.translate
        st.header(tr("About PULSE"))

        st.write(tr("""
        PULSE is an earthquake monitoring and data exploration
        platform that brings seismic information together in
        one accessible and interactive space. Using data from
        the United States Geological Survey (USGS), it helps
        users explore and understand earthquake activity worldwide.
        """))

        st.subheader(tr("What We Offer"))

        offers = [
            "Interactive earthquake maps and visualisations.",
            "Access to earthquake records and data analysis.",
            "Personalised preferences and saved bookmarks.",
            "Community reviews and feedback."
        ]

        for offer in offers:
            st.markdown(f"- {tr(offer)}")

        st.subheader(tr("Our Mission"))
        st.write(tr("""
        Our mission is to make seismic information more
        accessible and easier to understand, encouraging
        curiosity, knowledge and awareness of earthquake activity.
        """))

        st.subheader(tr("A Little About Us"))
        st.write(tr("""
        Built with curiosity and a passion for technology,
        PULSE brings data and discovery together. We believe
        that understanding our planet begins with making
        information easier to explore.
        """))

        st.markdown("**Bringing Earthquake Data into Focus.**")


class AdminPanel:
    """Manage administrative views for users, activity and security."""

    def __init__(self, conn, user_id):
        self.conn = conn
        self.user_id = user_id

        self.tr = TranslationManager.translate

    
    def display(self):
        """Display the administration panel and its five sections."""

        tr = self.tr
        st.header(tr("Administration Panel"))
        st.divider()

        # Divide administrative functionality into five separate sections.
        admin_tabs = st.tabs([
            tr("Overview"),
            tr("Users"),
            tr("Activity"),
            tr("Security"),
            tr("Reported Issues")
        ])

        with admin_tabs[0]:
            self.display_overview()

        with admin_tabs[1]:
            self.display_users()

        with admin_tabs[2]:
            self.display_activity()

        with admin_tabs[3]:
            self.display_security()

        with admin_tabs[4]:
            self.display_issues()

    def display_overview(self):
        """Display account totals and public review rating statistics."""

        tr = self.tr
        st.subheader(tr("System Overview"))

        total_users = self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]

        active_accounts = self.conn.execute("SELECT COUNT(*) FROM users WHERE account_status = 'active'").fetchone()[0]

        total_admins = self.conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND account_status = 'active'").fetchone()[0]

        # Retrieve the highest, lowest and average public review ratings, together with the total number of rated reviews.
        review_stats = self.conn.execute("""
            SELECT MAX(rating), MIN(rating), AVG(rating), COUNT(*)
            FROM feedback
            WHERE category = 'review' AND rating IS NOT NULL
        """).fetchone()

        highest_review, lowest_review, average_review = review_stats[:3]

        columns = st.columns(3)

        with columns[0]:
            st.metric("👥 " + tr("Registered users"), total_users)

        with columns[1]:
            st.metric(tr("Active accounts"), active_accounts)

        with columns[2]:
            st.metric(tr("Active administrators"), total_admins)

        st.divider()
        st.subheader(tr("Review Ratings"))

        # Display public review rating statistics in three columns.
        columns = st.columns(3)

        with columns[0]:
            st.metric(tr("Highest rating"), f"{highest_review:g}/5" if highest_review is not None else "N/A")

        with columns[1]:
            st.metric(tr("Lowest rating"), f"{lowest_review:g}/5" if lowest_review is not None else "N/A")

        with columns[2]:
            st.metric(tr("Average rating"), f"{average_review:.2f}/5" if average_review is not None else "N/A")

    def display_users(self):
        """Display registered accounts and allow administrators to update them."""

        tr = self.tr
        st.subheader(tr("Registered accounts"))

        # Retrieve account information for administrative inspection.
        # Password hashes are excluded because they are not needed in this view.
        users = pd.read_sql_query("""
            SELECT user_id, username, email, role, account_status, created_at
            FROM users
            ORDER BY created_at DESC
        """, self.conn)

        st.dataframe(users, use_container_width=True, hide_index=True)
        st.divider()
        st.subheader(tr("Manage accounts"))

        if users.empty:
            st.info(tr("No registered accounts found."))
            return

        # Allow the admins to select an account using its user ID.
        # format_func displays the corresponding username instead of the ID.
        selected_user_id = st.selectbox(tr("Select account"), users["user_id"].tolist(), format_func=lambda value: users.loc[users["user_id"] == value, "username"].iloc[0])

        # Retrieve the selected account's current role and status.
        selected_account = self.conn.execute("SELECT username, role, account_status FROM users WHERE user_id = ?", (selected_user_id,)).fetchone()

        if not selected_account:
            return

        selected_username, current_role, current_status = selected_account

        # Provide the two permitted roles and account statuses.
        new_role = st.selectbox(tr("Role"), ["user", "admin"], index=["user", "admin"].index(current_role) if current_role in ["user", "admin"] else 0)
        new_status = st.selectbox(tr("Account status"), ["active", "inactive"], index=["active", "inactive"].index(current_status) if current_status in ["active", "inactive"] else 0)

        if st.button(tr("Update account")):
            # Prevent the currently authenticated administrator from removing their own administrative privileges or deactivating their own account through this interface.
            if selected_user_id == self.user_id and (new_role != "admin" or new_status != "active"):
                st.error(tr("You cannot demote or deactivate your own admin account."))

            else:
                # Update the selected account's role and account status.
                self.conn.execute("UPDATE users SET role = ?, account_status = ? WHERE user_id = ?", (new_role, new_status, selected_user_id))
                self.conn.commit()

                st.success(tr("Account updated."))
                st.rerun()

    def display_activity(self):
        """Display recorded user activity."""

        tr = self.tr
        st.subheader(tr("User Activity Logs"))

        # Retrieve recorded activity entries in reverse chronological order; this allows admins to inspect the most recent activity first.
        activity = pd.read_sql_query("""
            SELECT activity_id, user_id, action, details, recorded_at
            FROM activity_logs
            ORDER BY recorded_at DESC
        """, self.conn)

        st.metric(tr("Total recorded activities"), len(activity))

        if activity.empty:
            st.info(tr("No activity records found."))

        else:
            st.dataframe(activity, use_container_width=True, hide_index=True)

    def display_security(self):
        """Display recorded security events and their hash information."""

        tr = self.tr
        st.subheader(tr("Security Logs"))

        # Retrieve security events together with their hash-chain information.
        # previous_hash and event_hash allow administrators to inspect the integrity information associated with recorded security events.
        security = pd.read_sql_query("""
            SELECT log_id, username, event, recorded_at, previous_hash, event_hash
            FROM security_logs
            ORDER BY log_id DESC
        """, self.conn)

        if security.empty:
            st.info(tr("No security records found."))

        else:
            st.dataframe(security, use_container_width=True, hide_index=True)

    def display_issues(self):
        """Allow administrators to inspect user-reported issues."""

        tr = self.tr
        st.subheader(tr("Reported Issues"))

        # Retrieve submitted issue reports with their corresponding usernames.
        issues = pd.read_sql_query("""
            SELECT
                f.feedback_id,
                u.username,
                f.message,
                f.submitted_at
            FROM feedback f
            LEFT JOIN users u ON f.user_id = u.user_id
            WHERE f.category = 'bug_report'
            ORDER BY f.submitted_at DESC
        """, self.conn)

        st.metric(tr("Total reported issues"), len(issues))

        if issues.empty:
            st.info(tr("No issues have been reported yet."))

        else:
            for _, issue in issues.iterrows():
                with st.expander(
                    f"{issue['username'] or 'PULSE user'} – "
                    f"{issue['submitted_at']}"
                ):
                    st.write(issue["message"])
                    st.caption(
                        f"{tr('Report ID')}: {issue['feedback_id']}"
                    )



if __name__ == "__main__":
    page = AccountCentrePage()

    try:
        page.run()

    finally:

        page.conn.close()