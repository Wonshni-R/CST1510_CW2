"""
Name :  Wonshni Reedoy
auth.py - Week 9: register and log in from the terminal.

Passwords are hashed with bcrypt. Users are kept in DATA/users.txt, one per line: username,hash

Run it:  python auth.py
"""

from pathlib import Path
from email.message import EmailMessage
from datetime import datetime, timezone
from dotenv import load_dotenv
load_dotenv()

import bcrypt
import csv
import secrets
import time
import re
import ssl
import hmac
import json
import os
import hashlib
import smtplib


USERS_FILE = Path(__file__).parent / "DATA" / "users.txt"

class PasswordManager:
    """Manage password validation, hashing and verification."""

    MIN_LENGTH = 8
    MAX_BYTES = 72
    ROUNDS = 12 

    @staticmethod
    def validate(password):
        """Check whether a password meets the security requirement.
        Returns a validity status and an explanatory message.
        """

        if len(password) < PasswordManager.MIN_LENGTH:
            return False, "Password must contain at least 8 characters."
        # bcrypt has a 72-byte limit; UTF-8 characters can use multiple bytes.
        if len(password.encode("utf-8")) > PasswordManager.MAX_BYTES: 
            return False, "Password must not exceed 72 UTF-8 bytes."
        if not any(char.isupper() for char in password):
            return False, "Password must contain at least one uppercase letter."
        if not any(char.isdigit() for char in password):
            return False, "Password must contain at least one number."
        if not any (not char.isalnum() for char in password):
            return False, "Password must contain at least one special character."
        
        return True, "Password accepted."

    @staticmethod
    def hash_password(password):
        """Generate a secure bcrypt hash using a random salt."""

        # A random salt prevents identical passwords from producing identical hashes.
        salt = bcrypt.gensalt(rounds=PasswordManager.ROUNDS)
        return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

    @staticmethod
    def verify_password(password, hashed):
        """Verify a password against its stored bcrypt hash."""

        try:
            return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
        except (ValueError, TypeError):
            return False


class UserRepository:
    """Handle local user account storage."""

    def __init__(self, path=USERS_FILE):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def read_users(self):
        """Retrieve a user's stored password hash, if the user exists."""

        if not self.path.exists():
            return []
        with self.path.open("r", newline="", encoding="utf-8") as file:
            return list(csv.reader(file))

    @staticmethod
    def _normalise(row):
        """Convert older account records to the current four-field format."""

        if len(row) >= 4:
            return row[:4]
        if len(row) == 3:   
            return [row[0], row[1], row[2], "user"]
        if len(row) == 2: 
            # Legacy records contain only a username and password-hash.
            # Missing email and role fields are supplied to preserve compatibility.
            return [row[0], "", row[1], "user"]
        
        return None

    def find_by_username(self, username):
        """Find an account using its username."""

        target = username.strip().casefold()
 
        for row in self.read_users():
            # Case-insensitive matching prevents duplicate accounts caused by letter casing.
            if row and row[0].strip().casefold() == target:  
                return self._normalise(row)
            
        return None
    
    def find_by_email(self, email):
        """Find an account using its email address."""

        target = email.strip().casefold()
        for row in self.read_users():
            if len(row) >= 4 and row[1].casefold() == target:
                return self._normalise(row)
            
        return None
    
    def find_user(self, username):
        """Retrieve a user's stored password hash."""

        row = self.find_by_username(username)
        return row[2] if row else None
    
    def find_email(self, username):
        """Retrieve the email address associated with a username."""

        row = self.find_by_username(username)
        return row[1] if row else None
    
    def find_username_by_email(self, email):
        """Retrieve the username associated with an email address."""

        row = self.find_by_email(email)
        return row[0] if row else None
    
    def add_user(self, username, email, password_hash, role="user"):
        """Save a new user account."""

        with self.path.open("a", newline="", encoding="utf-8") as file:
            csv.writer(file).writerow(
                [username, email, password_hash, role, ""]
            )
    
    def update_field(self, username, field_index, value):
        """Update a specific field in an existing user record."""

        # Restrict updates to email, password hash and role; never overwrite the username.
        if field_index not in (1, 2, 3, 4):
            return False
    
        rows = self.read_users()
        updated = False
    
        for index, row in enumerate(rows):
            if row and row[0].casefold() == username.strip().casefold():
                # Normalise before updating so older records use the current field positions.
                rows[index] = self._normalise(row)
                rows[index][field_index] = value
                updated = True
                break
    
        if updated:
            with self.path.open("w", newline="", encoding="utf-8") as file:
                # Rewrite the file only after finding and updating the requested account.
                csv.writer(file).writerows(rows)
        return updated
    
    def update_password(self, username, new_hash):
        """Replace a user's stored password hash."""

        return self.update_field(username, 2, new_hash)
    
    def user_exists(self, username):
        """Check whether a username is already registered."""

        return self.find_by_username(username) is not None


