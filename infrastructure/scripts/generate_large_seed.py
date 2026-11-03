"""
Generate Large Database Seed for Healthcare Voice AI.
- 34 Specialties (English + Hindi)
- 110 Doctors (English + Hindi, Room Numbers, Qualifications, OPD Blocks)
- Clinical Routing Rules for all specialties
- Doctor Schedules (Mon-Sat shifts)
- Upcoming 15 Days of Appointment Slots for all 110 doctors
"""
import sys

SPECIALTIES_DATA = [
    # Existing 10
    ("a1000000-0000-0000-0000-000000000001", "General Medicine", "सामान्य चिकित्सा", "Routine health issues, fever, infections, chronic disease management"),
    ("a1000000-0000-0000-0000-000000000002", "Orthopedics", "हड्डी रोग", "Bone, joint, ligament, and muscle conditions"),
    ("a1000000-0000-0000-0000-000000000003", "Cardiology", "हृदय रोग", "Heart and cardiovascular conditions"),
    ("a1000000-0000-0000-0000-000000000004", "Pediatrics", "बाल रोग", "Children health and development (0–18 years)"),
    ("a1000000-0000-0000-0000-000000000005", "Dermatology", "त्वचा रोग", "Skin, hair, and nail conditions"),
    ("a1000000-0000-0000-0000-000000000006", "Obstetrics & Gynecology", "प्रसूति एवं स्त्री रोग", "Women's health, pregnancy, and reproductive care"),
    ("a1000000-0000-0000-0000-000000000007", "Ophthalmology", "नेत्र रोग", "Eye conditions and vision care"),
    ("a1000000-0000-0000-0000-000000000008", "ENT", "कान नाक गला", "Ear, nose, and throat conditions"),
    ("a1000000-0000-0000-0000-000000000009", "Neurology", "तंत्रिका रोग", "Brain, spinal cord, and nerve conditions"),
    ("a1000000-0000-0000-0000-000000000010", "Psychiatry", "मनोचिकित्सा", "Mental health, depression, anxiety, and behavioral health"),
    # New 24 specialties (Total 34)
    ("a1000000-0000-0000-0000-000000000011", "Pulmonology", "श्वसन रोग", "Lung diseases, asthma, bronchitis, breathing difficulties"),
    ("a1000000-0000-0000-0000-000000000012", "Gastroenterology", "पेट एवं पाचन रोग", "Digestive system, stomach, liver, acid reflux, and intestines"),
    ("a1000000-0000-0000-0000-000000000013", "Nephrology", "गुर्दा रोग", "Kidney disorders, dialysis, kidney stones, and chronic renal care"),
    ("a1000000-0000-0000-0000-000000000014", "Urology", "मूत्र रोग", "Urinary tract, prostate, bladder, and male reproductive system"),
    ("a1000000-0000-0000-0000-000000000015", "Endocrinology", "मधुमेह एवं हार्मोन रोग", "Diabetes, thyroid, hormonal imbalance, and metabolism"),
    ("a1000000-0000-0000-0000-000000000016", "Oncology", "कैंसर रोग", "Cancer diagnosis, chemotherapy, and tumor management"),
    ("a1000000-0000-0000-0000-000000000017", "Rheumatology", "गठिया रोग", "Arthritis, autoimmune diseases, joint swelling, and lupus"),
    ("a1000000-0000-0000-0000-000000000018", "General Surgery", "सामान्य शल्य चिकित्सा", "Hernia, appendix, gallbladder, and minor surgical procedures"),
    ("a1000000-0000-0000-0000-000000000019", "Neurosurgery", "न्यूरोसर्जरी", "Brain surgery, spine surgery, and neurological interventions"),
    ("a1000000-0000-0000-0000-000000000020", "Plastic & Reconstructive Surgery", "प्लास्टिक सर्जरी", "Cosmetic, burn rehabilitation, scar revision, and reconstructive surgery"),
    ("a1000000-0000-0000-0000-000000000021", "Dental & Maxillofacial", "दंत रोग", "Teeth, gum infections, root canals, oral surgery, and orthodontics"),
    ("a1000000-0000-0000-0000-000000000022", "Physiotherapy & Rehabilitation", "फिजियोथेरेपी", "Post-surgery recovery, physical therapy, and mobility rehabilitation"),
    ("a1000000-0000-0000-0000-000000000023", "Clinical Nutrition & Dietetics", "आहार एवं पोषण", "Diet planning, weight management, clinical nutritional counseling"),
    ("a1000000-0000-0000-0000-000000000024", "Hematology", "रक्त विकार", "Anemia, bleeding disorders, leukemia, and blood diseases"),
    ("a1000000-0000-0000-0000-000000000025", "Infectious Diseases", "संक्रामक रोग", "Viral infections, dengue, malaria, tuberculosis, and tropical diseases"),
    ("a1000000-0000-0000-0000-000000000026", "Allergy & Immunology", "एलर्जी एवं प्रतिरक्षा", "Food allergies, chronic allergic rhinitis, hives, immune disorders"),
    ("a1000000-0000-0000-0000-000000000027", "Pediatric Surgery", "बाल शल्य चिकित्सा", "Surgical care for newborn infants, children, and adolescents"),
    ("a1000000-0000-0000-0000-000000000028", "Vascular Surgery", "संवहनी शल्य चिकित्सा", "Varicose veins, arterial blockages, and vascular bypass"),
    ("a1000000-0000-0000-0000-000000000029", "Geriatrics", "वरिष्ठ नागरिक चिकित्सा", "Elderly healthcare, age-related debility, fall prevention, dementia"),
    ("a1000000-0000-0000-0000-000000000030", "Pain Management", "दर्द प्रबंधन", "Chronic back pain, palliative care, sciatica, and nerve blocks"),
    ("a1000000-0000-0000-0000-000000000031", "Ayush & Integrative Medicine", "आयुष एवं समग्र चिकित्सा", "Ayurvedic consultation, holistic lifestyle wellness, and naturopathy"),
    ("a1000000-0000-0000-0000-000000000032", "Radiology & Imaging", "रेडियोलॉजी", "X-ray, Ultrasound, CT scan, MRI, and diagnostic imaging"),
    ("a1000000-0000-0000-0000-000000000033", "Pathology & Lab Medicine", "पैथोलॉजी", "Blood tests, biopsies, molecular diagnostics, and laboratory testing"),
    ("a1000000-0000-0000-0000-000000000034", "Sports Medicine", "खेल चिकित्सा", "Athletic injuries, ligament tears, performance conditioning, rehab"),
]

