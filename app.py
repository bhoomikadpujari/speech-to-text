
import os
import json
import asyncio

from flask import Flask, jsonify, render_template, request
from flask_sock import Sock
from dotenv import load_dotenv

from google import genai
from google.genai import types

from database import get_connection

# Load environment variables
load_dotenv()

app = Flask(__name__)
sock = Sock(app)

API_KEY = os.getenv("GEMINI_API_KEY")
MODEL_NAME = "gemini-3.5-transcribe-live"


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/test-db")
def test_db():
    connection = get_connection()

    if connection:
        connection.close()
        return jsonify({
            "message": "Python connected to MySQL successfully!"
        })

    return jsonify({
        "message": "Database connection failed!"
    }), 500


# Send JSON messages to browser
async def send_to_browser(ws, data):
    await asyncio.to_thread(ws.send, json.dumps(data))


# Real-time transcription WebSocket
@sock.route("/ws/transcribe")
def transcribe(ws):

    if not API_KEY:
        ws.send(json.dumps({
            "type": "error",
            "message": "Gemini API key not configured."
        }))
        return

    async def run_live_session():

        # Receive the selected language from the browser
        initial_message = await asyncio.to_thread(ws.receive)

        selected_language = "auto"

        if initial_message:
            try:
                settings = json.loads(initial_message)

                if settings.get("type") == "config":
                    selected_language = settings.get(
                        "language", "auto"
                    )

            except (json.JSONDecodeError, TypeError):
                selected_language = "auto"

        # Allow only languages supported by the dropdown
        supported_languages = {
            "en-US", "hi-IN", "kn-IN",
            "te-IN", "ta-IN", "mr-IN"
        }

        if selected_language == "auto":
            language_codes = []
        elif selected_language in supported_languages:
            language_codes = [selected_language]
        else:
            language_codes = []


        client = genai.Client(
            api_key=API_KEY,
            http_options={"api_version": "v1beta"}
        )

        config = types.LiveConnectConfig(
            response_modalities=["TEXT"],
            input_audio_transcription=types.AudioTranscriptionConfig(
                language_codes=language_codes
            )
        )

        async with client.aio.live.connect(
            model=MODEL_NAME,
            config=config
        ) as session:

            stop_requested = asyncio.Event()

            await send_to_browser(ws, {
                "type": "ready",
                "message": "Connected to Gemini Live Transcription!"
            })

            # Receive audio from browser and forward it to Gemini
            async def send_audio_to_gemini():

                try:
                    while True:

                        data = await asyncio.to_thread(ws.receive)

                        if data is None:
                            break

                        if isinstance(data, str):

                            if data == "STOP":
                                break

                            continue

                        await session.send_realtime_input(
                            audio=types.Blob(
                                data=data,
                                mime_type="audio/pcm;rate=16000"
                            )
                        )

                finally:
                    stop_requested.set()

                    try:
                        await session.send_realtime_input(
                            audio_stream_end=True
                        )
                    except Exception:
                        pass

            # Receive transcription from Gemini
            async def receive_transcription():

                while True:

                    async for response in session.receive():

                        content = response.server_content

                        if not content:
                            continue

                        # Partial live transcription
                        if content.interim_input_transcription:

                            text = (
                                content.interim_input_transcription.text
                            )

                            if text:
                                await send_to_browser(ws, {
                                    "type": "interim",
                                    "text": text
                                })

                        # Finalized transcription
                        if content.input_transcription:

                            text = content.input_transcription.text or ""

                            await send_to_browser(ws, {
                                "type": "final",
                                "text": text
                            })

                            if stop_requested.is_set():
                                await send_to_browser(ws, {
                                    "type": "done"
                                })
                                return

                    if stop_requested.is_set():
                        await send_to_browser(ws, {
                            "type": "done"
                        })
                        return

            sender = asyncio.create_task(send_audio_to_gemini())
            receiver = asyncio.create_task(receive_transcription())

            try:
                await sender

                # Allow the final transcription to arrive
                await asyncio.wait_for(receiver, timeout=8)

            except asyncio.TimeoutError:
                receiver.cancel()

                await send_to_browser(ws, {
                    "type": "done"
                })

            finally:
                if not receiver.done():
                    receiver.cancel()

                await asyncio.gather(
                    receiver,
                    return_exceptions=True
                )

    try:
        asyncio.run(run_live_session())

    except Exception as error:
        print("Live transcription error:", error)

        try:
            ws.send(json.dumps({
                "type": "error",
                "message": str(error)
            }))
        except Exception:
            pass


