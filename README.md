# 🏥 Healthcare Voice AI — Bilingual Voice Receptionist (Browser Edition)

An automated, bilingual (**English + Hindi**) voice-to-voice healthcare receptionist system designed for Indian multi-specialty clinics. Patients can tap a single button on their web browser to talk directly with **Priya (AI Voice Receptionist)**, describe their symptoms or requested doctor, have their concern intelligently routed, place a 5-minute hold on a slot, and receive instant confirmation with room assignments and calendar invites delivered directly to their **Gmail**.

---

## 🌟 Key Architecture & Highlights

- **100% Free / Zero-Cost Capable**:
  - Eliminates Indian PSTN telecom carrier costs (Twilio/Exotel) and DLT registration hurdles by using **Browser Voice Calling** via WebRTC / Audio streaming.
  - Powered by **ElevenLabs Conversational AI** for natural, human-like voice-to-voice interaction.
  - Free **Groq LLM** (`llama-3.3-70b-versatile`) fallback for concern classification and keyword extraction.
  - Free self-hosted **n8n** engine for Gmail booking confirmations, hourly reminders, and staff escalations.
- **30 Verified Doctors across 10 Specialties**:
  - Full pre-seeded database with Cardiology, Dermatology, Orthopedics, Pediatrics, General Medicine, Neurology, ENT, Gynecology, Ophthalmology, and Psychiatry.
  - Dedicated in-person consultation room assignments (e.g. Rooms 101 to 317).
- **Concurrency & Double-Booking Protection**:
  - Uses `SELECT ... FOR UPDATE` row locks in PostgreSQL.
  - 5-minute temporary slot hold state machine (`available` → `held` → `booked`).
  - UUID idempotency keys to guarantee exactly-once booking execution.
- **Safety & Emergency Detection**:
  - Immediate keyword detection for urgent medical symptoms (chest pain, severe bleeding, acute shortness of breath).
  - Non-diagnostic triage: immediately advises calling **112 (National Emergency Helpline)** and notifies clinic staff.
- **Modern Web Application**:
  - High-polish dark-mode UI with pulsing voice orb, dynamic audio frequency visualizer, live transcript stream, and slot hold countdown timer.
  - Integrated clinic staff dashboard for live appointment tracking, room allocation, and emergency escalation alerts.

---

## 📁 Repository Structure

```
healthcare-voice-ai/
├── backend/
│   ├── app/
│   │   ├── config.py                 # Pydantic environment settings
│   │   ├── database.py               # Async SQLAlchemy PostgreSQL engine
│   │   ├── main.py                   # FastAPI app with static file mount & CORS
│   │   ├── models/                   # ORM models (Doctor, Slot, Appointment, etc.)
│   │   ├── routers/                  # API endpoints (calls, appointments, slots, etc.)
│   │   ├── services/                 # Booking, ElevenLabs bridge, routing, notifications
│   │   ├── tools/                    # ElevenLabs webhook schemas & exporter
│   │   └── prompts/                  # System prompts (en/hi) & urgent symptoms
│   ├── alembic/                      # Database migrations
│   └── requirements.txt              # Backend dependencies
├── frontend/
│   ├── index.html                    # Patient voice portal & staff dashboard
│   ├── css/style.css                 # Dark-mode design system & animations
│   └── js/
│       ├── app.js                    # UI state, directory filtering, modals
│       ├── voice-client.js           # WebRTC / Web Speech audio coordinator
│       └── api.js                    # Backend REST API client
├── n8n/
│   └── workflows/
│       ├── booking_confirmed.json    # Gmail confirmation with HTML template
│       ├── escalation_alert.json     # Urgent staff notification via Gmail
│       └── hourly_reminders.json     # Scheduled appointment reminder checks
├── data/
│   └── seed/
│       └── 00_seed.sql               # Seed SQL: 30 doctors, slots, routing rules
├── infrastructure/
│   ├── docker/
│   │   └── Dockerfile.backend        # Container image for FastAPI backend
│   ├── nginx/
│   │   └── nginx.conf                # Reverse proxy for frontend, API, and n8n
│   └── scripts/
│       ├── start.sh                  # One-click startup script
│       └── export_agent_config.py    # Generates ElevenLabs agent webhook schemas
├── docker-compose.yml                # Multi-container orchestration (Postgres, Redis, n8n, Backend)
└── .env.example                      # Configuration template
```

---

## 🚀 Quick Start Guide

### 1. Configure Environment Variables
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```
Add your free keys:
- `ELEVENLABS_API_KEY`: From [ElevenLabs Console](https://elevenlabs.io/)
- `GROQ_API_KEY`: From [Groq Console](https://console.groq.com/)
- `GMAIL_SENDER_EMAIL` & `GMAIL_SENDER_PASSWORD`: Your Gmail address and Google App Password

### 2. Start Services via Docker Compose
Run the stack:
```bash
./infrastructure/scripts/start.sh
```
This automatically initializes:
- **Web App & Voice Interface**: [http://localhost:8000/app/](http://localhost:8000/app/)
- **FastAPI Interactive Docs**: [http://localhost:8000/api/docs](http://localhost:8000/api/docs)
- **n8n Workflow Automation**: [http://localhost:5678](http://localhost:5678) (admin / changeme)
- **PostgreSQL**: `localhost:5432` (auto-seeded with 30 doctors and 14 days of slots)

---

## 🎙️ ElevenLabs Agent Setup

To link your ElevenLabs Conversational AI Agent with the backend:
1. Export the ready-to-import webhook configuration:
   ```bash
   python infrastructure/scripts/export_agent_config.py --backend-url http://<YOUR_HOST>:8000
   ```
2. Navigate to **ElevenLabs Conversational AI Dashboard**.
3. Import the generated `elevenlabs_agent_config.json` containing the tools:
   - `check_doctor_availability`
   - `route_patient_concern`
   - `hold_appointment_slot`
   - `confirm_appointment_booking`
   - `release_appointment_hold`
   - `escalate_to_human`

---

## ✉️ Gmail Delivery via n8n

1. Open `http://localhost:5678` in your browser.
2. Go to **Workflows** → **Import from File**.
3. Import `n8n/workflows/booking_confirmed.json`.
4. Connect your Gmail credential or standard SMTP credential.
5. Whenever a booking is confirmed, n8n formats the consultation details (Doctor, Room Number, Time, Clinic Address) and dispatches it immediately to the patient's Gmail.
