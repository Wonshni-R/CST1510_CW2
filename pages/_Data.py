"""
Name :  Wonshni Reedoy
_Data.py  "

Run it:  python _Data.py
"""

import streamlit as st
import pandas as pd

from app_model.db import connect_database
from app_model.session import SessionManager, TranslationManager

st.set_page_config(page_title="PULSE | Data", page_icon="〰️", layout="wide")

T = TranslationManager.translate


class EarthquakeData:
    """Load and prepare earthquake records from the database."""

    @staticmethod
    def load(conn):
        """Retrieve earthquake records and prepare their data types."""

        # Retrieve all earthquake records from the database.
        with st.spinner(T("Loading earthquake records...")):
            df = pd.read_sql_query("SELECT rowid AS row_id, * FROM records", conn)

        # Convert magnitude values into numeric data for calculations and filtering.
        if "magnitude" in df.columns:
            df["magnitude"] = pd.to_numeric(df["magnitude"], errors="coerce")

        # Convert timestamps into datetime objects for date-based operations.
        if "time" in df.columns:
            df["time"] = pd.to_datetime(df["time"], errors="coerce")

        return df


class DataFilters:
    """Handle earthquake searching, filtering and sorting."""

    @staticmethod
    def apply(df):
        """Apply search and magnitude filters to the earthquake records."""

        # Provide a search field for locating records using any available column.
        search = st.text_input(T("Search earthquake records"), placeholder=T("Search any field..."))

        filtered = df.copy()

        # Search across all columns using case-insensitive partial matching.
        if search.strip():
            mask = filtered.astype(str).apply(lambda col: col.str.contains(search, case=False, na=False, regex=False)).any(axis=1)
            filtered = filtered[mask]

        # Display a magnitude slider when valid magnitude values are available.
        if "magnitude" in filtered.columns:
            valid = filtered["magnitude"].dropna()

            if not valid.empty and valid.min() < valid.max():
                selected = st.slider(T("Magnitude range"), float(valid.min()), float(valid.max()), (float(valid.min()), float(valid.max())))

                # Retain only records within the selected magnitude range.
                filtered = filtered[filtered["magnitude"].between(selected[0], selected[1])]

        return filtered

    @staticmethod
    def sort(filtered):
        """Sort the filtered earthquake records."""

        # Allow users to select a database column for sorting.
        sort_column = st.selectbox(T("Sort by"), ["None"] + list(filtered.columns), format_func=lambda value: T(value) if value == "None" else value)

        sort_direction = st.selectbox(T("Sort order"), [T("Descending"), T("Ascending")])

        # Sort the records when a column other than None is selected.
        if sort_column != "None":
            filtered = filtered.sort_values(by=sort_column, ascending=sort_direction == "Ascending", na_position="last")

        return filtered


class DataStatistics:
    """Calculate and display earthquake summary statistics."""

    @staticmethod
    def display_stat(column, label, value, detail=None):
        """Display a single earthquake summary statistic in a column."""

        # Group each statistic inside its assigned Streamlit column.
        with column:
            st.caption(label)
            st.write(f"**{value}**")

            if detail:
                st.caption(detail)

    @staticmethod
    def calculate(filtered):
        """Calculate summary statistics from filtered earthquake records."""

        statistics = {"tsunami_events": 0, "distinct_locations": 0, "most_frequent_location": "N/A", "location_count": 0, "latest_earthquake": None, "busiest_date": "N/A", "busiest_count": 0}

        # Return the default statistics when no records match the filters.
        if filtered.empty:
            return statistics

        # Count records identified as tsunami events.
        if "tsunami" in filtered.columns:
            tsunami_values = pd.to_numeric(filtered["tsunami"], errors="coerce").fillna(0)
            statistics["tsunami_events"] = int(tsunami_values.eq(1).sum())

        # Calculate the number of distinct recorded earthquake locations.
        if "place" in filtered.columns:
            locations = filtered["place"].dropna()
            statistics["distinct_locations"] = locations.nunique()

            # Identify the location appearing most frequently in the records.
            if not locations.empty:
                frequencies = locations.value_counts()
                statistics["most_frequent_location"] = frequencies.index[0]
                statistics["location_count"] = int(frequencies.iloc[0])

        # Identify the latest earthquake and the date with the highest activity.
        if "time" in filtered.columns:
            valid_times = filtered["time"].dropna()

            if not valid_times.empty:
                statistics["latest_earthquake"] = filtered.loc[valid_times.idxmax()]

                # Group valid timestamps by date and count the recorded events.
                daily_counts = valid_times.dt.date.value_counts()

                statistics["busiest_date"] = daily_counts.index[0]
                statistics["busiest_count"] = int(daily_counts.iloc[0])

        return statistics

    @staticmethod
    def display(df, filtered):
        """Display the six earthquake summary statistics."""

        st.divider()
        st.subheader(T("Earthquake Summary Statistics"))

        stats = DataStatistics.calculate(filtered)

        first_row = st.columns(3)  # Arrange the first three statistics in a row of three columns.

        DataStatistics.display_stat(first_row[0], T("Total Records"), f"{len(df):,}")
        DataStatistics.display_stat(first_row[1], "🌊 " + T("Tsunami Events"), f"{stats['tsunami_events']:,}")
        DataStatistics.display_stat(first_row[2], "📍 " + T("Recorded Locations"), f"{stats['distinct_locations']:,}")

        second_row = st.columns(3)  # Arrange the next three statistics in a second row of three columns.

        DataStatistics.display_stat(second_row[0], "📌 " + T("Most Frequent Location"), stats["most_frequent_location"], f"{stats['location_count']:,} " + T("recorded events"))

        latest = stats["latest_earthquake"]

        # Format its date and retrieve its recorded location.
        if latest is not None:
            latest_date = latest["time"].strftime("%d %b %Y")
            latest_place = str(latest["place"]) if "place" in filtered.columns else None
        else:
            latest_date = "N/A"
            latest_place = None

        DataStatistics.display_stat(second_row[1], "🕒 " + T("Latest Earthquake"), latest_date, latest_place)

        # Format the busiest date for display.
        busiest_date = stats["busiest_date"]
        busiest_date_display = busiest_date.strftime("%d %b %Y") if busiest_date != "N/A" else "N/A"

        DataStatistics.display_stat(second_row[2], "📅 " + T("Busiest Day"), busiest_date_display, f"{stats['busiest_count']:,} " + T("earthquakes recorded"))

        # Inform users when the selected filters produce no matching records.
        if filtered.empty:
            st.info(T("No matching records available for statistics."))


