-- ============================================================
-- HEALTHCARE VOICE AI — COMPLETE DATABASE SEED
-- Run order: 00_seed.sql (single file — auto-loaded by Docker)
-- ============================================================

-- Extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ─── SPECIALTIES (10) ────────────────────────────────────────
INSERT INTO specialties (id, name, name_hi, description) VALUES
  ('a1000000-0000-0000-0000-000000000001', 'General Medicine',        'सामान्य चिकित्सा',        'Routine health issues, fever, infections, chronic disease management'),
  ('a1000000-0000-0000-0000-000000000002', 'Orthopedics',             'हड्डी रोग',               'Bone, joint, ligament, and muscle conditions'),
  ('a1000000-0000-0000-0000-000000000003', 'Cardiology',              'हृदय रोग',                'Heart and cardiovascular conditions'),
  ('a1000000-0000-0000-0000-000000000004', 'Pediatrics',              'बाल रोग',                 'Children health and development (0–18 years)'),
  ('a1000000-0000-0000-0000-000000000005', 'Dermatology',             'त्वचा रोग',               'Skin, hair, and nail conditions'),
  ('a1000000-0000-0000-0000-000000000006', 'Obstetrics & Gynecology', 'प्रसूति एवं स्त्री रोग', 'Women''s health, pregnancy, and reproductive care'),
  ('a1000000-0000-0000-0000-000000000007', 'Ophthalmology',           'नेत्र रोग',               'Eye conditions and vision care'),
  ('a1000000-0000-0000-0000-000000000008', 'ENT',                     'कान नाक गला',             'Ear, nose, and throat conditions'),
  ('a1000000-0000-0000-0000-000000000009', 'Neurology',               'तंत्रिका रोग',             'Brain, spinal cord, and nerve conditions'),
  ('a1000000-0000-0000-0000-000000000010', 'Psychiatry',              'मनोचिकित्सा',             'Mental health, depression, anxiety, and behavioral health')
ON CONFLICT (id) DO NOTHING;

-- ─── LOCATION (1 main clinic) ────────────────────────────────
INSERT INTO locations (id, name, address_line1, address_line2, city, state, pincode, phone, maps_url) VALUES
  ('b1000000-0000-0000-0000-000000000001',
   'City MultiCare Clinic — Main Branch',
   '123, MG Road', 'Near Town Hall', 'Bangalore', 'Karnataka', '560001',
   '+91-80-1234-5678',
   'https://maps.google.com/?q=City+MultiCare+Clinic+MG+Road+Bangalore')
ON CONFLICT (id) DO NOTHING;

-- ─── DOCTORS (30) ────────────────────────────────────────────
-- General Medicine (3)
INSERT INTO doctors (id, employee_id, full_name, full_name_hi, specialty_id, location_id, qualification, room_number, opd_block, languages) VALUES
  ('c1000000-0000-0000-0001-000000000001','EMP-001','Dr. Rajesh Verma',    'डॉ. राजेश वर्मा',    'a1000000-0000-0000-0000-000000000001','b1000000-0000-0000-0000-000000000001','MBBS, MD (Internal Medicine)','Room 101','Ground Floor, Wing A','{en,hi}'),
  ('c1000000-0000-0000-0001-000000000002','EMP-002','Dr. Neha Singh',      'डॉ. नेहा सिंह',      'a1000000-0000-0000-0000-000000000001','b1000000-0000-0000-0000-000000000001','MBBS, DNB (General Medicine)','Room 102','Ground Floor, Wing A','{en,hi}'),
  ('c1000000-0000-0000-0001-000000000003','EMP-003','Dr. Alok Mishra',     'डॉ. आलोक मिश्रा',    'a1000000-0000-0000-0000-000000000001','b1000000-0000-0000-0000-000000000001','MBBS, MD (Medicine)',         'Room 103','Ground Floor, Wing A','{en,hi}')
ON CONFLICT (id) DO NOTHING;

