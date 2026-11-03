/**
 * API client for Healthcare Voice AI Backend
 */

const API_BASE = (window.location.origin.includes(':8000') || window.location.pathname.startsWith('/app'))
  ? '/api/v1'
  : (window.location.origin.includes('5500') || window.location.origin.includes('3000') ? 'http://localhost:8000/api/v1' : '/api/v1');

export const api = {
  // ── Doctors & Slots ──
  async getDoctors(specialtyId = null, query = '') {
    const params = new URLSearchParams();
    if (specialtyId) params.append('specialty_id', specialtyId);
    if (query) params.append('query', query);
    const res = await fetch(`${API_BASE}/doctors?${params}`);
    return res.json();
  },

  async getAvailableSlots(specialtyName = '', doctorName = '', targetDate = '') {
    const params = new URLSearchParams();
    if (specialtyName) params.append('specialty_name', specialtyName);
    if (doctorName) params.append('doctor_name', doctorName);
    if (targetDate) params.append('target_date', targetDate);
    const res = await fetch(`${API_BASE}/slots/available?${params}`);
    return res.json();
  },

  // ── Voice Session ──
  async startBrowserCall(language = 'en', patientPhone = null) {
    const res = await fetch(`${API_BASE}/calls/browser/start`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      // backend schema uses patient_phone_last4 (max 4 chars)
      body: JSON.stringify({
        language,
        patient_phone_last4: patientPhone ? patientPhone.slice(-4) : null
      })
    });
    return res.json();
  },

  async interact(sessionId, message, language = 'en') {
    const res = await fetch(`${API_BASE}/calls/browser/interact`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: sessionId,
        message: message,
        language: language,
      })
    });
    return res.json();
  },

  async transcribeAudio(audioBlob, language = 'hi') {
    const formData = new FormData();
    formData.append('file', audioBlob, 'mic_speech.webm');
    formData.append('language', language);
    const res = await fetch(`${API_BASE}/calls/browser/transcribe`, {
      method: 'POST',
      body: formData
    });
    return res.json();
  },

  async textToSpeech(text, language = 'en') {
    try {
      const res = await fetch(`${API_BASE}/calls/tts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, language })
      });
      if (!res.ok) return null;
      const blob = await res.blob();
      return URL.createObjectURL(blob);
    } catch (e) {
      console.warn('ElevenLabs TTS API request failed:', e);
      return null;
    }
  },

  async endBrowserCall(sessionId, outcome = 'no_action') {
    try {
      const res = await fetch(`${API_BASE}/calls/browser/end`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId, outcome })
      });
      return res.json();
    } catch (e) {
      console.warn('endBrowserCall error:', e);
      return null;
    }
  },

  // ── Booking Operations ──
  async holdSlot(slotId, callSessionId) {
    const res = await fetch(`${API_BASE}/appointments/hold`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ slot_id: slotId, call_session_id: callSessionId })
    });
    return res.json();
  },

  async releaseHold(slotId, callSessionId) {
    const res = await fetch(`${API_BASE}/appointments/hold`, {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ slot_id: slotId, call_session_id: callSessionId })
    });
    return res.json();
  },

  async confirmBooking(bookingData) {
    const res = await fetch(`${API_BASE}/appointments/confirm`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(bookingData)
    });
    return res.json();
  },

  async routeConcern(concernText, language = 'en') {
    const res = await fetch(`${API_BASE}/appointments/route`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ concern_text: concernText, language })
    });
    return res.json();
  },

  async escalateHandoff(callSessionId, reason, patientPhone = null) {
    const res = await fetch(`${API_BASE}/handoff/escalate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        call_session_id: callSessionId,
        reason,
        patient_phone: patientPhone
      })
    });
    return res.json();
  },

  // ── Staff Analytics & Appointments ──
  async getStaffSummary() {
    const res = await fetch(`${API_BASE}/staff/dashboard/summary`);
    return res.json();
  },

  async getStaffAppointments(limit = 30) {
    const res = await fetch(`${API_BASE}/staff/dashboard/appointments?limit=${limit}`);
    return res.json();
  },

  async getRecentAppointments() {
    const res = await fetch(`${API_BASE}/appointments?limit=20`);
    return res.json();
  }
};
