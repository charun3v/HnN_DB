from datetime import date
from django.db import models
from django.utils import timezone
from patients.models import Patient
from core.models import PhaseTag


# --- Lookup Tables ---

class PrimarySite(models.Model):
    site_id = models.IntegerField(primary_key=True)
    site = models.CharField(max_length=150)
    site_group = models.CharField(max_length=100, blank=True, null=True)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblPrimarysite'
        ordering = ['display_order', 'site']

    def __str__(self):
        return self.site


class Histology(models.Model):
    histology_id = models.IntegerField(primary_key=True)
    histology_name = models.CharField(max_length=150)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblHistology'
        ordering = ['display_order', 'histology_name']

    def __str__(self):
        return self.histology_name


class Grade(models.Model):
    grade_id = models.IntegerField(primary_key=True)
    grade_name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblGrade'
        ordering = ['display_order']

    def __str__(self):
        return self.grade_name


class StagingSystem(models.Model):
    staging_system_id = models.IntegerField(primary_key=True)
    system_name = models.CharField(max_length=120)
    system_version = models.CharField(max_length=50, blank=True, null=True)
    applies_to_disease = models.CharField(max_length=120, blank=True, null=True)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblStagingSystem'
        ordering = ['display_order', 'system_name']

    def __str__(self):
        return f"{self.system_name} {self.system_version or ''}".strip()


class BasisOfDiagnosis(models.Model):
    basis_id = models.IntegerField(primary_key=True)
    basis_name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblBasisOfDiagnosis'
        ordering = ['display_order']

    def __str__(self):
        return self.basis_name


class ECOGScore(models.Model):
    ecog_id = models.IntegerField(primary_key=True)
    score = models.IntegerField()
    description = models.CharField(max_length=255)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblECOG'
        ordering = ['score']

    def __str__(self):
        return f"ECOG {self.score}: {self.description}"


class EncounterType(models.Model):
    encounter_type_id = models.IntegerField(primary_key=True)
    encounter_type_name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblEncounterType'
        ordering = ['display_order']

    def __str__(self):
        return self.encounter_type_name


class SVGRegion(models.Model):
    """96 anatomical regions across the 3 Head & Neck SVG diagrams."""
    DIAGRAM_CHOICES = [
        ('oral_cavity', 'Oral Cavity'),
        ('oc_fom', 'Ventral Tongue & Floor of Mouth'),
        ('idl', 'IDL (Larynx & Hypopharynx)'),
    ]

    svg_region_id = models.AutoField(primary_key=True)
    diagram_key = models.CharField(max_length=30, choices=DIAGRAM_CHOICES, db_index=True)
    region_code = models.CharField(max_length=100, unique=True)
    display_label = models.CharField(max_length=150)
    side = models.CharField(max_length=40, blank=True, null=True)
    anatomical_group = models.CharField(max_length=100, blank=True, null=True)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblSVGRegions'
        ordering = ['diagram_key', 'display_order', 'display_label']

    def __str__(self):
        side_str = f" ({self.side})" if self.side else ""
        return f"{self.display_label}{side_str} [{self.region_code}]"


# --- Core Clinical Entities ---

RESPONSE_CHOICES = [
    ('', '— Not Evaluated —'),
    ('CR', 'Complete Response (CR)'),
    ('PR', 'Partial Response (PR)'),
    ('SD', 'Stable Disease (SD)'),
    ('PD', 'Progressive Disease (PD)'),
    ('NE', 'Not Evaluable (NE)'),
]