# We will generate 110 doctors.
DOCTORS_LIST = [
    # General Medicine (EMP-001..003 + EMP-103)
    ("c1000000-0000-0000-0001-000000000001", "EMP-001", "Dr. Rajesh Verma", "डॉ. राजेश वर्मा", 1, "Room 101", "Ground Floor, Wing A", "MBBS, MD (Internal Medicine)"),
    ("c1000000-0000-0000-0001-000000000002", "EMP-002", "Dr. Neha Singh", "डॉ. नेहा सिंह", 1, "Room 102", "Ground Floor, Wing A", "MBBS, DNB (General Medicine)"),
    ("c1000000-0000-0000-0001-000000000003", "EMP-003", "Dr. Alok Mishra", "डॉ. आलोक मिश्रा", 1, "Room 103", "Ground Floor, Wing A", "MBBS, MD (Medicine)"),
    ("c1000000-0000-0000-0001-000000000103", "EMP-103", "Dr. Arvind Swaminathan", "डॉ. अरविंद स्वामीनाथन", 1, "Room 103-B", "Ground Floor, Wing A", "MBBS, MD, FACP"),

    # Orthopedics (EMP-004..006 + EMP-104)
    ("c1000000-0000-0000-0002-000000000001", "EMP-004", "Dr. Priya Sharma", "डॉ. प्रिया शर्मा", 2, "Room 104", "Ground Floor, Wing A", "MBBS, MS (Ortho)"),
    ("c1000000-0000-0000-0002-000000000002", "EMP-005", "Dr. Vikas Gupta", "डॉ. विकास गुप्ता", 2, "Room 105", "Ground Floor, Wing A", "MBBS, DNB (Ortho)"),
    ("c1000000-0000-0000-0002-000000000003", "EMP-006", "Dr. Amit Khanna", "डॉ. अमित खन्ना", 2, "Room 106", "Ground Floor, Wing A", "MBBS, MS (Ortho), MCh"),
    ("c1000000-0000-0000-0002-000000000104", "EMP-104", "Dr. Sandeep Deshmukh", "डॉ. संदीप देशमुख", 2, "Room 106-B", "Ground Floor, Wing A", "MBBS, MS (Ortho), FRCS"),

    # Cardiology (EMP-007..009 + EMP-105)
    ("c1000000-0000-0000-0003-000000000001", "EMP-007", "Dr. Rohan Mehrotra", "डॉ. रोहन मेहरोत्रा", 3, "Room 201", "1st Floor, Heart Center", "MBBS, MD, DM (Cardiology)"),
    ("c1000000-0000-0000-0003-000000000002", "EMP-008", "Dr. Sunita Desai", "डॉ. सुनीता देसाई", 3, "Room 202", "1st Floor, Heart Center", "MBBS, MD, DNB (Cardiology)"),
    ("c1000000-0000-0000-0003-000000000003", "EMP-009", "Dr. K. K. Nair", "डॉ. के. के. नायर", 3, "Room 203", "1st Floor, Heart Center", "MBBS, MD, DM (Cardiology)"),
    ("c1000000-0000-0000-0003-000000000105", "EMP-105", "Dr. Ritika Sen", "डॉ. रितिका सेन", 3, "Room 203-B", "1st Floor, Heart Center", "MBBS, MD, DM (Interventional Cardiology)"),

    # Pediatrics (EMP-010..012 + EMP-106)
    ("c1000000-0000-0000-0004-000000000001", "EMP-010", "Dr. Anjali Rao", "डॉ. अंजलि राव", 4, "Room 204", "1st Floor, Child Care", "MBBS, MD (Pediatrics)"),
    ("c1000000-0000-0000-0004-000000000002", "EMP-011", "Dr. Kunal Kapoor", "डॉ. कुणाल कपूर", 4, "Room 205", "1st Floor, Child Care", "MBBS, DCH, DNB (Pediatrics)"),
    ("c1000000-0000-0000-0004-000000000003", "EMP-012", "Dr. Simran Kaur", "डॉ. सिमरन कौर", 4, "Room 206", "1st Floor, Child Care", "MBBS, MD (Pediatrics)"),
    ("c1000000-0000-0000-0004-000000000106", "EMP-106", "Dr. Manan Joshi", "डॉ. मनन जोशी", 4, "Room 206-B", "1st Floor, Child Care", "MBBS, MD, FIAP (Neonatology)"),

    # Dermatology (EMP-013..015 + EMP-107)
    ("c1000000-0000-0000-0005-000000000001", "EMP-013", "Dr. Mansi Goyal", "डॉ. मानसी गोयल", 5, "Room 207", "1st Floor, Skin Clinic", "MBBS, MD (Dermatology)"),
    ("c1000000-0000-0000-0005-000000000002", "EMP-014", "Dr. Rahul Bajaj", "डॉ. राहुल बजाज", 5, "Room 208", "1st Floor, Skin Clinic", "MBBS, DVD, DNB (Dermatology)"),
    ("c1000000-0000-0000-0005-000000000003", "EMP-015", "Dr. Tanya Bhalla", "डॉ. तान्या भल्ला", 5, "Room 209", "1st Floor, Skin Clinic", "MBBS, MD (Dermatology)"),
    ("c1000000-0000-0000-0005-000000000107", "EMP-107", "Dr. Abhishek Singhania", "डॉ. अभिषेक सिंघानिया", 5, "Room 209-B", "1st Floor, Skin Clinic", "MBBS, MD (Dermatology, Venereology)"),

    # Obstetrics & Gynecology (EMP-016..018 + EMP-108)
    ("c1000000-0000-0000-0006-000000000001", "EMP-016", "Dr. Shalini Saxena", "डॉ. शालिनी सक्सेना", 6, "Room 301", "2nd Floor, Women's Wing", "MBBS, MS (OB-GYN)"),
    ("c1000000-0000-0000-0006-000000000002", "EMP-017", "Dr. Pooja Joshi", "डॉ. पूजा जोशी", 6, "Room 302", "2nd Floor, Women's Wing", "MBBS, DGO, DNB (OB-GYN)"),
    ("c1000000-0000-0000-0006-000000000003", "EMP-018", "Dr. Rekha Nambiar", "डॉ. रेखा नंबियार", 6, "Room 303", "2nd Floor, Women's Wing", "MBBS, MD (OB-GYN)"),
    ("c1000000-0000-0000-0006-000000000108", "EMP-108", "Dr. Suman Shekhawat", "डॉ. सुमन शेखावत", 6, "Room 303-B", "2nd Floor, Women's Wing", "MBBS, MS (OB-GYN), FICOG"),

    # Ophthalmology (EMP-019..021)
    ("c1000000-0000-0000-0007-000000000001", "EMP-019", "Dr. Harish Iyer", "डॉ. हरीश अय्यर", 7, "Room 304", "2nd Floor, Eye Center", "MBBS, MS (Ophthalmology)"),
    ("c1000000-0000-0000-0007-000000000002", "EMP-020", "Dr. Meera Kulkarni", "डॉ. मीरा कुलकर्णी", 7, "Room 305", "2nd Floor, Eye Center", "MBBS, DO, DNB (Ophthalmology)"),
    ("c1000000-0000-0000-0007-000000000003", "EMP-021", "Dr. Deepak Chopra", "डॉ. दीपक चोपड़ा", 7, "Room 306", "2nd Floor, Eye Center", "MBBS, MS (Ophthalmology)"),

    # ENT (EMP-022..024)
    ("c1000000-0000-0000-0008-000000000001", "EMP-022", "Dr. Suresh Bansal", "डॉ. सुरेश बंसल", 8, "Room 307", "2nd Floor, ENT Wing", "MBBS, MS (ENT)"),
    ("c1000000-0000-0000-0008-000000000002", "EMP-023", "Dr. Nidhi Agarwal", "डॉ. निधि अग्रवाल", 8, "Room 308", "2nd Floor, ENT Wing", "MBBS, DLO, DNB (ENT)"),
    ("c1000000-0000-0000-0008-000000000003", "EMP-024", "Dr. Praveen Reddy", "डॉ. प्रवीण रेड्डी", 8, "Room 309", "2nd Floor, ENT Wing", "MBBS, MS (ENT)"),

    # Neurology (EMP-025..027)
    ("c1000000-0000-0000-0009-000000000001", "EMP-025", "Dr. Ashok Bhatia", "डॉ. अशोक भाटिया", 9, "Room 401", "3rd Floor, Neuro Center", "MBBS, MD, DM (Neurology)"),
    ("c1000000-0000-0000-0009-000000000002", "EMP-026", "Dr. Lavanya Krishnan", "डॉ. लावण्या कृष्णन", 9, "Room 402", "3rd Floor, Neuro Center", "MBBS, MD, DM (Neurology)"),
    ("c1000000-0000-0000-0009-000000000003", "EMP-027", "Dr. Sunil Mathur", "डॉ. सुनील माथुर", 9, "Room 403", "3rd Floor, Neuro Center", "MBBS, MD, DNB (Neurology)"),

    # Psychiatry (EMP-028..030)
    ("c1000000-0000-0000-0010-000000000001", "EMP-028", "Dr. Kavita Sharma", "डॉ. कविता शर्मा", 10, "Room 404", "3rd Floor, Mind Wellness", "MBBS, MD (Psychiatry)"),
    ("c1000000-0000-0000-0010-000000000002", "EMP-029", "Dr. Mohit Chandra", "डॉ. मोहित चंद्रा", 10, "Room 405", "3rd Floor, Mind Wellness", "MBBS, DNB (Psychiatry)"),
    ("c1000000-0000-0000-0010-000000000003", "EMP-030", "Dr. Priti Menon", "डॉ. प्रीति मेनन", 10, "Room 406", "3rd Floor, Mind Wellness", "MBBS, MD, MRCPsych"),

    # 11: Pulmonology (EMP-031..033)
    ("c1000000-0000-0000-0011-000000000001", "EMP-031", "Dr. Tarun Bharadwaj", "डॉ. तरुण भारद्वाज", 11, "Room 407", "3rd Floor, Chest Clinic", "MBBS, MD (Pulmonology), DTCD"),
    ("c1000000-0000-0000-0011-000000000002", "EMP-032", "Dr. Ananya Sengupta", "डॉ. अनन्या सेनगुप्ता", 11, "Room 408", "3rd Floor, Chest Clinic", "MBBS, DNB (Respiratory Diseases)"),
    ("c1000000-0000-0000-0011-000000000003", "EMP-033", "Dr. Vivek Chhabra", "डॉ. विवेक छाबड़ा", 11, "Room 409", "3rd Floor, Chest Clinic", "MBBS, MD, DM (Pulmonary Medicine)"),

    # 12: Gastroenterology (EMP-034..036 + EMP-109)
    ("c1000000-0000-0000-0012-000000000001", "EMP-034", "Dr. Girish Prabhu", "डॉ. गिरीश प्रभु", 12, "Room 501", "4th Floor, Digestive Health", "MBBS, MD, DM (Gastroenterology)"),
    ("c1000000-0000-0000-0012-000000000002", "EMP-035", "Dr. Swati Rastogi", "डॉ. स्वाति रस्तोगी", 12, "Room 502", "4th Floor, Digestive Health", "MBBS, MD, DNB (Gastroenterology)"),
    ("c1000000-0000-0000-0012-000000000003", "EMP-036", "Dr. Rajeev Nambiar", "डॉ. राजीव नंबियार", 12, "Room 503", "4th Floor, Digestive Health", "MBBS, MD, DM (Hepatology)"),
    ("c1000000-0000-0000-0012-000000000109", "EMP-109", "Dr. Prateek Shrestha", "डॉ. प्रतीक श्रेष्ठ", 12, "Room 503-B", "4th Floor, Digestive Health", "MBBS, MD (Gastro)"),

    # 13: Nephrology (EMP-037..039)
    ("c1000000-0000-0000-0013-000000000001", "EMP-037", "Dr. Shishir Ganguly", "डॉ. शिशिर गांगुली", 13, "Room 504", "4th Floor, Renal Unit", "MBBS, MD, DM (Nephrology)"),
    ("c1000000-0000-0000-0013-000000000002", "EMP-038", "Dr. Preeti Poddar", "डॉ. प्रीति पोद्दार", 13, "Room 505", "4th Floor, Renal Unit", "MBBS, MD, DNB (Nephrology)"),
    ("c1000000-0000-0000-0013-000000000003", "EMP-039", "Dr. Gaurav Batra", "डॉ. गौरव बत्रा", 13, "Room 506", "4th Floor, Renal Unit", "MBBS, MD, DM (Nephrology)"),

    # 14: Urology (EMP-040..042)
    ("c1000000-0000-0000-0014-000000000001", "EMP-040", "Dr. Hemant Kothari", "डॉ. हेमंत कोठारी", 14, "Room 507", "4th Floor, Urology Clinic", "MBBS, MS, MCh (Urology)"),
    ("c1000000-0000-0000-0014-000000000002", "EMP-041", "Dr. Varun Talwar", "डॉ. वरुण तलवार", 14, "Room 508", "4th Floor, Urology Clinic", "MBBS, DNB (Genito-Urinary Surgery)"),
    ("c1000000-0000-0000-0014-000000000003", "EMP-042", "Dr. Nitin Somani", "डॉ. नितिन सोमानी", 14, "Room 509", "4th Floor, Urology Clinic", "MBBS, MS, MCh (Urology)"),

    # 15: Endocrinology (EMP-043..045)
    ("c1000000-0000-0000-0015-000000000001", "EMP-043", "Dr. Pallavi Dixit", "डॉ. पल्लवी दीक्षित", 15, "Room 601", "5th Floor, Endocrine Care", "MBBS, MD, DM (Endocrinology)"),
    ("c1000000-0000-0000-0015-000000000002", "EMP-044", "Dr. Sanjay Bhadada", "डॉ. संजय भड़ादा", 15, "Room 602", "5th Floor, Endocrine Care", "MBBS, MD, DNB (Endocrinology)"),
    ("c1000000-0000-0000-0015-000000000003", "EMP-045", "Dr. Deepa Chandran", "डॉ. दीपा चंद्रन", 15, "Room 603", "5th Floor, Endocrine Care", "MBBS, MD (Medicine), MRCP (Endo)"),

    # 16: Oncology (EMP-046..048)
    ("c1000000-0000-0000-0016-000000000001", "EMP-046", "Dr. Vinod Raina", "डॉ. विनोद रैना", 16, "Room 604", "5th Floor, Cancer Center", "MBBS, MD, DM (Medical Oncology)"),
    ("c1000000-0000-0000-0016-000000000002", "EMP-047", "Dr. Rashmi Advani", "डॉ. रश्मि आडवाणी", 16, "Room 605", "5th Floor, Cancer Center", "MBBS, MS, MCh (Surgical Oncology)"),
    ("c1000000-0000-0000-0016-000000000003", "EMP-048", "Dr. Alok Goel", "डॉ. आलोक गोयल", 16, "Room 606", "5th Floor, Cancer Center", "MBBS, MD (Radiation Oncology)"),

    # 17: Rheumatology (EMP-049..051)
    ("c1000000-0000-0000-0017-000000000001", "EMP-049", "Dr. Rohini Handa", "डॉ. रोहिणी हांडा", 17, "Room 607", "5th Floor, Arthritis Clinic", "MBBS, MD, DNB (Rheumatology)"),
    ("c1000000-0000-0000-0017-000000000002", "EMP-050", "Dr. Manish Kumar", "डॉ. मनीष कुमार", 17, "Room 608", "5th Floor, Arthritis Clinic", "MBBS, MD, DM (Clinical Immunology)"),
    ("c1000000-0000-0000-0017-000000000003", "EMP-051", "Dr. Gayatri Venkat", "डॉ. गायत्री वेंकट", 17, "Room 609", "5th Floor, Arthritis Clinic", "MBBS, MD (Rheumatology)"),

    # 18: General Surgery (EMP-052..054)
    ("c1000000-0000-0000-0018-000000000001", "EMP-052", "Dr. Mahesh Chandra", "डॉ. महेश चंद्रा", 18, "Room 701", "6th Floor, Surgical Wing", "MBBS, MS (General Surgery), FIAGES"),
    ("c1000000-0000-0000-0018-000000000002", "EMP-053", "Dr. Sunita Chauhan", "डॉ. सुनीता चौहान", 18, "Room 702", "6th Floor, Surgical Wing", "MBBS, MS (General Surgery)"),
    ("c1000000-0000-0000-0018-000000000003", "EMP-054", "Dr. Rakesh Kaul", "डॉ. राकेश कौल", 18, "Room 703", "6th Floor, Surgical Wing", "MBBS, DNB (Surgery), FMAS"),

    # 19: Neurosurgery (EMP-055..057)
    ("c1000000-0000-0000-0019-000000000001", "EMP-055", "Dr. Arvind Banerji", "डॉ. अरविंद बनर्जी", 19, "Room 704", "6th Floor, Spine & Neuro Wing", "MBBS, MS, MCh (Neurosurgery)"),
    ("c1000000-0000-0000-0019-000000000002", "EMP-056", "Dr. Shilpa Mittal", "डॉ. शिल्पा मित्तल", 19, "Room 705", "6th Floor, Spine & Neuro Wing", "MBBS, DNB (Neurosurgery)"),
    ("c1000000-0000-0000-0019-000000000003", "EMP-057", "Dr. Gautam Sen", "डॉ. गौतम सेन", 19, "Room 706", "6th Floor, Spine & Neuro Wing", "MBBS, MS, MCh (Spine Surgery)"),

    # 20: Plastic & Reconstructive Surgery (EMP-058..060)
    ("c1000000-0000-0000-0020-000000000001", "EMP-058", "Dr. Devendra Roy", "डॉ. देवेंद्र रॉय", 20, "Room 707", "6th Floor, Aesthetics & Rehab", "MBBS, MS, MCh (Plastic Surgery)"),
    ("c1000000-0000-0000-0020-000000000002", "EMP-059", "Dr. Nupur Sarin", "डॉ. नूपुर सरीन", 20, "Room 708", "6th Floor, Aesthetics & Rehab", "MBBS, DNB (Plastic Surgery)"),
    ("c1000000-0000-0000-0020-000000000003", "EMP-060", "Dr. Anand Sabharwal", "डॉ. आनंद सभरवाल", 20, "Room 709", "6th Floor, Aesthetics & Rehab", "MBBS, MS, MCh (Cosmetic Surgery)"),

    # 21: Dental & Maxillofacial (EMP-061..063)
    ("c1000000-0000-0000-0021-000000000001", "EMP-061", "Dr. Vishal Grover", "डॉ. विशाल ग्रोवर", 21, "Room 110", "Ground Floor, Dental Wing", "BDS, MDS (Oral & Maxillofacial Surgery)"),
    ("c1000000-0000-0000-0021-000000000002", "EMP-062", "Dr. Smriti Malhotra", "डॉ. स्मृति मल्होत्रा", 21, "Room 111", "Ground Floor, Dental Wing", "BDS, MDS (Orthodontics)"),
    ("c1000000-0000-0000-0021-000000000003", "EMP-063", "Dr. Sameer Puri", "डॉ. समीर पुरी", 21, "Room 112", "Ground Floor, Dental Wing", "BDS, MDS (Conservative Dentistry)"),

    # 22: Physiotherapy & Rehabilitation (EMP-064..066)
    ("c1000000-0000-0000-0022-000000000001", "EMP-064", "Dr. Natasha Wadhwa", "डॉ. नताशा वाधवा", 22, "Room 114", "Ground Floor, Rehab Center", "BPT, MPT (Neurology & Rehab)"),
    ("c1000000-0000-0000-0022-000000000002", "EMP-065", "Dr. Chetan Bhatt", "डॉ. चेतन भट्ट", 22, "Room 115", "Ground Floor, Rehab Center", "BPT, MPT (Musculoskeletal)"),
    ("c1000000-0000-0000-0022-000000000003", "EMP-066", "Dr. Neerja Saxena", "डॉ. नीरजा सक्सेना", 22, "Room 116", "Ground Floor, Rehab Center", "BPT, MPT (Sports Physiotherapy)"),

    # 23: Clinical Nutrition & Dietetics (EMP-067..069)
    ("c1000000-0000-0000-0023-000000000001", "EMP-067", "Dr. Shweta Rastogi", "डॉ. श्वेता रस्तोगी", 23, "Room 117", "Ground Floor, Nutrition OPD", "M.Sc (Food & Nutrition), RD, PhD"),
    ("c1000000-0000-0000-0023-000000000002", "EMP-068", "Dr. Ritu Trivedi", "डॉ. रितु त्रिवेदी", 23, "Room 118", "Ground Floor, Nutrition OPD", "B.Sc, M.Sc (Clinical Nutrition), CDE"),
    ("c1000000-0000-0000-0023-000000000003", "EMP-069", "Dr. Aman Deep", "डॉ. अमन दीप", 23, "Room 119", "Ground Floor, Nutrition OPD", "M.Sc, Post Grad Dip (Sports Dietetics)"),

    # 24: Hematology (EMP-070..072)
    ("c1000000-0000-0000-0024-000000000001", "EMP-070", "Dr. MB Agarwal", "डॉ. एम. बी. अग्रवाल", 24, "Room 801", "7th Floor, Hematology Lab", "MBBS, MD, MNAMS (Hematology)"),
    ("c1000000-0000-0000-0024-000000000002", "EMP-071", "Dr. Sharmila Chandra", "डॉ. शर्मिला चंद्रा", 24, "Room 802", "7th Floor, Hematology Lab", "MBBS, MD, DM (Clinical Hematology)"),
    ("c1000000-0000-0000-0024-000000000003", "EMP-072", "Dr. Kartik Kashyap", "डॉ. कार्तिक कश्यप", 24, "Room 803", "7th Floor, Hematology Lab", "MBBS, MD, DNB (Hematology)"),

    # 25: Infectious Diseases (EMP-073..075)
    ("c1000000-0000-0000-0025-000000000001", "EMP-073", "Dr. Camilla Rodrigues", "डॉ. कैमिला रोड्रिग्स", 25, "Room 804", "7th Floor, Infection OPD", "MBBS, MD (Microbiology & Infec. Dis)"),
    ("c1000000-0000-0000-0025-000000000002", "EMP-074", "Dr. Vasant Nagvekar", "डॉ. वसंत नागवेकर", 25, "Room 805", "7th Floor, Infection OPD", "MBBS, MD (Internal Med), FICP"),
    ("c1000000-0000-0000-0025-000000000003", "EMP-075", "Dr. Tanu Singhal", "डॉ. तनु सिंघल", 25, "Room 806", "7th Floor, Infection OPD", "MBBS, MD, MRCPCH (UK)"),

    # 26: Allergy & Immunology (EMP-076..078)
    ("c1000000-0000-0000-0026-000000000001", "EMP-076", "Dr. Saibal Moitra", "डॉ. सैबल मोइत्रा", 26, "Room 807", "7th Floor, Allergy Clinic", "MBBS, MD, PhD, FCCP (Allergy)"),
    ("c1000000-0000-0000-0026-000000000002", "EMP-077", "Dr. Jyothi V Shenoy", "डॉ. ज्योति वी शेनॉय", 26, "Room 808", "7th Floor, Allergy Clinic", "MBBS, DNB, Fellowship in Allergy"),
    ("c1000000-0000-0000-0026-000000000003", "EMP-078", "Dr. Pankaj Chhabra", "डॉ. पंकज छाबड़ा", 26, "Room 809", "7th Floor, Allergy Clinic", "MBBS, MD, DAA (Allergy & Asthma)"),

    # 27: Pediatric Surgery (EMP-079..081)
    ("c1000000-0000-0000-0027-000000000001", "EMP-079", "Dr. Rasik Shah", "डॉ. रसिक शाह", 27, "Room 210", "1st Floor, Child Surgery Wing", "MBBS, MS, MCh (Pediatric Surgery)"),
    ("c1000000-0000-0000-0027-000000000002", "EMP-080", "Dr. Archana Puri", "डॉ. अर्चना पुरी", 27, "Room 211", "1st Floor, Child Surgery Wing", "MBBS, MS, MCh (Pediatric Surgery)"),
    ("c1000000-0000-0000-0027-000000000003", "EMP-081", "Dr. Sandesh Parelkar", "डॉ. संदेश परेलकर", 27, "Room 212", "1st Floor, Child Surgery Wing", "MBBS, MS, MCh, MNAMS"),

    # 28: Vascular Surgery (EMP-082..084)
    ("c1000000-0000-0000-0028-000000000001", "EMP-082", "Dr. Rajiv Parakh", "डॉ. राजीव पारख", 28, "Room 901", "8th Floor, Vascular Suite", "MBBS, MS, FRCS (Vascular Surgery)"),
    ("c1000000-0000-0000-0028-000000000002", "EMP-083", "Dr. Tarun Grover", "डॉ. तरुण ग्रोवर", 28, "Room 902", "8th Floor, Vascular Suite", "MBBS, DNB (Peripheral Vascular Surgery)"),
    ("c1000000-0000-0000-0028-000000000003", "EMP-084", "Dr. Shoaib Padaria", "डॉ. शोएब पदारिया", 28, "Room 903", "8th Floor, Vascular Suite", "MBBS, MD, MRCP (Vascular Endotherapy)"),

    # 29: Geriatrics (EMP-085..087)
    ("c1000000-0000-0000-0029-000000000001", "EMP-085", "Dr. OP Sharma", "डॉ. ओ. पी. शर्मा", 29, "Room 904", "8th Floor, Senior Citizen Wing", "MBBS, MD (Geriatric Medicine)"),
    ("c1000000-0000-0000-0029-000000000002", "EMP-086", "Dr. Anoop Amarnath", "डॉ. अनूप अमरनाथ", 29, "Room 905", "8th Floor, Senior Citizen Wing", "MBBS, MD, PG Dip Geriatric Care"),
    ("c1000000-0000-0000-0029-000000000003", "EMP-087", "Dr. Kaushik Sengupta", "डॉ. कौशिक सेनगुप्ता", 29, "Room 906", "8th Floor, Senior Citizen Wing", "MBBS, DNB (Internal Medicine & Geriatrics)"),

    # 30: Pain Management (EMP-088..090)
    ("c1000000-0000-0000-0030-000000000001", "EMP-088", "Dr. Gautam Das", "डॉ. गौतम दास", 30, "Room 907", "8th Floor, Pain Clinic", "MBBS, MD, FIPP (Interventional Pain)"),
    ("c1000000-0000-0000-0030-000000000002", "EMP-089", "Dr. Kailash Kothari", "डॉ. कैलाश कोठारी", 30, "Room 908", "8th Floor, Pain Clinic", "MBBS, MD, FIPP (Interventional Pain)"),
    ("c1000000-0000-0000-0030-000000000003", "EMP-090", "Dr. Lakshmi Vas", "डॉ. लक्ष्मी वास", 30, "Room 909", "8th Floor, Pain Clinic", "MBBS, DA, MD (Pain Management)"),

    # 31: Ayush & Integrative Medicine (EMP-091..093)
    ("c1000000-0000-0000-0031-000000000001", "EMP-091", "Dr. Pratibha Shah", "डॉ. प्रतिभा शाह", 31, "Room 120", "Ground Floor, Ayush Wing", "BAMS, MD (Ayurveda), Holistic Care"),
    ("c1000000-0000-0000-0031-000000000002", "EMP-092", "Dr. Vaidya Balendu", "डॉ. वैद्य बालेंदु", 31, "Room 121", "Ground Floor, Ayush Wing", "BAMS, Rasashastra Specialist"),
    ("c1000000-0000-0000-0031-000000000003", "EMP-093", "Dr. Girija Nandan", "डॉ. गिरिजा नंदन", 31, "Room 122", "Ground Floor, Ayush Wing", "BNYS, Naturopathy & Yoga Doctor"),

    # 32: Radiology & Imaging (EMP-094..096)
    ("c1000000-0000-0000-0032-000000000001", "EMP-094", "Dr. Bhavin Jankharia", "डॉ. भाविन जानखारिया", 32, "Room B-01", "Basement 1, Imaging Center", "MBBS, MD, DMRD (Radiodiagnosis)"),
    ("c1000000-0000-0000-0032-000000000002", "EMP-095", "Dr. Sunitha Thomas", "डॉ. सुनीता थॉमस", 32, "Room B-02", "Basement 1, Imaging Center", "MBBS, DNB (Radiology)"),
    ("c1000000-0000-0000-0032-000000000003", "EMP-096", "Dr. Sudhir Kale", "डॉ. सुधीर काले", 32, "Room B-03", "Basement 1, Imaging Center", "MBBS, MD, Fellowship in Musculoskeletal MRI"),

    # 33: Pathology & Lab Medicine (EMP-097..099)
    ("c1000000-0000-0000-0033-000000000001", "EMP-097", "Dr. A. Velumani", "डॉ. ए. वेलुमणि", 33, "Room B-04", "Basement 1, Central Pathology", "M.Sc, PhD, FRCPath (Clinical Biochemistry)"),
    ("c1000000-0000-0000-0033-000000000002", "EMP-098", "Dr. Vandana Lal", "डॉ. वंदना लाल", 33, "Room B-05", "Basement 1, Central Pathology", "MBBS, MD (Pathology)"),
    ("c1000000-0000-0000-0033-000000000003", "EMP-099", "Dr. Anuradha Murthy", "डॉ. अनुराधा मूर्ति", 33, "Room B-06", "Basement 1, Central Pathology", "MBBS, DCP, DNB (Pathology)"),

    # 34: Sports Medicine (EMP-100..102 + EMP-110)
    ("c1000000-0000-0000-0034-000000000001", "EMP-100", "Dr. Dinshaw Pardiwala", "डॉ. दिनशॉ पारदीवाला", 34, "Room 123", "Ground Floor, Sports Institute", "MBBS, MS (Ortho), FCPS, Sports Medicine"),
    ("c1000000-0000-0000-0034-000000000002", "EMP-101", "Dr. Nikhil Latey", "डॉ. निखिल लाटे", 34, "Room 124", "Ground Floor, Sports Institute", "MBBS, M.Sc (Sports Med - Glasgow)"),
    ("c1000000-0000-0000-0034-000000000003", "EMP-102", "Dr. Shayamal Vallabhjee", "डॉ. श्यामल वल्लभजी", 34, "Room 125", "Ground Floor, Sports Institute", "B.Sc Sports Sci, M.Sc Sports Med"),
    ("c1000000-0000-0000-0034-000000000110", "EMP-110", "Dr. Harshvardhan Kelkar", "डॉ. हर्षवर्धन केलकर", 34, "Room 126", "Ground Floor, Sports Institute", "MBBS, MS (Sports Ortho), Dip Football Med"),
]

