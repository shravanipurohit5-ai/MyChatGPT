
import os
import requests
from dotenv import load_dotenv
from langdetect import detect, DetectorFactory
from langdetect.lang_detect_exception import LangDetectException

load_dotenv()

# Keep language detection consistent
DetectorFactory.seed = 0

CLOUDFLARE_MODEL = "@cf/google/gemma-4-26b-a4b-it"

SUPPORTED_LANGUAGES = {
    "en": "English",
    "mr": "Marathi",
    "hi": "Hindi",
    "gu": "Gujarati",
    "te": "Telugu",
    "ta": "Tamil",
}


def detect_language(message: str) -> str:
    """Automatically detect the user's language."""

    try:
        detected_code = detect(message)

        if detected_code in SUPPORTED_LANGUAGES:
            return SUPPORTED_LANGUAGES[detected_code]

        return "English"

    except LangDetectException:
        return "English"


def get_ai_response(message: str, image_data_url: str = None) -> str:
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    api_token = os.getenv("CLOUDFLARE_API_TOKEN")

    if not account_id or not api_token:
        return "AI service error: Cloudflare credentials are missing."

    # Detect user's language
    language = detect_language(message)

    print("Detected language:", language)

    # Instructions for multilingual responses
    language_instruction = (
        f"Respond in {language}. "
        f"Understand the user's message in {language}. "
        f"Keep your entire response in {language}, "
        "unless the user explicitly requests another language. "
        "Preserve the original meaning and use natural, clear language. "
        "If the user mixes languages, understand the complete message "
        "and respond naturally in the dominant language."
    )

    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{account_id}/ai/run/{CLOUDFLARE_MODEL}"
    )

    headers = {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "application/json"
    }

    prompt = f"{language_instruction}\n\nUser message:\n{message}"

    if image_data_url:
        content = [
            {"type": "text", "text": prompt},
            {
                "type": "image_url",
                "image_url": {
                    "url": image_data_url,
                    "detail": "high"
                }
            }
        ]
    else:
        content = prompt

    payload = {
        "messages": [
            {"role": "user", "content": content}
        ],
        "temperature": 0.7
    }

    try:
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=90
        )

        print("Cloudflare HTTP Status:", response.status_code)

        if response.status_code >= 400:
            print("Cloudflare Error:", response.text[:1000])
            return f"AI service error: Cloudflare HTTP {response.status_code}."

        data = response.json()

        if not data.get("success"):
            print("Cloudflare Error:", data)
            return "AI service error: Cloudflare inference failed."

        result = data.get("result") or {}
        answer = result.get("response") if isinstance(result, dict) else None

        if not answer and isinstance(result, dict):
            choices = result.get("choices", [])
            if choices:
                answer = choices[0].get("message", {}).get("content")

        if not answer:
            return "AI service error: Empty AI response."

        return str(answer)

    except requests.Timeout:
        return "AI service error: Cloudflare request timed out."

    except requests.RequestException as e:
        print("Cloudflare connection error:", str(e))
        return "AI service error: Could not connect to Cloudflare."

    except (ValueError, KeyError, TypeError, IndexError):
        return "AI service error: Invalid response from Cloudflare."
