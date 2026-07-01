import os

from dotenv import load_dotenv

load_dotenv()  # reads .env in this folder, if present

SERVER_URL = os.environ.get("SERVER_URL", "http://192.168.1.100:8000")

# Anthropic
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

# Google Gemini
GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY", "")
GOOGLE_PROJECT_ID = os.environ.get("GOOGLE_PROJECT_ID", "")
GOOGLE_PROJECT_NUM = os.environ.get("GOOGLE_PROJECT_NUM", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.1-pro-preview")

WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "base")
CHUNK_SECONDS = int(os.environ.get("CHUNK_SECONDS", "30"))
SAMPLE_RATE = 16000
CHANNELS = 1
RETRY_INTERVAL = 10  # seconds between retries when server is unreachable
MAX_QUEUE_SIZE = 500  # max locally queued transcripts before dropping