class OTPManager:
    """Generate and verify purpose-specific, short-lived OTP codes."""

    EXPIRY_SECONDS = 120
    MAX_ATTEMPTS = 5
    RESEND_WAIT = 30

    def __init__(self):
        self.pending = {}
        self.secret = secrets.token_bytes(32)
        self.last_sent = {}

    def generate(self, identity, purpose):
        """Generate a six-digit OTP for a specific identity and purpose."""

        identity = identity.strip().casefold()
        key = (identity, purpose)
        now = time.time()

        # Separate keys prevent codes issued for different purposes from being mixed up.
        if now - self.last_sent.get(key, 0) < self.RESEND_WAIT:
            raise ValueError("Please wait before requesting another code.")

        code = f"{secrets.randbelow(1_000_000):06d}"

        # Store an HMAC digest instead of the actual OTP to reduce exposure if records are accessed.
        digest = hmac.new(
            self.secret,
            f"{identity}:{purpose}:{code}".encode(),
            hashlib.sha256
        ).hexdigest()

        self.pending[key] = {
            "digest": digest,
            "expires": now + self.EXPIRY_SECONDS,
            "attempts": 0
        }
        self.last_sent[key] = now
        return code

    def verify(self, identity, purpose, code):
        """Validate an OTP and enforce expiry and attempt limits."""

        identity = identity.strip().casefold()
        key = (identity, purpose)
        record = self.pending.get(key)

        if not record:
            return False
        if time.time() >= record["expires"]:
            self.pending.pop(key, None)
            return False

        candidate = hmac.new(
            self.secret,
            f"{identity}:{purpose}:{str(code).strip()}".encode(),
            hashlib.sha256
        ).hexdigest()

        # Constant-time comparison helps prevent timing-based attacks.
        if hmac.compare_digest(candidate, record["digest"]):
            self.pending.pop(key, None)
            return True

        record["attempts"] += 1
        if record["attempts"] >= self.MAX_ATTEMPTS:
            # Invalidate the code after repeated incorrect guesses.
            self.pending.pop(key, None)
        return False

    def cancel(self, identity, purpose):
        """Invalidate a pending OTP."""
        self.pending.pop((identity.strip().casefold(), purpose), None)