-- Orthopedics (3)
INSERT INTO doctors (id, employee_id, full_name, full_name_hi, specialty_id, location_id, qualification, room_number, opd_block, languages) VALUES
  ('c1000000-0000-0000-0002-000000000001','EMP-004','Dr. Priya Sharma',    'डॉ. प्रिया शर्मा',   'a1000000-0000-0000-0000-000000000002','b1000000-0000-0000-0000-000000000001','MBBS, MS (Ortho)',             'Room 104','Ground Floor, Wing A','{en,hi}'),
  ('c1000000-0000-0000-0002-000000000002','EMP-005','Dr. Vikas Gupta',     'डॉ. विकास गुप्ता',    'a1000000-0000-0000-0000-000000000002','b1000000-0000-0000-0000-000000000001','MBBS, DNB (Ortho)',            'Room 105','Ground Floor, Wing A','{en,hi}'),
  ('c1000000-0000-0000-0002-000000000003','EMP-006','Dr. Amit Khanna',     'डॉ. अमित खन्ना',     'a1000000-0000-0000-0000-000000000002','b1000000-0000-0000-0000-000000000001','MBBS, MS (Ortho), MCh',       'Room 106','Ground Floor, Wing A','{en,hi}')
ON CONFLICT (id) DO NOTHING;

-- Cardiology (3)
INSERT INTO doctors (id, employee_id, full_name, full_name_hi, specialty_id, location_id, qualification, room_number, opd_block, languages) VALUES
  ('c1000000-0000-0000-0003-000000000001','EMP-007','Dr. Rohan Mehrotra',  'डॉ. रोहन मेहरोत्रा', 'a1000000-0000-0000-0000-000000000003','b1000000-0000-0000-0000-000000000001','MBBS, MD, DM (Cardiology)',   'Room 201','1st Floor, Heart Center','{en,hi}'),
  ('c1000000-0000-0000-0003-000000000002','EMP-008','Dr. Sunita Desai',    'डॉ. सुनीता देसाई',    'a1000000-0000-0000-0000-000000000003','b1000000-0000-0000-0000-000000000001','MBBS, MD, DNB (Cardiology)',  'Room 202','1st Floor, Heart Center','{en,hi}'),
  ('c1000000-0000-0000-0003-000000000003','EMP-009','Dr. K. K. Nair',      'डॉ. के. के. नायर',   'a1000000-0000-0000-0000-000000000003','b1000000-0000-0000-0000-000000000001','MBBS, MD, DM (Cardiology)',   'Room 203','1st Floor, Heart Center','{en,hi}')
ON CONFLICT (id) DO NOTHING;

-- Pediatrics (3)
INSERT INTO doctors (id, employee_id, full_name, full_name_hi, specialty_id, location_id, qualification, room_number, opd_block, languages) VALUES
  ('c1000000-0000-0000-0004-000000000001','EMP-010','Dr. Anjali Rao',      'डॉ. अंजलि राव',      'a1000000-0000-0000-0000-000000000004','b1000000-0000-0000-0000-000000000001','MBBS, MD (Pediatrics)',       'Room 204','1st Floor, Child Care','{en,hi}'),
  ('c1000000-0000-0000-0004-000000000002','EMP-011','Dr. Kunal Kapoor',    'डॉ. कुणाल कपूर',     'a1000000-0000-0000-0000-000000000004','b1000000-0000-0000-0000-000000000001','MBBS, DCH, DNB (Pediatrics)', 'Room 205','1st Floor, Child Care','{en,hi}'),
  ('c1000000-0000-0000-0004-000000000003','EMP-012','Dr. Simran Kaur',     'डॉ. सिमरन कौर',      'a1000000-0000-0000-0000-000000000004','b1000000-0000-0000-0000-000000000001','MBBS, MD (Pediatrics)',       'Room 206','1st Floor, Child Care','{en,hi}')
ON CONFLICT (id) DO NOTHING;

-- Dermatology (3)
INSERT INTO doctors (id, employee_id, full_name, full_name_hi, specialty_id, location_id, qualification, room_number, opd_block, languages) VALUES
  ('c1000000-0000-0000-0005-000000000001','EMP-013','Dr. Mansi Goyal',     'डॉ. मानसी गोयल',     'a1000000-0000-0000-0000-000000000005','b1000000-0000-0000-0000-000000000001','MBBS, MD (Dermatology)',      'Room 207','1st Floor, Skin Clinic','{en,hi}'),
  ('c1000000-0000-0000-0005-000000000002','EMP-014','Dr. Rahul Bajaj',     'डॉ. राहुल बजाज',     'a1000000-0000-0000-0000-000000000005','b1000000-0000-0000-0000-000000000001','MBBS, DVD, DNB (Dermatology)','Room 208','1st Floor, Skin Clinic','{en,hi}'),
  ('c1000000-0000-0000-0005-000000000003','EMP-015','Dr. Tanya Bhalla',    'डॉ. तान्या भल्ला',    'a1000000-0000-0000-0000-000000000005','b1000000-0000-0000-0000-000000000001','MBBS, MD (Dermatology)',      'Room 209','1st Floor, Skin Clinic','{en,hi}')
