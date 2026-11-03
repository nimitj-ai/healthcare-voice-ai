import os
import pytest

# Ensure test env vars
os.environ["APP_ENV"] = "test"
os.environ["APP_SECRET_KEY"] = "test-secret-key-for-unit-tests-32b"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["DATABASE_URL_SYNC"] = "sqlite:///:memory:"
os.environ["REDIS_URL"] = "redis://localhost:6379/1"
os.environ["ELEVENLABS_API_KEY"] = "mock_key"
os.environ["ELEVENLABS_AGENT_ID"] = "mock_agent"
os.environ["GROQ_API_KEY"] = "mock_groq"