class Encounter(models.Model):
    """Clinical findings encounter (Baseline, Post-NAST, Pre-RT, Post-Op, Follow-up, Recurrence)."""
    clinical_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='encounters')
    disease_episode = models.ForeignKey('treatment_planning.DiseaseEpisode', on_delete=models.SET_NULL, null=True, blank=True, related_name='encounters')
    encounter_type = models.ForeignKey(EncounterType, on_delete=models.SET_NULL, null=True, blank=True)
    phase_tag = models.ForeignKey(PhaseTag, on_delete=models.SET_NULL, null=True, blank=True, related_name='encounters')
    encounter_date = models.DateField(default=date.today)

    height = models.FloatField(null=True, blank=True, help_text="Height in cm")
    weight = models.FloatField(null=True, blank=True, help_text="Weight in kg")
    ecog = models.ForeignKey(ECOGScore, on_delete=models.SET_NULL, null=True, blank=True)

    number_of_lesions = models.PositiveSmallIntegerField(default=1, verbose_name="Number of Lesions")
    presenting_complaints = models.TextField(blank=True, null=True)
    examination_findings = models.TextField(blank=True, null=True, verbose_name="Clinical Findings Notes")
    prev_tx_history = models.CharField(max_length=255, blank=True, null=True)

    # H&N Exam Summary Fields
    mouth_opening_mm = models.FloatField(null=True, blank=True, verbose_name="Inter-incisal Distance (mm)")
    trismus = models.BooleanField(null=True, blank=True, default=None)
    oral_cavity_findings = models.TextField(blank=True, null=True)
    idl_findings = models.TextField(blank=True, null=True, verbose_name="IDL / Laryngoscopy Findings")
    neck_node_examination = models.TextField(blank=True, null=True, verbose_name="Neck Node Examination")
    neck_nodes_present = models.BooleanField(null=True, blank=True, default=None)
    neck_node_levels = models.CharField(max_length=150, blank=True, null=True, help_text="e.g. Right Level IB, II")
    neck_node_largest_mm = models.FloatField(null=True, blank=True)
    cranial_nerve_palsy = models.BooleanField(null=True, blank=True, default=None)
    cranial_nerve_details = models.CharField(max_length=255, blank=True, null=True)
    airway_voice_status = models.CharField(max_length=200, blank=True, null=True)

    # Post-NAST / reassessment response
    overall_response = models.CharField(max_length=20, choices=RESPONSE_CHOICES, blank=True, default='')
    response_notes = models.TextField(blank=True, null=True)

    # Carry-forward reference (from Baseline or previous encounter)
    autopopulated_from_clinical_id = models.BigIntegerField(null=True, blank=True)

    # Approval & locking
    findings_approved_by = models.CharField(max_length=100, blank=True, null=True)
    findings_approved_on = models.DateTimeField(null=True, blank=True)
    findings_locked = models.BooleanField(default=False)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblEncounter'
        ordering = ['-encounter_date', '-clinical_id']

    def __str__(self):
        et = self.encounter_type.encounter_type_name if self.encounter_type else "Encounter"
        return f"{self.patient.pt_name} - {et} ({self.encounter_date})"

    @property
    def active_lesions(self):
        return self.lesions.filter(soft_deleted=False).order_by('lesion_number', 'lesion_id')

    @property
    def active_svg_findings(self):
        return self.svg_findings.filter(soft_deleted=False).select_related('region')

    @property
    def bsa(self):
        if self.height and self.weight and self.height > 0 and self.weight > 0:
            import math
            return round(math.sqrt((self.height * self.weight) / 3600.0), 2)
        return None


