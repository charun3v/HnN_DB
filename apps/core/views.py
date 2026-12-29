from datetime import date, time
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.http import JsonResponse, FileResponse, Http404
from django.utils import timezone
from django.db import transaction
from django.db.models import ProtectedError

from core.models import (
    Role, Department, UserProfile, State, District, Consultant,
    PhaseTag, AuditLog, ComplianceReason, TreatmentStatusLookup,
    UserRecentPatient, BackupConfig, PrintTemplateConfig,
)
from core.permissions import is_admin_user, can_manage_users, can_manage_roles, can_export_data
from core.audit import log_action
from core.exports import (
    export_main_data_response, export_user_data_response,
    import_main_data_excel, import_user_data_excel, build_export_filename,
)
from core.backup_service import execute_dual_backup, list_backups, get_backup_dir
from patients.models import Patient
from clinical.models import PrimarySite, Histology, Grade, StagingSystem, BasisOfDiagnosis, EncounterType
from investigations.models import ImagingType, ImagingSite, PathSpecimen, PathBiopsySite, FNACSite, PathType, MolecularType, MolecularMarker, ProcedureType
from mdt.models import DiscussionPurpose, MDTPanelMember, MDTPriority, MDTStatusLookup, MDTCloseReason
from radiotherapy.models import EBRTIntent, EBRTTechnique, EBRTSite, TreatmentCentre, RTMachine, InterruptionReason
from systemic.models import ChemoAgent, ChemoRegimen, ChemoRoute, DoseUnit, ResponseStatus
from followup.models import DiseaseStatus, FollowUpContactType, RecurrenceSite, CauseOfDeath
from treatment_planning.models import (
    DiseaseEpisodeType, TreatmentIntent, TreatmentDecisionSource,
    TreatmentComponentType, PlanRevisionReason, TreatmentProtocolTemplate, TreatmentModalityLookup,
)

import os


def _build_patient_row(p):
    curr_diag = p.current_diagnosis
    site_badge = curr_diag.primary_site.site_group if (curr_diag and curr_diag.primary_site and curr_diag.primary_site.site_group) else (
        curr_diag.primary_site.site if (curr_diag and curr_diag.primary_site) else 'Head & Neck'
    )
    return {
        'mr_no': p.mr_no,
        'pt_name': p.pt_name,
        'sex': p.sex,
        'age': p.age,
        'site_badge': site_badge,
        'curr_diag': curr_diag,
        'has_history': p.histories.filter(soft_deleted=False).exists(),
        'encounters_count': p.encounters.filter(soft_deleted=False).count(),
        'has_baseline': p.encounters.filter(soft_deleted=False).exists(),
        'has_post_nast': p.encounters.filter(soft_deleted=False, phase_tag__phase_code='POST_NAST').exists(),
        'inv_count': (
            p.blood_tests.filter(soft_deleted=False).count()
            + p.imaging_studies.filter(soft_deleted=False).count()
            + p.pathology_reports.filter(soft_deleted=False).count()
            + p.molecular_tests.filter(soft_deleted=False).count()
            + p.echo_studies.filter(soft_deleted=False).count()
        ),
        'diag_count': p.diagnoses.filter(soft_deleted=False).count(),
        'nast_count': p.nast_courses.filter(soft_deleted=False).count(),
        'surgery_count': p.surgeries.filter(soft_deleted=False).count(),
        'ebrt_count': p.ebrt_courses.filter(soft_deleted=False).count(),
        'brachy_count': p.brachy_courses.filter(soft_deleted=False).count(),
        'weekly_rt_count': p.weekly_rt_reviews.filter(soft_deleted=False).count(),
        'conc_count': p.concurrent_chemo_courses.filter(soft_deleted=False).count(),
        'adj_count': p.adjuvant_sast_courses.filter(soft_deleted=False).count(),
        'fu_count': p.follow_up_records.filter(soft_deleted=False).count(),
        'doc_count': p.documents.count() + p.module_photos.filter(soft_deleted=False).count(),
        'open_mdt': p.open_mdt,
        'mdt_count': p.mdt_cases.filter(soft_deleted=False).count(),
    }


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        user = authenticate(request, username=username, password=password)
        if user is None:
            messages.error(request, 'Invalid username or password.')
        elif not user.is_active:
            messages.error(request, 'This account is inactive. Please contact Administrator.')
        else:
            profile = getattr(user, 'profile', None)
            if profile and not profile.is_approved and not user.is_superuser:
                messages.warning(request, 'Your account is awaiting Administrator approval.')
            else:
                login(request, user)
                log_action(user, 'LOGIN', 'auth_user', user.username, 'User logged in')
                return redirect(request.GET.get('next') or 'dashboard')
    return render(request, 'core/login.html')