class EmailService:
    """Send verification emails through a configured SMTP server."""

    def __init__(self):
        # Load credentials from environment variables rather than exposing them in source code.
        self.host = os.getenv("SMTP_HOST")
        self.port = int(os.getenv("SMTP_PORT", "587"))
        self.sender = os.getenv("EMAIL_ADDRESS")
        self.password = os.getenv("EMAIL_PASSWORD")

    def send_otp(self, recipient, code, purpose):
        """Send an OTP email and report whether delivery succeeded."""

        if not all((self.host, self.sender, self.password)):
            return False, "Email delivery is not configured."

        subject = (
            "Password reset" if purpose == "reset"
            else "Email verification" if purpose == "email_verify"
            else "Login verification"
        )
        message = EmailMessage()
        message["Subject"] = f"{subject} - Earthquake Monitor"
        message["From"] = self.sender
        message["To"] = recipient
        message.set_content(
            f"Your Earthquake Monitor {subject.lower()} code is: {code}\n\n"
            "\nThis code expires in 2 minutes and can only be used once."
            "\nIf you did not request it, please disregard this email."
            "\n\nRegards, \n"
            "Earthquake Monitor Security Team.\n"
        )

        try:
            with smtplib.SMTP(self.host, self.port, timeout=15) as server:
                # Encrypt the SMTP connection before sending credentials or OTPs.
                server.starttls(context=ssl.create_default_context())
                server.login(self.sender, self.password)
                server.send_message(message)

            return True, "Verification email sent."
        
        except (OSError, smtplib.SMTPException):
            # Handle connection and SMTP failures without exposing server details.
            return False, "Unable to send the verification email."


class LoginAttemptTracker:
    """Track failed logins and apply temporary account lockouts."""

    CAPTCHA_THRESHOLD = 2
    MAX_FAILURES = 3
    LOCKOUT_DURATION = 300

    def __init__(self):
        self.attempts = {}

    def get_record(self, username):
        """Retrieve or create a user's login attempt record."""

        return self.attempts.setdefault(username, {"failures":0, "locked_until":0})
    
    def remaining_lockout(self, username):
        """Return the remaining lockout time in seconds."""

        record = self.get_record(username)
        remaining = record["locked_until"] - time.time()

        if remaining <= 0 and record["locked_until"]:
            #Remove expired lockout records so the account can start fresh.
            self.attempts.pop(username, None)
            return 0
        
        return max(0, int(remaining) +1)
    
    def is_locked(self, username):
        """Check whether an account is temporarily locked."""

        return self.remaining_lockout(username) > 0
    
    def needs_captcha(self, username):
        """Check whether another login attempt requires captcha."""

        if self.is_locked(username):
            return False
        
        return (self.get_record(username)["failures"] >= self.CAPTCHA_THRESHOLD)
    
    def record_failure(self, username):
        """Record a failed login and apply a lockout when necessary."""

        record = self.get_record(username)
        record["failures"] +=1

        if record["failures"] >= self.MAX_FAILURES:
            # Temporarily block further attempts after repeated failures.
            record["locked_until"] = (time.time() + self.LOCKOUT_DURATION)

    def record_success(self, username):
        """Clear failed login attempts after successful authentication."""

        self.attempts.pop(username, None)


class CaptchaManager:
    """"Generate and verify visual object-identification challenges."""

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
        self.challenges = {}
        self.rng = secrets.SystemRandom()

    def generate(self):
        """Create a shuffled grid containing three matching objects."""

        category = self.rng.choice(list(self.OBJECTS))
        targets = self.rng.sample(self.OBJECTS[category], self.TARGET_COUNT)

        # Select distractors from other categories to make the challenge meaningful.
        distractors = [
            emoji 
            for other_category, emojis in self.OBJECTS.items() 
            if other_category != category 
            for emoji in emojis]
        
        tiles = targets + self.rng.sample(distractors, self.TILE_COUNT - self.TARGET_COUNT)

        # Shuffle the grid so target positions cannot be predicted.
        self.rng.shuffle(tiles)

        answer = {index for index, emoji in enumerate(tiles, start=1)
                  if emoji in targets}
        
        challenge_id = secrets.token_urlsafe(16)

        self.challenges[challenge_id] = (answer, time.time() + self.EXPIRY)
        return f"Select all {category}:", challenge_id, tiles
    
    def verify(self, challenge_id, selected_tiles):
        """Check the selected positions and consume the challenge."""

        # Remove the challenge immediately so the challenge cannot be submitted twice.
        challenge = self.challenges.pop(challenge_id, None)

        if challenge is None:
            return False
        
        answer, expiry=challenge
        if time.time() > expiry:
            return False

        try:
            selected = {int(position) for position in selected_tiles}
        except (TypeError, ValueError):
            return False
        return selected == answer and all(1 <= position <= 9 for position in selected)


