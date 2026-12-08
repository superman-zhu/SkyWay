"""Database and app settings. Edit these values to match your own MySQL installation."""
import os

# Read settings from a ".env" file next to this file, if there is one (see .env.example).
# Real environment variables still win. Works without python-dotenv too (the file is then ignored).
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(__file__), ".env"), override=True)
except ImportError:
    pass

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "127.0.0.1"),
    "port": int(os.environ.get("DB_PORT", 3306)),      # MAMP usually uses 8889
    # The web app logs in as the account created by sql/roles_triggers.sql. It does not need your
    # MySQL root password: it activates a role (guest / customer / agent / staff ...) after connecting.
    "user": os.environ.get("DB_USER", "atrs_app"),
    "password": os.environ.get("DB_PASSWORD", "atrs_app_pw"),
    "database": os.environ.get("DB_NAME", "air_ticket"),
}

SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-secret-key-for-air-ticket-system")

# commission a booking agent receives on each ticket (10% of the ticket price)
COMMISSION_RATE = 0.10

# all status values a flight can have
FLIGHT_STATUSES = ["upcoming", "on-time", "delayed", "in-progress", "landed", "cancelled"]

# ---- AI flight assistant (ai_chat.py) ----
# Put your DeepSeek key in an environment variable instead of writing it into the code:
#   Mac/Linux:  export DEEPSEEK_API_KEY="sk-..."        Windows (PowerShell):  $env:DEEPSEEK_API_KEY="sk-..."
# Without a key the assistant still works in a basic (rule-based) mode.
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
DEEPSEEK_TIMEOUT = 20          # seconds to wait for the model before falling back to the basic mode
AI_MAX_PER_HOUR = 30           # questions per customer per hour (keeps the API cost small)