class ClinicalLesion(models.Model):
    """Per-lesion site and dimensions in mm (AP x LL x Thickness)."""
    lesion_id = models.BigAutoField(primary_key=True)
    encounter = models.ForeignKey(Encounter, on_delete=models.CASCADE, related_name='lesions')
    lesion_number = models.PositiveSmallIntegerField(default=1)
    site = models.CharField(max_length=200, verbose_name="Lesion Site")
    laterality = models.CharField(
        max_length=30,
        blank=True,
        default='',
        choices=[('', '—'), ('Right', 'Right'), ('Left', 'Left'), ('Midline', 'Midline'), ('Bilateral', 'Bilateral')],
    )
    size_ap_mm = models.FloatField(null=True, blank=True, verbose_name="AP (mm)")
    size_ll_mm = models.FloatField(null=True, blank=True, verbose_name="LL (mm)")
    size_thickness_mm = models.FloatField(null=True, blank=True, verbose_name="Thickness (mm)")
    lesion_notes = models.CharField(max_length=255, blank=True, null=True)
    carried_forward_from_id = models.BigIntegerField(null=True, blank=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblClinicalLesions'
        ordering = ['lesion_number', 'lesion_id']

    @property
    def dimensions_display(self):
        ap = f"{self.size_ap_mm:g}" if self.size_ap_mm is not None else "—"
        ll = f"{self.size_ll_mm:g}" if self.size_ll_mm is not None else "—"
        th = f"{self.size_thickness_mm:g}" if self.size_thickness_mm is not None else "—"
        if self.size_ap_mm is None and self.size_ll_mm is None and self.size_thickness_mm is None:
            return "—"
        return f"{ap} × {ll} × {th} mm"

    def __str__(self):
        return f"Lesion {self.lesion_number}: {self.site} ({self.dimensions_display})"


class ClinicalSVGFinding(models.Model):
    """Marked anatomical regions from the 3 H&N SVG diagrams (shared per encounter)."""
    svg_finding_id = models.BigAutoField(primary_key=True)
    encounter = models.ForeignKey(Encounter, on_delete=models.CASCADE, related_name='svg_findings')
    region = models.ForeignKey(SVGRegion, on_delete=models.CASCADE, related_name='findings')

    involvement_type = models.CharField(max_length=100, blank=True, null=True)
    lesion_type = models.CharField(max_length=100, blank=True, null=True)
    region_notes = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblClinicalSVGFindings'
        unique_together = ('encounter', 'region')

    def __str__(self):
        return f"Encounter #{self.encounter_id} - {self.region.display_label}"


class ClinicalHistory(models.Model):
    """Head & Neck oncology clinical history, habits, comorbidities, and presenting symptoms."""
    history_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='histories')
    encounter = models.ForeignKey(Encounter, on_delete=models.SET_NULL, null=True, blank=True)
    snapshot_date = models.DateField(default=date.today)

    hpi = models.TextField(blank=True, null=True, verbose_name="History of Present Illness")
    past_med_surg = models.TextField(blank=True, null=True, verbose_name="Past Medical / Surgical History")

    # Comorbidities (tri-state)
    hypertension = models.BooleanField(null=True, blank=True, default=None)
    diabetic = models.BooleanField(null=True, blank=True, default=None)
    hypothyroidism = models.BooleanField(null=True, blank=True, default=None)
    ihd_cardiac = models.BooleanField(null=True, blank=True, default=None, verbose_name="IHD / Cardiac Disease")
    ckd = models.BooleanField(null=True, blank=True, default=None, verbose_name="CKD / Renal Disease")
    seizures = models.BooleanField(null=True, blank=True, default=None)
    comorbidity_others = models.BooleanField(null=True, blank=True, default=None)
    comorbidity_notes = models.TextField(blank=True, null=True)

    # H&N Habits (tri-state)
    smoking = models.BooleanField(null=True, blank=True, default=None)
    smoking_pack_years = models.CharField(max_length=60, blank=True, null=True)
    alcohol = models.BooleanField(null=True, blank=True, default=None)
    tobacco_chewing = models.BooleanField(null=True, blank=True, default=None)
    gutkha_areca = models.BooleanField(null=True, blank=True, default=None, verbose_name="Gutkha / Areca Nut / Betel Quid")
    habits_others = models.BooleanField(null=True, blank=True, default=None)
    habits_notes = models.TextField(blank=True, null=True)

    # H&N Presenting Symptoms (tri-state)
    sym_ulcer_growth = models.BooleanField(null=True, blank=True, default=None, verbose_name="Oral Ulcer / Growth")
    sym_pain_otalgia = models.BooleanField(null=True, blank=True, default=None, verbose_name="Pain / Referred Otalgia")
    sym_dysphagia = models.BooleanField(null=True, blank=True, default=None, verbose_name="Dysphagia / Odynophagia")
    sym_hoarseness = models.BooleanField(null=True, blank=True, default=None, verbose_name="Hoarseness / Voice Change")
    sym_neck_swelling = models.BooleanField(null=True, blank=True, default=None, verbose_name="Neck Swelling")
    sym_trismus = models.BooleanField(null=True, blank=True, default=None, verbose_name="Reduced Mouth Opening / Trismus")
    sym_bleeding = models.BooleanField(null=True, blank=True, default=None, verbose_name="Oral Bleeding / Epistaxis")
    sym_breathing_difficulty = models.BooleanField(null=True, blank=True, default=None, verbose_name="Stridor / Breathing Difficulty")
    sym_nasal_obstruction = models.BooleanField(null=True, blank=True, default=None, verbose_name="Nasal Obstruction")
    symptom_duration = models.CharField(max_length=120, blank=True, null=True)

    # Prior Treatments
    prior_radiation = models.BooleanField(null=True, blank=True, default=None)
    prior_radiation_details = models.TextField(blank=True, null=True)
    previous_surgery = models.BooleanField(null=True, blank=True, default=None)
    previous_surgery_details = models.TextField(blank=True, null=True)
    prior_chemo = models.BooleanField(null=True, blank=True, default=None)
    prior_chemo_details = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblHistory'
        ordering = ['-snapshot_date', '-history_id']

    def __str__(self):
        return f"History ({self.snapshot_date}) - {self.patient.pt_name}"