class SecurityLogger:
    """Maintain an in-memory hash chain for security events."""

    def __init__(self):
        self.entries = []
        self.previous_hash = "0" * 64

    def log(self, event, username=""):
        """Record a security event and link it to the previous entry."""

        timestamp = datetime.now(timezone.utc).isoformat()
        payload = {
            "timestamp": timestamp,
            "event": event,
            "username": username
        }

        raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))

        # Include the previous hash so each entry is linked to the preceding event.
        digest = hashlib.sha256(
            f"{self.previous_hash}{raw}".encode()
        ).hexdigest()

        self.entries.append({
            **payload,
            "previous_hash": self.previous_hash,
            "hash": digest
        })

        self.previous_hash = digest

    def verify_chain(self):
        """Check whether the security event chain has been altered."""

        previous = "0" * 64
        for entry in self.entries:
            payload = {
                "timestamp": entry["timestamp"],
                "event": entry["event"],
                "username": entry["username"]
            }

            raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))

            # Recalculate each hash to check its integrity and connection to the previous entry.
            expected = hashlib.sha256(
                f"{previous}{raw}".encode()
            ).hexdigest()

            if entry["previous_hash"] != previous or entry["hash"] != expected:
                return False
            
            previous = entry["hash"]

        return True


class SessionManager:
    """Creates expiring session tokens for use by the website layer."""

    SESSION_SECONDS = 7200

    def __init__(self):
        self.sessions = {}

    def create(self, username, role):
        """Create a session token for an authenticated user."""

        token = secrets.token_urlsafe(32)
        self.sessions[token] = {
            "username": username,
            "role": role,
            "expires": time.time() + self.SESSION_SECONDS
        }
        # Store an expiry time so the session's validity can be checked later.
        return token

    def get(self, token):
        """Retrieve a valid session or reject an expired one."""

        session = self.sessions.get(token)

        if not session:
            return None
        
        if time.time() >= session["expires"]:
            # Remove expired sessions so their tokens cannot be reused.
            self.sessions.pop(token, None)
            return None
        
        return session.copy()

    def revoke(self, token):
        """Invalidate an active session token."""

        self.sessions.pop(token, None)


