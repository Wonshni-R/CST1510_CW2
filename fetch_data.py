"""
Name :  Wonshni Reedoy
fetch_data.py - Week 8: get data from an API and save it as DATA/raw.csv.

Run it:  python fetch_data.py
"""

from pathlib import Path
import logging 
import re
import pandas as pd
import requests


URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
PARAMS = {"format": "geojson", "minmagnitude": 2.5, "limit": 500}

RECORDS_KEY = "features"  # The key that holds the list of earthquake records.

# Map the nested GeoJson field names to shorter, meaningful column names.
RENAME = {
    "id": "event_id",
    "properties_mag": "magnitude",
    "properties_place": "place",
    "properties_magType": "mag_type",
    "properties_sig": "significance",
    "properties_tsunami": "tsunami",
    "properties_time": "time",
    "geometry_coordinates": "coordinates"
}

KEEP = list(RENAME.values()) + ["depth_km"]  # Retain the renamed fields and the additional depth column.

MUST_HAVE = [
    "event_id",
    "magnitude",
    "place",
    "time"
]

RAW_FILE = Path(__file__).parent / "DATA" / "raw.csv"

# Configure logging to display informational messages and include timestamps and severity levels.
logging.basicConfig(
    level = logging.INFO,
    format = "%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger(__name__)


class EarthquakeAPI:
    """Retrieve earthquake data from the USGS API."""

    def __init__(self):
        self.url = URL
        self.params = PARAMS

    def get_data(self):
        """Fetch earthquake records and return the JSON response."""

        try:
            response = requests.get(
                self.url,
                params=self.params,
                timeout=30
            )

            response.raise_for_status()  # Raise an exception for unsuccessful HTTP responses (such as 404 or 500).
            data = response.json()
            logger.info(
                "Succesfully retrieved %s earthquake records.",
                len(data[RECORDS_KEY])
            )

            return data
        
        # Handle connection errors, timeouts and unsuccessful HTTP responses.
        except requests.RequestException as error:
            logger.error("API request failed: %s", error)
            raise


class EarthquakeProcessor:
    """Prepare earthquake records for data processing."""

    def parse_data(self, data):
        """Extract earthquake records and flattenthe nested Json responses."""

        # Access the features list and flatten nested JSON properties into columns.
        return pd.json_normalize(
            data[RECORDS_KEY],
            sep="_"
        )

    def tidy_data(self, table):
        """Rename, keep and clean the columns."""

        table = table.rename(columns=RENAME)

        # GeoJson coordinates are ordered as longitude, latitude and depth.
        table["depth_km"] = table["coordinates"].apply(lambda coords: coords[2])

        # Convert timestamps (milliseconds) into standard date and time format.
        table["time"] = pd.to_datetime(table["time"], unit="ms").dt.strftime("%Y-%m-%d %H:%M:%S")

        table = table[KEEP]

        initial_count = len(table)

        table = table.dropna(subset=MUST_HAVE)  # Remove records missing essential information.

        removed_count = initial_count - len(table)

        logger.info(
            "Removed %s incomplete earthquake records.",
            removed_count
        )

        return table

    def clean_text(self, table):
        """Standardise whitespace and comma spacing in location names."""

        # Replace repeated whitespace with one space and standardise comma spacing.
        table["place"] = table["place"].apply(
            lambda place: re.sub(
                r"\s*,\s*",
                ", ",
                re.sub(r"\s+", " ", place)
            ).strip()
        )

        return table

    
    def validate_data(self, table):
        """Check earthquake values for logical validity."""

        table = table.copy()  # Avoid modifying the DataFrame passed into this method.

        # Convert magnitudes to numbers; invalid values become NaN.
        table["magnitude"] = pd.to_numeric(
        table["magnitude"], errors="coerce"
        )

        # Extract longitude and latitude from the coordinate list.
        longitude = pd.to_numeric(
        table["coordinates"].str[0], errors="coerce"
        )

        latitude = pd.to_numeric(
        table["coordinates"].str[1], errors="coerce"
        )

        # Convert the validation rules into one Boolean mask.
        # Coordinates must fall within valid geographical ranges.
        valid_mask = (
            table["event_id"].astype("string").str.strip().ne("")
            & table["magnitude"].notna()
            & table["coordinates"].str.len().eq(3)
            & longitude.between(-180, 180)
            & latitude.between(-90, 90)
        )

        invalid_count = (~valid_mask).sum()  # Count records that fail at least one validation condition.

        table = table[valid_mask].copy()  # Retain only valid records and creates an independent DataFrame.

        logger.info(
            "Data validation removed %s invalid records.",
            invalid_count
        )

        return table

    
    def remove_duplicates(self, table):
        """Remove duplicate earthquake records using their event IDs."""

        # Identify repeated event IDs before removing them.
        duplicate_count = table.duplicated(
            subset = "event_id"
        ).sum()

        # Keep the first occurrence of each ID.
        table = table.drop_duplicates(
        subset="event_id",
        keep="first"
        ).copy()

        logger.info(
            """Remove %s duplicate earthquake records.""",
            duplicate_count
        )

        return table
    

    def detect_anomalies(self, table):
        """Identify unsually high earthquake magnitudes using IQR."""

        q1 = table["magnitude"].quantile(0.25)
        q3 = table["magnitude"].quantile(0.75)

        # Values above this upper fence are flagged as statistical outliers.
        iqr = q3 - q1
        upper_bound = q3 + (1.5 * iqr)

        anomalies = table[
            table["magnitude"] > upper_bound
        ]

        logger.info(
            """Detected %s magnitude anomalies.""",
            len(anomalies)
        )

        return anomalies  # Return anomalies separated rather than deleting potentially valid events.
    

    def generate_quality_report(self, raw_table, tidied_table, validated_table, final_table, anomalies):
        """Print a summary of the earthquake datset's quality."""

        report = {
            "Records retrieved:": len(raw_table),
            "Incomplete records removed:": len(raw_table) - len(tidied_table),
            "Invalid records removed:": len(tidied_table) - len(validated_table),
            "Duplicate records removed:": len(validated_table) - len(final_table),
            "Anomalies detected:": len(anomalies),
            "Final records:": len(final_table),
            "Missing values remaining:": int(final_table.isna().sum().sum())
        }

        print ("\n =======DATA QUALITY REPORT========")

        # Align the report labels and values.
        for metric, value in report.items():
            print(f"{metric:<30}: {value}")

        print ("=" * 35)

        return report


    def save_data(self, table):
        """Save the cleaned earthquake dataset as a CSV file."""

        # Create the DATA directory if it does not already exist.
        RAW_FILE.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        table.to_csv(RAW_FILE, index=False)  #index=False prevents pandas from adding an unnecessary row-column number.

        logger.info(
            "Saved %s cleaned records tp %s.",
            len(table),
            RAW_FILE
        )


def main():
    """Run the completeearthquake data pipeline."""

    api = EarthquakeAPI()
    processor = EarthquakeProcessor()

    data = api.get_data()
    raw_table= processor.parse_data(data)  # Parse the JSON records into a structured DataFrame.
    tidied_table = processor.tidy_data(raw_table)  # Rename columns, extract depth and format timestamps.
    tidied_table = processor.clean_text(tidied_table)  # Standardise location names by cleaning unnecessary whitespace.
    validated_table = processor.validate_data(tidied_table)  # Check that magnitudes and geographic coordinates contain values.
    final_table = processor.remove_duplicates(validated_table)  # Remove repeated events using their unique event IDs.
    anomalies = processor.detect_anomalies(final_table)  # Flag unusually high magnitudes without deleting those records.

    # Summarise the changes made throughout the processing pipeline.
    processor.generate_quality_report(
        raw_table,
        tidied_table,
        validated_table,
        final_table,
        anomalies
    )

    processor.save_data(final_table)  # Save the cleaned and validated dataset as a CSV file.
    
    print("\n", final_table.head())

if __name__ == "__main__":
    main()