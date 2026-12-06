"""
Name :  Wonshni Reedoy
_Dashboard.py"

Run it:  python _Dashboard.py
"""


import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from app_model.db import connect_database
from app_model.session import SessionManager, TranslationManager

T = TranslationManager.translate

st.set_page_config(page_title="PULSE | Dashboard", page_icon="〰️", layout="wide")


class DashboardData:
    """Load and prepare earthquake records for the dashboard."""

    @staticmethod
    def load():
        """Load earthquake records from the database."""

        conn = connect_database()

        try:
            # Display a loading indicator while retrieving earthquake records.
            # rowid provides a unique database row reference for each record.
            with st.spinner(T("Loading earthquake information...")):
                df = pd.read_sql_query("SELECT rowid AS row_id, * FROM records", conn)
        finally:
            conn.close()

        return df

    @staticmethod
    def prepare(df):
        """Convert numerical and date columns into usable formats."""

        # Convert magnitude values into numeric data for calculations and charts.
        # Invalid values are converted to NaN instead of causing an error.
        if "magnitude" in df.columns:
            df["magnitude"] = pd.to_numeric(df["magnitude"], errors="coerce")

        if "depth_km" in df.columns:
            df["depth_km"] = pd.to_numeric(df["depth_km"], errors="coerce")

        if "time" in df.columns:
            df["time"] = pd.to_datetime(df["time"], errors="coerce", utc=True)

        return df


class DashboardFilters:
    """Display and apply dashboard filters for earthquake records."""

    TIME_PERIODS = {
        T("Last 24 hours"): 1,
        T("Last 7 days"): 7,
        T("Last 30 days"): 30,
        T("Last 90 days"): 90,
        T("Last year"): 365
    }

    @staticmethod
    def display(df):
        """Filter earthquake records by time horizon and magnitude."""

        st.sidebar.title(T("Dashboard Filters"))

        time_horizon = st.sidebar.radio(T("Time Horizon"), [T("Last 24 hours"), T("Last 7 days"), T("Last 30 days"), T("Last 90 days"), T("Last year"), T("All available data")], index=5)

        # Retrieve the minimum magnitude saved in the user's session.
        # Use zero as the default if no preference has been configured.
        minimum = float(st.session_state.get("minimum_magnitude", 0.0))

        filtered = df.copy()

        if time_horizon in DashboardFilters.TIME_PERIODS:
            if "time" in filtered.columns:
                filtered["time"] = pd.to_datetime(filtered["time"], utc=True, errors="coerce")
            # Calculate the earliest timestamp included in the selected period.
            cutoff_date = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=DashboardFilters.TIME_PERIODS[time_horizon])

            filtered = filtered[filtered["time"] >= cutoff_date]

        minimum = float(st.session_state.get("minimum_magnitude", 0.0))

        # Exclude earthquakes below the user's minimum magnitude preference.
        if "magnitude" in filtered.columns:
            filtered["magnitude"] = pd.to_numeric(filtered["magnitude"], errors="coerce")

            filtered = filtered[filtered["magnitude"] >= minimum]

        return filtered


class GeographicData:
    """Prepare and display geographic information for earthquake records."""

    @staticmethod
    def prepare(filtered):
        """Extract longitude and latitude from earthquake coordinates."""

        coordinate_data = pd.DataFrame()

        if "coordinates" in filtered.columns:

            # Reset indexes before combining coordinates with dates; this prevents filtered rows from becoming misaligned.
            filtered_data = filtered.reset_index(drop=True)

            # Extract longitude and latitude from the stored coordinate strings.
            # The regular expression also accommodates negative and decimal values.
            extracted = filtered_data["coordinates"].astype(str).str.extract(r"\[\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")

            # Convert extracted coordinate values into numeric columns; Invalid coordinate values become NaN.
            coordinate_data = pd.DataFrame({
                "longitude": pd.to_numeric(extracted[0], errors="coerce"),
                "latitude": pd.to_numeric(extracted[1], errors="coerce")
            })

            # Preserve timestamps so geographical records can also be analysed over time.
            if "time" in filtered_data.columns:
                coordinate_data["time"] = filtered_data["time"]

            # Latitude must be between -90 and 90 degrees and Longitude must be between -180 and 180 degrees.
            coordinate_data = coordinate_data[coordinate_data["latitude"].between(-90, 90) & coordinate_data["longitude"].between(-180, 180)].copy()

        return coordinate_data


