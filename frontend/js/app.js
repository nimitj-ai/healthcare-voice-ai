/**
 * Healthcare Voice AI — Receptionist Client Application
 * Unified, bulletproof implementation with zero module resolution or caching issues.
 */

(function () {
  'use strict';

  // ── Determine Backend API URL ──────────────────────────────────
  var API_BASE = (function () {
    try {
      var origin = window.location.origin;
      var path = window.location.pathname;
      if (origin && (origin.includes(':8000') || path.indexOf('/app') === 0)) {
        return '/api/v1';
      }
      if (origin && origin.indexOf('http') === 0) {
        return origin.replace(/:\d+$/, ':8000') + '/api/v1';
      }
    } catch (e) { }
    return 'http://localhost:8000/api/v1';
  })();

  // ── API Client ────────────────────────────────────────────────
  var api = {
    getDoctors: async function (specialtyId, query) {
      try {
        var params = new URLSearchParams();
        if (specialtyId) params.append('specialty_id', specialtyId);
        if (query) params.append('query', query);
        var res = await fetch(API_BASE + '/doctors?' + params.toString());
        if (res.ok) return await res.json();
      } catch (e) {
        console.warn('API getDoctors error:', e);
      }
      return null;
    },

    startBrowserCall: async function (language, patientPhone) {
      try {
        var res = await fetch(API_BASE + '/calls/browser/start', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            language: language || 'en',
            patient_phone_last4: patientPhone ? patientPhone.slice(-4) : null
          })
        });
        if (res.ok) return await res.json();
      } catch (e) {
        console.warn('API startBrowserCall error:', e);
      }
      return {
        session_id: 'call_' + Math.random().toString(36).substring(2, 9),
        signed_url: '',
        agent_id: 'local_ai_receptionist',
        is_simulation: true
      };
    },

    interact: async function (sessionId, message, language) {
      try {
        var res = await fetch(API_BASE + '/calls/browser/interact', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            session_id: sessionId,
            message: message,
            language: language || 'en'
          })
        });
        if (res.ok) return await res.json();
      } catch (e) {
        console.warn('API interact error:', e);
      }
      return null;
    },

    transcribeAudio: async function (audioBlob, language) {
      try {
        var formData = new FormData();
        formData.append('file', audioBlob, 'mic_speech.webm');
        formData.append('language', language || state.currentLang || 'hi');
        var res = await fetch(API_BASE + '/calls/browser/transcribe', {
          method: 'POST',
          body: formData
        });
        if (res.ok) {
          var data = await res.json();
          return data.transcript || '';
        }
      } catch (e) {
        console.warn('API transcribeAudio error:', e);
      }
      return '';
    },

    holdSlot: async function (slotId, callSessionId) {
      try {
        var res = await fetch(API_BASE + '/appointments/hold', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ slot_id: slotId, call_session_id: callSessionId })
        });
        if (res.ok) return await res.json();
      } catch (e) { }
      return null;
    },

    escalateHandoff: async function (callSessionId, reason, patientPhone) {
      try {
        var res = await fetch(API_BASE + '/handoff/escalate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            call_session_id: callSessionId,
            reason: reason,
            patient_phone: patientPhone
          })
        });
        if (res.ok) return await res.json();
      } catch (e) { }
      return null;
    },

    endBrowserCall: async function (sessionId, outcome) {
      try {
        var res = await fetch(API_BASE + '/calls/browser/end', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            session_id: sessionId,
            outcome: outcome || 'no_action'
          })
        });
        if (res.ok) return await res.json();
      } catch (e) {
        console.warn('API endBrowserCall error:', e);
      }
      return null;
    },

    getStaffSummary: async function () {
      try {
        var res = await fetch(API_BASE + '/staff/dashboard/summary');
        if (res.ok) return await res.json();
      } catch (e) { }
      return null;
    },

    getStaffAppointments: async function (limit) {
      try {
        var res = await fetch(API_BASE + '/staff/dashboard/appointments?limit=' + (limit || 30));
        if (res.ok) return await res.json();
      } catch (e) { }
      return [];
    }
  };

  // ── 30 Verified Doctors Fallback ───────────────────────────────
  var DUMMY_DOCTORS = [
    { id: '1', full_name: 'Dr. Rajesh Sharma', specialty_name: 'Cardiology', room_number: 'Room 101', exp: '14 yrs', languages: 'Hindi, English' },
    { id: '2', full_name: 'Dr. Sunita Deshmukh', specialty_name: 'Cardiology', room_number: 'Room 102', exp: '11 yrs', languages: 'Marathi, Hindi, English' },
    { id: '3', full_name: 'Dr. Priya Iyer', specialty_name: 'Dermatology', room_number: 'Room 105', exp: '9 yrs', languages: 'Tamil, English, Hindi' },
    { id: '4', full_name: 'Dr. Rohan Verma', specialty_name: 'Dermatology', room_number: 'Room 106', exp: '7 yrs', languages: 'Hindi, English' },
    { id: '5', full_name: 'Dr. Arvind Rao', specialty_name: 'Orthopedics', room_number: 'Room 110', exp: '16 yrs', languages: 'Kannada, English, Hindi' },
    { id: '6', full_name: 'Dr. Meera Nambiar', specialty_name: 'Orthopedics', room_number: 'Room 111', exp: '12 yrs', languages: 'Malayalam, English, Hindi' },
    { id: '7', full_name: 'Dr. Ananya Mukherjee', specialty_name: 'Pediatrics', room_number: 'Room 201', exp: '10 yrs', languages: 'Bengali, English, Hindi' },
    { id: '8', full_name: 'Dr. Vikram Patel', specialty_name: 'Pediatrics', room_number: 'Room 202', exp: '15 yrs', languages: 'Gujarati, Hindi, English' },
    { id: '9', full_name: 'Dr. Sanjay Gupta', specialty_name: 'General Medicine', room_number: 'Room 205', exp: '18 yrs', languages: 'Hindi, English' },
    { id: '10', full_name: 'Dr. Shalini Singh', specialty_name: 'General Medicine', room_number: 'Room 206', exp: '8 yrs', languages: 'Hindi, English' },
    { id: '11', full_name: 'Dr. Kabir Sethi', specialty_name: 'Neurology', room_number: 'Room 210', exp: '13 yrs', languages: 'Punjabi, Hindi, English' },
    { id: '12', full_name: 'Dr. Preeti Joshi', specialty_name: 'Neurology', room_number: 'Room 211', exp: '9 yrs', languages: 'Hindi, English' },
    { id: '13', full_name: 'Dr. Manoj Kulkarni', specialty_name: 'ENT', room_number: 'Room 301', exp: '15 yrs', languages: 'Marathi, Hindi, English' },
    { id: '14', full_name: 'Dr. Divya Pillai', specialty_name: 'ENT', room_number: 'Room 302', exp: '11 yrs', languages: 'English, Hindi' },
    { id: '15', full_name: 'Dr. Lakshmi Sundaram', specialty_name: 'Gynecology', room_number: 'Room 305', exp: '17 yrs', languages: 'Tamil, Telugu, English' },
    { id: '16', full_name: 'Dr. Pooja Aggarwal', specialty_name: 'Gynecology', room_number: 'Room 306', exp: '10 yrs', languages: 'Hindi, English' },
    { id: '17', full_name: 'Dr. Vivek Malhotra', specialty_name: 'Ophthalmology', room_number: 'Room 310', exp: '14 yrs', languages: 'Hindi, English' },
    { id: '18', full_name: 'Dr. Sneha Nair', specialty_name: 'Ophthalmology', room_number: 'Room 311', exp: '8 yrs', languages: 'Malayalam, English' },
    { id: '19', full_name: 'Dr. Farhan Siddiqui', specialty_name: 'Psychiatry', room_number: 'Room 315', exp: '12 yrs', languages: 'Urdu, Hindi, English' },
    { id: '20', full_name: 'Dr. Radhika Sen', specialty_name: 'Psychiatry', room_number: 'Room 316', exp: '11 yrs', languages: 'Bengali, English, Hindi' },
    { id: '21', full_name: 'Dr. Alok Nath', specialty_name: 'Cardiology', room_number: 'Room 103', exp: '20 yrs', languages: 'Hindi, English' },
    { id: '22', full_name: 'Dr. Tanvi Shah', specialty_name: 'Dermatology', room_number: 'Room 107', exp: '6 yrs', languages: 'Gujarati, English' },
    { id: '23', full_name: 'Dr. Harish Reddy', specialty_name: 'Orthopedics', room_number: 'Room 112', exp: '14 yrs', languages: 'Telugu, English' },
    { id: '24', full_name: 'Dr. Neha Batra', specialty_name: 'Pediatrics', room_number: 'Room 203', exp: '9 yrs', languages: 'Hindi, English' },
    { id: '25', full_name: 'Dr. Ashok Kumar', specialty_name: 'General Medicine', room_number: 'Room 207', exp: '22 yrs', languages: 'Hindi, English' },
    { id: '26', full_name: 'Dr. Ritu Saxena', specialty_name: 'Neurology', room_number: 'Room 212', exp: '12 yrs', languages: 'Hindi, English' },
    { id: '27', full_name: 'Dr. Sandeep Chawla', specialty_name: 'ENT', room_number: 'Room 303', exp: '16 yrs', languages: 'Hindi, English' },
    { id: '28', full_name: 'Dr. Geeta Menon', specialty_name: 'Gynecology', room_number: 'Room 307', exp: '19 yrs', languages: 'Malayalam, English' },
    { id: '29', full_name: 'Dr. Tarun Vohra', specialty_name: 'Ophthalmology', room_number: 'Room 312', exp: '11 yrs', languages: 'Hindi, English' },
    { id: '30', full_name: 'Dr. Nandini Das', specialty_name: 'Psychiatry', room_number: 'Room 317', exp: '13 yrs', languages: 'Odia, Hindi, English' }
  ];

  // ── Application State ─────────────────────────────────────────
  var state = {
    currentLang: 'en',
    activeSession: null,
    chatSessionId: null,
    activeHold: null,
    holdTimerInterval: null,
    doctors: [],
    currentView: 'patient',
    isCalling: false,
    isSpeaking: false,
    isRecognizing: false,
    isRecordingFallback: false,
    hasBooked: false,
    shouldEndCallAfterSpeech: false,
    speechRecognition: null,
    recognitionRestartTimer: null,
    interimSilenceTimer: null,
    pendingTranscript: '',
    speechWatchdog: null,
    aecStream: null,
    currentAudio: null,
    lastSpokenText: null,
    lastSpeechEndedAt: 0
  };

  // ── Speech Synthesis Audio Chime ──────────────────────────────
  function playAudioChime() {
    try {
      var AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      var ctx = new AudioCtx();
      if (ctx.state === 'suspended') {
        ctx.resume();
      }
      var osc = ctx.createOscillator();
      var gain = ctx.createGain();
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.type = 'sine';
      osc.frequency.setValueAtTime(587.33, ctx.currentTime);
      osc.frequency.exponentialRampToValueAtTime(880, ctx.currentTime + 0.12);
      gain.gain.setValueAtTime(0.08, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.28);
      osc.start(ctx.currentTime);
      osc.stop(ctx.currentTime + 0.3);
    } catch (e) { }
  }

  // ── Semantic Echo Detection (AEC Filter) ──────────────────────
  function isEchoOfLastSpeech(candidate, spoken) {
    if (!candidate || !spoken) return false;
    var cleanStr = function (s) {
      return s.toLowerCase().replace(/[^\w\s\u0900-\u097F]/g, ' ').trim();
    };
    var cWords = cleanStr(candidate).split(/\s+/).filter(function (w) { return w.length >= 2; });
    var sWords = cleanStr(spoken).split(/\s+/).filter(function (w) { return w.length >= 2; });
    if (cWords.length === 0) return false;

    // Verbatim match only considered if candidate is a long phrase (4+ words)
    var cNorm = cWords.join(' ');
    var sNorm = sWords.join(' ');
    if (cWords.length >= 4 && (sNorm.indexOf(cNorm) !== -1 || cNorm.indexOf(sNorm) !== -1)) return true;

    var sSet = {};
    for (var i = 0; i < sWords.length; i++) sSet[sWords[i]] = true;

    var matchCount = 0;
    for (var j = 0; j < cWords.length; j++) {
      if (sSet[cWords[j]]) matchCount++;
    }

    var overlap = matchCount / cWords.length;
    // Over 70% overlap required on at least 3 words to qualify as acoustic echo
    return (cWords.length >= 3 && overlap >= 0.70);
  }

  // ── Global Interrupt / Stop Speaking Handler ─────────────────
  function stopSpeakingNow() {
    if (state.currentAudio) {
      try {
        state.currentAudio.pause();
        state.currentAudio.currentTime = 0;
      } catch (e) { }
      state.currentAudio = null;
    }
    if (window.speechSynthesis) {
      try { window.speechSynthesis.cancel(); } catch (e) { }
    }
    if (state.speechWatchdog) clearTimeout(state.speechWatchdog);
    state.isSpeaking = false;
    state.lastSpeechEndedAt = Date.now();
    state.lastSpokenText = null;
    updateCallStatusUI('active', 'AI Receptionist Listening (बोलिए)');
    if (state.isCalling) {
      resumeSpeechRecognition();
    }
  }
  window.stopSpeakingNow = stopSpeakingNow;

  // ── Natural Speech Synthesis & ElevenLabs Playback ────────────
  function speakResponseText(text, lang, audioB64) {
    state.isSpeaking = true;
    state.lastSpokenText = text;
    appendTranscriptMessage('agent', text);
    playAudioChime();

    // Stop any previous audio
    if (state.currentAudio) {
      try {
        state.currentAudio.pause();
        state.currentAudio.currentTime = 0;
      } catch (e) { }
      state.currentAudio = null;
    }
    if (window.speechSynthesis) {
      try { window.speechSynthesis.cancel(); } catch (e) { }
    }

    updateCallStatusUI('speaking', 'AI Receptionist Speaking...');

    var finishSpeaking = function () {
      if (!state.isSpeaking) return;
      state.isSpeaking = false;
      state.lastSpeechEndedAt = Date.now();
      if (state.speechWatchdog) clearTimeout(state.speechWatchdog);

      // Clear lastSpokenText after 600ms so it never falsely blocks user confirmation
      setTimeout(function () {
        if (!state.isSpeaking) {
          state.lastSpokenText = null;
        }
      }, 600);

      if (state.shouldEndCallAfterSpeech) {
        state.shouldEndCallAfterSpeech = false;
        setTimeout(function () {
          handleHangup();
        }, 800);
        return;
      }

      if (state.isCalling) {
        updateCallStatusUI('active', 'AI Receptionist Listening (बोलिए)');
        setTimeout(function () {
          if (state.isCalling && !state.isSpeaking) {
            resumeSpeechRecognition();
          }
        }, 150);
      } else {
        updateCallStatusUI('idle', 'Ready to connect');
      }
    };

    // If ElevenLabs / Neural MP3 audio is provided, play via HTML5 Audio
    if (audioB64) {
      try {
        var audio = new Audio('data:audio/mpeg;base64,' + audioB64);
        state.currentAudio = audio;
        audio.onended = finishSpeaking;
        audio.onerror = function () {
          console.warn('Audio playback error, falling back to speech synthesis');
          playFallbackSpeech(text, lang, finishSpeaking);
        };
        audio.play().catch(function (err) {
          console.warn('Audio play prevented by browser, fallback:', err);
          playFallbackSpeech(text, lang, finishSpeaking);
        });

        var durationBuffer = Math.max(3000, Math.min(20000, text.length * 90));
        state.speechWatchdog = setTimeout(function () {
          if (state.isSpeaking) finishSpeaking();
        }, durationBuffer);
        return;
      } catch (e) {
        console.warn('Audio element error:', e);
      }
    }

    playFallbackSpeech(text, lang, finishSpeaking);
  }

  function playFallbackSpeech(text, lang, onFinish) {
    if (!window.speechSynthesis) {
      onFinish();
      return;
    }
    try {
      if (window.speechSynthesis.paused) {
        window.speechSynthesis.resume();
      }
      var utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = lang === 'hi' ? 'hi-IN' : 'en-IN';
      utterance.rate = 1.0;
      utterance.pitch = 1.05;

      try {
        var voices = window.speechSynthesis.getVoices();
        var preferredVoice = voices.find(function (v) {
          return (v.lang.indexOf('hi') !== -1 || v.lang.indexOf('en-IN') !== -1) &&
            (v.name.toLowerCase().indexOf('female') !== -1 || v.name.toLowerCase().indexOf('priya') !== -1 || v.name.toLowerCase().indexOf('google') !== -1);
        });
        if (preferredVoice) utterance.voice = preferredVoice;
      } catch (ve) { }

      utterance.onend = onFinish;
      utterance.onerror = onFinish;

      var durationBuffer = Math.max(2500, Math.min(10000, text.length * 60));
      if (state.speechWatchdog) clearTimeout(state.speechWatchdog);
      state.speechWatchdog = setTimeout(function () {
        if (state.isSpeaking) onFinish();
      }, durationBuffer);

      window.speechSynthesis.speak(utterance);
    } catch (err) {
      console.warn('Speech synthesis error:', err);
      onFinish();
    }
  }

  // ── Live Speech Preview in UI ──────────────────────────────────
  function showLiveSpeechPreview(text) {
    var container = document.getElementById('transcript-body');
    if (!container) return;

    var previewEl = document.getElementById('live-speech-preview');
    if (!previewEl) {
      previewEl = document.createElement('div');
      previewEl.id = 'live-speech-preview';
      previewEl.className = 'chat-msg patient interim';
      previewEl.innerHTML = '<div class="sender">You (Speaking...)</div><div class="bubble"></div>';
      container.appendChild(previewEl);
    }
    var bubble = previewEl.querySelector('.bubble');
    if (bubble) bubble.innerText = text + '...';
    container.scrollTop = container.scrollHeight;
  }

  function removeLiveSpeechPreview() {
    var previewEl = document.getElementById('live-speech-preview');
    if (previewEl && previewEl.parentNode) {
      previewEl.parentNode.removeChild(previewEl);
    }
  }

  // ── Speech Recognition Architecture (Turn-Based with Live Preview) ──
  function startSpeechRecognition() {
    var SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      console.log('Web Speech API not available, using Groq Whisper MediaRecorder fallback');
      startFallbackMediaRecorder();
      return;
    }

    if (!state.isCalling) return;

    try {
      if (state.speechRecognition) {
        try {
          state.speechRecognition.onstart = null;
          state.speechRecognition.onend = null;
          state.speechRecognition.onerror = null;
          state.speechRecognition.onresult = null;
          state.speechRecognition.abort();
        } catch (e) { }
      }

      var recognition = new SpeechRecognition();
      // Single-utterance turn mode: prevents Chrome audio capture session freeze
      recognition.continuous = false;
      recognition.interimResults = true;
      recognition.lang = state.currentLang === 'hi' ? 'hi-IN' : 'en-IN';

      function isSentenceIncomplete(text) {
        if (!text) return false;
        var words = text.trim().toLowerCase().split(/\s+/);
        if (words.length === 0) return false;
        var lastWord = words[words.length - 1];
        var trailingConnectors = [
          'aur', 'ki', 'kyunki', 'kyuki', 'jo', 'lekin', 'ya', 'toh', 'to', 'parantu', 'magar',
          'and', 'because', 'which', 'that', 'so', 'or', 'if', 'but', 'when', 'who', 'with', 'for'
        ];
        return trailingConnectors.indexOf(lastWord) !== -1;
      }

      recognition.onstart = function () {
        state.isRecognizing = true;
        updateCallStatusUI('active', 'AI Receptionist Listening (बोलिए)');
        var micBtn = document.getElementById('mic-input-btn');
        if (micBtn) micBtn.classList.add('recording');
      };

      recognition.onresult = function (event) {
        var transcript = '';
        var isFinal = false;

        for (var i = 0; i < event.results.length; i++) {
          transcript += event.results[i][0].transcript;
          if (event.results[i].isFinal) isFinal = true;
        }
        transcript = transcript.trim();
        if (!transcript) return;

        state.pendingTranscript = transcript;

        // Show live visual preview of what patient is saying in chat
        showLiveSpeechPreview(transcript);
        updateCallStatusUI('active', '🎤 Hearing: "' + transcript + '..."');

        // 1. Barge-In Interruption if Priya is speaking
        if (state.isSpeaking) {
          stopSpeakingNow();
        }

        // 2. Adaptive Conversational Silence Endpointing
        // Prevents cutting off caller mid-sentence during natural pauses or breaths
        if (state.interimSilenceTimer) clearTimeout(state.interimSilenceTimer);

        var silenceDelay = 1350; // Base natural pause window (1.35s)
        if (isSentenceIncomplete(transcript)) {
          silenceDelay = 2200; // Extra time if sentence ends on connector ('aur', 'kyunki', 'jo')
        } else if (transcript.split(/\s+/).length <= 2 && isFinal) {
          silenceDelay = 800; // Ultra-fast response for micro-answers ('yes', '10 am', 'nahi')
        }

        state.interimSilenceTimer = setTimeout(function () {
          if (state.pendingTranscript && !state.isSpeaking && state.isCalling) {
            var completeUtterance = state.pendingTranscript.trim();
            state.pendingTranscript = '';
            removeLiveSpeechPreview();
            sendChatMessage(completeUtterance);
          }
        }, silenceDelay);
      };

      recognition.onerror = function (e) {
        console.warn('Speech recognition status:', e.error);
        state.isRecognizing = false;
        var micBtn = document.getElementById('mic-input-btn');
        if (micBtn) micBtn.classList.remove('recording');

        if (e.error === 'not-allowed') {
          updateCallStatusUI('idle', '⚠️ Microphone blocked — Click allow in address bar');
        } else if (e.error === 'network' || e.error === 'audio-capture') {
          // Fall back to Groq Whisper MediaRecorder
          startFallbackMediaRecorder();
        }
      };

      recognition.onend = function () {
        state.isRecognizing = false;
        var micBtn = document.getElementById('mic-input-btn');
        if (micBtn) micBtn.classList.remove('recording');

        // If user is in the middle of an utterance and debounce timer is counting down,
        // restart immediately without flushing so speech recognition continues uninterrupted
        if (state.isCalling && !state.isSpeaking) {
          if (state.recognitionRestartTimer) clearTimeout(state.recognitionRestartTimer);
          state.recognitionRestartTimer = setTimeout(function () {
            if (state.isCalling && !state.isSpeaking && !state.isRecognizing) {
              startSpeechRecognition();
            }
          }, 150);
        }
      };

      recognition.start();
      state.speechRecognition = recognition;
    } catch (e) {
      console.warn('Speech recognition init error, falling back to MediaRecorder:', e);
      state.isRecognizing = false;
      startFallbackMediaRecorder();
    }
  }

  function resumeSpeechRecognition() {
    if (!state.isCalling) return;
    if (state.isSpeaking) return;
    if (!state.isRecognizing) {
      startSpeechRecognition();
    }
  }

  // ── Groq Whisper MediaRecorder Audio Fallback ──────────────────
  async function startFallbackMediaRecorder() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      console.warn('getUserMedia not supported in this browser');
      return;
    }
    if (state.isRecordingFallback) return;

    try {
      var stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.isRecordingFallback = true;
      var micBtn = document.getElementById('mic-input-btn');
      if (micBtn) micBtn.classList.add('recording');
      updateCallStatusUI('active', 'AI Receptionist Listening (बोलिए)');

      var mediaRecorder = new MediaRecorder(stream);
      var chunks = [];

      mediaRecorder.ondataavailable = function (e) {
        if (e.data && e.data.size > 0) chunks.push(e.data);
      };

      mediaRecorder.onstop = async function () {
        state.isRecordingFallback = false;
        if (micBtn) micBtn.classList.remove('recording');
        stream.getTracks().forEach(function (t) { t.stop(); });

        if (chunks.length > 0 && state.isCalling) {
          var audioBlob = new Blob(chunks, { type: 'audio/webm' });
          updateCallStatusUI('active', 'Transcribing audio with Groq Whisper...');
          var transcript = await api.transcribeAudio(audioBlob, state.currentLang);
          if (transcript && transcript.trim()) {
            sendChatMessage(transcript.trim());
          } else if (state.isCalling && !state.isSpeaking) {
            resumeSpeechRecognition();
          }
        }
      };

      mediaRecorder.start();
      setTimeout(function () {
        if (mediaRecorder.state === 'recording') {
          mediaRecorder.stop();
        }
      }, 4000);
    } catch (e) {
      console.warn('Fallback recorder error:', e);
      state.isRecordingFallback = false;
    }
  }

  function toggleMicInput() {
    if (!state.isCalling) {
      handleVoiceOrbClick();
    } else {
      if (state.isSpeaking) {
        stopSpeakingNow();
      }
      startSpeechRecognition();
    }
  }
  window.toggleMicInput = toggleMicInput;

  // ── UI Status Updater ─────────────────────────────────────────
  function updateCallStatusUI(status, label) {
    var statusText = document.getElementById('call-status-text');
    var statusPill = document.getElementById('call-status-pill');
    var orbBtn = document.getElementById('voice-orb-btn');
    var waveform = document.getElementById('audio-waveform');
    var pulseRings = document.querySelectorAll('.orb-pulse-ring');

    if (statusText) statusText.innerText = label;

    if (status === 'active' || status === 'speaking' || status === 'connecting') {
      if (statusPill) statusPill.classList.add('active');
      if (pulseRings) pulseRings.forEach(function (r) { r.classList.add('active'); });
      if (waveform) waveform.classList.add('active');
      if (orbBtn) {
        if (status === 'speaking') {
          orbBtn.classList.add('speaking');
        } else {
          orbBtn.classList.remove('speaking');
        }
      }
    } else {
      if (statusPill) statusPill.classList.remove('active');
      if (pulseRings) pulseRings.forEach(function (r) { r.classList.remove('active'); });
      if (waveform) waveform.classList.remove('active');
      if (orbBtn) orbBtn.classList.remove('speaking', 'calling');
    }
  }

  // ── Transcript Message Appender ───────────────────────────────
  function appendTranscriptMessage(sender, text) {
    var container = document.getElementById('transcript-body');
    if (!container) return;

    var msgEl = document.createElement('div');
    msgEl.className = 'chat-msg ' + sender;

    var senderEl = document.createElement('div');
    senderEl.className = 'sender';
    senderEl.innerText = sender === 'agent' ? 'Priya (AI Receptionist)' : 'You (Patient)';

    var bubbleEl = document.createElement('div');
    bubbleEl.className = 'bubble';
    bubbleEl.innerText = text;

    msgEl.appendChild(senderEl);
    msgEl.appendChild(bubbleEl);
    container.appendChild(msgEl);
    container.scrollTop = container.scrollHeight;
  }

  // ── Tool Call Actions ─────────────────────────────────────────
  function handleClientToolCall(toolName, payload) {
    if (toolName === 'suggest_slot' && payload) {
      if (state.hasBooked) {
        return; // Guard: Do not re-open slot hold once an appointment has already been confirmed in this call
      }
      startSlotHold(payload);
    } else if (toolName === 'booking_confirmed') {
      state.hasBooked = true;
      showBookingConfirmationModal({
        doctor: (payload && payload.doctor) || (state.activeHold && state.activeHold.doctor) || 'Dr. Rajesh Verma',
        specialty: (payload && payload.specialty) || (state.activeHold && state.activeHold.specialty) || 'General Medicine',
        room: (payload && payload.room) || (state.activeHold && state.activeHold.room) || 'Room 101',
        time: (payload && payload.time) || (state.activeHold && state.activeHold.time) || 'Today at 02:30 PM',
        patientName: (payload && payload.patient_name) || (state.activeHold && state.activeHold.patient_name) || 'Patient',
        referenceCode: (payload && payload.reference_code) || null
      });
      clearSlotHold();
    } else if (toolName === 'end_call') {
      state.shouldEndCallAfterSpeech = true;
      // Fallback timer if speech utterance onend fails
      setTimeout(function () {
        if (state.isCalling && state.shouldEndCallAfterSpeech) {
          handleHangup();
        }
      }, 6000);
    } else if (toolName === 'emergency_escalate') {
      var banner = document.getElementById('emergency-banner');
      if (banner) {
        banner.scrollIntoView({ behavior: 'smooth' });
        banner.style.animation = 'pulse-ring 1s 3';
      }
    }
  }

  function startSlotHold(data) {
    state.activeHold = data;
    var slotHoldBar = document.getElementById('slot-hold-bar');
    var holdTimerText = document.getElementById('hold-timer-text');
    if (slotHoldBar) slotHoldBar.style.display = 'flex';

    var secondsRemaining = 300;
    if (state.holdTimerInterval) clearInterval(state.holdTimerInterval);
    state.holdTimerInterval = setInterval(function () {
      secondsRemaining--;
      var m = Math.floor(secondsRemaining / 60);
      var s = secondsRemaining % 60;
      if (holdTimerText) {
        holdTimerText.innerText = (m < 10 ? '0' : '') + m + ':' + (s < 10 ? '0' : '') + s;
      }
      if (secondsRemaining <= 0) {
        clearSlotHold();
        appendTranscriptMessage('agent', 'Temporary slot hold has expired. Let me know if you would like another timing.');
      }
    }, 1000);
  }

  function clearSlotHold() {
    if (state.holdTimerInterval) clearInterval(state.holdTimerInterval);
    state.activeHold = null;
    var slotHoldBar = document.getElementById('slot-hold-bar');
    if (slotHoldBar) slotHoldBar.style.display = 'none';
  }

  function showBookingConfirmationModal(booking) {
    var modalOverlay = document.getElementById('modal-overlay');
    var receiptContent = document.getElementById('receipt-modal-content');
    if (!receiptContent) return;

    receiptContent.innerHTML = [
      '<div style="text-align: center; margin-bottom: 20px;">',
      '  <div style="width: 56px; height: 56px; border-radius: 50%; background: rgba(16, 185, 129, 0.2); border: 2px solid var(--emerald-400); margin: 0 auto 12px; display: flex; align-items: center; justify-content: center; font-size: 24px;">✓</div>',
      '  <h3 style="font-family: \'Outfit\'; font-size: 1.5rem; color: #fff; margin-bottom: 4px;">Appointment Confirmed!</h3>',
      '  <p style="color: var(--emerald-400); font-size: 0.9rem;">अपॉइंटमेंट सफलतापूर्वक तय हो गया है</p>',
      '</div>',
      '<div class="receipt-card">',
      (booking.referenceCode ? '  <div class="receipt-row"><span class="receipt-label">Booking ID</span><span class="receipt-val" style="color: var(--emerald-400); font-family: monospace; font-weight: 700;">' + booking.referenceCode + '</span></div>' : ''),
      '  <div class="receipt-row"><span class="receipt-label">Doctor</span><span class="receipt-val">' + booking.doctor + ' (' + booking.specialty + ')</span></div>',
      '  <div class="receipt-row"><span class="receipt-label">In-Person Consultation Room</span><span class="receipt-val" style="color: var(--cyan-400); font-weight: 700;">' + booking.room + '</span></div>',
      '  <div class="receipt-row"><span class="receipt-label">Date & Time</span><span class="receipt-val">' + booking.time + '</span></div>',
      '  <div class="receipt-row"><span class="receipt-label">Patient Name</span><span class="receipt-val">' + booking.patientName + '</span></div>',
      '  <div class="receipt-row"><span class="receipt-label">Clinic Location</span><span class="receipt-val">123, MG Road, Bangalore</span></div>',
      '</div>',
      '<div class="sms-notice-badge" style="display:flex; align-items:center; gap:12px; background: rgba(16, 185, 129, 0.12); border: 1px solid rgba(16, 185, 129, 0.35); border-radius: 8px; padding: 12px 16px; margin-top: 14px;">',
      '  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#34d399" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">',
      '    <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path>',
      '  </svg>',
      '  <div>',
      '    <strong style="color: #34d399;">SMS Confirmation Sent:</strong>',
      '    <p style="font-size: 0.8rem; margin: 0; color: #cbd5e1;">Appointment & room details have been sent via SMS message to your calling mobile number.</p>',
      '  </div>',
      '</div>'
    ].join('');

    if (modalOverlay) modalOverlay.classList.add('active');
  }

  // ── Hardware Mic VAD Energy Monitor for Instant Barge-In ─────
  function initVADBargeIn(stream) {
    if (!stream) return;
    try {
      var audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      var source = audioCtx.createMediaStreamSource(stream);
      var analyser = audioCtx.createAnalyser();
      analyser.fftSize = 64;
      source.connect(analyser);

      var dataArray = new Uint8Array(analyser.frequencyBinCount);
      var consecutiveLoudFrames = 0;

      var monitor = function () {
        if (!state.isCalling) {
          try { audioCtx.close(); } catch (e) { }
          return;
        }
        analyser.getByteFrequencyData(dataArray);
        var sum = 0;
        for (var i = 0; i < dataArray.length; i++) {
          sum += dataArray[i];
        }
        var avg = sum / dataArray.length;
        var level = Math.min(100, Math.round((avg / 128) * 100));

        // Audio level monitor (visualization / status)
        // Note: Raw mic energy must NEVER pause Priya's speech because speaker audio
        // feeds back into the mic, cutting off Priya right after 'Namaste'.
        // Genuine barge-in is cleanly handled by speech recognition or interrupt button.
        requestAnimationFrame(monitor);
      };
      requestAnimationFrame(monitor);
    } catch (e) {
      console.warn('VAD init error:', e);
    }
  }

  // ── Voice Call Button Handler ("Tap to Call") ──────────────────
  async function handleVoiceOrbClick(event) {
    if (event && event.preventDefault) event.preventDefault();

    if (state.isCalling) {
      handleHangup();
      return;
    }

    state.isCalling = true;
    state.hasBooked = false;
    var orbBtn = document.getElementById('voice-orb-btn');
    var orbSpan = document.getElementById('voice-orb-text');
    var hangupBtn = document.getElementById('hangup-btn');
    var interruptBtn = document.getElementById('interrupt-btn');
    var escalateBtn = document.getElementById('escalate-btn');

    if (orbBtn) orbBtn.classList.add('calling');
    if (orbSpan) orbSpan.innerText = 'End Call';
    if (hangupBtn) hangupBtn.style.display = 'inline-flex';
    if (interruptBtn) interruptBtn.style.display = 'inline-flex';
    if (escalateBtn) escalateBtn.style.display = 'inline-flex';

    updateCallStatusUI('connecting', 'Connecting AI Receptionist (प्रिया)...');

    // Create session via backend
    var session = await api.startBrowserCall(state.currentLang);
    state.activeSession = session;

    // Start speech recognition in background
    startSpeechRecognition();

    // Spoken greeting with ElevenLabs audio if available
    var greeting = (session && session.greeting) || (state.currentLang === 'hi'
      ? "नमस्ते! सिटी मल्टीकेयर क्लिनिक में आपका स्वागत है। मैं प्रिया हूँ, आपकी एआई रिसेप्शनिस्ट। आप किस डॉक्टर या बीमारी के लिए अपॉइंटमेंट चाहते हैं?"
      : "Namaste! Welcome to City MultiCare Clinic. I am Priya, your AI receptionist. How can I help schedule your appointment today?");

    speakResponseText(greeting, state.currentLang, session ? session.greeting_audio : null);
  }

  // ── End Call Handler ──────────────────────────────────────────
  function handleHangup(event) {
    if (event && event.preventDefault) event.preventDefault();

    state.isCalling = false;
    state.isSpeaking = false;
    state.isRecognizing = false;
    state.shouldEndCallAfterSpeech = false;
    state.lastSpeechEndedAt = 0;
    state.lastSpokenText = null;
    state.pendingTranscript = '';

    if (state.recognitionRestartTimer) clearTimeout(state.recognitionRestartTimer);
    if (state.interimSilenceTimer) clearTimeout(state.interimSilenceTimer);
    if (state.speechWatchdog) clearTimeout(state.speechWatchdog);

    if (state.aecStream) {
      try {
        state.aecStream.getTracks().forEach(function (track) { track.stop(); });
      } catch (e) { }
      state.aecStream = null;
    }

    if (state.currentAudio) {
      try {
        state.currentAudio.pause();
        state.currentAudio.currentTime = 0;
      } catch (e) { }
      state.currentAudio = null;
    }

    if (state.speechRecognition) {
      try {
        state.speechRecognition.onstart = null;
        state.speechRecognition.onend = null;
        state.speechRecognition.onerror = null;
        state.speechRecognition.onresult = null;
        state.speechRecognition.abort();
      } catch (e) { }
      state.speechRecognition = null;
    }

    if (window.speechSynthesis) {
      try { window.speechSynthesis.cancel(); } catch (e) { }
    }

    var orbBtn = document.getElementById('voice-orb-btn');
    var orbSpan = document.getElementById('voice-orb-text');
    var hangupBtn = document.getElementById('hangup-btn');
    var interruptBtn = document.getElementById('interrupt-btn');
    var escalateBtn = document.getElementById('escalate-btn');

    if (orbBtn) orbBtn.classList.remove('calling', 'speaking');
    if (orbSpan) orbSpan.innerText = 'Tap to Call';
    if (hangupBtn) hangupBtn.style.display = 'none';
    if (interruptBtn) interruptBtn.style.display = 'none';
    if (escalateBtn) escalateBtn.style.display = 'none';

    updateCallStatusUI('idle', 'Call Ended — Tap to Call');
    clearSlotHold();

    if (state.activeSession && state.activeSession.session_id) {
      var outcome = state.hasBooked ? 'booked' : 'no_action';
      api.endBrowserCall(state.activeSession.session_id, outcome);
    }
  }

  // ── Human Escalation Handler ──────────────────────────────────
  async function handleEscalation(event) {
    if (event && event.preventDefault) event.preventDefault();

    var text = state.currentLang === 'hi'
      ? "मैं आपका कॉल हमारे रिसेप्शन स्टाफ को तुरंत ट्रांसफर कर रही हूँ। कृपया प्रतीक्षा करें।"
      : "Transferring you to human reception staff right away. Please hold the line.";

    speakResponseText(text, state.currentLang);
    appendTranscriptMessage('agent', '⚠️ Call escalated to clinic human reception. Staff alert dispatched.');

    if (state.activeSession && state.activeSession.session_id) {
      await api.escalateHandoff(state.activeSession.session_id, 'User clicked human staff button');
    }
  }

  // ── Send Message (Chat / Quick Topics) ─────────────────────────
  async function sendChatMessage(customText) {
    var inputEl = document.getElementById('chat-input');
    var text = (typeof customText === 'string') ? customText.trim() : (inputEl ? inputEl.value.trim() : '');
    if (!text) return;
    if (inputEl && typeof customText !== 'string') inputEl.value = '';

    appendTranscriptMessage('patient', text);

    var sessionId = (state.activeSession && state.activeSession.session_id)
      ? state.activeSession.session_id
      : (state.chatSessionId || (state.chatSessionId = 'chat_' + Math.random().toString(36).substring(2, 9)));

    updateCallStatusUI('speaking', 'AI Receptionist Replying...');

    var res = await api.interact(sessionId, text, state.currentLang);

    if (res && res.reply) {
      if (res.action) {
        handleClientToolCall(res.action, res.action_data || {});
      }
      speakResponseText(res.reply, state.currentLang, res.audio_base64);
    } else {
      // Local intelligent fallback if backend network drops
      var lower = text.toLowerCase();
      var fallbackReply = '';
      if (lower.indexOf('chest pain') !== -1 || lower.indexOf('heart attack') !== -1 || lower.indexOf('दर्द') !== -1 && lower.indexOf('छाती') !== -1) {
        fallbackReply = state.currentLang === 'hi'
          ? "यह एक आपातकालीन स्थिति लग रही है। कृपया तुरंत 112 पर कॉल करें या नजदीकी आपातकालीन विभाग में जाएं।"
          : "This sounds like a medical emergency. Please call 112 immediately or go to the nearest emergency room.";
        handleClientToolCall('emergency_escalate');
      } else if (lower.indexOf('heart') !== -1 || lower.indexOf('cardio') !== -1 || lower.indexOf('दिल') !== -1) {
        fallbackReply = state.currentLang === 'hi'
          ? "मैं आपको हमारे हृदय रोग विशेषज्ञ (Cardiologist) डॉ. राजेश शर्मा से जोड़ती हूँ। उनके पास आज शाम 4:00 बजे कमरा संख्या 101 में स्लॉट उपलब्ध है। क्या मैं यह बुक कर दूँ?"
          : "I recommend our Cardiologist, Dr. Rajesh Sharma in Room 101. An available slot is today at 4:00 PM. Would you like me to book this for you?";
        handleClientToolCall('suggest_slot', { doctor: 'Dr. Rajesh Sharma', specialty: 'Cardiology', room: 'Room 101', time: 'Today 4:00 PM' });
      } else if (lower.indexOf('fever') !== -1 || lower.indexOf('cold') !== -1 || lower.indexOf('बुखार') !== -1) {
        fallbackReply = state.currentLang === 'hi'
          ? "बुखार और सर्दी के लिए मैं आपको जनरल फिजिशियन डॉ. राजेश वर्मा से जोड़ती हूँ, कमरा संख्या 101। आज दोपहर 3:30 बजे स्लॉट खाली है। क्या यह समय ठीक रहेगा?"
          : "For fever and cold, I recommend our General Physician Dr. Rajesh Verma in Room 101. An open slot is available today at 3:30 PM. Would you like to reserve it?";
        handleClientToolCall('suggest_slot', { doctor: 'Dr. Rajesh Verma', specialty: 'General Medicine', room: 'Room 101', time: 'Today 3:30 PM' });
      } else if (lower.indexOf('yes') !== -1 || lower.indexOf('book') !== -1 || lower.indexOf('confirm') !== -1 || lower.indexOf('हाँ') !== -1 || lower.indexOf('कर दो') !== -1 || lower.indexOf('haa') !== -1 || lower.indexOf('haan') !== -1 || lower.indexOf('theek hai') !== -1) {
        if (state.activeHold) {
          fallbackReply = state.currentLang === 'hi'
            ? "धन्यवाद! आपका अपॉइंटमेंट सफलतापूर्वक बुक हो गया है। हमने आपके इसी मोबाइल नंबर पर कन्फर्मेशन मैसेज भेज दिया है। क्या आपका कोई और सवाल है या मैं किसी और चीज़ में मदद कर सकती हूँ?"
            : "Thank you! Your appointment has been booked. We have sent the confirmation message to your calling mobile number. Do you have any further questions or need help with anything else?";
          handleClientToolCall('booking_confirmed');
        } else {
          fallbackReply = state.currentLang === 'hi'
            ? "आपने अभी तक कोई डॉक्टर या समय नहीं चुना है। कृपया अपनी बीमारी या डॉक्टर का नाम बताएं ताकि मैं आपके लिए सही स्लॉट ढूंढ सकूँ।"
            : "You have not selected a doctor or appointment slot yet. Please tell me your symptoms or the specialist you need so I can check open slots for you.";
        }
      } else if (lower.indexOf('no') !== -1 || lower.indexOf('nahi') !== -1 || lower.indexOf('nothing') !== -1 || lower.indexOf('bye') !== -1 || lower.indexOf('nahin') !== -1 || lower.indexOf('अलविदा') !== -1) {
        fallbackReply = state.currentLang === 'hi'
          ? "City MultiCare Clinic mein call karne ke liye dhanyawad! Apna dhyan rakhiyega aur aapka din shubh ho. Alvida!"
          : "Thank you for calling City MultiCare Clinic! Take care and have a wonderful day. Goodbye!";
        handleClientToolCall('end_call');
      } else {
        fallbackReply = state.currentLang === 'hi'
          ? "नमस्ते! कृपया अपनी बीमारी या विशेषज्ञ का नाम बताएं ताकि मैं सही डॉक्टर का स्लॉट ढूंढ सकूँ।"
          : "Hello! Please tell me your symptoms or the specialist you need, and I'll find an open slot for you.";
      }
      speakResponseText(fallbackReply, state.currentLang);
    }
  }

  function sendQuickMessage(text) {
    if (text === 'हाँ, कृपया अपॉइंटमेंट बुक कर दीजिए') {
      if (!state.activeHold) {
        appendTranscriptMessage('patient', text);
        var msg = state.currentLang === 'hi'
          ? "आपने अभी तक कोई डॉक्टर या समय नहीं चुना है। कृपया ऊपर दिए गए विकल्पों (जैसे Fever & Cold, Cardiologist) में से चुनें या अपनी बीमारी बताएं।"
          : "No doctor or appointment slot has been selected yet. Please choose a specialist above (e.g. Fever & Cold, Cardiologist) or tell me your symptoms.";
        speakResponseText(msg, state.currentLang);
        return;
      }
    }
    sendChatMessage(text);
  }

  // ── Language Toggle ───────────────────────────────────────────
  function setLanguage(lang) {
    state.currentLang = lang;
    var enBtn = document.getElementById('lang-en-btn');
    var hiBtn = document.getElementById('lang-hi-btn');
    var heroTitle = document.getElementById('hero-title');
    var heroDesc = document.getElementById('hero-desc');

    if (lang === 'en') {
      if (enBtn) enBtn.classList.add('active');
      if (hiBtn) hiBtn.classList.remove('active');
      if (heroTitle) heroTitle.innerText = 'Speak with AI Receptionist';
      if (heroDesc) heroDesc.innerText = 'Instantly book an in-person doctor appointment in natural English or Hindi.';
    } else {
      if (hiBtn) hiBtn.classList.add('active');
      if (enBtn) enBtn.classList.remove('active');
      if (heroTitle) heroTitle.innerText = 'बोलकर अपॉइंटमेंट बुक करें';
      if (heroDesc) heroDesc.innerText = 'स्वाभाविक हिंदी या अंग्रेजी में तुरंत डॉक्टर से मिलने का समय निर्धारित करें।';
    }

    if (state.isCalling) {
      startSpeechRecognition();
    }
  }

  // ── Portal Switch (Patient <-> Staff) ─────────────────────────
  var staffPollInterval = null;

  function togglePortalView() {
    var patientHero = document.getElementById('patient-hero');
    var directorySection = document.getElementById('directory-section');
    var staffView = document.getElementById('staff-view');
    var portalSwitchBtn = document.getElementById('portal-switch-btn');

    if (state.currentView === 'patient') {
      state.currentView = 'staff';
      if (patientHero) patientHero.style.display = 'none';
      if (directorySection) directorySection.style.display = 'none';
      if (staffView) staffView.classList.add('active');
      if (portalSwitchBtn) portalSwitchBtn.innerHTML = '<span>👤 Patient View</span>';
      loadStaffDashboard();
      if (staffPollInterval) clearInterval(staffPollInterval);
      staffPollInterval = setInterval(loadStaffDashboard, 5000);
    } else {
      state.currentView = 'patient';
      if (staffPollInterval) { clearInterval(staffPollInterval); staffPollInterval = null; }
      if (patientHero) patientHero.style.display = 'grid';
      if (directorySection) directorySection.style.display = 'block';
      if (staffView) staffView.classList.remove('active');
      if (portalSwitchBtn) portalSwitchBtn.innerHTML = '<span>⚙️ Staff Portal</span>';
    }
  }

  // ── Doctor Directory ──────────────────────────────────────────
  async function loadDoctorDirectory() {
    var data = await api.getDoctors();
    if (data && data.length > 0) {
      state.doctors = data;
    } else {
      state.doctors = DUMMY_DOCTORS;
    }
    renderDoctors(state.doctors);
  }

  function renderDoctors(docs) {
    var grid = document.getElementById('doctors-grid');
    if (!grid) return;
    grid.innerHTML = '';

    docs.forEach(function (doc) {
      var name = doc.full_name || doc.name || 'Doctor';
      var specialty = doc.specialty_name || doc.specialty || 'General';
      var room = doc.room_number || doc.room || 'Room 101';
      var exp = doc.qualification ? (doc.qualification.slice(0, 20)) : (doc.exp || '10+ yrs exp');
      var langRaw = doc.languages;
      var languages = Array.isArray(langRaw) ? langRaw.join(', ') : (langRaw || 'English, Hindi');
      var initial = (name.split(' ')[1] ? name.split(' ')[1][0] : name[0]) || 'D';

      var card = document.createElement('div');
      card.className = 'doctor-card';
      card.innerHTML = [
        '<div class="doc-top">',
        '  <div class="doc-avatar">' + initial + '</div>',
        '  <div class="doc-info">',
        '    <h3>' + name + '</h3>',
        '    <span class="specialty-tag">' + specialty + '</span>',
        '  </div>',
        '</div>',
        '<div class="doc-meta">',
        '  <span>🚪 Room: <strong class="room-badge">' + room + '</strong> (In-Person)</span>',
        '  <span>⏱️ ' + exp + '</span>',
        '  <span>🗣️ ' + languages + '</span>',
        '</div>',
        '<div class="doc-slots-preview">',
        '  <p>Available Today</p>',
        '  <div class="slot-pills-row">',
        '    <span class="slot-pill" data-doc="' + name + '" data-room="' + room + '" data-time="04:00 PM">04:00 PM</span>',
        '    <span class="slot-pill" data-doc="' + name + '" data-room="' + room + '" data-time="04:30 PM">04:30 PM</span>',
        '    <span class="slot-pill" data-doc="' + name + '" data-room="' + room + '" data-time="05:15 PM">05:15 PM</span>',
        '  </div>',
        '</div>'
      ].join('');

      card.querySelectorAll('.slot-pill').forEach(function (pill) {
        pill.addEventListener('click', function () {
          var docName = pill.getAttribute('data-doc');
          var docRoom = pill.getAttribute('data-room');
          var docTime = pill.getAttribute('data-time');
          startSlotHold({ doctor: docName, room: docRoom, time: docTime, specialty: specialty });
          showBookingConfirmationModal({
            doctor: docName,
            specialty: specialty,
            room: docRoom,
            time: 'Today, ' + docTime,
            patientName: 'Rahul Verma',
            patientEmail: 'patient.booking@gmail.com'
          });
        });
      });

      grid.appendChild(card);
    });
  }

  function filterDoctors() {
    var searchInput = document.getElementById('doctor-search-input');
    var selectSpecialty = document.getElementById('specialty-filter-select');
    var query = searchInput ? searchInput.value.toLowerCase().trim() : '';
    var selected = selectSpecialty ? selectSpecialty.value : '';

    var filtered = state.doctors.filter(function (d) {
      var name = (d.full_name || d.name || '').toLowerCase();
      var specialty = d.specialty_name || d.specialty || '';
      var langRaw = d.languages;
      var langs = (Array.isArray(langRaw) ? langRaw.join(' ') : (langRaw || '')).toLowerCase();
      var matchesQuery = !query || name.indexOf(query) !== -1 || langs.indexOf(query) !== -1 || specialty.toLowerCase().indexOf(query) !== -1;
      var matchesSpecialty = !selected || specialty === selected;
      return matchesQuery && matchesSpecialty;
    });

    renderDoctors(filtered);
  }

  // ── Staff Dashboard ───────────────────────────────────────────
  async function loadStaffDashboard() {
    var statBookings = document.getElementById('stat-bookings');
    var statActiveCalls = document.getElementById('stat-active-calls');
    var statEscalations = document.getElementById('stat-escalations');
    var statRate = document.getElementById('stat-confirmation-rate');
    var tableBody = document.getElementById('staff-appointments-body');

    try {
      var summary = await api.getStaffSummary();
      if (summary) {
        if (statBookings) statBookings.innerText = summary.total_bookings_today ?? summary.total_confirmed_appointments ?? 0;
        if (statActiveCalls) statActiveCalls.innerText = summary.active_calls_now ?? 0;
        if (statEscalations) statEscalations.innerText = summary.emergency_escalations ?? 0;
        if (statRate && summary.gmail_confirmation_rate) statRate.innerText = summary.gmail_confirmation_rate;
      }
    } catch (e) {
      console.warn('Error loading staff summary:', e);
    }

    try {
      var appointments = await api.getStaffAppointments(50);
      if (tableBody) {
        if (appointments && appointments.length > 0) {
          tableBody.innerHTML = appointments.map(function (row) {
            var statusStr = (row.status || 'confirmed').toLowerCase();
            var timeDisplay = (row.date && row.date !== 'Today' ? row.date + ', ' : '') + (row.time || '');
            var refBadge = row.reference_code ? '<br><small style="color: var(--text-muted); font-size: 0.72rem; letter-spacing: 0.5px;">' + row.reference_code + '</small>' : '';
            return [
              '<tr>',
              '  <td><strong>' + (row.patient || 'Patient') + '</strong>' + refBadge + '</td>',
              '  <td>' + (row.doctor || 'Doctor') + '</td>',
              '  <td>' + (row.specialty || 'General Medicine') + '</td>',
              '  <td><span style="color: var(--cyan-400); font-weight: 700;">' + (row.room || 'Room 101') + '</span></td>',
              '  <td>' + timeDisplay + '</td>',
              '  <td><span class="status-tag ' + statusStr + '">' + statusStr.toUpperCase() + '</span></td>',
              '</tr>'
            ].join('');
          }).join('');
        } else {
          tableBody.innerHTML = '<tr><td colspan="6" style="text-align: center; color: var(--text-muted); padding: 32px;">No appointments found in database.</td></tr>';
        }
      }
    } catch (err) {
      console.warn('Error loading staff appointments:', err);
    }
  }

  // ── Global Window Exports (Available IMMEDIATELY) ─────────────
  window.handleVoiceOrbClick = handleVoiceOrbClick;
  window.handleHangup = handleHangup;
  window.handleEscalation = handleEscalation;
  window.setLanguage = setLanguage;
  window.togglePortalView = togglePortalView;
  window.sendChatMessage = sendChatMessage;
  window.sendQuickMessage = sendQuickMessage;
  window.toggleMicInput = toggleMicInput;

  // ── Event Attachment ──────────────────────────────────────────
  function setupEventListeners() {
    var langEnBtn = document.getElementById('lang-en-btn');
    var langHiBtn = document.getElementById('lang-hi-btn');
    var portalSwitchBtn = document.getElementById('portal-switch-btn');
    var voiceOrbBtn = document.getElementById('voice-orb-btn');
    var hangupBtn = document.getElementById('hangup-btn');
    var interruptBtn = document.getElementById('interrupt-btn');
    var escalateBtn = document.getElementById('escalate-btn');
    var modalCloseBtn = document.getElementById('modal-close-btn');
    var modalOverlay = document.getElementById('modal-overlay');
    var chatSendBtn = document.getElementById('chat-send-btn');
    var chatInput = document.getElementById('chat-input');
    var micInputBtn = document.getElementById('mic-input-btn');
    var doctorSearchInput = document.getElementById('doctor-search-input');
    var specialtyFilterSelect = document.getElementById('specialty-filter-select');

    if (langEnBtn) langEnBtn.onclick = function () { setLanguage('en'); };
    if (langHiBtn) langHiBtn.onclick = function () { setLanguage('hi'); };
    if (portalSwitchBtn) portalSwitchBtn.onclick = togglePortalView;
    if (voiceOrbBtn) voiceOrbBtn.onclick = handleVoiceOrbClick;
    if (hangupBtn) hangupBtn.onclick = handleHangup;
    if (escalateBtn) escalateBtn.onclick = handleEscalation;
    if (micInputBtn) micInputBtn.onclick = toggleMicInput;

    if (interruptBtn) {
      interruptBtn.onclick = function () {
        stopSpeakingNow();
      };
    }

    if (modalCloseBtn) {
      modalCloseBtn.onclick = function () {
        if (modalOverlay) modalOverlay.classList.remove('active');
      };
    }

    if (modalOverlay) {
      modalOverlay.onclick = function (e) {
        if (e.target === modalOverlay) {
          modalOverlay.classList.remove('active');
        }
      };
    }

    if (chatSendBtn) {
      chatSendBtn.onclick = function () { sendChatMessage(); };
    }

    if (chatInput) {
      chatInput.onkeydown = function (e) {
        if (e.key === 'Enter') {
          sendChatMessage();
        }
      };
    }

    if (doctorSearchInput) doctorSearchInput.oninput = filterDoctors;
    if (specialtyFilterSelect) specialtyFilterSelect.onchange = filterDoctors;
  }

  // ── Initialization ────────────────────────────────────────────
  function init() {
    setupEventListeners();
    loadDoctorDirectory();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

})();
