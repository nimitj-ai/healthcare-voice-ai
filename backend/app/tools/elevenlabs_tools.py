"""
ElevenLabs Conversational AI Agent Tool Definitions.

This module provides the complete JSON schemas for the tools that the
ElevenLabs Conversational AI agent calls via webhooks.
These can be exported and imported directly into the ElevenLabs agent configuration.
"""
from typing import Any, Dict, List

# ElevenLabs webhook tool configurations
ELEVENLABS_TOOLS: List[Dict[str, Any]] = [
    {
        "type": "webhook",
        "name": "check_doctor_availability",
        "description": "Find available doctor appointment slots by specialty, date, and doctor name. Always call this when a patient asks about available timings or doctor availability.",
        "api_schema": {
            "url": "{{BACKEND_URL}}/api/v1/slots/available",
            "method": "GET",
            "query_params": {
                "specialty_name": {
                    "type": "string",
                    "description": "Medical specialty name, e.g. Cardiology, Dermatology, Pediatrics, General Medicine"
                },
                "doctor_name": {
                    "type": "string",
                    "description": "Optional doctor name to filter by"
                },
                "target_date": {
                    "type": "string",
                    "description": "Target date in YYYY-MM-DD format (defaults to today if omitted)"
                }
            }
        }
    },
    {
        "type": "webhook",
        "name": "route_patient_concern",
        "description": "Categorize the patient's medical concern or symptom into an approved medical specialty. Call this when patient states their complaint or symptoms.",
        "api_schema": {
            "url": "{{BACKEND_URL}}/api/v1/appointments/route",
            "method": "POST",
            "request_body": {
                "concern_text": {
                    "type": "string",
                    "description": "Patient's verbatim complaint or symptom description in English or Hindi"
                },
                "language": {
                    "type": "string",
                    "description": "Language code: 'en' or 'hi'"
                }
            }
        }
    },
    {
        "type": "webhook",
        "name": "hold_appointment_slot",
        "description": "Place a temporary 5-minute hold on a chosen appointment slot while obtaining patient confirmation and contact details. Prevents double booking.",
        "api_schema": {
            "url": "{{BACKEND_URL}}/api/v1/appointments/hold",
            "method": "POST",
            "request_body": {
                "slot_id": {
                    "type": "string",
                    "description": "The UUID of the appointment slot to hold"
                },
                "call_session_id": {
                    "type": "string",
                    "description": "The active call session UUID"
                }
            }
        }
    },
    {
        "type": "webhook",
        "name": "confirm_appointment_booking",
        "description": "Transactionally confirm the held appointment slot. Requires patient name, phone number, and optional email. Triggers instant Gmail confirmation.",
        "api_schema": {
            "url": "{{BACKEND_URL}}/api/v1/appointments/confirm",
            "method": "POST",
            "request_body": {
                "slot_id": {
                    "type": "string",
                    "description": "The held slot UUID"
                },
                "call_session_id": {
                    "type": "string",
                    "description": "The active call session UUID"
                },
                "patient_name": {
                    "type": "string",
                    "description": "Patient full name"
                },
                "patient_phone": {
                    "type": "string",
                    "description": "Patient Indian phone number (10 digits or +91 format)"
                },
                "patient_email": {
                    "type": "string",
                    "description": "Optional patient email address for Gmail confirmation and Google Calendar invite"
                },
                "doctor_id": {
                    "type": "string",
                    "description": "UUID of the assigned doctor"
                },
                "location_id": {
                    "type": "string",
                    "description": "UUID of the clinic location"
                },
                "specialty_id": {
                    "type": "string",
                    "description": "UUID of the medical specialty"
                },
                "stated_concern": {
                    "type": "string",
                    "description": "Brief description of the patient's concern"
                },
                "idempotency_key": {
                    "type": "string",
                    "description": "Unique UUID idempotency key to prevent duplicate booking"
                }
            }
        }
    },
    {
        "type": "webhook",
        "name": "release_appointment_hold",
        "description": "Release a previously held slot if the patient decides not to book that slot or changes their preference.",
        "api_schema": {
            "url": "{{BACKEND_URL}}/api/v1/appointments/hold",
            "method": "DELETE",
            "request_body": {
                "slot_id": {
                    "type": "string",
                    "description": "The slot UUID to release"
                },
                "call_session_id": {
                    "type": "string",
                    "description": "The active call session UUID"
                }
            }
        }
    },
    {
        "type": "webhook",
        "name": "escalate_to_human",
        "description": "Escalate the session to human receptionist when AI cannot resolve the request or caller explicitly asks for a human.",
        "api_schema": {
            "url": "{{BACKEND_URL}}/api/v1/handoff/escalate",
            "method": "POST",
            "request_body": {
                "call_session_id": {
                    "type": "string",
                    "description": "The active call session UUID"
                },
                "reason": {
                    "type": "string",
                    "description": "Reason for human escalation"
                },
                "patient_phone": {
                    "type": "string",
                    "description": "Optional patient contact number for human callback"
                }
            }
        }
    }
]


def get_agent_config(backend_base_url: str) -> Dict[str, Any]:
    """Generate ready-to-import ElevenLabs agent configuration."""
    tools_formatted = []
    for tool in ELEVENLABS_TOOLS:
        t_copy = dict(tool)
        t_copy["api_schema"] = dict(tool["api_schema"])
        t_copy["api_schema"]["url"] = tool["api_schema"]["url"].replace(
            "{{BACKEND_URL}}", backend_base_url
        )
        tools_formatted.append(t_copy)

    return {
        "agent_name": "Priya — Healthcare AI Voice Receptionist",
        "language": "hi-en",
        "conversation_config": {
            "agent": {
                "prompt": {
                    "prompt": "You are Priya, the AI voice receptionist for City MultiCare Clinic. Help callers book appointments warmly in Hindi or English.",
                    "tools": tools_formatted
                },
                "first_message": "Namaste! Welcome to City MultiCare Clinic. I am Priya, an AI automated assistant. How can I help you book your appointment today? (नमस्ते! मैं आपकी क्या सहायता कर सकती हूँ?)",
                "language": "en"
            },
            "asr": {
                "quality": "high"
            },
            "turn": {
                "turn_timeout": 7
            }
        }
    }
