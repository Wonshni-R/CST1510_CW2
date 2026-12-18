<div align="center">

# PULSE
**Platform for Understanding and Locating Seismic Events**

*Beneath the surface. Beyond the ordinary.*

[![Python](https://img.shields.io/badge/Python-3.14-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-App-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)

[Live App](https://pulse-seismicmonitoring.streamlit.app)

</div>


## About

PULSE (Platform for Understanding and Locating Seismic Events) is an intelligent web application designed to help users explore, analyse and manage earthquake data.

It uses earthquake records from the USGS to provide interactive visualisations, data management tools and AI-assisted insights into seismic activity.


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


## Tech Stack

| Category | Technology |
|---|---|
| Programming Language | Python |
| Web Framework | Streamlit |
| Database | SQLite |
| Data Processing | Pandas, NumPy |
| Data Visualisation | Plotly, Matplotlib |
| Authentication and Security | Bcrypt, Streamlit Secrets |
| Machine Learning | Scikit-learn |
| AI Integration | Groq API |
| Speech Recognition | OpenAI Whisper |
| Text-to-Speech | Edge TTS |
| Data Source | USGS Earthquake API |
| PDF Generation | ReportLab |
| Translation | Argos Translate |


## Getting Started

### Prerequisites
```bash
git clone https://github.com/Wonshni-R/CST1510_CW2.git
cd CST1510_CW2
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt  # Create dependencies
python fetch_data.py            
python load_data.py               
streamlit run main.py
```


## Configuration
API keys are stored in `.streamlit/secrets.toml`.  **Never commit this file.**

The `.streamlit/` directory contains:
- `config.toml` 
- `secrets.toml` 


## Usage
1. Launch PULSE using Streamlit.
2. Register a new account or log in with existing credentials.
3. Navigate through the application using the sidebar.
4. Use the Dashboard to explore earthquake activity and visualisations.
5. Access the Data page to browse, search, filter and manage earthquake records.
6. Access the Manage page to manage account-related settings and administrative functions.
7. Use PULSE AI to ask questions about the available seismic dataset.
8. Explore additional tools, including Seismic DNA, Sound Lab, audio interaction and PDF reports.


## Security
- **Password Hashing:** User passwords are securely hashed using bcrypt.
- **SQL Injection Protection:** Parameterised SQL queries are used for database operations.
- **Secret Management:** API keys and sensitive credentials are stored using Streamlit secrets.
- **Authentication:** User authentication and role-based access control help protect application features.
- **OTP Verification:** Time-limited one-time passwords provide an additional verification layer.
- **CAPTCHA:** CAPTCHA challenges help protect against automated login attempts.
- **Session Management:** Session state is used to manage authenticated user sessions.
- **Activity Monitoring:** Application activity and security events are logged.
- **API keys** are kept in `.streamlit/secrets.toml`, which is listed in `.gitignore`.
- **Protected pages** check `st.session_state` and redirect logged-out users to the login page.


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


## Testing
Automated tests are included in the `tests/` directory.

Tests can be discovered and executed using the **Testing** panel in Visual Studio Code.


## Deployment
PULSE is deployed using Streamlit Community Cloud.

To deploy your own instance:
1. Push the project repository to GitHub.
2. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/).
3. Create a new app and connect your GitHub repository.
4. Configure the required secrets in the app settings.
5. Deploy the application.


## Author
**Name:** Wonshni Reedoy

**Student ID:** M01126021

**GitHub:** [CST1510_CW2](https://github.com/Wonshni-R/CST1510_CW2)


## Acknowledgements
- **USGS:** [USGS Earthquake API Documentation](https://earthquake.usgs.gov/fdsnws/event/1/query)
- **Streamlit:** Web application framework.
- **Python Libraries:** [Streamlit](https://docs.streamlit.io/), [bcrypt](https://pypi.org/project/bcrypt/), [pandas](https://pandas.pydata.org/)


## License
This project was developed as part of the CST1510 coursework at Middlesex University Mauritius.