ON CONFLICT (id) DO NOTHING;

-- Obstetrics & Gynecology (3)
INSERT INTO doctors (id, employee_id, full_name, full_name_hi, specialty_id, location_id, qualification, room_number, opd_block, languages) VALUES
  ('c1000000-0000-0000-0006-000000000001','EMP-016','Dr. Shalini Saxena',  'डॉ. शालिनी सक्सेना', 'a1000000-0000-0000-0000-000000000006','b1000000-0000-0000-0000-000000000001','MBBS, MS (OB-GYN)',           'Room 301','2nd Floor, Women''s Wing','{en,hi}'),
  ('c1000000-0000-0000-0006-000000000002','EMP-017','Dr. Pooja Joshi',     'डॉ. पूजा जोशी',      'a1000000-0000-0000-0000-000000000006','b1000000-0000-0000-0000-000000000001','MBBS, DGO, DNB (OB-GYN)',     'Room 302','2nd Floor, Women''s Wing','{en,hi}'),
  ('c1000000-0000-0000-0006-000000000003','EMP-018','Dr. Rekha Nambiar',   'डॉ. रेखा नंबियार',   'a1000000-0000-0000-0000-000000000006','b1000000-0000-0000-0000-000000000001','MBBS, MD (OB-GYN)',           'Room 303','2nd Floor, Women''s Wing','{en,hi}')
ON CONFLICT (id) DO NOTHING;

-- Ophthalmology (3)
INSERT INTO doctors (id, employee_id, full_name, full_name_hi, specialty_id, location_id, qualification, room_number, opd_block, languages) VALUES
  ('c1000000-0000-0000-0007-000000000001','EMP-019','Dr. Harish Iyer',     'डॉ. हरीश अय्यर',     'a1000000-0000-0000-0000-000000000007','b1000000-0000-0000-0000-000000000001','MBBS, MS (Ophthalmology)',    'Room 304','2nd Floor, Eye Center','{en,hi}'),
  ('c1000000-0000-0000-0007-000000000002','EMP-020','Dr. Meera Kulkarni',  'डॉ. मीरा कुलकर्णी',  'a1000000-0000-0000-0000-000000000007','b1000000-0000-0000-0000-000000000001','MBBS, DO, DNB (Ophthalmology)','Room 305','2nd Floor, Eye Center','{en,hi}'),
  ('c1000000-0000-0000-0007-000000000003','EMP-021','Dr. Deepak Chopra',   'डॉ. दीपक चोपड़ा',    'a1000000-0000-0000-0000-000000000007','b1000000-0000-0000-0000-000000000001','MBBS, MS (Ophthalmology)',    'Room 306','2nd Floor, Eye Center','{en,hi}')
ON CONFLICT (id) DO NOTHING;

-- ENT (3)
INSERT INTO doctors (id, employee_id, full_name, full_name_hi, specialty_id, location_id, qualification, room_number, opd_block, languages) VALUES
  ('c1000000-0000-0000-0008-000000000001','EMP-022','Dr. Suresh Bansal',   'डॉ. सुरेश बंसल',     'a1000000-0000-0000-0000-000000000008','b1000000-0000-0000-0000-000000000001','MBBS, MS (ENT)',               'Room 307','2nd Floor, ENT Wing','{en,hi}'),
  ('c1000000-0000-0000-0008-000000000002','EMP-023','Dr. Nidhi Agarwal',   'डॉ. निधि अग्रवाल',   'a1000000-0000-0000-0000-000000000008','b1000000-0000-0000-0000-000000000001','MBBS, DLO, DNB (ENT)',         'Room 308','2nd Floor, ENT Wing','{en,hi}'),
  ('c1000000-0000-0000-0008-000000000003','EMP-024','Dr. Praveen Reddy',   'डॉ. प्रवीण रेड्डी',   'a1000000-0000-0000-0000-000000000008','b1000000-0000-0000-0000-000000000001','MBBS, MS (ENT)',               'Room 309','2nd Floor, ENT Wing','{en,hi}')