def logout_view(request):
    if request.user.is_authenticated:
        log_action(request.user, 'LOGOUT', 'auth_user', request.user.username, 'User logged out')
    logout(request)
    return redirect('login')


def register_account_view(request):
    departments = Department.objects.filter(is_active=True).order_by('display_order', 'name')
    roles = Role.objects.filter(is_active=True).exclude(role_name__iexact='Admin').order_by('display_order', 'role_name')
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        confirm = request.POST.get('password_confirm', '')
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        email = request.POST.get('email', '').strip()
        prefix = request.POST.get('prefix', 'Dr.').strip()
        dept_id = request.POST.get('department') or None
        role_id = request.POST.get('role') or None
        designation = request.POST.get('designation', '').strip()

        if not username or not password or not first_name:
            messages.error(request, 'Username, First Name, and Password are required.')
        elif password != confirm:
            messages.error(request, 'Passwords do not match.')
        elif not dept_id:
            messages.error(request, 'Please select your Department.')
        elif User.objects.filter(username__iexact=username).exists():
            messages.error(request, 'Username already exists.')
        else:
            with transaction.atomic():
                user = User.objects.create_user(
                    username=username, password=password, email=email,
                    first_name=first_name, last_name=last_name, is_active=True,
                )
                dept = Department.objects.filter(pk=dept_id).first()
                role = Role.objects.filter(pk=role_id).exclude(role_name__iexact='Admin').first() if role_id else Role.objects.filter(role_name='Resident').first()
                UserProfile.objects.create(
                    user=user, prefix=prefix, department=dept, role=role,
                    designation=designation, is_approved=False,
                )
                log_action(user, 'REGISTER', 'tblUsers', username, f'Self-registered ({dept}, {role}) - awaiting approval')
            messages.success(request, 'Registration submitted! An Administrator will approve your account shortly.')
            return redirect('login')
    return render(request, 'core/register_account.html', {'departments': departments, 'roles': roles})


@login_required
def dashboard(request):
    recent_links = (
        UserRecentPatient.objects.filter(user=request.user, patient__soft_deleted=False)
        .select_related('patient')
        .order_by('-last_opened_at')[:15]
    )
    pts = [r.patient for r in recent_links]
    if not pts:
        pts = list(Patient.objects.filter(soft_deleted=False).order_by('-date_of_registration', '-entered_on')[:15])
    rows = [_build_patient_row(p) for p in pts]
    return render(request, 'core/dashboard.html', {'patients': rows, 'is_single_patient': False})


