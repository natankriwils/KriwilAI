"""Application configuration defaults for Kriwil AI v1.0."""
from pathlib import Path
import os

APP_NAME = "Kriwil AI"
APP_VERSION = "1.0.0"
PROJECT_ROOT = Path(__file__).resolve().parent
WORKSPACE_ROOT = Path(os.getenv("KRIWIL_WORKSPACE", PROJECT_ROOT)).expanduser().resolve()
MAX_PLAN_STEPS = 8
MAX_WORKSPACE_FILE_READ_BYTES = 512 * 1024
MAX_WORKSPACE_WRITE_CHARS = 40_000
