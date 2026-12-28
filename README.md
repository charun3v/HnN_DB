# Head & Neck Oncology Clinical Database & MDT System

Kidwai Memorial Institute of Oncology (KMIO) — Django 5.2 clinical database and multidisciplinary tumour board (MDT) system modeled after the Gynae Oncology Database design with full MDT workflow.

## Default Port
- Local / LAN development server: **`http://127.0.0.1:8003/`** (launch via `Start_HnN_Database.bat`).
- Default admin credentials created on first lookup seed: `admin` / `admin123` (change password after login).

## Key Features
- **Care Pathway:** `Demographics → Clinical Findings → NAST → Surgery (multiple allowed) → Radiotherapy (EBRT + Brachytherapy before or after EBRT + Concurrent Chemo + Weekly RT Follow-Up) → Adjuvant SAST → Follow-Up`
- **Clinical Findings:** Dynamic **Number of Lesions** (default 1) with Site and Size (`AP × LL × Thickness` in mm), free-text findings notes, **3 clickable SVG diagrams** (96 total verified regions: Oral Cavity, Ventral Tongue & FOM, IDL), baseline-to-follow-up **carry-forward** (both lesions & SVG markings), Post-NAST reassessment shortcut, and clinical photo uploads.
- **Simple Imaging Form:** Lightweight CT/MRI/PET-CT/USG/X-Ray form (no elaborate MRI Pelvis tables), tagged by Phase/Timepoint (`Baseline`, `Post-NAST`, `Post-Op`, `Pre-RT`, `Follow-Up`).
- **Simple H&N Brachytherapy:** Number of planes (`1, 2, 3, ...`), dose prescribed, fractions, timing relative to EBRT (before/after/standalone), plus separate **Clinical** and **Plan** picture uploads.
- **Weekly RT Follow-Up:** Week #, date, fractions/dose to date, weight, CTCAE/RTOG grades (Mucositis, Dermatitis, Dysphagia, Pain, Xerostomia, Voice), feeding tube, treatment gap/interruption, notes, and photos.
- **MDT Workflow:** MDT button on all forms; prevents opening a second MDT while an incomplete MDT is open (Admin/SubAdmin can mark **Not Done** with a mandatory audit-logged reason); MDT-by-date worklist; schedule/lock settings; Department-driven specialty quorum check; live presentation view; consensus version history; and A4 PDF reports.
- **User Registration:** Includes **Department** from Reference Lookup tables (`Radiation Oncology`, `Head and Neck Oncology`, `Surgical Oncology`, `Medical Oncology`, `Pathology`, `Radiology`, etc.) with Admin approval workflow.
