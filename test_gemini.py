

import os
from dotenv import load_dotenv
from google import genai

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    print("API key not found in .env")
else:
    try:
        client = genai.Client(api_key=api_key)

        print("Connecting to Gemini...")

        response = client.interactions.create(
            model="gemini-4-hydrogen",
            input="Reply with: Gemini connection successful!"
        )

        print("SUCCESS!")
        print(response.output_text)

    except Exception as error:
        print("Gemini API error:", error)