class DashboardOverview:
    """Display filtered earthquake statistics and geographical information."""

    @staticmethod
    def display(filtered, coordinate_data):
        """Show statistics and locations based on selected dashboard filters."""

        st.title(T("Earthquake Dashboard"))
        st.caption(T("Explore earthquake activity around the world."))

        col1, col2, col3 = st.columns(3)

        # Calculate statistics using records matching the selected filters.
        magnitudes = (pd.to_numeric(filtered["magnitude"], errors="coerce").dropna()
            if "magnitude" in filtered.columns
            else pd.Series(dtype=float))

        col1.metric(T("Total earthquakes"), f"{len(filtered):,}")
        col2.metric(T("Average magnitude"), f"{magnitudes.mean():.2f}" if not magnitudes.empty else "N/A")
        col3.metric(T("Highest magnitude"), f"{magnitudes.max():.2f}" if not magnitudes.empty else "N/A")

        st.divider()

        overview, analytics, timeline = st.tabs([T("Overview"), T("Analytics"), T("Timeline")])

        with overview:
            st.subheader(T("Earthquake locations"))

            # Display locations matching the selected filters.
            if not coordinate_data.empty:
                st.map(coordinate_data, latitude="latitude", longitude="longitude")
            else:
                st.info(T("No valid coordinates available."))

        return analytics, timeline
    