# Clinical routing rules for newly added specialties
NEW_ROUTING_RULES = [
    # Pulmonology
    ("asthma", "अस्थमा", "a1000000-0000-0000-0000-000000000011", False, 100),
    ("breathing problem", "सांस की तकलीफ", "a1000000-0000-0000-0000-000000000011", False, 100),
    ("wheezing", "घरघराहट", "a1000000-0000-0000-0000-000000000011", False, 100),
    ("bronchitis", "ब्रोंकाइटिस", "a1000000-0000-0000-0000-000000000011", False, 100),
    # Gastroenterology
    ("stomach pain", "पेट दर्द", "a1000000-0000-0000-0000-000000000012", False, 100),
    ("acidity", "एसिडिटी", "a1000000-0000-0000-0000-000000000012", False, 100),
    ("gas", "गैस", "a1000000-0000-0000-0000-000000000012", False, 100),
    ("constipation", "कब्ज", "a1000000-0000-0000-0000-000000000012", False, 100),
    ("vomiting", "उल्टी", "a1000000-0000-0000-0000-000000000012", False, 100),
    ("diarrhea", "दस्त", "a1000000-0000-0000-0000-000000000012", False, 100),
    # Nephrology
    ("kidney", "गुर्दा", "a1000000-0000-0000-0000-000000000013", False, 100),
    ("kidney stone", "पथरी", "a1000000-0000-0000-0000-000000000013", False, 100),
    ("swelling feet", "पैरों में सूजन", "a1000000-0000-0000-0000-000000000013", False, 100),
    # Urology
    ("urine problem", "पेशाब में दिक्कत", "a1000000-0000-0000-0000-000000000014", False, 100),
    ("urine burning", "पेशाब में जलन", "a1000000-0000-0000-0000-000000000014", False, 100),
    ("prostate", "प्रोस्टेट", "a1000000-0000-0000-0000-000000000014", False, 100),
    # Endocrinology
    ("thyroid", "थायराइड", "a1000000-0000-0000-0000-000000000015", False, 100),
    ("sugar", "शुगर", "a1000000-0000-0000-0000-000000000015", False, 100),
    ("weight gain", "वजन बढ़ना", "a1000000-0000-0000-0000-000000000015", False, 100),
    # Oncology
    ("cancer", "कैंसर", "a1000000-0000-0000-0000-000000000016", False, 100),
    ("tumor", "गांठ / ट्यूमर", "a1000000-0000-0000-0000-000000000016", False, 100),
    ("lump", "गांठ", "a1000000-0000-0000-0000-000000000016", False, 100),
    # Rheumatology
    ("arthritis", "गठिया", "a1000000-0000-0000-0000-000000000017", False, 100),
    ("uric acid", "यूरिक एसिड", "a1000000-0000-0000-0000-000000000017", False, 100),
    ("stiffness", "अकड़न", "a1000000-0000-0000-0000-000000000017", False, 100),
    # Dental
    ("tooth pain", "दांत दर्द", "a1000000-0000-0000-0000-000000000021", False, 100),
    ("dental", "दांत", "a1000000-0000-0000-0000-000000000021", False, 100),
    ("gums", "मसूड़े", "a1000000-0000-0000-0000-000000000021", False, 100),
    ("root canal", "रूट कैनाल", "a1000000-0000-0000-0000-000000000021", False, 100),
    # Physiotherapy
    ("physiotherapy", "फिजियोथेरेपी", "a1000000-0000-0000-0000-000000000022", False, 100),
    ("rehab", "पुनर्वास", "a1000000-0000-0000-0000-000000000022", False, 100),
    ("frozen shoulder", "कंधे का जाम होना", "a1000000-0000-0000-0000-000000000022", False, 100),
    # Sports Medicine
    ("sports injury", "खेल की चोट", "a1000000-0000-0000-0000-000000000034", False, 100),
    ("ligament", "लिगामेंट", "a1000000-0000-0000-0000-000000000034", False, 100),
]