class EarthquakeComparison:
    """Allow users to compare two earthquake records."""

    @staticmethod
    def get_record_label(filtered, record_id):
        """Create a readable label for an earthquake record."""

        # Retrieve the selected earthquake record using its row ID.
        record = filtered[filtered["row_id"] == record_id].iloc[0]

        # Extract the magnitude, location and recorded time.
        magnitude = record.get("magnitude")
        place = record.get("place")
        recorded_time = record.get("time")

        # Format the record details and provide fallback values for missing data.
        magnitude_text = f"M{magnitude:.1f}" if pd.notna(magnitude) else T("Unknown magnitude")
        place_text = str(place) if pd.notna(place) else T("Unknown location")
        date_text = recorded_time.strftime("%d %b %Y") if pd.notna(recorded_time) else T("Unknown date")

        return f"{magnitude_text} | {place_text} | {date_text}"

    @staticmethod
    def comparison_value(value, suffix=""):
        """Format a comparison value and handle missing data."""

        # Display a fallback message when the value is missing; otherwise add its suffix.
        return T("Unavailable") if pd.isna(value) else f"{value}{suffix}"

    @staticmethod
    def display_record(column, record, label):
        """Display an earthquake record inside a comparison container."""

        # Retrieve the details required for the comparison display.
        magnitude = record.get("magnitude")
        depth = record.get("depth_km")
        place = record.get("place")
        recorded_time = record.get("time")

        # Format the recorded date and time, handling missing values.
        date = recorded_time.strftime("%d %b %Y, %H:%M") if pd.notna(recorded_time) else T("Unavailable")

        # Display the selected earthquake details inside its comparison column.
        with column:
            with st.container(border=True):
                st.caption(label)
                st.metric(T("Magnitude"), f"{magnitude:.1f}" if pd.notna(magnitude) else T("Unavailable"))
                st.write(f"**{T('Depth')}**")
                st.write(EarthquakeComparison.comparison_value(depth, " km"))
                st.write(f"**{T('Location')}**")
                st.write(EarthquakeComparison.comparison_value(place))
                st.write(f"**{T('Recorded date')}**")
                st.write(date)

    @staticmethod
    def display_insights(first_magnitude, second_magnitude, first_depth, second_depth):
        """Generate insights from the two selected earthquakes."""

        insights = []

        # Compare magnitudes when both records contain valid values.
        if pd.notna(first_magnitude) and pd.notna(second_magnitude):
            if first_magnitude > second_magnitude:
                insights.append(T("Earthquake A has the higher magnitude."))
            elif second_magnitude > first_magnitude:
                insights.append(T("Earthquake B has the higher magnitude."))
            else:
                insights.append(T("Both earthquakes have the same magnitude."))

        # Compare depths when both records contain valid values.
        if pd.notna(first_depth) and pd.notna(second_depth):
            if first_depth < second_depth:
                insights.append(T("Earthquake A is shallower than Earthquake B."))
            elif second_depth < first_depth:
                insights.append(T("Earthquake B is shallower than Earthquake A."))
            else:
                insights.append(T("Both earthquakes have the same recorded depth."))

        # Display the generated insights or a fallback message if no comparison is possible.
        if insights:
            st.info("💡 " + " ".join(insights))
        else:
            st.info(T("Not enough information is available to generate a comparison insight."))

    @staticmethod
    def display(filtered):
        """Display the earthquake comparison interface."""

        st.divider()
        st.subheader("⚖️ " + T("Compare Earthquakes"))
        st.write(T("Select two earthquake records to compare their magnitude, depth, location and recorded date."))

        # Require at least two records before allowing a comparison.
        if len(filtered) < 2:
            st.info(T("At least two earthquake records are needed for comparison."))
            return

        # Retrieve the available record IDs and prepare their display labels.
        record_ids = filtered["row_id"].tolist()
        label_function = lambda record_id: EarthquakeComparison.get_record_label(filtered, record_id)

        selection_columns = st.columns(2)

        with selection_columns[0]:
            first_id = st.selectbox(T("First earthquake"), record_ids, format_func=label_function, key="comparison_first")

        with selection_columns[1]:
            second_id = st.selectbox(T("Second earthquake"), record_ids, index=1, format_func=label_function, key="comparison_second")

        # Prevent the same earthquake from being selected twice.
        if first_id == second_id:
            st.warning(T("Please select two different earthquake records."))
            return

        first_record = filtered[filtered["row_id"] == first_id].iloc[0]
        second_record = filtered[filtered["row_id"] == second_id].iloc[0]

        first_magnitude = first_record.get("magnitude")
        second_magnitude = second_record.get("magnitude")
        first_depth = first_record.get("depth_km")
        second_depth = second_record.get("depth_km")

        # Display both selected earthquake records side by side.
        comparison_columns = st.columns(2)

        EarthquakeComparison.display_record(comparison_columns[0], first_record, T("EARTHQUAKE A"))
        EarthquakeComparison.display_record(comparison_columns[1], second_record, T("EARTHQUAKE B"))

        st.markdown(f"**{T('Comparison results')}**")

        result_columns = st.columns(2)

        # Calculate the absolute magnitude difference when both values are available.
        if pd.notna(first_magnitude) and pd.notna(second_magnitude):
            magnitude_difference = abs(float(first_magnitude) - float(second_magnitude))
            magnitude_result = f"{magnitude_difference:.1f}"
        else:
            magnitude_result = T("Unavailable")

        # Calculate the absolute depth difference when both values are available.
        if pd.notna(first_depth) and pd.notna(second_depth):
            depth_difference = abs(float(first_depth) - float(second_depth))
            depth_result = f"{depth_difference:.1f} km"
        else:
            depth_result = T("Unavailable")

        DataStatistics.display_stat(result_columns[0], T("Magnitude difference"), magnitude_result)
        DataStatistics.display_stat(result_columns[1], T("Depth difference"), depth_result)
        EarthquakeComparison.display_insights(first_magnitude, second_magnitude, first_depth, second_depth)


