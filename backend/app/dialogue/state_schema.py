"""
Dialogue State Schema — Typed State Definitions, Patient Slots, and Transition Types.
"""
from datetime import date
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class DialogueState(str, Enum):
    GREETING = "GREETING"
    SYMPTOM_ROUTING = "SYMPTOM_ROUTING"
    SLOT_DISCOVERY = "SLOT_DISCOVERY"
    SLOT_HOLD_RESERVED = "SLOT_HOLD_RESERVED"
    PATIENT_REGISTRATION = "PATIENT_REGISTRATION"
    BOOKING_CONFIRMED = "BOOKING_CONFIRMED"
    CLINIC_FAQ = "CLINIC_FAQ"
    CALL_CLOSING = "CALL_CLOSING"
    APPOINTMENT_LOOKUP = "APPOINTMENT_LOOKUP"
    RESCHEDULE_FLOW = "RESCHEDULE_FLOW"


class PatientSlots(BaseModel):
    name: Optional[str] = None
    age: Optional[int] = None
    phone: Optional[str] = None
    symptoms: Optional[str] = None
    specialty_name: Optional[str] = None
    doctor_name: Optional[str] = None
    room_number: Optional[str] = None
    selected_date: Optional[date] = None
    day_label: Optional[str] = None
    time_slot: Optional[str] = None
    slot_id: Optional[str] = None
    reference_code: Optional[str] = None
    active_appointment_id: Optional[str] = None


class DialogueSession(BaseModel):
    session_id: str
    current_state: DialogueState = DialogueState.GREETING
    language: str = "hi"
    slots: PatientSlots = Field(default_factory=PatientSlots)
    messages: List[Dict[str, str]] = Field(default_factory=list)
    available_schedule_days: List[Dict[str, Any]] = Field(default_factory=list)
    asked_clinic_info: bool = False
    is_booked: bool = False
    is_interrupted: bool = False
    turn_count: int = 0
    summary: Optional[str] = None
    rejected_specialties: List[str] = Field(default_factory=list)
    rejected_doctors: List[str] = Field(default_factory=list)
    stated_symptoms: Optional[str] = None
    reprompt_count: int = 0
    confirmed_appointments: List[Dict[str, Any]] = Field(default_factory=list)


class GraphStepResult(BaseModel):
    reply: str
    language: str = "hi"
    new_state: DialogueState
    action: Optional[str] = None
    action_data: Optional[Dict[str, Any]] = None
    is_urgent: bool = False
