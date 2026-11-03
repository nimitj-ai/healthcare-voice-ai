import pytest
from app.services.routing_service import check_urgent_symptoms, route_concern


def test_urgent_symptom_detection_english():
    is_urgent, msg = check_urgent_symptoms("I have severe chest pain and pressure", "en")
    assert is_urgent is True
    assert "112" in msg


def test_urgent_symptom_detection_hindi():
    is_urgent, msg = check_urgent_symptoms("मुझे सांस लेने में बहुत तकलीफ हो रही है", "hi")
    assert is_urgent is True
    assert "112" in msg


def test_non_urgent_symptom():
    is_urgent, msg = check_urgent_symptoms("I need a routine eye checkup", "en")
    assert is_urgent is False
    assert msg is None