class AuthenticationManager:
    """Coordinate registration, login and account security."""

    def __init__(self):
        self.passwords = PasswordManager()
        self.users = UserRepository()
        self.captcha = CaptchaManager()
        self.attempts = LoginAttemptTracker()
        self.otp = OTPManager()
        self.email = EmailService()
        self.pending_registrations = {}
        self.logger = SecurityLogger()
        self.sessions = SessionManager()

        # Load priviledged usernames from environment variables rather than hardcoding them.
        self.admin_usernames = {
            name.strip().casefold()
            for name in os.getenv("ADMIN_USERNAMES", "").split(",")
            if name.strip()
        }

    def register(self, username, email, password):
        """Register a user after validating their details."""

        username = username.strip()
        email = email.strip().lower()

        # Validate account details before processing registration.
        if not username.isalnum() or not 3 <= len(username) <= 20:
            return False, "Enter a valid username (1-50 characters)."
        
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return False, "Please enter a valid email address."
        
        valid, message = self.passwords.validate(password)
        if not valid:
            return False, message

        # Prevent duplicate usernames and email addresses.
        if self.users.user_exists(username):
            return False, "Username already exists."
        
        if self.users.find_by_email(email):
            return False, "Email address is already registered."

        # Assign administrator privileges only to configured usernames.
        role = "admin" if username.casefold() in self.admin_usernames else "user"
        password_hash = self.passwords.hash_password(password)

        # Keep new accounts pending until their email addresses are  verified.
        code = self.otp.generate(email, "registration_email")
        sent, message = self.email.send_otp(email, code, "email_verify")

        if not sent:
            return False, message

        self.pending_registrations[email] = (
            username, email, password_hash, role
        )

        self.logger.log("registration_otp_sent", username)
        return True, "Verification code sent to your email."

    def check_password(self, username, password, captcha_id=None, captcha_answer=None):
        """Verify credentials and enforce login protection."""

        # Stop authentication immediately when the account is locked.
        if self.attempts.is_locked(username):
            remaining = self.attempts.remaining_lockout(username)
            return False, f"Account temporarily locked. Try again in {remaining} seconds."

        # Require captcha after repeated failed login attempts.
        if self.attempts.needs_captcha(username):
            if not self.captcha.verify(captcha_id, captcha_answer):
                self.attempts.record_failure(username)
                return False, "Incorrect or expired CAPTCHA."

        # Retrieve the stored hash instead of comparing plaintext passwords.
        stored_hash = self.users.find_user(username)

        if stored_hash is None or not self.passwords.verify_password(password, stored_hash):
            self.attempts.record_failure(username)
            return False, "Invalid username or password."
        
        # Clear the failed-attempt counter after successful verification.
        self.attempts.record_success(username)
        return True, "Password verified."

    def verify_registration_otp(self, email, code):
        """Complete registration after email verification."""

        email = email.strip().lower()
        pending = self.pending_registrations.get(email)

        if not pending:
            return False, "No pending registration found."

        # Only accept a valid code issued for registration verification.
        if not self.otp.verify(email, "registration_email", code):
            self.logger.log("registration_otp_failed", pending[0])
            return False, "Invalid or expired verification code."
        
        username, email, password_hash, role = pending

        self.users.add_user(username, email, password_hash, role) 

        self.pending_registrations.pop(email)

        self.logger.log("registration", username)
        return True, "Account created successfully."

    def begin_login(self, username, password,
                    captcha_id=None, captcha_answer=None):
        """Verify credentials and send a loginverification code."""

        success, message = self.check_password(
            username, password, captcha_id, captcha_answer
        )
        if not success:
            return False, message

        row = self.users.find_by_username(username)
        email = row[1]

        if not email:
            return False, "No email address is registered."

        # Generate a login-specific OTP, respecting its resend cooldown.
        try:
            code = self.otp.generate(email, "login_email")
        except ValueError as error:
            return False, str(error)
        
        sent, message = self.email.send_otp(email, code, "login")

        # Cancel the pending code if email delivery fail.
        if not sent:
            self.otp.cancel(email, "login_email")
            return False, message

        # Require email verification before creating an authenticated session.
        self.logger.log("email_2fa_code_sent", username)
        return True, "Verification code sent to your registered email."

    def verify_login_otp(self, username, code):
        """Complete login after successful email verification."""

        row = self.users.find_by_username(username)
        if not row or not row[1]:
            return False, "User account not found.", None
        email = row[1]

        # Reject incorrect, expired or previously used verification codes.
        if not self.otp.verify(email, "login_email", code):
            self.logger.log("email_2fa_failed", username)
            return False, "Invalid or expired verification code.", None

        # Create a session only after both authentication factors succeed.
        token = self.sessions.create(username, row[3])
        self.logger.log("login_success", username)
        return True, "Login successful.", token

    def display_captcha(authentication):
        """Display a 3*3 CAPTCHA and collect the selected tile numbers."""

        question, captcha_id, tiles = authentication.captcha.generate()

        print("DEBUG:", repr(tiles))
        print("NUMBER OF TILES:", len(tiles))
        print("\n" + question)

        for index, tile in enumerate(tiles, start=1):
            print(f"{index}. {tile}", end="  ")

            if index % 3 == 0:
                print()
            
        selected = input("\nEnter the matching tile numbers (e.g 1,3,7): ")

        # Invalid selections are treated as an unsuccessful captcha response.
        try:
            selected_tiles = [int(position.strip()) for position in selected.split(",")]
        except ValueError:
            selected_tiles = []
        return captcha_id, selected_tiles

    def request_password_reset(self, email):
            """Request a password reset using email verification."""

            email = email.strip().casefold()
            row = self.users.find_by_email(email)
    
            # Return the same response for unknown addresses to prevent account discovery.
            if not row:
                return True, "If the account exists, a reset email will be sent."
    
            try:
                code = self.otp.generate(email, "password_reset")
            except ValueError as error:
                return False, str(error)
    
            sent, message = self.email.send_otp(email, code, "password_reset")

            if not sent:
                self.otp.cancel(email, "password_reset")
                return False, message
            
            self.logger.log("password_reset_requested", row[0])

            return True, "If the account exists, a reset email will be sent."

    def reset_password(self, email, code, new_password):
        """Change a password after validating the reset code."""

        email = email.strip().casefold()
        valid, message = self.passwords.validate(new_password)
        if not valid:
            return False, message
    
        row = self.users.find_by_email(email)

        # Require a valid reset code before updating the stored password hash.
        if not row or not self.otp.verify(email, "password_reset", code):
            self.logger.log("password_reset_failed", row[0] if row else "")
            return False, "Invalid or expired verification code."
    
        new_hash = self.passwords.hash_password(new_password)
        if not self.users.update_password(row[0], new_hash):
            return False, "Unable to update the password."
    
        self.logger.log("password_reset_success", row[0])
        return True, "Password changed successfully."

    def has_permission(self, token, required_role="user"):
        """Check whether a session has the required access level."""

        session = self.sessions.get(token)
        if not session:
            return False
        
        # Administrators can access resources requiring either role.
        return (
            session["role"] == "admin" 
            or session["role"] == required_role
        )

    
