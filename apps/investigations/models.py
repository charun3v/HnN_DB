from datetime import date
from django.db import models
from django.utils import timezone
from patients.models import Patient
from core.models import PhaseTag
from clinical.models import Encounter


# --- Lookup Tables ---

class ImagingType(models.Model):
    imaging_type_id = models.IntegerField(primary_key=True)
    imaging_type_name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblImagingType'
        ordering = ['display_order', 'imaging_type_name']

    def __str__(self):
        return self.imaging_type_name


class ImagingSite(models.Model):
    imaging_site_id = models.IntegerField(primary_key=True)
    imaging_site_name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblImagingSite'
        ordering = ['display_order', 'imaging_site_name']

    def __str__(self):
        return self.imaging_site_name


class PathSpecimen(models.Model):
    specimen_id = models.IntegerField(primary_key=True)
    specimen_name = models.CharField(max_length=150)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblPathSpecimen'
        ordering = ['display_order', 'specimen_name']

    def __str__(self):
        return self.specimen_name


class PathBiopsySite(models.Model):
    biopsy_site_id = models.IntegerField(primary_key=True)
    biopsy_site_name = models.CharField(max_length=150)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblPathBiopsySite'
        ordering = ['display_order', 'biopsy_site_name']

    def __str__(self):
        return self.biopsy_site_name


class FNACSite(models.Model):
    fnac_site_id = models.IntegerField(primary_key=True)
    fnac_site_name = models.CharField(max_length=150)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblFNACSite'
        ordering = ['display_order', 'fnac_site_name']

    def __str__(self):
        return self.fnac_site_name


class PathType(models.Model):
    path_type_id = models.IntegerField(primary_key=True)
    path_type_name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblPathType'
        ordering = ['display_order']

    def __str__(self):
        return self.path_type_name


class MolecularType(models.Model):
    molecular_type_id = models.IntegerField(primary_key=True)
    test_type_mol = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblMolecularType'
        ordering = ['display_order']

    def __str__(self):
        return self.test_type_mol


class MolecularMarker(models.Model):
    marker_id = models.IntegerField(primary_key=True)
    marker_name = models.CharField(max_length=100)
    marker_category = models.CharField(max_length=100, blank=True, null=True)
    result_type = models.CharField(max_length=50, blank=True, null=True)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblMolecularMarker'
        ordering = ['display_order', 'marker_name']

    def __str__(self):
        return self.marker_name


class ProcedureType(models.Model):
    """Configurable lookup for Procedures & Pathology-source procedures (Surgery, Endoscopy, DNE, Bronchoscopy, Colonoscopy, USG, etc.)."""
    procedure_type_id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=150, unique=True)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblProcedureType'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


# --- Future AI-ready provenance mixin (manual default; AI hook ready for later) ---

class DataSourceMixin(models.Model):
    DATA_SOURCE_CHOICES = [
        ('manual', 'Manual Entry'),
        ('ai', 'AI Extracted (Future)'),
    ]
    data_source = models.CharField(max_length=20, choices=DATA_SOURCE_CHOICES, default='manual')
    is_verified = models.BooleanField(default=True)
    disease_episode = models.ForeignKey('treatment_planning.DiseaseEpisode', on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        abstract = True


# --- Core Investigation Models ---

class BloodInvestigation(DataSourceMixin, models.Model):
    blood_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='blood_tests')
    phase_tag = models.ForeignKey(PhaseTag, on_delete=models.SET_NULL, null=True, blank=True)
    encounter = models.ForeignKey(Encounter, on_delete=models.SET_NULL, null=True, blank=True, related_name='blood_tests')
    test_date = models.DateField(default=date.today)
    lab_reference_no = models.CharField(max_length=100, blank=True, null=True)
    specimen_type = models.CharField(max_length=100, default='Blood')

    # CBC
    hb = models.FloatField(null=True, blank=True, verbose_name="Hemoglobin (g/dL)")
    tc = models.FloatField(null=True, blank=True, verbose_name="Total Leukocyte Count (/uL)")
    anc = models.FloatField(null=True, blank=True, verbose_name="ANC (/uL)")
    alc = models.FloatField(null=True, blank=True, verbose_name="ALC (/uL)")
    platelet = models.FloatField(null=True, blank=True, verbose_name="Platelets (lakhs/uL)")
    # RFT
    serum_urea = models.FloatField(null=True, blank=True, verbose_name="Urea (mg/dL)")
    serum_creatinine = models.FloatField(null=True, blank=True, verbose_name="Creatinine (mg/dL)")
    # LFT
    total_protein = models.FloatField(null=True, blank=True, verbose_name="Total Protein (g/dL)")
    serum_albumin = models.FloatField(null=True, blank=True, verbose_name="Albumin (g/dL)")
    sgot = models.FloatField(null=True, blank=True, verbose_name="SGOT / AST (U/L)")
    sgpt = models.FloatField(null=True, blank=True, verbose_name="SGPT / ALT (U/L)")
    alp = models.FloatField(null=True, blank=True, verbose_name="ALP (U/L)")
    # Electrolytes & Thyroid
    serum_sodium = models.FloatField(null=True, blank=True, verbose_name="Sodium (mEq/L)")
    serum_potassium = models.FloatField(null=True, blank=True, verbose_name="Potassium (mEq/L)")
    serum_calcium = models.FloatField(null=True, blank=True, verbose_name="Calcium (mg/dL)")
    tsh = models.FloatField(null=True, blank=True, verbose_name="TSH (mIU/L)")

    details = models.TextField(blank=True, null=True)
    impression = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblBlood'
        ordering = ['-test_date', '-blood_id']

    def __str__(self):
        return f"Blood ({self.test_date}) - {self.patient.pt_name}"