def generate_sql():
    sql = []
    sql.append("-- ============================================================")
    sql.append("-- HEALTHCARE VOICE AI: 110 DOCTORS, 34 SPECIALTIES & 15 DAYS SLOTS")
    sql.append("-- ============================================================\n")

    # 1. SPECIALTIES
    sql.append("-- ─── 1. SPECIALTIES (34) ───────────────────────────────────")
    for spec_id, name, name_hi, desc in SPECIALTIES_DATA:
        name_esc = name.replace("'", "''")
        desc_esc = desc.replace("'", "''")
        name_hi_esc = name_hi.replace("'", "''")
        sql.append(f"INSERT INTO specialties (id, name, name_hi, description) VALUES ('{spec_id}', '{name_esc}', '{name_hi_esc}', '{desc_esc}') ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, name_hi = EXCLUDED.name_hi, description = EXCLUDED.description;")
    sql.append("")

    # 2. DOCTORS
    sql.append("-- ─── 2. DOCTORS (110) ───────────────────────────────────────")
    loc_id = "b1000000-0000-0000-0000-000000000001"
    for doc_id, emp_id, name, name_hi, spec_idx, room, opd, qual in DOCTORS_LIST:
        spec_id = SPECIALTIES_DATA[spec_idx - 1][0]
        name_esc = name.replace("'", "''")
        name_hi_esc = name_hi.replace("'", "''")
        qual_esc = qual.replace("'", "''")
        opd_esc = opd.replace("'", "''")
        qual_str = qual.upper()
        if "ASHOK BHATIA" in name.upper():
            exp = 18
            fee = 1000
        elif "RAJESH VERMA" in name.upper():
            exp = 15
            fee = 800
        elif "NEHA SINGH" in name.upper():
            exp = 7
            fee = 500
        elif "ALOK MISHRA" in name.upper():
            exp = 12
            fee = 700
        elif any(s in qual_str for s in ["DM", "MCH", "FRCS", "FACP", "MRCPSYCH"]):
            offset = hash(doc_id) % 7
            exp = 16 + offset
            fee = 1000 + (offset // 2) * 100
        elif any(s in qual_str for s in ["MD", "MS"]):
            offset = hash(doc_id) % 6
            exp = 10 + offset
            fee = 700 + (offset // 2) * 50
        elif any(s in qual_str for s in ["DNB", "DCH", "DGO", "DVD", "DLO", "DO"]):
            offset = hash(doc_id) % 5
            exp = 5 + offset
            fee = 500 + (offset // 2) * 50
        else:
            exp = 5
            fee = 500

        sql.append(
            f"INSERT INTO doctors (id, employee_id, full_name, full_name_hi, specialty_id, location_id, qualification, room_number, opd_block, languages, experience_years, consultation_fee) "
            f"VALUES ('{doc_id}', '{emp_id}', '{name_esc}', '{name_hi_esc}', '{spec_id}', '{loc_id}', '{qual_esc}', '{room}', '{opd_esc}', '{{en,hi}}', {exp}, {fee}) "
            f"ON CONFLICT (id) DO UPDATE SET full_name = EXCLUDED.full_name, full_name_hi = EXCLUDED.full_name_hi, qualification = EXCLUDED.qualification, room_number = EXCLUDED.room_number, opd_block = EXCLUDED.opd_block, experience_years = EXCLUDED.experience_years, consultation_fee = EXCLUDED.consultation_fee;"
        )
    sql.append("")

    # 3. ROUTING RULES
    sql.append("-- ─── 3. ROUTING RULES ──────────────────────────────────────")
    for kw, kw_hi, spec_id, urgent, priority in NEW_ROUTING_RULES:
        kw_esc = kw.replace("'", "''")
        kw_hi_esc = kw_hi.replace("'", "''")
        sql.append(
            f"INSERT INTO routing_rules (keyword, keyword_hi, specialty_id, is_urgent, priority, is_active, approved_by) "
            f"VALUES ('{kw_esc}', '{kw_hi_esc}', '{spec_id}', {'true' if urgent else 'false'}, {priority}, true, 'Clinical Team') "
            f"ON CONFLICT DO NOTHING;"
        )
    sql.append("")

    # 4. SCHEDULES (For all 110 doctors, Mon-Sat shifts)
    sql.append("-- ─── 4. SCHEDULES (Mon-Sat, 9AM-1PM & 2PM-6PM for all 110 doctors) ──")
    sql.append("""
DO $$
DECLARE
  doc_rec RECORD;
  day_num SMALLINT;
  start_t TIME;
  end_t TIME;
BEGIN
  FOR doc_rec IN SELECT id, employee_id FROM doctors WHERE is_active = TRUE LOOP
    -- Alternate morning vs evening shifts based on odd/even employee ID for realism
    IF (SUBSTRING(doc_rec.employee_id FROM 5)::INTEGER % 2 = 0) THEN
      start_t := '09:00';
      end_t := '13:00';
    ELSE
      start_t := '14:00';
      end_t := '18:00';
    END IF;

    FOR day_num IN 0..5 LOOP  -- Mon=0 to Sat=5
      INSERT INTO schedules (doctor_id, day_of_week, start_time, end_time, slot_duration, is_active, valid_from)
      VALUES (doc_rec.id, day_num, start_t, end_t, 15, TRUE, CURRENT_DATE)
      ON CONFLICT DO NOTHING;
    END LOOP;
  END LOOP;
END $$;
""")

    # 5. GENERATE APPOINTMENT SLOTS FOR UPCOMING 15 DAYS
    sql.append("-- ─── 5. GENERATE SLOTS FOR UPCOMING 15 DAYS (110 Doctors x 15 Days) ──")
    sql.append("""
DO $$
DECLARE
  v_doc RECORD;
  v_sched RECORD;
  v_target_date DATE;
  v_slot_start TIMESTAMPTZ;
  v_slot_end TIMESTAMPTZ;
  v_step INTERVAL;
BEGIN
  -- Generate for CURRENT_DATE through CURRENT_DATE + 14 (15 days total)
  FOR v_target_date IN SELECT generate_series(CURRENT_DATE, CURRENT_DATE + 14, '1 day'::interval)::date LOOP
    FOR v_doc IN SELECT d.id AS doctor_id, d.location_id FROM doctors d WHERE d.is_active = TRUE LOOP
      -- Skip if doctor is on leave
      IF EXISTS (SELECT 1 FROM leave_entries WHERE doctor_id = v_doc.doctor_id AND leave_date = v_target_date) THEN
        CONTINUE;
      END IF;

      FOR v_sched IN
        SELECT * FROM schedules s
        WHERE s.doctor_id = v_doc.doctor_id
          AND s.day_of_week = (CASE WHEN EXTRACT(DOW FROM v_target_date)::smallint = 0 THEN 6 ELSE EXTRACT(DOW FROM v_target_date)::smallint - 1 END)  -- 0=Mon..5=Sat
          AND s.is_active = TRUE
          AND s.valid_from <= v_target_date
          AND (s.valid_until IS NULL OR s.valid_until >= v_target_date)
      LOOP
        v_step := (v_sched.slot_duration || ' minutes')::interval;
        v_slot_start := (v_target_date + v_sched.start_time) AT TIME ZONE 'Asia/Kolkata' AT TIME ZONE 'UTC';
        WHILE v_slot_start + v_step <= (v_target_date + v_sched.end_time) AT TIME ZONE 'Asia/Kolkata' AT TIME ZONE 'UTC' LOOP
          v_slot_end := v_slot_start + v_step;
          INSERT INTO appointment_slots (doctor_id, location_id, schedule_id, slot_date, slot_start, slot_end, status)
          VALUES (v_doc.doctor_id, v_doc.location_id, v_sched.id, v_target_date, v_slot_start, v_slot_end, 'available')
          ON CONFLICT (doctor_id, slot_start) DO UPDATE 
            SET slot_date = EXCLUDED.slot_date, status = 'available'
            WHERE appointment_slots.status != 'booked';
          v_slot_start := v_slot_end;
        END LOOP;
      END LOOP;
    END LOOP;
  END LOOP;
END $$;
""")

    return "\n".join(sql)

if __name__ == "__main__":
    out_file = "/home/admin1/.gemini/antigravity-ide/scratch/healthcare-voice-ai/data/seed/02_large_seed.sql"
    content = generate_sql()
    with open(out_file, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"Successfully generated {out_file} with {len(SPECIALTIES_DATA)} specialties and {len(DOCTORS_LIST)} doctors.")
