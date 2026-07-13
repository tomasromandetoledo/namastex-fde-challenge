import os

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
MODEL = os.getenv("AGENT_MODEL", "claude-sonnet-5")
QUOTE_API_URL = os.getenv("QUOTE_API_URL", "http://localhost:8000")
MAX_CLARIFICATION_ROUNDS = int(os.getenv("MAX_CLARIFICATION_ROUNDS", "3"))
