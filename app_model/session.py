"""
Name :  Wonshni Reedoy
session.py - Week 11: Manage authenticated user sessions in the Streamlit application."

Run it:  python session.py
"""

import time
import json
import streamlit as st
import argostranslate.package
import argostranslate.translate

class TranslationManager:
    """Manage interface translations using the Argos Translate library."""

    @staticmethod
    @st.cache_resource(show_spinner=False)
    def install_french_model():
        """Check for and install the English-to-French translation model."""

        # Retrieve the English source language and French target language.
        source = argostranslate.translate.get_language_from_code("en")
        target = argostranslate.translate.get_language_from_code("fr")

        # Check whether the required translation model is already installed.
        if source and target and source.get_translation(target):
            return True

        # Retrieve the translation models available for installation.
        packages = argostranslate.package.get_available_packages()

        package = next((item for item in packages
            if item.from_code == "en" and item.to_code == "fr"), None)

        if package is None:
            return False

        package.install()
        return True

    @staticmethod
    @st.cache_data(ttl=86400, show_spinner=False)
    def translate_text(text, language):
        """Translate interface text into the selected language."""

        # Return the original value if the input is not valid text.
        if not isinstance(text, str) or not text.strip():
            return text

        if language == "English":
            return text

        try:
            # Ensure the required French translation model is installed.
            if not TranslationManager.install_french_model():
                return text

            return argostranslate.translate.translate(text, "en", "fr")

        except Exception:
            return text

    @classmethod
    def translate(cls, text):
        """Translate text according to the user's saved language preference."""

        # Retrieve the preferred language from the current Streamlit session.
        language = st.session_state.get("preferred_language", "English")

        # Pass the text and selected language to the translation method.
        return cls.translate_text(text, language)