class EarthquakeBookmarks:
    """Allow authenticated users to save earthquake records."""

    @staticmethod
    def display(conn, filtered, session):
        """Display the bookmark selection and saving interface."""

        st.divider()
        st.subheader(T("Save an earthquake to your bookmarks"))

        user = session.get_current_user()

        # Allow bookmarking only when a valid user is logged in.
        if user and user["user_id"] is not None:
            if not filtered.empty:
                # Allow the user to select an earthquake record by its row ID.
                record_id = st.selectbox(T("Select record ID"), filtered["row_id"].tolist(), key="bookmark_record")

                # Save the selected earthquake as a bookmark when the button is clicked.
                if st.button(T("Add bookmark")):
                    conn.execute("INSERT OR IGNORE INTO bookmarks (user_id, earthquake_id) VALUES (?, ?)", (user["user_id"], str(record_id)))
                    conn.commit()
                    st.success(T("Bookmark saved."))
            else:
                st.info(T("No records available to bookmark."))


class DataPage:
    """Manage and display the PULSE earthquake data page."""

    def __init__(self):
        """Initialise the session manager and verify user authentication."""

        self.session = SessionManager()

        self.session.init_session()
        self.session.require_login()

    def run(self):
        """Execute the earthquake data page."""

        st.title("PULSE " + T("Earthquake Data"))

        conn = connect_database()

        try:
            df = EarthquakeData.load(conn)

            # Stop further processing if no earthquake records are available.
            if df.empty:
                st.info(T("No records available."))
                return

            # Apply the user's selected filters to the earthquake records.
            filtered = DataFilters.apply(df)

            DataStatistics.display(df, filtered)

            st.divider()
            st.subheader(T("Earthquake Records"))
            st.write(f"{len(filtered):,} " + T("matching records"))

            filtered = DataFilters.sort(filtered)

            st.dataframe(filtered, use_container_width=True, hide_index=True)

            # Provide an option to download the displayed records as a CSV file.
            st.download_button(T("Download CSV"), filtered.to_csv(index=False).encode("utf-8"), "pulse_earthquakes.csv", "text/csv")

            EarthquakeComparison.display(filtered)
            EarthquakeBookmarks.display(conn, filtered, self.session)

        finally:
            conn.close()


DataPage().run()