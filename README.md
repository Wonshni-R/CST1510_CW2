
# PULSE
**Platform for Understanding and Locating Seismic Events**

*Beneath the surface. Beyond the ordinary.*


## Features

- **Interactive Dashboard** – Explore earthquake activity through interactive maps, magnitude charts and time-based filters.
- **Earthquake Data Management** – Browse, filter, organise and manage seismic records.
- **PULSE AI** – Ask questions about earthquake data and receive AI-assisted insights.
- **Seismic DNA** – Identify similarities between earthquake events using machine learning.
- **Sound Lab** – Transform seismic measurements into audio representations.
- **Audio Interaction** – Use speech input and audio responses to interact with the application.
- **PDF Reports** – Generate downloadable earthquake briefings.
- **Translation** – Access interface content in English and French.
- **Account & Security Management** – User authentication, password hashing, OTP verification, CAPTCHA and activity monitoring.


### Installation
Clone the repository

```bash
git clone https://github.com/Wonshni-R/CST1510_CW2.git
cd CST1510_CW2
```


### Create a virtual environment
```bash
python3 -m venv venv
source venv/bin/activate
```


### Install dependencies
```bash
pip install -r requirements.txt
```


## Configuration
The `.streamlit/` directory contains:
- `config.toml` 
- `secrets.toml` 

Ensure the required credentials are configured in `streamlit/secrets.toml`.


## Running the Application
Start PULSE using Streamlit:
```bash
streamlit run main.py
```

Alternatively, access the deployed application:
[Launch PULSE](https://pulse-seismicmonitoring.streamlit.app)


## Project Structure
```text
CST1510_CW2/
├── .streamlit/
│   ├── config.toml
│   └── secrets.toml
├── .vscode/
│   ├── settings.json
├── app_model/
│   ├── __init__.py
│   ├── ai.py
│   ├── db.py
│   ├── records.py
│   ├── schema.py
│   ├── session.py
│   ├── test_database.py
│   └── users.py
├── DATA/
│   ├── profiles/
│   ├── app.db
│   ├── raw.csv
│   └── users.txt
├── pages/
│   ├── _Ask_AI.py
│   ├── _Dashboard.py
│   ├── _Data.py
│   └── _Manage.py
├── tests/
│   └── test_project.py
├── .gitignore
├── auth.py
├── fetch_data.py
├── load_data.py
├── main.py
├── packages.txt
├── README.md
├── requirements.txt
```


## Data Source
Earthquake data is retrieved from the **United States Geological Survey (USGS)**.

- **Format:** GeoJSON
- **Service:** FDSN Event Web Service
- **Source:** [USGS Earthquake API Documentation](https://earthquake.usgs.gov/fdsnws/event/1/query)


## Testing
Automated tests are included in the `tests/` directory.

Tests can be discovered and executed using the **Testing** panel in Visual Studio Code.


## Repository
[View the PULSE GitHub Repository](https://github.com/Wonshni-R/CST1510_CW2)