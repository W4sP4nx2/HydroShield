from __future__ import annotations

import os
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Tests never call Google, even on a computer where Earth Engine is set up.
os.environ["HYDROSHIELD_EARTH_ENGINE_PROJECT"] = ""
# Tests never write to a real database. The Postgres tests use their own variable.
os.environ.pop("DATABASE_URL", None)
# Every service in a test checks the same sign-in token.
os.environ["HYDROSHIELD_JWT_SECRET"] = "tests-only-" * 4
# Tests never read a person's own AI keys.
os.environ["HYDROSHIELD_ENV_FILE"] = ""
for name in ("OPENROUTER_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "REDIS_URL", "DATABASE_URL_UNPOOLED", "HYDROSHIELD_LLM_URL"):
    os.environ.pop(name, None)