# ===================================
# CRUD OPERATIONS FOR TRANSCRIPTIONS
# ===================================

# CREATE - Save a transcription
@app.route("/api/transcriptions", methods=["POST"])
def save_transcription():

    data = request.get_json(silent=True) or {}

    text = data.get("text", "").strip()
    language = data.get("language", "Auto-detected")

    if not text:
        return jsonify({"error": "Transcript cannot be empty"}), 400

    connection = get_connection()

    if not connection:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = None

    try:
        cursor = connection.cursor()

        query = """
            INSERT INTO transcriptions (original_text, language)
            VALUES (%s, %s)
        """

        cursor.execute(query, (text, language))
        connection.commit()

        return jsonify({
            "message": "Transcription saved successfully!",
            "id": cursor.lastrowid
        }), 201

    except Exception as error:
        connection.rollback()
        print("Save error:", error)
        return jsonify({"error": "Unable to save transcription"}), 500

    finally:
        if cursor:
            cursor.close()
        connection.close()


# READ - Display transcription history
@app.route("/api/transcriptions", methods=["GET"])
def get_transcriptions():

    connection = get_connection()

    if not connection:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT id, original_text, language, created_at, updated_at
            FROM transcriptions
            ORDER BY created_at DESC
        """)

        records = cursor.fetchall()

        return jsonify({"transcriptions": records})

    except Exception as error:
        print("Read error:", error)
        return jsonify({"error": "Unable to retrieve history"}), 500

    finally:
        if cursor:
            cursor.close()
        connection.close()


# UPDATE - Edit a saved transcription
@app.route("/api/transcriptions/<int:record_id>", methods=["PUT"])
def update_transcription(record_id):

    data = request.get_json(silent=True) or {}

    text = data.get("text", "").strip()
    language = data.get("language", "Auto-detected")

    if not text:
        return jsonify({"error": "Transcript cannot be empty"}), 400

    connection = get_connection()

    if not connection:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = None

    try:
        cursor = connection.cursor()

        cursor.execute(
            "SELECT id FROM transcriptions WHERE id = %s",
            (record_id,)
        )

        if not cursor.fetchone():
            return jsonify({"error": "Transcription not found"}), 404

        cursor.execute("""
            UPDATE transcriptions
            SET original_text = %s, language = %s
            WHERE id = %s
        """, (text, language, record_id))

        connection.commit()

        return jsonify({
            "message": "Transcription updated successfully!"
        })

    except Exception as error:
        connection.rollback()
        print("Update error:", error)
        return jsonify({"error": "Unable to update transcription"}), 500

    finally:
        if cursor:
            cursor.close()
        connection.close()


# DELETE - Delete a saved transcription
@app.route("/api/transcriptions/<int:record_id>", methods=["DELETE"])
def delete_transcription(record_id):

    connection = get_connection()

    if not connection:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = None

    try:
        cursor = connection.cursor()

        cursor.execute(
            "DELETE FROM transcriptions WHERE id = %s",
            (record_id,)
        )

        if cursor.rowcount == 0:
            return jsonify({"error": "Transcription not found"}), 404

        connection.commit()

        return jsonify({
            "message": "Transcription deleted successfully!"
        })

    except Exception as error:
        connection.rollback()
        print("Delete error:", error)
        return jsonify({"error": "Unable to delete transcription"}), 500

    finally:
        if cursor:
            cursor.close()
        connection.close()

if __name__ == "__main__":
    app.run(
        debug=True,
        use_reloader=False,
        threaded=True
    )

