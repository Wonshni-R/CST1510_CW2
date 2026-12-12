"""
Name :  Wonshni Reedoy
ai.py  "

Run it:  python ai.py
"""


import pandas as pd
from openai import OpenAI, OpenAIError


class AI_Manager:
    """Manage PULSE AI requests and earthquake data summaries."""

    AI_BASE_URL = "https://api.groq.com/openai/v1"
    AI_MODEL = "openai/gpt-oss-120b"

    SYSTEM_PROMPT = """
    You are PULSE AI, an assistant integrated into an earthquake monitoring application.
    Your role is to explain earthquake records, identify patterns and provide concise data-driven insights.

    Rules:
    - Base factual claims about records only on the supplied dataset.
    - Never invent earthquake events, statistics or measurements.
    - Distinguish observed patterns from possible explanations.
    - State when the dataset lacks requested information.
    - Never present observations as earthquake predictions.
    - Use clear, professional and accessible language.
    """

    def __init__(self, api_key=None, client=None):
        """Initialise the AI manager with an optional test client."""
        self.client = client or self.make_client(api_key)

    @classmethod
    def make_client(cls, api_key):
        """Create an OpenAI-compatible client connected to Groq."""
        if not api_key:
            raise ValueError("The AI API key is missing.")

        return OpenAI(
            api_key=api_key,
            base_url=cls.AI_BASE_URL
        )

    @staticmethod
    def build_data_summary(dataframe):
        """Convert earthquake records into a concise AI-readable summary."""
        if dataframe is None or dataframe.empty:
            return "No earthquake records are currently available."

        summary = [
            f"Total earthquake records: {len(dataframe)}",
            f"Available columns: {', '.join(dataframe.columns)}"
        ]

        numeric = dataframe.select_dtypes(include="number")
        if not numeric.empty:
            summary.append(
                "\nNumerical statistics:\n"
                + numeric.describe().round(2).to_string()
            )

        for column in ["place", "mag_type", "tsunami"]:
            if column in dataframe.columns:
                summary.append(
                    f"\n{column} distribution:\n"
                    + dataframe[column].value_counts(
                        dropna=False
                    ).head(10).to_string()
                )

        columns = [
            column for column in [
                "magnitude", "place", "depth_km", "tsunami", "time"
            ]
            if column in dataframe.columns
        ]

        if columns:
            summary.append(
                "\nSample earthquake records:\n"
                + dataframe[columns].head(5).to_string(index=False)
            )

        return "\n".join(summary)

    def ask(self, question, dataframe, history=None):
        """Generate a data-driven response using the Groq AI service."""
        if not question or not question.strip():
            raise ValueError("Please enter a question.")

        if dataframe is None or dataframe.empty:
            raise ValueError("No earthquake data is available.")

        messages = [
            {"role": "system", "content": self.SYSTEM_PROMPT},
            {
                "role": "system",
                "content": (
                    "Current PULSE earthquake dataset:\n"
                    + self.build_data_summary(dataframe)
                )
            }
        ]

        if history:
            messages.extend(history)

        messages.append({
            "role": "user",
            "content": question.strip()
        })

        try:
            response = self.client.chat.completions.create(
                model=self.AI_MODEL,
                messages=messages,
                temperature=0.3,
                max_tokens=700
            )
            return response.choices[0].message.content.strip()

        except OpenAIError as error:
            raise RuntimeError(
                "The AI service could not generate a response. "
                "Please try again later."
            ) from error

def make_client(api_key):
    """Create the PULSE AI client."""
    return AI_Manager.make_client(api_key)


def build_data_summary(dataframe):
    """Build a summary of the supplied earthquake records."""
    return AI_Manager.build_data_summary(dataframe)


def ask_ai(question, dataframe, api_key=None, history=None, client=None):
    """Generate an AI response using the existing application interface."""
    manager = AI_Manager(api_key, client)
    return manager.ask(question, dataframe, history)