class EarthquakeAnalytics:
    """Display earthquake analytics, including magnitude and depth distributions."""

    @staticmethod
    def magnitude_distribution(filtered):
        """Display earthquake magnitude distribution and its interpretation."""

        st.subheader(T("Magnitude distribution"))

        if "magnitude" in filtered.columns:

            magnitude_data = filtered.dropna(subset=["magnitude"]).copy()

            if not magnitude_data.empty:

                magnitude_labels = [T("Below 2"), T("2 to 3"), T("3 to 4"), T("4 to 5"), T("5 and above")]

                # Classify each earthquake using the specified magnitude boundaries.
                # right=False means each interval includes its lower boundary.
                magnitude_data["Magnitude category"] = pd.cut(magnitude_data["magnitude"], bins=[-float("inf"), 2, 3, 4, 5, float("inf")], labels=magnitude_labels, right=False)

                # Generate an overlaid histogram to visualise magnitude frequencies.
                fig = px.histogram(magnitude_data, x="magnitude", color="Magnitude category", nbins=20, barmode="overlay", opacity=0.85, title=T("Magnitude distribution"), labels={"magnitude": T("Magnitude"), "Magnitude category": T("Magnitude category"), "count": T("Number of earthquakes")}, color_discrete_sequence=["#D69AB0", "#C47F9B", "#B56D8B", "#A65C7B", "#874563"])

                fig.update_traces(marker_line_color="#F5EAF0", marker_line_width=0.5)
                fig.update_layout(legend_title_text=T("Magnitude category"))

                st.plotly_chart(fig, width="stretch")

                # Reindexing ensures that categories with zero events are included.
                magnitude_counts = magnitude_data["Magnitude category"].value_counts().reindex(magnitude_labels, fill_value=0)

                total_magnitudes = len(magnitude_data)

                # Identify the most frequently occurring magnitude category.
                dominant_magnitude = magnitude_counts.idxmax()
                dominant_magnitude_count = int(magnitude_counts.max())

                # Calculate the percentage represented by the dominant category.
                dominant_magnitude_percentage = (dominant_magnitude_count / total_magnitudes) * 100

                # Compare the frequency of lower and higher magnitude events.
                lower_magnitude_count = int(magnitude_counts.iloc[:3].sum())
                higher_magnitude_count = int(magnitude_counts.iloc[3:].sum())

                # Express both groups as percentages of the valid records.
                lower_magnitude_percentage = (lower_magnitude_count / total_magnitudes) * 100
                higher_magnitude_percentage = (higher_magnitude_count / total_magnitudes) * 100

                # Identify the strongest recorded magnitude and count events of magnitude 5 or above.
                strongest_magnitude = magnitude_data["magnitude"].max()
                magnitude_5_plus = int((magnitude_data["magnitude"] >= 5).sum())

                st.markdown(f"**{T('Magnitude interpretation')}**")

                st.write(T(f"The most common magnitude range is {dominant_magnitude}, accounting for {dominant_magnitude_percentage:.1f}% ({dominant_magnitude_count} earthquakes) of the recorded events."))

                st.write(T(f"Earthquakes below magnitude 4 account for {lower_magnitude_percentage:.1f}% of events, compared with {higher_magnitude_percentage:.1f}% for earthquakes of magnitude 4 and above. "))

                st.write(T(f"The strongest recorded earthquake has a magnitude of {strongest_magnitude:.2f}, while {magnitude_5_plus} recorded events have a magnitude of 5 or above."))

                st.info(T("Magnitude uses a logarithmic scale. An increase of one magnitude unit represents approximately ten times the wave amplitude and 32 times the energy released. Magnitude alone does not determine the damage caused by an earthquake."))

        st.divider()

    @staticmethod
    def prepare_depth_data(filtered):
        """Prepare earthquake depth data for analysis and visualization."""

        depth_data = filtered.copy()

        if "depth_km" in depth_data.columns:

            # Convert depth values into numbers and remove invalid or missing values.
            depth_data["depth_km"] = pd.to_numeric(depth_data["depth_km"], errors="coerce")
            depth_data = depth_data.dropna(subset=["depth_km"])
        else:
            depth_data = pd.DataFrame()

        return depth_data

    @staticmethod
    def depth_distribution(depth_data):
        """Display earthquake depth distribution and its interpretation."""

        st.subheader(T("Earthquake Depth Distribution"))

        if not depth_data.empty:

            depth_data["Depth Category"] = pd.cut(depth_data["depth_km"], bins=[-float("inf"), 70, 300, float("inf")], labels=["Shallow", "Intermediate", "Deep"])

            # Count the events in each depth category.
            # Reindexing retains categories even when their count is zero.
            depth_counts = depth_data["Depth Category"].value_counts().reindex(["Shallow", "Intermediate", "Deep"], fill_value=0).reset_index()

            depth_counts.columns = ["Depth Category", "Earthquakes"]

            depth_counts["Display Category"] = depth_counts["Depth Category"].map({"Shallow": T("Shallow"), "Intermediate": T("Intermediate"), "Deep": T("Deep")})

            fig_depth = px.bar(depth_counts, x="Depth Category", y="Earthquakes", color="Depth Category", color_discrete_map={"Shallow": "#D69AB0", "Intermediate": "#B56D8B", "Deep": "#874563"}, text="Earthquakes", title=T("Distribution of Earthquakes by Depth"))

            fig_depth.update_traces(marker_line_color="#F5EAF0", marker_line_width=0.5)
            fig_depth.update_layout(xaxis_title=T("Depth Category"), yaxis_title=T("Number of earthquakes"), legend_title=T("Depth Category"))

            st.plotly_chart(fig_depth, width="stretch")
        else:
            st.info(T("No valid depth information is available."))

        st.divider()

    @staticmethod
    def depth_interpretation(depth_data):
        """Provide an interpretation of earthquake depth distribution and its significance."""

        st.subheader(T("Understanding Earthquake Depth"))

        if not depth_data.empty:

            total_depths = len(depth_data)

            depth_category_counts = depth_data["Depth Category"].value_counts().reindex(["Shallow", "Intermediate", "Deep"], fill_value=0)

            shallow = int(depth_category_counts["Shallow"])
            intermediate = int(depth_category_counts["Intermediate"])
            deep = int(depth_category_counts["Deep"])

            # Calculate the percentage represented by each category.
            shallow_percentage = shallow / total_depths * 100
            intermediate_percentage = intermediate / total_depths * 100
            deep_percentage = deep / total_depths * 100

            # Identify the most frequent depth category.
            categories = {"Shallow": shallow, "Intermediate": intermediate, "Deep": deep}

            dominant_category = max(categories, key=categories.get)
            dominant_count = categories[dominant_category]
            dominant_percentage = (dominant_count / total_depths) * 100

            # Calculate the median depth to describe the typical recorded depth.
            median_depth = depth_data["depth_km"].median()

            st.markdown(f"**{T('Depth distribution')}**")

            st.write(T(f"Shallow earthquakes account for {shallow_percentage:.1f}% ({shallow} events) of the dataset."))

            st.write(T(f"Intermediate earthquakes account for {intermediate_percentage:.1f}% ({intermediate} events) of the dataset."))

            st.write(T(f"Deep earthquakes account for {deep_percentage:.1f}% ({deep} events) of the dataset."))

            st.markdown(f"**{T('Key interpretation')}**")

            st.write(T(f"The {dominant_category.lower()} category is the most frequent, representing {dominant_percentage:.1f}% of recorded earthquakes. The median earthquake depth is {median_depth:.2f} km, meaning half of the recorded events occurred at or below this depth and half at or above it."))

            if dominant_category == "Shallow":
                depth_explanation = ("The dataset is concentrated towards shallower depths. Shallow earthquakes can produce stronger shaking at the surface than deeper earthquakes of similar magnitude, although their actual impact depends on several factors.")

            elif dominant_category == "Intermediate":
                depth_explanation = ("The dataset contains more earthquakes at intermediate depths, between 70 and 300 km. These earthquakes originate further below the surface, and their effects depend on their magnitude, location and surrounding conditions.")

            else:
                depth_explanation = ("The dataset contains more earthquakes at depths greater than 300 km. These events originate deep within the Earth, and their effects at the surface depend on their magnitude and other local conditions.")

            st.info(T(depth_explanation))

        else:
            st.info(T("No valid depth information is available."))

    @staticmethod
    def display(filtered):
        """Display earthquake analytics, including magnitude and depth distributions."""

        EarthquakeAnalytics.magnitude_distribution(filtered)

        depth_data = EarthquakeAnalytics.prepare_depth_data(filtered)

        EarthquakeAnalytics.depth_distribution(depth_data)
        EarthquakeAnalytics.depth_interpretation(depth_data)