ON CONFLICT (id) DO NOTHING;

-- Neurology (3)
INSERT INTO doctors (id, employee_id, full_name, full_name_hi, specialty_id, location_id, qualification, room_number, opd_block, languages) VALUES
  ('c1000000-0000-0000-0009-000000000001','EMP-025','Dr. Ashok Bhatia',    'डॉ. अशोक भाटिया',    'a1000000-0000-0000-0000-000000000009','b1000000-0000-0000-0000-000000000001','MBBS, MD, DM (Neurology)',    'Room 401','3rd Floor, Neuro Center','{en,hi}'),
  ('c1000000-0000-0000-0009-000000000002','EMP-026','Dr. Lavanya Krishnan', 'डॉ. लावण्या कृष्णन', 'a1000000-0000-0000-0000-000000000009','b1000000-0000-0000-0000-000000000001','MBBS, MD, DM (Neurology)',    'Room 402','3rd Floor, Neuro Center','{en,hi}'),
  ('c1000000-0000-0000-0009-000000000003','EMP-027','Dr. Sunil Mathur',    'डॉ. सुनील माथुर',     'a1000000-0000-0000-0000-000000000009','b1000000-0000-0000-0000-000000000001','MBBS, MD, DNB (Neurology)',   'Room 403','3rd Floor, Neuro Center','{en,hi}')
ON CONFLICT (id) DO NOTHING;

-- Psychiatry (3)
INSERT INTO doctors (id, employee_id, full_name, full_name_hi, specialty_id, location_id, qualification, room_number, opd_block, languages) VALUES
  ('c1000000-0000-0000-0010-000000000001','EMP-028','Dr. Kavita Sharma',   'डॉ. कविता शर्मा',    'a1000000-0000-0000-0000-000000000010','b1000000-0000-0000-0000-000000000001','MBBS, MD (Psychiatry)',       'Room 404','3rd Floor, Mind Wellness','{en,hi}'),
  ('c1000000-0000-0000-0010-000000000002','EMP-029','Dr. Mohit Chandra',   'डॉ. मोहित चंद्रा',   'a1000000-0000-0000-0000-000000000010','b1000000-0000-0000-0000-000000000001','MBBS, DNB (Psychiatry)',      'Room 405','3rd Floor, Mind Wellness','{en,hi}'),
  ('c1000000-0000-0000-0010-000000000003','EMP-030','Dr. Priti Menon',     'डॉ. प्रीति मेनन',     'a1000000-0000-0000-0000-000000000010','b1000000-0000-0000-0000-000000000001','MBBS, MD, MRCPsych',          'Room 406','3rd Floor, Mind Wellness','{en,hi}')
ON CONFLICT (id) DO NOTHING;

-- ─── SCHEDULES (Mon-Sat, 9AM-1PM, 15-min slots for all doctors) ──
-- Using a stored procedure approach for brevity
DO $$
DECLARE
  doc_id UUID;
  day_num SMALLINT;
BEGIN
  FOR doc_id IN SELECT id FROM doctors LOOP
    FOR day_num IN 0..5 LOOP  -- Mon=0 to Sat=5
      INSERT INTO schedules (doctor_id, day_of_week, start_time, end_time, slot_duration, is_active, valid_from)
      VALUES (doc_id, day_num, '09:00', '13:00', 15, TRUE, CURRENT_DATE)
      ON CONFLICT DO NOTHING;
    END LOOP;
  END LOOP;
END $$;