def main():
    """Run the command-line menu for testing the authentication system."""

    authentication = AuthenticationManager()

    while True:
        print("\n1. Register\n2. Log in\n3. Forgot password\n4. Exit")
        choice = input("\nChoose an option: ").strip()

        if choice == "1":
            username = input("Create username: ").strip()
            email = input("Enter email address: ")
            password = input("Create password: ")
            success, message = authentication.register(username, email, password)
            print(message)
            
            if success:
                # Complete registration only after email verification code is accepted.
                code = input("Enter the verification code sent to your email: ").strip()
                verified, message = authentication.verify_registration_otp(
                    email, code
                )
                print(message)
            continue
            
        elif choice == "2":
            username = input("Username: ").strip()

            # Check for an active lockout before requesting the password.
            if authentication.attempts.is_locked(username):
                remaining = authentication.attempts.remaining_lockout(username)
                print(f"Account temporarily locked. Try again in {remaining} seconds.")
                continue

            password = input("Password: ")
            captcha_id = None
            captcha_answer = None

            # Display captcha only when the failed-login threshold is reached.
            if authentication.attempts.needs_captcha(username):
                captcha_id, captcha_answer = authentication.display_captcha()

            success, message = authentication.begin_login(
                username, password, captcha_id, captcha_answer
            )
            print(message)

            if success:
                code = input("Enter the verification code sent to your email: ").strip()

                verified, message, token = authentication.verify_login_otp(username, code)
                print(message)
                if verified:
                    print(f"Welcome, {username}!")

        elif choice == "3":
            email  = input("Enter your registered email address: ").strip()
            username = authentication.users.find_username_by_email(email)
            if not username:
                print("No account found with that email address.")
            success, message = authentication.request_password_reset(email)
            print(message)

            if success:
                code = input("Enter the OTP sent to your email: ").strip()
                new_password = input("Enter your new password: ")
                success, message = authentication.reset_password(
                    email, code, new_password
                )
                print(message)

        elif choice == "4":
            print("Existing authentication system.")
            break

            
        else:
            print("Invalid option. Please choose 1, 2, 3 or 4.")


if __name__ == "__main__":
    main()