class ContinentalAnalysis:
    """Classify earthquake coordinates into approximate continents."""

    # Define approximate geographical boundaries using longitude and latitude points.
    # These polygons provide a simplified method of classifying earthquake locations.
    CONTINENT_POLYGONS = {
        "Africa": [(-17, 37), (10, 37), (32, 31), (51, 12), (43, -12), (40, -26), (32, -35), (18, -35), (10, -17), (-5, -5), (-17, 15)],
        "Europe": [(-11, 36), (-10, 44), (-9, 50), (-5, 58), (0, 60), (10, 71), (30, 71), (40, 60), (35, 45), (28, 36), (20, 35)],
        "Asia": [(25, 40), (40, 60), (60, 70), (100, 78), (180, 65), (180, -10), (130, -10), (110, 0), (95, 5), (80, 8), (70, 20), (55, 25), (45, 35)],
        "North America": [(-168, 72), (-130, 72), (-100, 75), (-50, 50), (-60, 10), (-80, 7), (-95, 15), (-110, 25), (-120, 30), (-130, 50), (-168, 55)],
        "South America": [(-82, 13), (-60, 12), (-35, -5), (-45, -25), (-55, -55), (-75, -55), (-80, -20)],
        "Oceania": [(112, -10), (154, -10), (154, -40), (130, -45), (113, -25)]
    }

    # Define additional polygons for island areas not fully represented by the main boundaries.
    OCEANIA_ISLANDS = [
        [(140, -2), (155, -2), (155, -10), (140, -10)],
        [(166, -34), (179, -34), (179, -47), (166, -47)]
    ]

    @staticmethod
    def point_in_polygon(longitude, latitude, polygon):
        """Check whether a geographic point lies inside a polygon."""

        # Start with the assumption that the point is outside the polygon.
        inside = False

        # Begin with the polygon's final vertex to compare it with the first vertex.
        j = len(polygon) - 1

        # Examine each polygon edge to determine whether it crosses the point's latitude.
        for i in range(len(polygon)):
            xi, yi = polygon[i]
            xj, yj = polygon[j]

            # Use the ray-casting algorithm to determine whether the point is inside.
            # Each crossing of a polygon boundary changes the inside/outside state.
            if (yi > latitude) != (yj > latitude) and longitude < ((xj - xi) * (latitude - yi) / (yj - yi) + xi):
                inside = not inside

            j = i

        return inside

    @classmethod
    def get_continent(cls, longitude, latitude):
        """Assign a geographic coordinate to an approximate continent."""

        # Check the additional island boundaries before checking the main continents.
        for polygon in cls.OCEANIA_ISLANDS:
            if cls.point_in_polygon(longitude, latitude, polygon):
                return "Oceania"

        # Check the coordinate against each main continental polygon.
        for continent, polygon in cls.CONTINENT_POLYGONS.items():
            if cls.point_in_polygon(longitude, latitude, polygon):
                return continent

        return None

    @classmethod
    def classify(cls, coordinate_data):
        """Assign approximate continental classifications to earthquake coordinates."""

        continental_data = coordinate_data.dropna(subset=["time"]).copy()

        # Apply the geographical classification to each row.
        continental_data["Continent"] = continental_data.apply(lambda row: cls.get_continent(row["longitude"], row["latitude"]), axis=1)

        return continental_data.dropna(subset=["Continent"])


