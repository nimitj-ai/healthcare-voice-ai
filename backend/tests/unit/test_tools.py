import pytest
from app.tools.elevenlabs_tools import ELEVENLABS_TOOLS, get_agent_config


def test_elevenlabs_tools_structure():
    assert len(ELEVENLABS_TOOLS) >= 5
    tool_names = [t["name"] for t in ELEVENLABS_TOOLS]
    assert "check_doctor_availability" in tool_names
    assert "hold_appointment_slot" in tool_names
    assert "confirm_appointment_booking" in tool_names
    assert "release_appointment_hold" in tool_names


def test_get_agent_config_url_replacement():
    backend_url = "https://clinic-api.example.com"
    config = get_agent_config(backend_url)
    assert "conversation_config" in config
    tools = config["conversation_config"]["agent"]["prompt"]["tools"]
    for t in tools:
        assert "{{BACKEND_URL}}" not in t["api_schema"]["url"]
        assert t["api_schema"]["url"].startswith(backend_url)