-- ─── ROUTING RULES ────────────────────────────────────────────
INSERT INTO routing_rules (keyword, keyword_hi, specialty_id, is_urgent, priority, is_active, approved_by) VALUES
  -- General Medicine
  ('fever',          'बुखार',           'a1000000-0000-0000-0000-000000000001', false, 100, true, 'Clinical Team'),
  ('cold',           'सर्दी',            'a1000000-0000-0000-0000-000000000001', false, 100, true, 'Clinical Team'),
  ('cough',          'खांसी',           'a1000000-0000-0000-0000-000000000001', false, 100, true, 'Clinical Team'),
  ('diabetes',       'मधुमेह',           'a1000000-0000-0000-0000-000000000001', false, 100, true, 'Clinical Team'),
  ('blood pressure', 'रक्तचाप',          'a1000000-0000-0000-0000-000000000001', false, 100, true, 'Clinical Team'),
  ('weakness',       'कमजोरी',           'a1000000-0000-0000-0000-000000000001', false, 110, true, 'Clinical Team'),
  -- Orthopedics
  ('knee pain',      'घुटने में दर्द',   'a1000000-0000-0000-0000-000000000002', false, 100, true, 'Clinical Team'),
  ('back pain',      'कमर दर्द',         'a1000000-0000-0000-0000-000000000002', false, 100, true, 'Clinical Team'),
  ('joint pain',     'जोड़ों में दर्द',  'a1000000-0000-0000-0000-000000000002', false, 100, true, 'Clinical Team'),
  ('hand pain',      'हाथ में दर्द',     'a1000000-0000-0000-0000-000000000002', false, 100, true, 'Clinical Team'),
  ('hand',           'हाथ',              'a1000000-0000-0000-0000-000000000002', false, 100, true, 'Clinical Team'),
  ('wrist',          'कलाई',             'a1000000-0000-0000-0000-000000000002', false, 100, true, 'Clinical Team'),
  ('arm',            'बांह',             'a1000000-0000-0000-0000-000000000002', false, 100, true, 'Clinical Team'),
  ('shoulder',       'कंधा',             'a1000000-0000-0000-0000-000000000002', false, 100, true, 'Clinical Team'),
  ('fracture',       'हड्डी टूटना',      'a1000000-0000-0000-0000-000000000002', false, 100, true, 'Clinical Team'),
  ('bone',           'हड्डी',            'a1000000-0000-0000-0000-000000000002', false, 110, true, 'Clinical Team'),
  -- Cardiology
  ('palpitations',   'दिल की धड़कन',     'a1000000-0000-0000-0000-000000000003', false, 100, true, 'Clinical Team'),
  ('heart',          'दिल',             'a1000000-0000-0000-0000-000000000003', false, 100, true, 'Clinical Team'),
  ('chest',          'छाती',            'a1000000-0000-0000-0000-000000000003', false,  90, true, 'Clinical Team'),
  ('high bp',        'हाई बीपी',         'a1000000-0000-0000-0000-000000000003', false, 100, true, 'Clinical Team'),
  ('bp',             'बीपी',             'a1000000-0000-0000-0000-000000000003', false, 100, true, 'Clinical Team'),
  ('hypertension',   'उच्च रक्तचाप',      'a1000000-0000-0000-0000-000000000003', false, 100, true, 'Clinical Team'),
  -- Pediatrics
  ('child',          'बच्चा',            'a1000000-0000-0000-0000-000000000004', false, 100, true, 'Clinical Team'),
  ('baby',           'शिशु',            'a1000000-0000-0000-0000-000000000004', false, 100, true, 'Clinical Team'),
  ('infant',         'बच्चे को',         'a1000000-0000-0000-0000-000000000004', false, 100, true, 'Clinical Team'),
  ('vaccination',    'टीकाकरण',          'a1000000-0000-0000-0000-000000000004', false, 100, true, 'Clinical Team'),
  -- Dermatology
  ('skin',           'त्वचा',            'a1000000-0000-0000-0000-000000000005', false, 100, true, 'Clinical Team'),
  ('rash',           'दाने',             'a1000000-0000-0000-0000-000000000005', false, 100, true, 'Clinical Team'),
  ('acne',           'मुंहासे',           'a1000000-0000-0000-0000-000000000005', false, 100, true, 'Clinical Team'),
  ('hair loss',      'बालों का झड़ना',   'a1000000-0000-0000-0000-000000000005', false, 100, true, 'Clinical Team'),
  -- OB-GYN
  ('pregnancy',      'गर्भावस्था',        'a1000000-0000-0000-0000-000000000006', false, 100, true, 'Clinical Team'),
  ('gynecology',     'स्त्री रोग',       'a1000000-0000-0000-0000-000000000006', false, 100, true, 'Clinical Team'),
  ('periods',        'मासिक धर्म',       'a1000000-0000-0000-0000-000000000006', false, 100, true, 'Clinical Team'),
  -- Ophthalmology
  ('eye',            'आंख',             'a1000000-0000-0000-0000-000000000007', false, 100, true, 'Clinical Team'),
  ('vision',         'दृष्टि',           'a1000000-0000-0000-0000-000000000007', false, 100, true, 'Clinical Team'),
  -- ENT
  ('ear',            'कान',             'a1000000-0000-0000-0000-000000000008', false, 100, true, 'Clinical Team'),
  ('throat',         'गला',             'a1000000-0000-0000-0000-000000000008', false, 100, true, 'Clinical Team'),
  ('sinus',          'साइनस',            'a1000000-0000-0000-0000-000000000008', false, 100, true, 'Clinical Team'),
  ('hearing',        'सुनाई नहीं देना', 'a1000000-0000-0000-0000-000000000008', false, 100, true, 'Clinical Team'),
  -- Neurology
  ('headache',       'सिरदर्द',          'a1000000-0000-0000-0000-000000000009', false, 100, true, 'Clinical Team'),
  ('migraine',       'माइग्रेन',          'a1000000-0000-0000-0000-000000000009', false, 100, true, 'Clinical Team'),
  ('memory',         'याददाश्त',         'a1000000-0000-0000-0000-000000000009', false, 100, true, 'Clinical Team'),
  -- Psychiatry
  ('depression',     'अवसाद',            'a1000000-0000-0000-0000-000000000010', false, 100, true, 'Clinical Team'),
  ('anxiety',        'चिंता',            'a1000000-0000-0000-0000-000000000010', false, 100, true, 'Clinical Team'),
  ('stress',         'तनाव',             'a1000000-0000-0000-0000-000000000010', false,  95, true, 'Clinical Team'),
  ('work pressure',  'काम का दबाव',      'a1000000-0000-0000-0000-000000000010', false,  95, true, 'Clinical Team'),
  ('burnout',        'मानसिक थकान',      'a1000000-0000-0000-0000-000000000010', false,  95, true, 'Clinical Team'),
  ('tension',        'टेंशन',            'a1000000-0000-0000-0000-000000000010', false,  95, true, 'Clinical Team'),
  ('sleep',          'नींद',             'a1000000-0000-0000-0000-000000000010', false, 110, true, 'Clinical Team')