class EarthquakeTimeline:
    """Display global and continental earthquake timelines and their interpretations."""

    @staticmethod
    def display_global(filtered):
        """Display the global earthquake timeline and its interpretation."""

        st.subheader(T("Global earthquake activity over time"))

        if "time" in filtered.columns:

            timeline_data = filtered.dropna(subset=["time"]).copy()

            if not timeline_data.empty:
                timeline_data["Date"] = timeline_data["time"].dt.date

                # Count the number of earthquakes recorded on each date.
                daily = timeline_data.groupby("Date").size().reset_index(name="Events")


                fig = go.Figure()
                fig.add_trace(go.Scatter(x=daily["Date"], y=daily["Events"], mode="lines", name=T("Earthquake activity"), fill="tozeroy"))
                fig.update_layout(title=T("Earthquake activity over time"), xaxis_title=T("Date"), yaxis_title=T("Number of earthquakes"), showlegend=True, legend_title_text=T("Legend"))

                st.plotly_chart(fig, width="stretch")

                # Include days with no recorded events when calculating daily averages and comparing activity over time.
                daily_dates = pd.date_range(start=pd.to_datetime(daily["Date"].min()), end=pd.to_datetime(daily["Date"].max()), freq="D")

                # Reindex the daily counts so missing dates are represented by zero.
                daily_activity = daily.set_index(pd.to_datetime(daily["Date"]))["Events"].reindex(daily_dates, fill_value=0)

                # Calculate overall activity and identify the busiest and quietest days.
                total_events = int(daily_activity.sum())
                total_days = len(daily_activity)

                busiest_day = daily_activity.idxmax()
                busiest_day_events = int(daily_activity.max())

                quietest_day = daily_activity.idxmin()
                quietest_day_events = int(daily_activity.min())

                # Calculate the average and population standard deviation of daily activity.
                average_daily_events = daily_activity.mean()
                standard_deviation = daily_activity.std(ddof=0)

                st.markdown(f"**{T('Timeline interpretation')}**")
                st.write(f"**{T('Peak activity')}**")
                st.write(T(f"The busiest day was {busiest_day.date()}, with {busiest_day_events} earthquakes recorded."))
                st.write(f"**{T('Overall activity')}**")
                st.write(T(f"A total of {total_events} earthquakes were recorded across {total_days} days, averaging {average_daily_events:.1f} earthquakes per day."))
                st.write(f"**{T('Daily variation')}**")
                st.write(T(f"Daily earthquake counts ranged from {quietest_day_events} to {busiest_day_events}, a difference of {busiest_day_events - quietest_day_events} events. The standard deviation of daily activity was {standard_deviation:.1f}."))
                st.write(f"**{T('Activity trend')}**")

                # Compare the average activity in the first and second halves of the selected observation period.
                if total_days >= 2:

                    # Split the daily observations into two consecutive periods.
                    midpoint = total_days // 2

                    first_half_average = daily_activity.iloc[:midpoint].mean()
                    second_half_average = daily_activity.iloc[midpoint:].mean()

                    # Calculate the percentage change when the first half has activity.
                    if first_half_average > 0:
                        trend_percentage = ((second_half_average - first_half_average) / first_half_average) * 100

                        if trend_percentage > 0:
                            st.write(T(f"Average daily activity increased by {trend_percentage:.1f}% in the second half of the selected period compared with the first half."))

                        elif trend_percentage < 0:
                            st.write(T(f"Average daily activity decreased by {abs(trend_percentage):.1f}% in the second half of the selected period compared with the first half."))

                        else:
                            st.write(T("Average daily activity remained unchanged between the two halves of the selected period."))

                    # Handle the case where the first half has no recorded earthquakes.
                    elif second_half_average > 0:
                        st.write(T("No earthquakes were recorded during the first half on average, while activity was recorded during the second half."))

                    else:
                        st.write(T("No earthquake activity was recorded during either half of the selected period."))

                else:
                    st.write(T("A longer observation period is required to compare activity trends."))

                st.info(T("Daily activity can fluctuate considerably. A higher number of recorded events on a particular day does not necessarily indicate that overall seismic activity is increasing."))

        st.divider()

    @staticmethod
    def continental_activity(coordinate_data):
        """Display earthquake activity by continent and provide an interpretation of the data."""

        st.subheader(T("Earthquake activity by continent"))

        if not coordinate_data.empty and "time" in coordinate_data.columns:
            # Assign each valid coordinate to an approximate continent.
            continental_data = ContinentalAnalysis.classify(coordinate_data)

            if not continental_data.empty:
                continental_data["Date"] = continental_data["time"].dt.date

                # Count earthquake events for every date and continent combination.
                # Original continent names are retained for statistical calculations.
                continent_daily = continental_data.groupby(["Date", "Continent"]).size().reset_index(name="Events")

                chart_data = continent_daily.copy()
                chart_data["Continent"] = chart_data["Continent"].map(T)

                # Generate a multi-line chart comparing continental earthquake activity.
                fig = px.line(chart_data, x="Date", y="Events", color="Continent", markers=True, title=T("Earthquake activity by continent over time"), labels={"Date": T("Date"), "Events": T("Number of earthquakes"), "Continent": T("Continent")})

                fig.update_layout(showlegend=True, legend_title_text=T("Continent"))

                st.plotly_chart(fig, use_container_width=True)

                # Compare the total number of recorded earthquakes across continents.
                continent_totals = continent_daily.groupby("Continent")["Events"].sum().sort_values(ascending=False)

                total_continental_events = int(continent_totals.sum())


                busiest_continent = continent_totals.index[0]
                busiest_continent_events = int(continent_totals.iloc[0])

                busiest_continent_percentage = (busiest_continent_events / total_continental_events) * 100

                # Include zero-event days when comparing daily averages.
                continental_dates = pd.date_range(start=pd.to_datetime(continental_data["Date"].min()), end=pd.to_datetime(continental_data["Date"].max()), freq="D")

                # Reshape the data so each continent has its own column; missing date-continent combinations are assigned zero events.
                continental_comparison = continent_daily.pivot_table(index="Date", columns="Continent", values="Events", aggfunc="sum", fill_value=0)

                continental_comparison.index = pd.to_datetime(continental_comparison.index)

                # Add dates with no recorded events to ensure fair daily comparisons.
                continental_comparison = continental_comparison.reindex(continental_dates, fill_value=0)

                average_continental_activity = continental_comparison.mean().sort_values(ascending=False)

                highest_average_continent = average_continental_activity.index[0]
                highest_average_events = average_continental_activity.iloc[0]

                peak_continental_activity = continent_daily.loc[continent_daily["Events"].idxmax()]

                peak_continent = peak_continental_activity["Continent"]
                peak_date = peak_continental_activity["Date"]
                peak_events = int(peak_continental_activity["Events"])

                # Calculate the combined share of the two continents with the highest totals.
                top_two_percentage = (continent_totals.head(2).sum() / total_continental_events) * 100

                st.markdown(f"**{T('Continental interpretation')}**")

                st.write(f"**{T('Most active continent')}**")

                st.write(T(f"The highest total number of recorded earthquakes was in {T(busiest_continent)}, with {busiest_continent_events} events, representing {busiest_continent_percentage:.1f}% of all continent-classified events."))

                st.write(f"**{T('Average daily comparison')}**")

                st.write(T(f"{T(highest_average_continent)} had the highest average daily activity, with {highest_average_events:.1f} earthquakes per day."))

                st.write(f"**{T('Peak regional activity')}**")

                st.write(T(f"The highest single-day continental count occurred in {T(peak_continent)} on {peak_date}, with {peak_events} recorded earthquakes."))

                st.write(f"**{T('Regional concentration')}**")

                st.write(T(f"The two continents with the highest recorded totals accounted for {top_two_percentage:.1f}% of all classified earthquake events."))

                st.info(T("These comparisons describe the distribution of earthquakes in the available dataset. They do not establish that one continent is inherently more earthquake-prone than another."))

            else:
                st.info(T("No continental earthquake data available."))

        else:
            st.info(T("No valid coordinates available for continental analysis."))

    @staticmethod
    def display(filtered, coordinate_data):
        """Display the global and continental earthquake timelines."""

        EarthquakeTimeline.display_global(filtered)
        EarthquakeTimeline.continental_activity(coordinate_data)


class DashboardPage:
    """Initialize and run the earthquake dashboard, ensuring user authentication and session management."""

    def __init__(self):
        self.session = SessionManager()
        self.session.init_session()
        self.session.require_login()

    def run(self):
        """Load data and display the earthquake dashboard."""

        # Load and prepare all earthquake records.
        df = DashboardData.load()

        if df.empty:
            st.info(T("No earthquake records available."))
            return

        df = DashboardData.prepare(df)

        # Apply the selected time horizon and magnitude filters.
        filtered = DashboardFilters.display(df)
        
        # Prepare map coordinates from the filtered records.
        coordinate_data = GeographicData.prepare(filtered)

        analytics, timeline = DashboardOverview.display(filtered, coordinate_data)

        # Update analytics according to the selected filters.
        with analytics:
            EarthquakeAnalytics.display(filtered)

        # Update the timeline according to the selected filters.
        with timeline:
            EarthquakeTimeline.display(filtered, coordinate_data)

DashboardPage().run()