class Diagnosis(models.Model):
    """Multi-diagnosis & AJCC 8th TNM staging for Head & Neck Oncology."""
    diagnosis_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='diagnoses')
    diagnosis_sequence = models.IntegerField(default=1)
    date_of_diagnosis = models.DateField(default=date.today)

    primary_site = models.ForeignKey(PrimarySite, on_delete=models.SET_NULL, null=True, blank=True)
    subsite_detail = models.CharField(max_length=150, blank=True, null=True)
    diagnosis_description = models.CharField(max_length=255, blank=True, null=True)

    histology = models.ForeignKey(Histology, on_delete=models.SET_NULL, null=True, blank=True)
    histology_other = models.CharField(max_length=200, blank=True, null=True)
    grade = models.ForeignKey(Grade, on_delete=models.SET_NULL, null=True, blank=True)
    basis = models.ForeignKey(BasisOfDiagnosis, on_delete=models.SET_NULL, null=True, blank=True)

    staging_system = models.ForeignKey(StagingSystem, on_delete=models.SET_NULL, null=True, blank=True)
    stage_text = models.CharField(max_length=50, blank=True, null=True, help_text="e.g. I, II, III, IVA, IVB, IVC")
    t_status = models.CharField(max_length=50, blank=True, null=True)
    n_status = models.CharField(max_length=50, blank=True, null=True)
    m_status = models.CharField(max_length=50, blank=True, null=True)
    laterality = models.CharField(
        max_length=30,
        blank=True,
        null=True,
        choices=[('', '—'), ('Right', 'Right'), ('Left', 'Left'), ('Midline', 'Midline'), ('Bilateral', 'Bilateral')],
    )

    p16_status = models.CharField(
        max_length=30,
        blank=True,
        default='',
        choices=[('', 'Not Done / NA'), ('Positive', 'Positive'), ('Negative', 'Negative'), ('Equivocal', 'Equivocal')],
        verbose_name="p16 (Oropharynx)",
    )
    hpv_status = models.CharField(
        max_length=30,
        blank=True,
        default='',
        choices=[('', 'Not Done / NA'), ('Positive', 'Positive'), ('Negative', 'Negative')],
        verbose_name="HPV Status",
    )
    ene_clinical = models.CharField(
        max_length=30,
        blank=True,
        default='',
        choices=[('', 'Unknown / NA'), ('Absent', 'Absent'), ('Present', 'Present')],
        verbose_name="Clinical ENE",
    )

    pathology_text = models.TextField(blank=True, null=True)
    comments = models.TextField(blank=True, null=True)
    is_current = models.BooleanField(default=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblDiagnosis'
        ordering = ['-date_of_diagnosis', 'diagnosis_sequence']

    def __str__(self):
        site_str = self.primary_site.site if self.primary_site else "Unknown Site"
        stage_str = f" Stage {self.stage_text}" if self.stage_text else ""
        return f"{self.patient.pt_name} - {site_str}{stage_str}"


class SurgeryRecord(models.Model):
    """Multiple Head & Neck surgeries per patient with structured surgical pathology & photo support."""
    SURGICAL_INTENT_CHOICES = [
        ('Primary', 'Primary Definitive Surgery'),
        ('Post-NAST', 'Post-NAST Surgery'),
        ('Completion', 'Completion / Re-excision'),
        ('Neck Dissection', 'Staged / Isolated Neck Dissection'),
        ('Salvage', 'Salvage Surgery'),
        ('Palliative', 'Palliative / Debulking Surgery'),
    ]
    MARGIN_STATUS_CHOICES = [
        ('Negative (R0)', 'Negative (R0)'),
        ('Close (<5mm)', 'Close (<5mm)'),
        ('Microscopically Positive (R1)', 'Microscopically Positive (R1)'),
        ('Macroscopically Positive (R2)', 'Macroscopically Positive (R2)'),
        ('Not Recorded', 'Not Recorded'),
    ]
    NODAL_STATUS_CHOICES = [
        ('Negative (pN0)', 'Negative (pN0)'),
        ('Positive without ENE', 'Positive without ENE'),
        ('Positive with ENE', 'Positive with ENE'),
        ('Not Dissected (Nx)', 'Not Dissected (Nx)'),
        ('Not Recorded', 'Not Recorded'),
    ]

    surgery_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='surgeries')
    disease_episode = models.ForeignKey('treatment_planning.DiseaseEpisode', on_delete=models.SET_NULL, null=True, blank=True, related_name='surgeries')
    phase_tag = models.ForeignKey(PhaseTag, on_delete=models.SET_NULL, null=True, blank=True)
    surgery_date = models.DateField(null=True, blank=True)
    procedure_name = models.CharField(max_length=250)
    surgical_intent = models.CharField(max_length=50, blank=True, null=True, choices=SURGICAL_INTENT_CHOICES)
    reconstruction = models.CharField(max_length=200, blank=True, null=True, help_text="e.g. Free Radial Forearm Flap, PMMC, Primary Closure")

    # Neck Dissection
    neck_dissection_performed = models.BooleanField(null=True, blank=True, default=None)
    neck_dissection_type = models.CharField(max_length=150, blank=True, null=True, help_text="e.g. SOHND, MND, RND, Bilateral")
    neck_levels_dissected = models.CharField(max_length=150, blank=True, null=True, help_text="e.g. I-III, I-V")

    # H&N Surgical Pathology
    doi_mm = models.FloatField(null=True, blank=True, verbose_name="Depth of Invasion (mm)")
    margin_status = models.CharField(max_length=60, blank=True, null=True, choices=MARGIN_STATUS_CHOICES)
    closest_margin_mm = models.FloatField(null=True, blank=True, verbose_name="Closest Margin (mm)")
    pni = models.BooleanField(null=True, blank=True, default=None, verbose_name="Perineural Invasion (PNI)")
    lvi = models.BooleanField(null=True, blank=True, default=None, verbose_name="Lymphovascular Invasion (LVI)")
    ene = models.BooleanField(null=True, blank=True, default=None, verbose_name="Extranodal Extension (ENE)")
    bone_invasion = models.BooleanField(null=True, blank=True, default=None, verbose_name="Bone / Cartilage Invasion")
    wpoi = models.CharField(max_length=60, blank=True, null=True, verbose_name="WPOI (Worst Pattern of Invasion)")
    nodes_examined = models.IntegerField(null=True, blank=True)
    nodes_positive = models.IntegerField(null=True, blank=True)
    nodal_status = models.CharField(max_length=60, blank=True, null=True, choices=NODAL_STATUS_CHOICES)
    path_t = models.CharField(max_length=30, blank=True, null=True, verbose_name="pT")
    path_n = models.CharField(max_length=30, blank=True, null=True, verbose_name="pN")
    pathology_notes = models.TextField(blank=True, null=True)
    operative_notes = models.TextField(blank=True, null=True)
    special_notes = models.TextField(
        blank=True, null=True,
        verbose_name="Special Notes (shown in Patient Summary)",
    )
    post_op_complications = models.BooleanField(
        null=True, blank=True, default=None,
        verbose_name="Any Post-op Complications?",
    )
    complications = models.TextField(blank=True, null=True, verbose_name="Post-op Complication Details")

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblSurgeryRecord'
        ordering = ['-surgery_date', '-surgery_id']

    def __str__(self):
        return f"{self.procedure_name} ({self.surgery_date or 'No date'}) - {self.patient.pt_name}"
