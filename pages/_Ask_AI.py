"""
Name:  Wonshni Reedoy
_Ask_AI.py

Run it: python Ask_AI.py
"""

import io
import json
import os
import subprocess
import tempfile
import wave
import shutil
import asyncio
import edge_tts

import numpy as np
import pandas as pd
import streamlit as st
import matplotlib.pyplot as plt
import plotly.graph_objects as go

from datetime import datetime

from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler

from app_model.records import RecordRepository
from app_model.session import SessionManager, TranslationManager
from app_model.db import connect_database
from app_model.ai import ask_ai, make_client


SUGGESTED_PROMPTS = [
    "Summarise the earthquake activity in the dataset.",
    "Which magnitude range occurs most frequently?",
    "Explain the relationship between magnitude and depth.",
    "Which regions have the highest earthquake activity?",
    "How has earthquake activity changed over time?",
    "Explain the tsunami-related records."
]


class AI_HistoryRepository:
    """Store each user's AI conversations in SQLite."""

    def __init__(self, connection):
        self.connection = connection
        self.create_table()

    def create_table(self):
        self.connection.execute("""
            CREATE TABLE IF NOT EXISTS ai_conversations (
                conversation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                title TEXT NOT NULL,
                messages TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        self.connection.commit()

    def create_conversation(self, user_id, title):
        timestamp = datetime.now().isoformat(timespec="seconds")
        cursor = self.connection.execute("""
            INSERT INTO ai_conversations
            (user_id, title, messages, created_at, updated_at)
            VALUES (?, ?, '[]', ?, ?)
        """, (str(user_id), title, timestamp, timestamp))
        self.connection.commit()
        return cursor.lastrowid

    def save_messages(self, conversation_id, user_id, messages):
        timestamp = datetime.now().isoformat(timespec="seconds")
        self.connection.execute("""
            UPDATE ai_conversations
            SET messages = ?, updated_at = ?
            WHERE conversation_id = ? AND user_id = ?
        """, (json.dumps(messages), timestamp, conversation_id, str(user_id)))
        self.connection.commit()

    def get_messages(self, conversation_id, user_id):
        result = self.connection.execute("""
            SELECT messages FROM ai_conversations
            WHERE conversation_id = ? AND user_id = ?
        """, (conversation_id, str(user_id))).fetchone()
        return json.loads(result[0]) if result else []

    def get_conversations(self, user_id):
        return self.connection.execute("""
            SELECT conversation_id, title, created_at, updated_at
            FROM ai_conversations WHERE user_id = ?
            ORDER BY updated_at DESC
        """, (str(user_id),)).fetchall()

    def delete_conversation(self, conversation_id, user_id):
        self.connection.execute("""
            DELETE FROM ai_conversations
            WHERE conversation_id = ? AND user_id = ?
        """, (conversation_id, str(user_id)))
        self.connection.commit()


class AIAudioManager:
    """Handle Groq transcription and cross-platform neural speech generation."""

    TRANSCRIPTION_MODEL = "whisper-large-v3-turbo"

    @staticmethod
    def transcribe(audio_file, api_key):
        """Convert a voice recording into text using Groq Whisper."""
        if audio_file is None:
            raise ValueError("No recording was provided.")

        client = make_client(api_key)
        result = client.audio.transcriptions.create(
            model=AIAudioManager.TRANSCRIPTION_MODEL,
            file=(
                getattr(audio_file, "name", "recording.wav"),
                audio_file.getvalue(),
                getattr(audio_file, "type", "audio/wav")
            ),
            response_format="text"
        )
        return result if isinstance(result, str) else result.text

    @staticmethod
    def generate_speech(text):
        """Generate speech using macOS or Microsoft Edge Neural TTS."""
        if not text or not text.strip():
            raise ValueError("There is no text to read.")

        # Use the native speech engine on macOS.
        if shutil.which("say") and shutil.which("afconvert"):
            aiff_path = wav_path = None

            try:
                with tempfile.NamedTemporaryFile(
                    suffix=".aiff", delete=False
                ) as file:
                    aiff_path = file.name

                with tempfile.NamedTemporaryFile(
                    suffix=".wav", delete=False
                ) as file:
                    wav_path = file.name

                subprocess.run(
                    ["say", "-o", aiff_path, text],
                    check=True, capture_output=True, text=True
                )

                subprocess.run(
                    [
                        "afconvert", aiff_path, wav_path,
                        "-f", "WAVE", "-d", "LEI16"
                    ],
                    check=True, capture_output=True, text=True
                )

                with open(wav_path, "rb") as audio_file:
                    return audio_file.read(), "audio/wav"

            finally:
                for path in (aiff_path, wav_path):
                    if path and os.path.exists(path):
                        os.remove(path)

        # Use Microsoft's neural voice on Streamlit Cloud.
        async def generate_audio():

            communicate = edge_tts.Communicate(
                text,
                voice="en-US-AriaNeural",
                rate="+0%",
                pitch="+0Hz"
            )

            audio = bytearray()

            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])

            if not audio:
                raise RuntimeError(
                    "Neural speech generation returned no audio."
                )

            return bytes(audio)

        return asyncio.run(generate_audio()), "audio/mpeg"

class AskAIPage:
    """Render and manage the PULSE AI experience."""

    def __init__(self):
        self.user_id = None
        self.api_key = None
        self.session_manager = None

    @staticmethod
    def T(text):
        """Translate interface labels using the saved language."""
        return TranslationManager.translate(text)

    def initialise(self):
        """Check authentication/API access and initialise page state."""
        self.session_manager = SessionManager()
        self.session_manager.init_session()

        if not self.session_manager.is_authenticated():
            st.warning(self.T("Please log in to access PULSE AI."))
            st.stop()

        self.user_id = st.session_state.get("user_id")
        if self.user_id is None:
            st.error(self.T("Your user session could not be identified."))
            st.stop()

        self.api_key = self.get_api_key()
        if not self.api_key:
            st.error(self.T("The AI API key is missing from Streamlit secrets."))
            st.stop()

        # Defaults are only applied once, preserving existing session data.
        defaults = {
            "ai_history": [], "ai_conversation_id": None,
            "ai_history_loaded": False, "ai_feedback": {},
            "ai_pending_question": None, "ai_briefing": None,
            "ai_interaction_mode": "Chat", "ai_voice_turn": 0,
            "ai_transcript": "", "ai_read_audio": None,
            "ai_read_audio_format": "audio/wav",
            "ai_seismic_audio": None, "ai_seismic_interpretation": None,
            "ai_earth_signature": None, "seismic_dna_image": None,
            "seismic_dna_matches": None, "seismic_dna_selected": None,
            "seismic_dna_interpretation": None,
            "seismic_dna_interpretation_id": None
        }
        for key, value in defaults.items():
            if key not in st.session_state:
                st.session_state[key] = value

        if not st.session_state.ai_history_loaded:
            self.load_latest_conversation()
            st.session_state.ai_history_loaded = True

    @staticmethod
    def get_api_key():
        try:
            return st.secrets["AI_API_KEY"]
        except (KeyError, FileNotFoundError):
            return None

    @staticmethod
    def get_records():
        connection = connect_database()
        try:
            return RecordRepository(connection).read_records()
        finally:
            connection.close()

    def history_repository(self):
        connection = connect_database()
        return connection, AI_HistoryRepository(connection)

    def load_latest_conversation(self):
        connection, repository = self.history_repository()
        try:
            conversations = repository.get_conversations(self.user_id)
            if conversations:
                conversation_id = conversations[0][0]
                st.session_state.ai_conversation_id = conversation_id
                st.session_state.ai_history = repository.get_messages(
                    conversation_id, self.user_id
                )
        finally:
            connection.close()

    def save_history(self):
        conversation_id = st.session_state.ai_conversation_id
        if conversation_id is None:
            return
        connection, repository = self.history_repository()
        try:
            repository.save_messages(
                conversation_id, self.user_id, st.session_state.ai_history
            )
        finally:
            connection.close()

    def create_conversation(self, title="New conversation"):
        connection, repository = self.history_repository()
        try:
            conversation_id = repository.create_conversation(self.user_id, title)
        finally:
            connection.close()
        st.session_state.ai_conversation_id = conversation_id
        st.session_state.ai_history = []
        st.session_state.ai_feedback = {}

    def new_conversation(self):
        st.session_state.ai_conversation_id = None
        st.session_state.ai_history = []
        st.session_state.ai_feedback = {}
        st.session_state.ai_pending_question = None
        st.session_state.ai_read_audio = None

    def select_conversation(self, conversation_id):
        connection, repository = self.history_repository()
        try:
            messages = repository.get_messages(conversation_id, self.user_id)
        finally:
            connection.close()
        st.session_state.ai_conversation_id = conversation_id
        st.session_state.ai_history = messages
        st.session_state.ai_feedback = {}
        st.session_state.ai_pending_question = None
        st.session_state.ai_read_audio = None

    def delete_conversation(self, conversation_id):
        connection, repository = self.history_repository()
        try:
            repository.delete_conversation(conversation_id, self.user_id)
        finally:
            connection.close()
        if st.session_state.ai_conversation_id == conversation_id:
            self.new_conversation()
        st.rerun()

    def generate_response(self, question):
        dataframe = self.get_records()
        history = st.session_state.ai_history.copy()
        if history and history[-1]["role"] == "user":
            history = history[:-1]
        return ask_ai(
            question, dataframe, api_key=self.api_key, history=history
        )

    def process_question(self, question):
        question = question.strip()
        if not question:
            return
        if st.session_state.ai_conversation_id is None:
            self.create_conversation(question[:50])

        st.session_state.ai_read_audio = None
        st.session_state.ai_history.append({"role": "user", "content": question})

        with st.spinner(self.T("PULSE AI is analysing the earthquake data...")):
            try:
                response = self.generate_response(question)
                st.session_state.ai_history.append(
                    {"role": "assistant", "content": response}
                )
                self.save_history()

                if st.session_state.ai_interaction_mode == "Voice":
                    try:
                        audio, audio_format = AIAudioManager.generate_speech(response)
                        st.session_state.ai_read_audio = audio
                        st.session_state.ai_read_audio_format = audio_format

                    except Exception as error:
                        st.warning(f"{self.T('Speech generation failed:')} {error}")
                        
            except Exception as error:
                if st.session_state.ai_history[-1]["role"] == "user":
                    st.session_state.ai_history.pop()
                st.error(f"{self.T('Unable to generate a response:')} {error}")

    def regenerate_response(self):
        history = st.session_state.ai_history
        if not history or history[-1]["role"] != "assistant":
            return
        history.pop()
        if not history or history[-1]["role"] != "user":
            return

        question = history[-1]["content"]
        with st.spinner(self.T("Regenerating response...")):
            try:
                history.append({
                    "role": "assistant",
                    "content": self.generate_response(question)
                })
                self.save_history()
            except Exception as error:
                st.error(f"{self.T('Unable to regenerate a response:')} {error}")

    def display_sidebar(self):
        """Show saved conversations and account-specific history controls."""
        with st.sidebar:
            st.subheader(self.T("Chat history"))
            if st.button(self.T("＋ New conversation"), use_container_width=True,
                         key="ai_new_conversation"):
                self.create_conversation()
                st.rerun()

            connection, repository = self.history_repository()
            try:
                conversations = repository.get_conversations(self.user_id)
            finally:
                connection.close()

            if not conversations:
                st.caption(self.T("No saved conversations yet."))

            for conversation in conversations:
                conversation_id, title = conversation[0], conversation[1]
                col1, col2 = st.columns([5, 1])
                with col1:
                    if st.button(title[:35], key=f"ai_select_{conversation_id}",
                                 use_container_width=True):
                        self.select_conversation(conversation_id)
                        st.rerun()
                with col2:
                    if st.button("🗑️", key=f"ai_delete_{conversation_id}",
                                 help=self.T("Delete conversation")):
                        self.delete_conversation(conversation_id)

    def display_suggestions(self):
        """Show suggested prompts and process a selected suggestion."""
        if st.session_state.ai_history:
            return

        st.markdown(f"### {self.T('Suggested prompts')}")
        columns = st.columns(2)
        for index, prompt in enumerate(SUGGESTED_PROMPTS):
            translated = self.T(prompt)
            with columns[index % 2]:
                if st.button(translated, key=f"ai_prompt_{index}",
                             use_container_width=True):
                    st.session_state.ai_pending_question = translated
                    st.rerun()

        pending = st.session_state.ai_pending_question
        if pending:
            st.session_state.ai_pending_question = None
            self.process_question(pending)
            st.rerun()

    def record_voice_message(self):
        audio_file = st.audio_input(
            self.T("Record your question"),
            key=f"ai_voice_input_{st.session_state.ai_voice_turn}"
        )
        if audio_file is None:
            return

        if st.button(self.T("Transcribe and send"),
                     key=f"ai_transcribe_{st.session_state.ai_voice_turn}"):
            try:
                with st.spinner(self.T("Transcribing your voice...")):
                    transcript = AIAudioManager.transcribe(audio_file, self.api_key)
                st.session_state.ai_transcript = transcript
                if transcript.strip():
                    self.process_question(transcript)
                st.session_state.ai_voice_turn += 1
                st.rerun()
            except Exception as error:
                st.error(f"{self.T('Voice transcription failed:')} {error}")

    def display_voice_input(self):
        st.markdown(f"#### {self.T('Voice input')}")
        self.record_voice_message()
        if st.session_state.ai_transcript:
            st.caption(
                f"{self.T('Last transcription:')} {st.session_state.ai_transcript}"
            )


    def display_history(self):
        """Render saved chat messages with response and feedback controls."""
        for index, message in enumerate(st.session_state.ai_history):
            role = message["role"]

            if role not in ("user", "assistant"):
                continue

            with st.chat_message(role):
                st.markdown(message["content"])

                if role != "assistant":
                    continue

                col1, col2, col3 = st.columns([1, 1, 4])

                with col1:
                    if st.button(
                        self.T("Copy response"),
                        key=f"ai_copy_{index}"
                    ):
                        st.code(message["content"])

                with col2:
                    if st.button(
                        self.T("Read aloud"),
                        key=f"ai_read_{index}"
                    ):
                        try:
                            with st.spinner(
                                self.T("Generating speech...")
                            ):
                                audio, audio_format = (
                                    AIAudioManager.generate_speech(
                                        message["content"]
                                    )
                                )

                                st.session_state.ai_read_audio = audio
                                st.session_state.ai_read_audio_format = audio_format

                        except Exception as error:
                            st.error(
                                f"{self.T('Speech generation failed:')} {error}"
                            )

                with col3:
                    if index == len(st.session_state.ai_history) - 1:
                        if st.button(
                            self.T("Regenerate a response"),
                            key=f"ai_regenerate_{index}"
                        ):
                            self.regenerate_response()
                            st.rerun()

                feedback = st.session_state.ai_feedback.get(index)

                col1, col2 = st.columns(2)

                with col1:
                    if st.button("👍", key=f"ai_like_{index}"):
                        st.session_state.ai_feedback[index] = "positive"

                with col2:
                    if st.button("👎", key=f"ai_dislike_{index}"):
                        st.session_state.ai_feedback[index] = "negative"

                if feedback:
                    st.caption(
                        self.T("Thank you for your feedback.")
                    )

        # Play the generated audio using its actual format.
        if st.session_state.ai_read_audio:
            st.audio(
                st.session_state.ai_read_audio,
                format=st.session_state.ai_read_audio_format
            )

            if st.button(
                self.T("⏹ Stop reading"),
                key="ai_stop_reading"
            ):
                st.session_state.ai_read_audio = None
                st.rerun()


    def display_chat(self):
        """Render chat/voice mode while preserving translated labels."""
        st.subheader(self.T("PULSE AI Assistant"))
        st.caption(self.T(
            "Ask questions about earthquake records, patterns and analytical insights."
        ))

        modes = {"Chat": self.T("Chat"), "Voice": self.T("Voice")}
        selected_label = modes[st.session_state.ai_interaction_mode]
        options = list(modes.values())
        if st.session_state.get("ai_mode_display") not in options:
            st.session_state["ai_mode_display"] = selected_label

        selected = st.segmented_control(
            self.T("Interaction mode"), options=options,
            key="ai_mode_display"
        )
        if selected:
            st.session_state.ai_interaction_mode = next(
                mode for mode, label in modes.items() if label == selected
            )

        self.display_suggestions()
        self.display_history()
        if st.session_state.ai_interaction_mode == "Voice":
            self.display_voice_input()
        else:
            question = st.chat_input(
                self.T("Ask PULSE AI about earthquake activity...")
            )
            if question:
                self.process_question(question)
                st.rerun()

    def build_report_summary(self, dataframe):
        """Calculate descriptive statistics for the downloadable briefing."""
        data = dataframe.copy()
        sections = [
            self.T("PULSE EARTHQUAKE BRIEFING"),
            f"{self.T('Total earthquake records')}: {len(data):,}"
        ]

        for column, label in [
            ("magnitude", "Magnitude"), ("depth_km", "Depth")
        ]:
            if column not in data.columns:
                continue
            values = pd.to_numeric(data[column], errors="coerce").dropna()
            if values.empty:
                continue
            if column == "magnitude":
                sections.extend([
                    f"{self.T('Average magnitude')}: {values.mean():.2f}",
                    f"{self.T('Highest magnitude')}: {values.max():.2f}",
                    f"{self.T('Lowest magnitude')}: {values.min():.2f}",
                    f"{self.T('Median magnitude')}: {values.median():.2f}"
                ])
            else:
                sections.extend([
                    f"{self.T('Average depth')}: {values.mean():.2f} km",
                    f"{self.T('Median depth')}: {values.median():.2f} km"
                ])

        if "tsunami" in data.columns:
            tsunami = pd.to_numeric(data["tsunami"], errors="coerce").fillna(0)
            sections.append(
                f"{self.T('Tsunami-related records')}: {int((tsunami > 0).sum()):,}"
            )

        if "time" in data.columns:
            dates = pd.to_datetime(data["time"], errors="coerce", utc=True).dropna()
            if not dates.empty:
                sections.extend([
                    f"{self.T('Earliest recorded date')}: {dates.min()}",
                    f"{self.T('Latest recorded date')}: {dates.max()}"
                ])

        if "place" in data.columns:
            locations = data["place"].dropna().value_counts()
            if not locations.empty:
                sections.append(
                    f"{self.T('Most frequent location')}: "
                    f"{locations.index[0]} ({locations.iloc[0]} {self.T('records')})"
                )

        sections.append(self.T(
            "These statistics describe the available records and are not earthquake predictions."
        ))
        return sections

    def create_pdf(self):
        """Build a PDF briefing in memory; no temporary report file is needed."""
        summary = self.build_report_summary(self.get_records())
        buffer = io.BytesIO()
        document = SimpleDocTemplate(
            buffer, pagesize=A4, title=self.T("PULSE Earthquake Briefing")
        )
        styles = getSampleStyleSheet()
        content = [
            Paragraph(escape(self.T("PULSE Earthquake Briefing")), styles["Title"]),
            Spacer(1, 12),
            Paragraph(escape(self.T(
                "Platform for Understanding and Locating Seismic Events"
            )), styles["Normal"]),
            Spacer(1, 18),
            Paragraph(escape(self.T("Earthquake Data Overview")), styles["Heading2"]),
            Spacer(1, 8)
        ]
        for line in summary:
            content.extend([
                Paragraph(escape(line), styles["BodyText"]),
                Spacer(1, 7)
            ])
        content.extend([
            Spacer(1, 15),
            Paragraph(
                escape(f"{self.T('Generated on')} "
                       f"{datetime.now().strftime('%d %B %Y, %H:%M')}"),
                styles["Italic"]
            )
        ])
        document.build(content)
        buffer.seek(0)
        return buffer

    def display_briefing(self):
        st.subheader(self.T("Earthquake PDF Briefing"))
        st.write(self.T(
            "Generate a downloadable report containing an overview of the earthquake records and statistics."
        ))
        if st.button(self.T("Generate PDF briefing")):
            with st.spinner(self.T("Preparing your briefing...")):
                try:
                    st.session_state.ai_briefing = self.create_pdf()
                    st.success(self.T("Your PDF briefing is ready."))
                except Exception as error:
                    st.error(f"{self.T('Unable to create PDF:')} {error}")

        if st.session_state.ai_briefing:
            st.download_button(
                self.T("Download PDF briefing"),
                data=st.session_state.ai_briefing,
                file_name="PULSE_Earthquake_Briefing.pdf",
                mime="application/pdf"
            )

    @staticmethod
    def generate_waveform(audio):
        """Extract mono waveform samples and their time axis from WAV bytes."""
        with wave.open(io.BytesIO(audio), "rb") as audio_file:
            sample_rate = audio_file.getframerate()
            channels = audio_file.getnchannels()
            frames = audio_file.readframes(audio_file.getnframes())

        waveform = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768
        if channels > 1:
            waveform = waveform.reshape(-1, channels).mean(axis=1)
        return np.arange(len(waveform)) / sample_rate, waveform

    def display_waveform(self, audio):
        """Plot the generated seismic audio waveform."""
        time_axis, waveform = self.generate_waveform(audio)
        figure = go.Figure()
        figure.add_trace(go.Scatter(
            x=time_axis, y=waveform, mode="lines",
            line=dict(color="#E58AAE", width=1),
            name=self.T("Seismic waveform")
        ))
        figure.update_layout(
            title=self.T("Earthquake Audio Waveform"),
            xaxis_title=self.T("Time (seconds)"),
            yaxis_title=self.T("Amplitude"),
            height=350, template="plotly_dark"
        )
        st.plotly_chart(figure, use_container_width=True, key="seismic_waveform")

    @staticmethod
    def generate_seismic_audio(dataframe, profile):
        """Sonify each valid earthquake; magnitude/depth affect its sound."""
        data = dataframe.copy()
        if "magnitude" not in data.columns:
            raise ValueError("Magnitude data is unavailable.")
        data["magnitude"] = pd.to_numeric(data["magnitude"], errors="coerce")
        data = data.dropna(subset=["magnitude"])
        if data.empty:
            raise ValueError("No valid earthquake magnitudes were found.")
        if "time" in data.columns:
            data = data.sort_values("time")

        profiles = {
            "Balanced": (90, 900),
            "Low-frequency": (45, 400),
            "High-frequency": (220, 1600)
        }
        if profile not in profiles:
            raise ValueError("Invalid sound profile.")

        minimum_frequency, maximum_frequency = profiles[profile]
        sample_rate, gap = 22050, 0.035
        audio_parts = []

        for index, row in enumerate(data.itertuples(index=False)):
            magnitude = float(np.clip(row.magnitude, 0, 10))
            try:
                depth = float(getattr(row, "depth_km", 10))
                if not np.isfinite(depth):
                    depth = 10
            except (TypeError, ValueError):
                depth = 10
            try:
                significance = float(getattr(row, "significance", 100))
                if not np.isfinite(significance):
                    significance = 100
            except (TypeError, ValueError):
                significance = 100

            frequency = minimum_frequency * (
                (maximum_frequency / minimum_frequency) ** (magnitude / 10)
            )
            frequency *= 1 - min(max(depth, 0), 700) / 700 * 0.25
            duration = 0.18 + magnitude / 10 * 0.10
            time_axis = np.linspace(
                0, duration, int(sample_rate * duration), endpoint=False
            )

            # Shape each event with attack/decay and a deterministic noise layer.
            attack_length = min(int(sample_rate * 0.025), len(time_axis))
            envelope = np.ones(len(time_axis))
            envelope[:attack_length] = np.linspace(0, 1, attack_length)
            envelope *= np.exp(-4 * time_axis / duration)

            phase = 2 * np.pi * frequency * time_axis
            tone = (
                0.55 * np.sin(phase)
                + 0.25 * np.sin(phase * 1.8)
                + 0.12 * np.sin(phase * 2.7)
            )
            rng = np.random.default_rng(index)
            noise_points = rng.normal(0, 1, 45)
            noise = np.interp(
                np.linspace(0, 44, len(time_axis)),
                np.arange(45), noise_points
            )
            noise /= max(np.max(np.abs(noise)), 1e-8)
            intensity = (
                0.20 + magnitude / 10 * 0.55
            ) * (
                0.85 + min(max(significance, 0), 1000) / 1000 * 0.15
            )
            sound = (tone + noise * 0.12) * envelope * intensity
            audio_parts.extend([
                sound.astype(np.float32),
                np.zeros(int(sample_rate * gap), dtype=np.float32)
            ])

        waveform = np.concatenate(audio_parts)
        peak = np.max(np.abs(waveform))
        if peak > 1:
            waveform /= peak
        samples = np.clip(waveform * 32767, -32768, 32767).astype(np.int16)

        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as audio_file:
            audio_file.setnchannels(1)
            audio_file.setsampwidth(2)
            audio_file.setframerate(sample_rate)
            audio_file.writeframes(samples.tobytes())
        return buffer.getvalue()

    def prepare_seismic_dna(self, dataframe):
        """Validate and clean the numerical fields used in Seismic DNA."""
        features = ["magnitude", "depth_km", "significance", "tsunami"]
        required = ["row_id", "event_id", "place", "time"] + features
        missing = [column for column in required if column not in dataframe.columns]
        if missing:
            raise ValueError(f"Missing DNA columns: {', '.join(missing)}")

        dna = dataframe[required].copy()
        for column in features:
            dna[column] = pd.to_numeric(dna[column], errors="coerce")
        dna = dna.replace([np.inf, -np.inf], np.nan).dropna(subset=features)
        dna = dna.reset_index(drop=True)
        if dna.empty:
            raise ValueError("No valid earthquake records are available.")
        return dna

    def discover_similar_earthquakes(self, dataframe, selected_row_id, count=5):
        """Find nearest numerical profiles; this is similarity, not prediction."""
        dna = self.prepare_seismic_dna(dataframe)
        selected = dna[dna["row_id"] == selected_row_id]
        if selected.empty:
            raise ValueError("The selected earthquake has no valid DNA profile.")
        if len(dna) < 2:
            raise ValueError("At least two valid records are required.")

        features = ["magnitude", "depth_km", "significance", "tsunami"]
        scaled = StandardScaler().fit_transform(dna[features])
        model = NearestNeighbors(
            n_neighbors=min(count + 1, len(dna)), metric="euclidean"
        ).fit(scaled)

        selected_index = selected.index[0]
        distances, indices = model.kneighbors(
            scaled[selected_index].reshape(1, -1)
        )
        matches = []
        for distance, index in zip(distances[0], indices[0]):
            if index == selected_index:
                continue
            match = dna.iloc[index].copy()
            match["distance"] = float(distance)
            matches.append(match)
        return pd.DataFrame(matches)

    def generate_individual_dna(self, record):
        """Create an abstract polar artwork from one earthquake's fingerprint."""
        features = ["magnitude", "depth_km", "significance", "tsunami"]
        values = np.asarray([float(record[key]) for key in features], dtype=float)
        values = np.nan_to_num(values, nan=0.0, posinf=0.0, neginf=0.0)
        values /= np.max(np.abs(values)) or 1

        angles = np.linspace(0, 2 * np.pi, 500)
        figure, axis = plt.subplots(
            figsize=(6, 6), subplot_kw={"projection": "polar"}
        )
        colours = ["#D69AB0", "#B49ABF", "#A65C7B", "#8176A8"]
        for index, value in enumerate(values):
            radius = 1 + value * np.sin((index + 1) * angles * 3)
            axis.plot(
                angles, radius, color=colours[index],
                linewidth=1.8, alpha=0.85
            )
            axis.fill_between(
                angles, 0, radius, color=colours[index], alpha=0.09
            )

        axis.set_axis_off()
        figure.patch.set_alpha(0)
        axis.set_facecolor("none")
        figure.tight_layout()
        output = io.BytesIO()
        figure.savefig(
            output, format="png", dpi=180,
            transparent=True, bbox_inches="tight"
        )
        plt.close(figure)
        return output.getvalue()

    @staticmethod
    def generate_earth_signature(dataframe):
        """Create collective abstract artwork from the earthquake dataset."""
        data = dataframe.copy()
        required = ["magnitude", "depth_km", "significance"]
        missing = [column for column in required if column not in data.columns]
        if missing:
            raise ValueError(f"Missing artwork features: {', '.join(missing)}")

        for column in required:
            data[column] = pd.to_numeric(data[column], errors="coerce")
        data = data.replace([np.inf, -np.inf], np.nan).dropna(subset=required)
        if data.empty:
            raise ValueError("No valid earthquake records are available.")
        data = data.tail(500)

        # Scale each measurement so no single unit dominates the artwork.
        def normalise(values):
            minimum, maximum = np.min(values), np.max(values)
            return (
                np.full(len(values), 0.5) if maximum == minimum
                else (values - minimum) / (maximum - minimum)
            )

        magnitudes, depths, significance = [
            normalise(data[column].to_numpy()) for column in required
        ]
        angles = np.linspace(0, 2 * np.pi, len(data), endpoint=False)
        figure, axis = plt.subplots(
            figsize=(8, 8), subplot_kw={"projection": "polar"}
        )
        colours = ["#D69AB0", "#B49ABF", "#A65C7B", "#8176A8"]

        for index, angle in enumerate(angles):
            radius = 0.35 + magnitudes[index] * 0.45 + significance[index] * 0.35
            axis.plot(
                [angle, angle + 0.12 + magnitudes[index] * 0.2],
                [0.15, radius],
                color=colours[index % len(colours)],
                linewidth=1 + significance[index] * 2,
                alpha=0.35 + magnitudes[index] * 0.45
            )
            axis.scatter(
                angle, radius, s=8 + magnitudes[index] * 35,
                color=colours[index % len(colours)], alpha=0.7
            )

        axis.set_facecolor("#17121A")
        figure.patch.set_facecolor("#17121A")
        axis.grid(color="#B49ABF", alpha=0.12)
        axis.set_axis_off()
        figure.tight_layout()
        output = io.BytesIO()
        figure.savefig(
            output, format="png", dpi=200,
            facecolor=figure.get_facecolor(), bbox_inches="tight"
        )
        plt.close(figure)
        return output.getvalue()

    def display_earth_signature(self, dataframe):
        """Display collective artwork, individual DNA, matches and AI analysis."""
        st.markdown("---")
        st.subheader(self.T("Earth's Signature"))
        st.caption(self.T("Every earthquake leaves a unique signature."))
        st.write(self.T(
            "Explore the collective visual identity of earthquake activity "
            "and discover individual seismic fingerprints."
        ))

        if st.button(self.T("Generate Earth's Signature"),
                     key="generate_earth_signature"):
            try:
                with st.spinner(self.T("Creating your seismic artwork...")):
                    st.session_state.ai_earth_signature = (
                        self.generate_earth_signature(dataframe)
                    )
            except Exception as error:
                st.error(f"{self.T('Artwork generation failed:')} {error}")

        artwork = st.session_state.ai_earth_signature
        if artwork:
            st.image(
                artwork, caption=self.T("Every tremor, a story waiting to unfold."),
                width=650
            )
            st.caption(
                f"{self.T('Generated using')} {len(dataframe)} "
                f"{self.T('earthquake records.')}"
            )
            st.download_button(
                self.T("Download artwork"), data=artwork,
                file_name="PULSE_Earths_Signature.png",
                mime="image/png", key="download_earth_signature"
            )

        st.markdown("---")
        st.subheader(self.T("Seismic DNA"))
        st.write(self.T(
            "Every earthquake has a numerical fingerprint. Select an event "
            "to visualise its DNA and discover similar numerical profiles."
        ))

        try:
            dna = self.prepare_seismic_dna(dataframe)
            selected_id = st.selectbox(
                self.T("Select an earthquake"),
                options=dna["row_id"].tolist(),
                format_func=lambda row_id: (
                    f"{dna.loc[dna['row_id'] == row_id, 'event_id'].iloc[0]} — "
                    f"{dna.loc[dna['row_id'] == row_id, 'place'].iloc[0]}"
                ),
                key="seismic_dna_selection"
            )
            selected = dna[dna["row_id"] == selected_id].iloc[0]

            col1, col2, col3 = st.columns(3)
            col1.metric("Magnitude", f"{selected['magnitude']:.2f}")
            col2.metric("Depth", f"{selected['depth_km']:.2f} km")
            col3.metric("Significance", int(selected["significance"]))

            if st.button(self.T("Generate Seismic DNA"),
                         key="generate_individual_dna"):
                with st.spinner(self.T("Analysing seismic characteristics...")):
                    st.session_state.seismic_dna_image = (
                        self.generate_individual_dna(selected)
                    )
                    st.session_state.seismic_dna_matches = (
                        self.discover_similar_earthquakes(dataframe, selected_id)
                    )
                    st.session_state.seismic_dna_selected = selected_id
                    st.session_state.seismic_dna_interpretation = None
                    st.session_state.seismic_dna_interpretation_id = None

            if st.session_state.seismic_dna_selected == selected_id:
                fingerprint = st.session_state.seismic_dna_image
                if fingerprint:
                    st.image(
                        fingerprint,
                        caption=self.T("Individual Seismic DNA fingerprint"),
                        width=500
                    )
                    st.download_button(
                        self.T("Download Seismic DNA"), data=fingerprint,
                        file_name=f"PULSE_Seismic_DNA_{selected['event_id']}.png",
                        mime="image/png", key="download_individual_dna"
                    )

                matches = st.session_state.seismic_dna_matches
                if matches is not None and not matches.empty:
                    st.markdown("#### " + self.T("Similar Earthquakes"))
                    st.caption(self.T(
                        "Ranked by standardised numerical distance. Smaller "
                        "distances indicate more similar numerical profiles."
                    ))
                    st.dataframe(
                        matches[[
                            "event_id", "place", "magnitude", "depth_km",
                            "significance", "distance"
                        ]].round(3),
                        hide_index=True, use_container_width=True
                    )

                st.markdown("---")
                st.subheader(self.T("AI Seismic Interpretation"))
                st.write(self.T(
                    "Interpret the selected earthquake's numerical fingerprint "
                    "and its closest matches."
                ))

                if st.button(self.T("Interpret Seismic DNA"),
                             key="interpret_seismic_dna"):
                    profile = {
                        key: (
                            selected[key].item()
                            if isinstance(selected[key], np.generic)
                            else selected[key]
                        )
                        for key in [
                            "event_id", "place", "magnitude", "depth_km",
                            "significance", "tsunami"
                        ]
                    }
                    comparison = matches[[
                        "event_id", "place", "magnitude", "depth_km",
                        "significance", "distance"
                    ]].to_dict(orient="records") if matches is not None else []

                    question = (
                        "Interpret this Seismic DNA profile using only the "
                        "provided information.\n\n"
                        f"Selected earthquake:\n{json.dumps(profile, default=str)}\n\n"
                        f"Closest numerical matches:\n"
                        f"{json.dumps(comparison, default=str)}\n\n"
                        "Use headings: Earthquake Profile; Distinctive "
                        "Characteristics; Similarity Analysis; Scientific "
                        "Context and Limitations. Explain that numerical "
                        "similarity does not prove identical geological "
                        "conditions or future behaviour. Do not invent facts "
                        "or predict earthquakes."
                    )
                    try:
                        with st.spinner(self.T("Interpreting seismic characteristics...")):
                            st.session_state.seismic_dna_interpretation = ask_ai(
                                question, dataframe,
                                api_key=self.api_key, history=[]
                            )
                            st.session_state.seismic_dna_interpretation_id = selected_id
                    except Exception as error:
                        st.error(f"{self.T('AI interpretation failed:')} {error}")

                interpretation = st.session_state.seismic_dna_interpretation
                if (
                    interpretation
                    and st.session_state.seismic_dna_interpretation_id == selected_id
                ):
                    st.markdown("#### " + self.T("Interpretation"))
                    st.markdown(interpretation)
                    st.download_button(
                        self.T("Download AI interpretation"),
                        data=interpretation,
                        file_name="PULSE_Seismic_DNA_Interpretation.txt",
                        mime="text/plain",
                        key="download_seismic_interpretation"
                    )

        except Exception as error:
            st.error(f"{self.T('Seismic DNA analysis failed:')} {error}")

    def display_sound_lab(self):
        """Display sonification, waveform, audio interpretation and DNA tools."""
        st.subheader(self.T("Seismic Sound Lab"))
        st.write(self.T(
            "Explore earthquake activity through data-driven sound and waveform visualisation."
        ))

        profile = st.selectbox(
            self.T("Sound profile"),
            ["Balanced", "Low-frequency", "High-frequency"],
            key="seismic_sound_profile", format_func=self.T
        )
        dataframe = self.get_records()
        valid_records = dataframe.copy()
        valid_records["magnitude"] = pd.to_numeric(
            valid_records["magnitude"], errors="coerce"
        )
        valid_records = valid_records.dropna(subset=["magnitude"])

        if st.button(self.T("Generate seismic audio"),
                     key="generate_seismic_audio"):
            st.session_state.ai_seismic_audio = None
            st.session_state.ai_seismic_interpretation = None
            try:
                with st.spinner(
                    f"{self.T('Converting')} {len(valid_records)} "
                    f"{self.T('earthquake records...')}"
                ):
                    st.session_state.ai_seismic_audio = (
                        self.generate_seismic_audio(dataframe, profile)
                    )
            except Exception as error:
                st.error(f"{self.T('Audio generation failed:')} {error}")

        audio = st.session_state.ai_seismic_audio
        if audio:
            with wave.open(io.BytesIO(audio), "rb") as audio_file:
                duration = audio_file.getnframes() / audio_file.getframerate()

            st.markdown(f"#### {self.T('Generated seismic audio')}")
            col1, col2 = st.columns(2)
            col1.metric(self.T("Earthquakes represented"), len(valid_records))
            col2.metric(self.T("Audio duration"), f"{duration:.1f} {self.T('seconds')}")
            st.audio(audio, format="audio/wav")
            self.display_waveform(audio)
            st.download_button(
                self.T("Download seismic audio"), data=audio,
                file_name="PULSE_Seismic_Sound.wav", mime="audio/wav"
            )
            st.caption(self.T(
                "Each valid earthquake produces an individual sound event. "
                "Magnitude influences pitch, duration and intensity; depth "
                "influences the dominant frequency."
            ))

            if st.button(self.T("Interpret seismic sound"),
                         key="interpret_seismic_sound"):
                question = (
                    "Explain the earthquake patterns represented by this "
                    "generated sonification. Describe how magnitude, depth "
                    "and significance influence the sound. Do not claim to "
                    "have listened to the audio."
                )
                try:
                    with st.spinner(self.T("Analysing earthquake patterns...")):
                        st.session_state.ai_seismic_interpretation = ask_ai(
                            question, dataframe, api_key=self.api_key
                        )
                except Exception as error:
                    st.error(f"{self.T('Interpretation failed:')} {error}")

        if st.session_state.ai_seismic_interpretation:
            st.markdown(f"#### {self.T('AI interpretation')}")
            st.write(st.session_state.ai_seismic_interpretation)

        self.display_earth_signature(dataframe)

    def run(self):
        """Initialise the page and display its three main sections."""
        self.initialise()
        self.display_sidebar()
        st.title(self.T("PULSE AI"))
        st.caption(self.T("Beneath the surface. Beyond the ordinary."))

        chat_tab, sound_tab, briefing_tab = st.tabs([
            self.T("AI Chat"), self.T("Seismic Intelligence Lab"),
            self.T("PDF Briefing")
        ])
        with chat_tab:
            self.display_chat()
        with sound_tab:
            self.display_sound_lab()
        with briefing_tab:
            self.display_briefing()


page = AskAIPage()
page.run()