ON CONFLICT DO NOTHING;

-- ─── GENERATE SLOTS (next 14 days for all doctors) ───────────
-- Simple slot generation via PL/pgSQL
DO $$
DECLARE
  doc RECORD;
  sched RECORD;
  target_date DATE;
  slot_start TIMESTAMPTZ;
  slot_end TIMESTAMPTZ;
  step INTERVAL;
BEGIN
  FOR target_date IN SELECT generate_series(CURRENT_DATE, CURRENT_DATE + 13, '1 day'::interval)::date LOOP
    FOR doc IN SELECT d.id AS doctor_id, d.location_id FROM doctors d WHERE d.is_active = TRUE LOOP
      -- Skip if doctor on leave
      IF EXISTS (SELECT 1 FROM leave_entries WHERE doctor_id = doc.doctor_id AND leave_date = target_date) THEN
        CONTINUE;
      END IF;
      FOR sched IN
        SELECT * FROM schedules s
        WHERE s.doctor_id = doc.doctor_id
          AND s.day_of_week = EXTRACT(DOW FROM target_date)::smallint - 1  -- 0=Mon
          AND s.is_active = TRUE
          AND s.valid_from <= target_date
          AND (s.valid_until IS NULL OR s.valid_until >= target_date)
      LOOP
        step := (sched.slot_duration || ' minutes')::interval;
        slot_start := (target_date + sched.start_time) AT TIME ZONE 'Asia/Kolkata' AT TIME ZONE 'UTC';
        WHILE slot_start + step <= (target_date + sched.end_time) AT TIME ZONE 'Asia/Kolkata' AT TIME ZONE 'UTC' LOOP
          slot_end := slot_start + step;
          INSERT INTO appointment_slots (doctor_id, location_id, schedule_id, slot_start, slot_end, status)
          VALUES (doc.doctor_id, doc.location_id, sched.id, slot_start, slot_end, 'available')
          ON CONFLICT (doctor_id, slot_start) DO NOTHING;
          slot_start := slot_end;
        END LOOP;
      END LOOP;
    END LOOP;
  END LOOP;
END $$;

-- ─── DEFAULT STAFF USER ──────────────────────────────────────
-- Password: Admin@123 (bcrypt hash)
INSERT INTO staff_users (email, full_name, role, password_hash, is_active)
VALUES (
  'admin@citymulticare.example.com',
  'Clinic Admin',
  'admin',
  '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewKyNnuopMqLRmky',
  TRUE
) ON CONFLICT (email) DO NOTHING;