class PathologyInvestigation(DataSourceMixin, models.Model):
    path_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='pathology_reports')
    phase_tag = models.ForeignKey(PhaseTag, on_delete=models.SET_NULL, null=True, blank=True)
    encounter = models.ForeignKey(Encounter, on_delete=models.SET_NULL, null=True, blank=True, related_name='pathology_reports')
    path_date = models.DateField(default=date.today)
    lab_reference_no = models.CharField(max_length=100, blank=True, null=True)

    specimen = models.ForeignKey(PathSpecimen, on_delete=models.SET_NULL, null=True, blank=True)
    biopsy_site = models.ForeignKey(PathBiopsySite, on_delete=models.SET_NULL, null=True, blank=True)
    path_type = models.ForeignKey(PathType, on_delete=models.SET_NULL, null=True, blank=True)
    fnac_site = models.ForeignKey(FNACSite, on_delete=models.SET_NULL, null=True, blank=True)
    # Procedure tagging (clubbed with Procedure in Summary!)
    procedure_type = models.ForeignKey(ProcedureType, on_delete=models.SET_NULL, null=True, blank=True, related_name='pathology_reports')
    linked_procedure = models.ForeignKey('ProcedureInvestigation', on_delete=models.SET_NULL, null=True, blank=True, related_name='pathology_reports')
    linked_surgery = models.ForeignKey('clinical.SurgeryRecord', on_delete=models.SET_NULL, null=True, blank=True, related_name='pathology_reports')
    histology = models.ForeignKey('clinical.Histology', on_delete=models.SET_NULL, null=True, blank=True)
    grade = models.ForeignKey('clinical.Grade', on_delete=models.SET_NULL, null=True, blank=True)

    doi_mm = models.FloatField(null=True, blank=True, verbose_name="DOI (mm)")
    pni = models.BooleanField(null=True, blank=True, default=None, verbose_name="PNI")
    lvi = models.BooleanField(null=True, blank=True, default=None, verbose_name="LVI")
    ene = models.BooleanField(null=True, blank=True, default=None, verbose_name="ENE")

    details = models.TextField(blank=True, null=True)
    impression = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblPath'
        ordering = ['-path_date', '-path_id']

    @property
    def site_display(self):
        if self.biopsy_site:
            return self.biopsy_site.biopsy_site_name
        if self.fnac_site:
            return self.fnac_site.fnac_site_name
        return "-"

    def __str__(self):
        spec = self.specimen.specimen_name if self.specimen else "Pathology"
        return f"{spec} ({self.path_date}) - {self.patient.pt_name}"


class ImagingInvestigation(DataSourceMixin, models.Model):
    """Simple Head & Neck radiology form (no elaborate MRI Pelvis tables)."""
    imaging_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='imaging_studies')
    phase_tag = models.ForeignKey(PhaseTag, on_delete=models.SET_NULL, null=True, blank=True)
    encounter = models.ForeignKey(Encounter, on_delete=models.SET_NULL, null=True, blank=True, related_name='imaging_studies')
    imaging_date = models.DateField(default=date.today)
    imaging_type = models.ForeignKey(ImagingType, on_delete=models.SET_NULL, null=True, blank=True)
    imaging_sites = models.ManyToManyField(ImagingSite, blank=True, related_name='imaging_investigations')
    lab_reference_no = models.CharField(max_length=100, blank=True, null=True)
    other_modality = models.CharField(max_length=100, blank=True, null=True)

    largest_lesion_mm = models.CharField(max_length=100, blank=True, null=True, help_text="Optional e.g. 32 x 24 x 15 mm")
    nodal_summary = models.CharField(max_length=200, blank=True, null=True, help_text="Optional brief nodal summary")
    details = models.TextField(blank=True, null=True, verbose_name="Findings / Details")
    impression = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblImaging'
        ordering = ['-imaging_date', '-imaging_id']

    @property
    def sites_display(self):
        sites = list(self.imaging_sites.all())
        if sites:
            return ", ".join(s.imaging_site_name for s in sites)
        return "—"

    def __str__(self):
        mod = self.imaging_type.imaging_type_name if self.imaging_type else (self.other_modality or "Scan")
        return f"{mod} ({self.imaging_date}) - {self.patient.pt_name}"