@login_required
def patient_dashboard(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    row = _build_patient_row(patient)
    return render(request, 'core/dashboard.html', {
        'patients': [row],
        'is_single_patient': True,
        'single_patient': patient,
        'patient': patient,
    })


@login_required
def api_districts(request):
    state_id = request.GET.get('state_id')
    qs = District.objects.filter(state_id=state_id).order_by('district_name') if state_id else District.objects.none()
    return JsonResponse({'districts': [{'id': d.district_id, 'name': d.district_name} for d in qs]})


def api_integration_patient_view(request, mr_no):
    """Read-only JSON endpoint so PT Scheduler can query H&N patient summary."""
    p = Patient.objects.filter(mr_no=mr_no, soft_deleted=False).first()
    if not p:
        return JsonResponse({'found': False, 'mr_no': mr_no}, status=404)
    return JsonResponse({
        'found': True,
        'mr_no': p.mr_no,
        'pt_name': p.pt_name,
        'age': p.age,
        'sex': p.sex,
        'diagnosis': p.diagnosis_display,
        'consultants': p.all_consultants_display,
        'ebrt_courses': list(p.ebrt_courses.filter(soft_deleted=False).values('course_number', 'sim_date', 'start_date', 'end_date', 'planned_dose_gy', 'fractions_planned', 'status')),
        'brachy_courses': list(p.brachy_courses.filter(soft_deleted=False).values('course_number', 'timing_relative_to_ebrt', 'number_of_planes', 'dose_prescribed_gy', 'fractions_planned', 'status')),
    })


# --- User & Role Management ---

@login_required
def user_list_view(request):
    if not can_manage_users(request.user):
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    status_filter = request.GET.get('status', '')
    qs = UserProfile.objects.select_related('user', 'role', 'department').order_by('is_approved', 'user__username')
    if status_filter == 'pending':
        qs = qs.filter(is_approved=False)
    return render(request, 'core/user_list.html', {'profiles': qs, 'status_filter': status_filter})


@login_required
def user_approve_view(request, user_id):
    if not can_manage_users(request.user):
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    prof = get_object_or_404(UserProfile, user_id=user_id)
    if request.method == 'POST':
        role_id = request.POST.get('role')
        dept_id = request.POST.get('department')
        if role_id:
            prof.role = Role.objects.filter(pk=role_id).first()
        if dept_id:
            prof.department = Department.objects.filter(pk=dept_id).first()
        prof.is_approved = True
        prof.approved_by = request.user
        prof.approved_at = timezone.now()
        prof.save()
        log_action(request.user, 'APPROVE', 'tblUsers', prof.user.username, f'Approved user with role {prof.role} / {prof.department}')
        messages.success(request, f'User {prof.user.username} approved.')
        return redirect('user_list')
    return render(request, 'core/user_approve_confirm.html', {
        'profile': prof,
        'roles': Role.objects.filter(is_active=True),
        'departments': Department.objects.filter(is_active=True),
    })


@login_required
def user_form_view(request, user_id=None):
    if not can_manage_users(request.user):
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    prof = get_object_or_404(UserProfile, user_id=user_id) if user_id else None
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')
        prefix = request.POST.get('prefix', 'Dr.')
        role = Role.objects.filter(pk=request.POST.get('role') or None).first()
        dept = Department.objects.filter(pk=request.POST.get('department') or None).first()
        designation = request.POST.get('designation', '').strip()
        is_active = request.POST.get('is_active') == 'on'
        is_approved = request.POST.get('is_approved') == 'on'

        if prof:
            u = prof.user
            u.first_name = first_name
            u.last_name = last_name
            u.email = email
            u.is_active = is_active
            if password:
                u.set_password(password)
            u.save()
            prof.prefix = prefix
            prof.role = role
            prof.department = dept
            prof.designation = designation
            prof.is_approved = is_approved
            prof.save()
            log_action(request.user, 'UPDATE', 'tblUsers', u.username, 'Updated user profile')
            messages.success(request, f'Updated {u.username}.')
        else:
            if not username or not password:
                messages.error(request, 'Username and password required.')
                return redirect('user_create')
            u = User.objects.create_user(username=username, password=password, first_name=first_name, last_name=last_name, email=email, is_active=is_active)
            UserProfile.objects.create(user=u, prefix=prefix, role=role, department=dept, designation=designation, is_approved=is_approved, approved_by=request.user if is_approved else None, approved_at=timezone.now() if is_approved else None)
            log_action(request.user, 'INSERT', 'tblUsers', u.username, 'Created user account')
            messages.success(request, f'Created user {u.username}.')
        return redirect('user_list')
    return render(request, 'core/user_form.html', {
        'profile': prof,
        'roles': Role.objects.filter(is_active=True),
        'departments': Department.objects.filter(is_active=True),
    })


@login_required
def role_dashboard_view(request):
    if not can_manage_roles(request.user):
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    return render(request, 'core/role_dashboard.html', {'roles': Role.objects.all().order_by('display_order')})


@login_required
def role_edit_view(request, role_id):
    if not can_manage_roles(request.user):
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    role = get_object_or_404(Role, role_id=role_id)
    cap_fields = [f.name for f in Role._meta.fields if f.name.startswith('cap_')]
    if request.method == 'POST':
        role.role_description = request.POST.get('role_description', role.role_description)
        for cf in cap_fields:
            setattr(role, cf, request.POST.get(cf) == 'on')
        role.save()
        log_action(request.user, 'UPDATE', 'sbtblRole', role.role_name, 'Updated role permissions')
        messages.success(request, f'Updated permissions for {role.role_name}.')
        return redirect('role_dashboard')
    return render(request, 'core/role_form.html', {'role': role, 'cap_fields': [(cf, cf.replace('cap_', '').replace('_', ' ').title(), getattr(role, cf)) for cf in cap_fields]})


# --- Reference Lookup Manager (Add, Edit, Delete, Sort Alphabetically) ---

LOOKUP_REGISTRY = {
    'departments': ('Departments (Reg & MDT Quorum)', Department, 'name', 'department_id', ['short_code', 'counts_for_quorum']),
    'consultants': ('Consultants', Consultant, 'consultant_name', 'consultant_id', ['department']),
    'primary_sites': ('Primary Sites (H&N)', PrimarySite, 'site', 'site_id', ['site_group']),
    'histology': ('Histology', Histology, 'histology_name', 'histology_id', []),
    'grades': ('Grades', Grade, 'grade_name', 'grade_id', []),
    'staging_systems': ('Staging Systems', StagingSystem, 'system_name', 'staging_system_id', ['system_version', 'applies_to_disease']),
    'basis': ('Basis of Diagnosis', BasisOfDiagnosis, 'basis_name', 'basis_id', []),
    'encounter_types': ('Encounter Types', EncounterType, 'encounter_type_name', 'encounter_type_id', []),
    'phase_tags': ('Phase / Timepoint Tags', PhaseTag, 'phase_name', 'phase_id', ['phase_code']),
    'imaging_types': ('Imaging Modalities', ImagingType, 'imaging_type_name', 'imaging_type_id', []),
    'imaging_sites': ('Imaging Sites', ImagingSite, 'imaging_site_name', 'imaging_site_id', []),
    'path_specimens': ('Pathology Specimens', PathSpecimen, 'specimen_name', 'specimen_id', []),
    'biopsy_sites': ('Biopsy Sites', PathBiopsySite, 'biopsy_site_name', 'biopsy_site_id', []),
    'fnac_sites': ('FNAC Sites', FNACSite, 'fnac_site_name', 'fnac_site_id', []),
    'path_types': ('Pathology Test Types', PathType, 'path_type_name', 'path_type_id', []),
    'molecular_types': ('Molecular Test Types', MolecularType, 'test_type_mol', 'molecular_type_id', []),
    'molecular_markers': ('Molecular Markers', MolecularMarker, 'marker_name', 'marker_id', ['marker_category']),
    'mdt_purposes': ('MDT Discussion Purposes', DiscussionPurpose, 'name', 'purpose_id', []),
    'mdt_panel_members': ('MDT Panel Members', MDTPanelMember, 'name', 'member_id', ['specialty']),
    'ebrt_intents': ('EBRT Intents', EBRTIntent, 'intent_name', 'intent_id', []),
    'ebrt_techniques': ('EBRT Techniques', EBRTTechnique, 'technique_name', 'technique_id', []),
    'ebrt_sites': ('EBRT Target Sites', EBRTSite, 'site_name', 'site_id', []),
    'treatment_centres': ('Treatment Centres', TreatmentCentre, 'centre_name', 'centre_id', []),
    'rt_machines': ('RT Machines', RTMachine, 'machine_name', 'machine_id', []),
    'interruption_reasons': ('Interruption Reasons', InterruptionReason, 'reason_name', 'reason_id', []),
    'chemo_agents': ('Systemic Agents (Chemo/Targeted/IO)', ChemoAgent, 'agent_name', 'agent_id', ['agent_class']),
    'chemo_regimens': ('Systemic Regimens', ChemoRegimen, 'regimen_name', 'regimen_id', ['regimen_category']),
    'chemo_routes': ('Drug Routes', ChemoRoute, 'route_name', 'route_id', []),
    'dose_units': ('Dose Units', DoseUnit, 'unit_name', 'unit_id', []),
    'response_status': ('Response Status', ResponseStatus, 'response_name', 'response_id', []),
    'disease_status': ('Disease Status (FU)', DiseaseStatus, 'status_name', 'disease_status_id', []),
    'fu_contact_types': ('Follow-Up Contact Types', FollowUpContactType, 'contact_type', 'contact_type_id', []),
    'recurrence_sites': ('Recurrence Sites', RecurrenceSite, 'site_name', 'recurrence_site_id', ['site_category']),
    'causes_of_death': ('Causes of Death', CauseOfDeath, 'cause_name', 'cause_of_death_id', []),
    'compliance_reasons': ('Compliance Reasons', ComplianceReason, 'reason_name', 'reason_id', ['reason_code', 'is_clinician_directed']),
    'treatment_statuses': ('Treatment Statuses', TreatmentStatusLookup, 'status_name', 'status_id', ['status_code', 'requires_reason']),
    'episode_types': ('Disease Episode Types', DiseaseEpisodeType, 'name', 'episode_type_id', ['code']),
    'plan_intents': ('Treatment Plan Intents', TreatmentIntent, 'name', 'intent_id', ['code']),
    'decision_sources': ('Decision Sources', TreatmentDecisionSource, 'name', 'source_id', ['code']),
    'component_types': ('Treatment Component Types', TreatmentComponentType, 'name', 'component_type_id', ['code', 'modality_group']),
    'revision_reasons': ('Plan Revision Reasons', PlanRevisionReason, 'name', 'reason_id', ['code']),
    'pathway_templates': ('Treatment Pathway Templates', TreatmentProtocolTemplate, 'name', 'template_id', ['code', 'description']),
    'treatment_modalities': ('Add-Treatment Modalities', TreatmentModalityLookup, 'name', 'modality_id', ['code', 'handler']),
    'procedure_types': ('Investigation Procedure Types', ProcedureType, 'name', 'procedure_type_id', []),
    'mdt_priorities': ('MDT Priorities', MDTPriority, 'name', 'priority_id', ['code']),
    'mdt_statuses': ('MDT Statuses', MDTStatusLookup, 'name', 'status_id', ['code', 'is_open']),
    'mdt_close_reasons': ('MDT Close/Defer Reasons', MDTCloseReason, 'name', 'reason_id', ['code']),
}


@login_required
def lookup_manager_view(request, category='departments'):
    if not is_admin_user(request.user):
        messages.error(request, 'Only Administrators can manage lookup options.')
        return redirect('dashboard')
    if category not in LOOKUP_REGISTRY:
        category = 'departments'
    label, model_cls, name_field, pk_field, extra_fields = LOOKUP_REGISTRY[category]

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add':
            val = request.POST.get('name', '').strip()
            if val:
                kwargs = {name_field: val, 'is_active': True}
                pk_obj = model_cls._meta.get_field(pk_field)
                if not pk_obj.auto_created and pk_obj.get_internal_type() == 'IntegerField':
                    last = model_cls.objects.order_by(f'-{pk_field}').first()
                    kwargs[pk_field] = (getattr(last, pk_field) + 1) if last else 1
                for ef in extra_fields:
                    if ef == 'counts_for_quorum':
                        kwargs[ef] = request.POST.get(ef) == 'on'
                    elif ef == 'department':
                        kwargs['department_id'] = request.POST.get('department') or None
                    else:
                        kwargs[ef] = request.POST.get(ef, '').strip() or None
                obj = model_cls.objects.create(**kwargs)
                log_action(request.user, 'INSERT', model_cls._meta.db_table, getattr(obj, pk_field), f'Added lookup: {val}')
                messages.success(request, f'Added "{val}".')
        elif action == 'edit':
            obj = get_object_or_404(model_cls, pk=request.POST.get('item_id'))
            val = request.POST.get('name', '').strip()
            if val:
                setattr(obj, name_field, val)
                for ef in extra_fields:
                    if ef == 'counts_for_quorum':
                        setattr(obj, ef, request.POST.get(ef) == 'on')
                    elif ef == 'department':
                        obj.department_id = request.POST.get('department') or None
                    else:
                        setattr(obj, ef, request.POST.get(ef, '').strip() or None)
                obj.save()
                log_action(request.user, 'UPDATE', model_cls._meta.db_table, getattr(obj, pk_field), f'Edited lookup: {val}')
                messages.success(request, f'Updated "{val}".')
        elif action == 'delete':
            obj = get_object_or_404(model_cls, pk=request.POST.get('item_id'))
            old_name = getattr(obj, name_field)
            try:
                obj.delete()
                log_action(request.user, 'DELETE', model_cls._meta.db_table, request.POST.get('item_id'), f'Deleted lookup: {old_name}')
                messages.success(request, f'Deleted "{old_name}".')
            except (ProtectedError, Exception) as exc:
                messages.error(request, f'Cannot delete "{old_name}" because it is in use ({exc}). You can disable it instead.')
        elif action == 'sort_alpha':
            objs = sorted(model_cls.objects.all(), key=lambda x: (getattr(x, name_field) or '').lower())
            for idx, o in enumerate(objs, 1):
                o.display_order = idx
                o.save(update_fields=['display_order'])
            log_action(request.user, 'REORDER', model_cls._meta.db_table, 'ALL', f'Sorted {label} alphabetically (A-Z)')
            messages.success(request, f'{label} sorted alphabetically (A–Z).')
        elif action == 'toggle':
            obj = get_object_or_404(model_cls, pk=request.POST.get('item_id'))
            obj.is_active = not obj.is_active
            obj.save(update_fields=['is_active'])
            messages.success(request, 'Status updated.')
        elif action == 'toggle_quorum' and category == 'departments':
            obj = get_object_or_404(Department, pk=request.POST.get('item_id'))
            obj.counts_for_quorum = not obj.counts_for_quorum
            obj.save(update_fields=['counts_for_quorum'])
            messages.success(request, f'Updated quorum flag for {obj.name}.')
        return redirect('lookup_manager', category=category)

    items = []
    for obj in model_cls.objects.all():
        extras = {}
        for ef in extra_fields:
            if ef == 'department':
                extras[ef] = obj.department_id
                extras['department_label'] = obj.department.name if obj.department else ''
            else:
                extras[ef] = getattr(obj, ef)
        items.append({
            'id': getattr(obj, pk_field),
            'name': getattr(obj, name_field),
            'display_order': obj.display_order,
            'is_active': obj.is_active,
            'extras': extras,
        })
    return render(request, 'core/lookup_manager.html', {
        'categories': [(k, v[0]) for k, v in LOOKUP_REGISTRY.items()],
        'current_category': category,
        'current_label': label,
        'extra_fields': extra_fields,
        'items': items,
        'all_departments': Department.objects.filter(is_active=True).order_by('name'),
    })


@login_required
def lookup_reorder_api(request, category):
    """AJAX endpoint for interactive drag-and-drop reordering of lookup options."""
    if not is_admin_user(request.user):
        return JsonResponse({'ok': False, 'error': 'Permission denied'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'POST required'}, status=405)
    if category not in LOOKUP_REGISTRY:
        return JsonResponse({'ok': False, 'error': 'Invalid category'}, status=404)
    import json
    try:
        payload = json.loads(request.body.decode('utf-8'))
        ordered_ids = payload.get('ordered_ids') or []
    except Exception:
        return JsonResponse({'ok': False, 'error': 'Invalid JSON payload'}, status=400)

    label, model_cls, _, pk_field, _ = LOOKUP_REGISTRY[category]
    with transaction.atomic():
        for idx, raw_id in enumerate(ordered_ids, 1):
            model_cls.objects.filter(**{pk_field: raw_id}).update(display_order=idx)
    log_action(request.user, 'REORDER', model_cls._meta.db_table, 'DRAG', f'Manually reordered {len(ordered_ids)} option(s) in {label}')
    return JsonResponse({'ok': True, 'count': len(ordered_ids)})


# --- Export & Import Hub (Date Range + User Data + Round-Trip Duplicate-Safe Import) ---

@login_required
def export_hub_view(request):
    if not can_export_data(request.user):
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    import_report = None
    if request.method == 'POST' and request.FILES.get('import_file'):
        kind = request.POST.get('import_kind', 'main_data')
        f = request.FILES['import_file']
        try:
            if kind == 'user_data':
                import_report = import_user_data_excel(f)
            else:
                import_report = import_main_data_excel(f, username=request.user.username)
            log_action(request.user, 'IMPORT', kind, f.name, f"Created={import_report['created']} Skipped={import_report['skipped']}")
            messages.success(request, f'Import complete for {f.name}. Duplicates were skipped automatically.')
        except Exception as exc:
            messages.error(request, f'Import failed: {exc}')

    return render(request, 'core/export_hub.html', {
        'import_report': import_report,
        'sample_main_name': build_export_filename('main_data', 'xlsx'),
        'sample_user_name': build_export_filename('user_data', 'xlsx'),
    })


@login_required
def export_data_view(request):
    if not can_export_data(request.user):
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    kind = request.GET.get('kind', 'main_data').lower()
    if kind == 'user_data':
        resp, fname = export_user_data_response()
        log_action(request.user, 'EXPORT', 'USER_DATA', fname, 'Exported User Data Excel')
        return resp
    date_from = request.GET.get('date_from', '').strip() or None
    date_to = request.GET.get('date_to', '').strip() or None
    resp, fname = export_main_data_response(date_from=date_from, date_to=date_to)
    log_action(request.user, 'EXPORT', 'MAIN_DATA', fname, f'Exported Main Data (from={date_from}, to={date_to})')
    return resp


# --- Daily Dual-Folder Auto-Backup Manager ---

@login_required
def backup_manager_view(request):
    if not is_admin_user(request.user):
        messages.error(request, 'Only Administrators can manage backups.')
        return redirect('dashboard')
    cfg = BackupConfig.get_active()
    if request.method == 'POST':
        action = request.POST.get('action', 'run_now')
        if action == 'save_settings':
            cfg.auto_backup_enabled = request.POST.get('auto_backup_enabled') == 'on'
            bt = request.POST.get('backup_time', '').strip()
            if bt and ':' in bt:
                h, m = bt.split(':')[:2]
                cfg.backup_time = time(int(h), int(m))
            cfg.folder_1 = request.POST.get('folder_1', '').strip()
            cfg.folder_2 = request.POST.get('folder_2', '').strip()
            cfg.include_main_data = request.POST.get('include_main_data') == 'on'
            cfg.include_user_data = request.POST.get('include_user_data') == 'on'
            cfg.include_database = request.POST.get('include_database') == 'on'
            cfg.include_media = request.POST.get('include_media') == 'on'
            cfg.updated_by = request.user.username
            cfg.save()
            log_action(request.user, 'UPDATE', 'tblBackupConfig', 1, f'Saved auto-backup settings (enabled={cfg.auto_backup_enabled}, time={cfg.backup_time})')
            messages.success(request, 'Auto-backup settings saved.')
        else:
            status, msg, files = execute_dual_backup(cfg=cfg, is_auto=False, user=request.user)
            if status == 'Success':
                messages.success(request, f'Backup Success: {msg}')
            elif status == 'Partial':
                messages.warning(request, f'Backup Partial: {msg}')
            else:
                messages.error(request, f'Backup Failed: {msg}')
        return redirect('backup_manager')

    return render(request, 'core/backup_manager.html', {
        'cfg': cfg,
        'backups': list_backups(),
        'sample_main': build_export_filename('main_data', 'xlsx'),
        'sample_user': build_export_filename('user_data', 'xlsx'),
    })


@login_required
def backup_download_view(request, filename):
    if not is_admin_user(request.user):
        raise Http404
    safe_name = os.path.basename(filename)
    cfg = BackupConfig.get_active()
    for folder in [get_backup_dir(), (cfg.folder_1 or '').strip(), (cfg.folder_2 or '').strip()]:
        if folder:
            path = os.path.join(folder, safe_name)
            if os.path.exists(path):
                return FileResponse(open(path, 'rb'), as_attachment=True, filename=safe_name)
    raise Http404


@login_required
def audit_log_view(request):
    if not is_admin_user(request.user):
        messages.error(request, 'Only Administrators can view audit logs.')
        return redirect('dashboard')
    logs = AuditLog.objects.all()[:300]
    return render(request, 'core/audit_log.html', {'logs': logs})


@login_required
def print_settings_view(request):
    """Admin-configurable printout settings (hospital name/address, fonts, per-section sizes, line spacing, margins)."""
    if not is_admin_user(request.user):
        messages.error(request, 'Only Administrators can configure printout settings.')
        return redirect('dashboard')
    key = request.GET.get('template', 'OPERATIVE')
    valid_keys = [k for k, _ in PrintTemplateConfig.TEMPLATE_CHOICES]
    if key not in valid_keys:
        key = 'OPERATIVE'
    cfg = PrintTemplateConfig.get_for(key)

    if request.method == 'POST':
        apply_all = request.POST.get('apply_all') == 'on'
        targets = [PrintTemplateConfig.get_for(k) for k in valid_keys] if apply_all else [cfg]
        for t in targets:
            t.hospital_name = request.POST.get('hospital_name', t.hospital_name).strip() or t.hospital_name
            t.hospital_address = request.POST.get('hospital_address', t.hospital_address).strip()
            t.font_family = request.POST.get('font_family', t.font_family)
            for fn in ['hospital_font_size', 'patient_header_font_size', 'section_heading_font_size',
                       'body_font_size', 'line_spacing', 'margin_top_mm', 'margin_bottom_mm',
                       'margin_left_mm', 'margin_right_mm']:
                try:
                    val = float(request.POST.get(fn, getattr(t, fn)))
                    if val > 0:
                        setattr(t, fn, val)
                except (ValueError, TypeError):
                    pass
            t.updated_by = request.user.username
            t.save()
        log_action(request.user, 'UPDATE', 'tblPrintTemplateConfig', 'ALL' if apply_all else key, 'Updated printout formatting settings')
        messages.success(request, 'Printout settings saved for ALL templates.' if apply_all else f'Printout settings saved for {cfg.get_template_key_display()}.')
        return redirect(f'/print-settings/?template={key}')

    return render(request, 'core/print_settings.html', {
        'cfg': cfg,
        'templates': PrintTemplateConfig.TEMPLATE_CHOICES,
        'fonts': PrintTemplateConfig.FONT_CHOICES,
        'current_key': key,
    })