class SessionManager:
    """Manage user authentication, session duration and preferences."""

    # Define the maximum session duration in seconds (2 hours).
    SESSION_DURATION = 7200

    # Store the default values used to initialise and reset session variables.
    DEFAULTS = {
        "logged_in": False,
        "username": "",
        "role": "",
        "user_id": None,
        "login_time": None,
        "preferred_language": "English",
        "theme": "Light",
        "minimum_magnitude": 0.0,
        "preferred_regions": [],
        "show_onboarding": False,
        "first_name": "",
        "last_name": ""
    }

    def init_session(self):
        """Initialise session variables and check whether the session has expired."""

        for key, value in self.DEFAULTS.items():
            if key not in st.session_state:
                st.session_state[key] = value

        login_time = st.session_state["login_time"]

        # Check whether the authenticated session has exceeded its time limit.
        if (st.session_state["logged_in"] and login_time is not None and time.time() - login_time >= self.SESSION_DURATION):
            self.log_out()
            st.warning("Your session has expired. Please log in again.")

    def log_in(self, username, role, user_id=None):
        """Authenticate a user and store their account details in session state."""

        # Mark the session as authenticated and store the user's account information.
        st.session_state["logged_in"] = True
        st.session_state["username"] = username
        st.session_state["role"] = role
        st.session_state["user_id"] = user_id

        # Record the login timestamp for session expiry monitoring.
        st.session_state["login_time"] = time.time()

    def log_out(self):
        """Log out the current user and restore all session variables to their defaults."""

        for key, value in self.DEFAULTS.items():
            st.session_state[key] = value

    def is_authenticated(self):
        """Check whether the user has an active and valid authenticated session."""

        self.init_session()

        return st.session_state["logged_in"]

    def get_current_user(self):
        """Retrieve the authenticated user's account information."""

        if not self.is_authenticated():
            return None

        # Return the current user's details as a dictionary.
        return {
            "user_id": st.session_state["user_id"],
            "username": st.session_state["username"],
            "role": st.session_state["role"],
            "first_name": st.session_state["first_name"],
            "last_name": st.session_state["last_name"]
        }

    def is_admin(self):
        """Determine whether the currently authenticated user has administrator privileges."""

        user = self.get_current_user()

        # Confirm that the user exists and has the administrator role.
        return user is not None and user["role"] == "admin"

    def require_login(self):
        """Restrict access to pages and features that require authentication."""

        # Stop page execution if the user is not authenticated.
        if not self.is_authenticated():
            st.warning("Please log in first.")
            st.stop()

        # Display the username of the authenticated user in the sidebar.
        st.sidebar.write(f"Logged in as **{st.session_state['username']}**")

    def save_profile_names(self, conn, user_id, first_name, last_name):
        """Save the user's first and last names in the database and session state."""

        # Retrieve the user's existing preferences to preserve their saved settings.
        row = conn.execute(
            """
            SELECT preferred_language, minimum_magnitude,
                   preferred_regions, filters_json
            FROM user_preferences
            WHERE user_id = ?
            """, (user_id,)).fetchone()

        # Restore existing preferences when a database record is available.
        if row:
            language = row[0] or "English"
            magnitude = row[1]
            regions = row[2] or "[]"

            # Decode the additional preference settings stored as JSON.
            try:
                filters = json.loads(row[3] or "{}")
            except (ValueError, TypeError):
                filters = {}

        else:
            language = "English"
            magnitude = 0.0
            regions = "[]"
            filters = {}

        filters["first_name"] = first_name
        filters["last_name"] = last_name

        # Insert a new preference record or update the existing record.
        conn.execute(
            """
            INSERT INTO user_preferences (
                user_id, preferred_language, minimum_magnitude,
                preferred_regions, filters_json
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                filters_json = excluded.filters_json
            """,
            (user_id, language, magnitude, regions, json.dumps(filters)))

        conn.commit()

        st.session_state["first_name"] = first_name
        st.session_state["last_name"] = last_name

    def load_preferences(self, conn, user_id):
        """Retrieve saved user preferences and restore them to session state."""

        if user_id is None:
            return

        # Retrieve the user's language, magnitude, region and additional preferences.
        preferences = conn.execute(
            """
            SELECT preferred_language, minimum_magnitude,
                   preferred_regions, filters_json
            FROM user_preferences
            WHERE user_id = ?
            """,
            (user_id,)).fetchone()

        # Restore the saved preferences when a record exists.
        if preferences:
            st.session_state["preferred_language"] = (preferences[0] or "English")
            st.session_state["minimum_magnitude"] = (preferences[1] if preferences[1] is not None else 0.0)

            # Decode the user's preferred regions from JSON.
            try:
                st.session_state["preferred_regions"] = (json.loads(preferences[2] or "[]"))
            except (ValueError, TypeError):
                st.session_state["preferred_regions"] = []

            # Restore additional settings stored in the JSON preferences field.
            try:
                filters = json.loads(preferences[3] or "{}")

                st.session_state["theme"] = filters.get("theme", "Light")
                st.session_state["first_name"] = filters.get("first_name", "")
                st.session_state["last_name"] = filters.get("last_name", "")

            # Apply default values if the additional preference data is invalid.
            except (ValueError, TypeError):
                st.session_state["theme"] = "Light"
                st.session_state["first_name"] = ""
                st.session_state["last_name"] = ""

    def save_preferences(self, conn, user_id, language, minimum_magnitude, regions, theme):
        """Save the user's preferences and synchronise them with session state."""

        # Retrieve existing additional preferences to avoid overwriting other settings.
        row = conn.execute(
            """
            SELECT filters_json
            FROM user_preferences
            WHERE user_id = ?
            """,
            (user_id,)).fetchone()

        try:
            filters = json.loads(row[0] or "{}") if row else {}
        except (ValueError, TypeError):
            filters = {}

        # Update the selected theme in the additional preference settings.
        filters["theme"] = theme

        # Insert the preferences or update the existing database record.
        conn.execute(
            """
            INSERT INTO user_preferences
            (user_id, preferred_language, minimum_magnitude,
             preferred_regions, filters_json, updated_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                preferred_language = excluded.preferred_language,
                minimum_magnitude = excluded.minimum_magnitude,
                preferred_regions = excluded.preferred_regions,
                filters_json = excluded.filters_json,
                updated_at = CURRENT_TIMESTAMP
            """,
            (user_id, language, minimum_magnitude, json.dumps(regions), json.dumps(filters)))

        conn.commit()

        # Synchronise the saved preferences with the current session.
        st.session_state["preferred_language"] = language
        st.session_state["minimum_magnitude"] = minimum_magnitude
        st.session_state["preferred_regions"] = regions
        st.session_state["theme"] = theme