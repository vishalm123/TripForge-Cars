import os

# Required: no defaults. create_app() refuses to start if these are missing.
SECRET_KEY = os.environ.get("SECRET_KEY")
DATABASE_URL = os.environ.get("DATABASE_URL")

# Optional: safe defaults.
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
# Text here; create_app() converts it to int and validates it.
DB_STATEMENT_TIMEOUT_MS = os.environ.get("DB_STATEMENT_TIMEOUT_MS", "5000")