class MolecularInvestigation(DataSourceMixin, models.Model):
    molecular_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='molecular_tests')
    phase_tag = models.ForeignKey(PhaseTag, on_delete=models.SET_NULL, null=True, blank=True)
    encounter = models.ForeignKey(Encounter, on_delete=models.SET_NULL, null=True, blank=True, related_name='molecular_tests')
    test_date = models.DateField(default=date.today)
    lab_reference_no = models.CharField(max_length=100, blank=True, null=True)
    molecular_type = models.ForeignKey(MolecularType, on_delete=models.SET_NULL, null=True, blank=True)
    specimen = models.ForeignKey(PathSpecimen, on_delete=models.SET_NULL, null=True, blank=True)
    specimen_source = models.CharField(max_length=150, blank=True, null=True)
    testing_lab = models.CharField(max_length=150, blank=True, null=True)

    details = models.TextField(blank=True, null=True)
    impression = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblMolecular'
        ordering = ['-test_date', '-molecular_id']

    def __str__(self):
        return f"Molecular ({self.test_date}) - {self.patient.pt_name}"


class MolecularResult(models.Model):
    result_id = models.BigAutoField(primary_key=True)
    molecular = models.ForeignKey(MolecularInvestigation, on_delete=models.CASCADE, related_name='results')
    marker = models.ForeignKey(MolecularMarker, on_delete=models.CASCADE)
    result_value = models.CharField(max_length=150, blank=True, null=True)
    result_numeric = models.FloatField(null=True, blank=True)
    result_status = models.CharField(max_length=50, blank=True, null=True)
    notes = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        db_table = 'tblMolecularResults'

    def __str__(self):
        return f"{self.marker.marker_name}: {self.result_value}"


class EchocardiogramInvestigation(DataSourceMixin, models.Model):
    echo_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='echo_studies')
    phase_tag = models.ForeignKey(PhaseTag, on_delete=models.SET_NULL, null=True, blank=True)
    encounter = models.ForeignKey(Encounter, on_delete=models.SET_NULL, null=True, blank=True, related_name='echo_studies')
    echo_date = models.DateField(default=date.today)
    lab_reference_no = models.CharField(max_length=100, blank=True, null=True)
    ejection_fraction = models.FloatField(null=True, blank=True, verbose_name="LVEF (%)")
    findings = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblEchocardiogram'
        ordering = ['-echo_date', '-echo_id']

    def __str__(self):
        ef = f"LVEF {self.ejection_fraction:g}%" if self.ejection_fraction is not None else "Echo"
        return f"2D Echo ({ef}, {self.echo_date}) - {self.patient.pt_name}"


class ProcedureInvestigation(DataSourceMixin, models.Model):
    """Diagnostic/staging procedures in Investigations (Endoscopy, Laryngoscopy, DNE, Bronchoscopy, Colonoscopy, USG, etc.)."""
    procedure_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='procedures')
    phase_tag = models.ForeignKey(PhaseTag, on_delete=models.SET_NULL, null=True, blank=True)
    encounter = models.ForeignKey(Encounter, on_delete=models.SET_NULL, null=True, blank=True, related_name='procedures')
    procedure_date = models.DateField(verbose_name="Procedure Date")
    procedure_type = models.ForeignKey(ProcedureType, on_delete=models.SET_NULL, null=True, blank=True)
    procedure_detail = models.CharField(max_length=200, blank=True, null=True, help_text="Optional subtype or site")
    performed_by = models.CharField(max_length=150, blank=True, null=True)
    findings = models.TextField(blank=True, null=True)
    impression = models.TextField(blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblProcedureInvestigation'
        ordering = ['-procedure_date', '-procedure_id']

    def __str__(self):
        pt = self.procedure_type.name if self.procedure_type else "Procedure"
        return f"{pt} ({self.procedure_date}) - {self.patient.pt_name}"
