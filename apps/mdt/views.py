from datetime import date, datetime, time
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.utils import timezone
from django.db.models import Q

from patients.models import Patient
from core.models import PhaseTag, Department
from core.permissions import (
    is_admin_or_subadmin, can_mdt_approve, can_mdt_mark_not_done,
    can_raise_mdt, can_cancel_reschedule_mdt,
)
from core.audit import log_action
from mdt.models import (
    MDTConsensus, MDTConsensusVersion, DiscussionPurpose, MDTPanelMember,
    MDTDefaultSchedule, MDTPriority, MDTStatusLookup, MDTCloseReason, OPEN_MDT_STATUSES,
)


def _user_meta(user):
    prof = getattr(user, 'profile', None)
    role_name = prof.role.role_name if (prof and prof.role) else ('Superuser' if user.is_superuser else '')
    dept_name = prof.department.name if (prof and prof.department) else ''
    return role_name, dept_name


def _validate_mdt_date(date_str, user):
    """Validates MDT date >= local today; checks 12:00 noon (or configured) cut-off for same-day."""
    today = timezone.localdate()
    try:
        chosen = date.fromisoformat(str(date_str).strip()[:10])
    except Exception:
        return None, False, "Invalid MDT date."
    if chosen < today:
        return None, False, f"MDT date must be today ({today}) or a future date."
    cfg = MDTDefaultSchedule.get_settings()
    cut_off = cfg.lock_time or time(12, 0)
    now_local = timezone.localtime()
    after_cutoff = (chosen == today) and (now_local.time() > cut_off)
    return chosen, after_cutoff, None


@login_required
def mdt_launch_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    open_case = patient.open_mdt
    if open_case:
        messages.warning(
            request,
            f"An open MDT ({open_case.mdt_id} — {open_case.status}) already exists for this patient. "
            f"A Consultant/Admin/SubAdmin must close it by entering/approving MDT data or selecting 'MDT Not Done' before opening another.",
        )
        return redirect('mdt_detail', mdt_pk=open_case.mdt_id_pk)
    return redirect('mdt_create', mr_no=mr_no)


@login_required
def mdt_patient_history_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    cases = patient.mdt_cases.filter(soft_deleted=False).select_related('purpose', 'phase_tag', 'encounter', 'priority', 'disease_episode')
    return render(request, 'mdt/mdt_patient_history.html', {
        'patient': patient,
        'cases': cases,
        'open_mdt': patient.open_mdt,
    })


@login_required
def mdt_create_view(request, mr_no):
    if not can_raise_mdt(request.user):
        messages.error(request, 'You do not have permission to raise MDT cases.')
        return redirect('patient_dashboard', mr_no=mr_no)
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    open_case = patient.open_mdt
    if open_case:
        messages.warning(request, f"Close open MDT {open_case.mdt_id} first (enter/approve data or mark 'MDT Not Done').")
        return redirect('mdt_detail', mdt_pk=open_case.mdt_id_pk)

    sched = MDTDefaultSchedule.get_settings()
    if request.method == 'POST':
        chosen_date, after_cutoff, err = _validate_mdt_date(request.POST.get('date_mdt_planned'), request.user)
        if err:
            messages.error(request, err)
            return redirect('mdt_create', mr_no=mr_no)

        prio = MDTPriority.objects.filter(pk=request.POST.get('priority') or None).first() or MDTPriority.objects.filter(code='ROUTINE').first()
        urgent_reason = request.POST.get('urgent_reason', '').strip()
        if after_cutoff and not urgent_reason:
            messages.error(request, f"Same-day MDT cut-off ({sched.lock_time.strftime('%I:%M %p')}) has passed. Please enter an urgent addition reason to proceed.")
            return redirect('mdt_create', mr_no=mr_no)

        role_nm, dept_nm = _user_meta(request.user)
        status_val = request.POST.get('status', 'Scheduled')
        if status_val not in ('Draft', 'Scheduled'):
            status_val = 'Scheduled'

        case = MDTConsensus.objects.create(
            patient=patient,
            diagnosis_id=request.POST.get('diagnosis') or (patient.current_diagnosis.diagnosis_id if patient.current_diagnosis else None),
            disease_episode_id=request.POST.get('disease_episode') or (patient.active_episode.episode_id if patient.active_episode else None),
            treatment_plan_id=request.POST.get('treatment_plan') or None,
            encounter_id=request.POST.get('encounter') or None,
            phase_tag_id=request.POST.get('phase_tag') or None,
            purpose_id=request.POST.get('purpose') or None,
            priority=prio,
            date_mdt_planned=chosen_date,
            clinical_question=request.POST.get('clinical_question', '').strip() or None,
            clinical_summary=request.POST.get('clinical_summary', '').strip() or None,
            status=status_val,
            urgent_override=after_cutoff,
            urgent_reason=urgent_reason or None,
            raised_by=request.user.username,
            raised_by_role=role_nm,
            raised_by_dept=dept_nm,
            raised_at=timezone.now(),
            entered_by=request.user.username,
        )
        log_action(
            request.user,
            'MDT_URGENT_SAME_DAY' if after_cutoff else 'INSERT',
            'tblMDTConsensus', case.mdt_id,
            f'Raised MDT for {patient.mr_no} on {chosen_date}',
            reason=urgent_reason or None,
        )
        messages.success(request, f'MDT case {case.mdt_id} raised for {chosen_date}.')
        return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)

    latest_enc = patient.encounters.filter(soft_deleted=False).first()
    pre_summary = f"{patient.age or '-'}y/{patient.sex}, {patient.diagnosis_display}."
    if latest_enc and latest_enc.examination_findings:
        pre_summary += f" Findings: {latest_enc.examination_findings[:250]}"
    now_local = timezone.localtime()
    cutoff_passed_today = now_local.time() > (sched.lock_time or time(12, 0))
    return render(request, 'mdt/mdt_create.html', {
        'patient': patient,
        'diagnoses': patient.diagnoses.filter(soft_deleted=False),
        'episodes': patient.disease_episodes.filter(soft_deleted=False),
        'plans': patient.treatment_plans.filter(soft_deleted=False),
        'purposes': DiscussionPurpose.objects.filter(is_active=True),
        'priorities': MDTPriority.objects.filter(is_active=True),
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'encounters': patient.encounters.filter(soft_deleted=False),
        'latest_enc': latest_enc,
        'pre_summary': pre_summary,
        'today': timezone.localdate(),
        'cutoff_str': (sched.lock_time or time(12, 0)).strftime('%I:%M %p'),
        'cutoff_passed_today': cutoff_passed_today,
    })


def _snapshot(case):
    return {
        'status': case.status,
        'date_mdt_conducted': str(case.date_mdt_conducted or ''),
        'mdt_discussion': case.mdt_discussion or '',
        'consensus': case.consensus or '',
        'followup_actions': case.followup_actions or '',
        'attendees_text': case.attendees_text or '',
        'attendee_users': list(case.attendee_users.values_list('username', flat=True)),
    }


@login_required
def mdt_detail_view(request, mdt_pk):
    case = get_object_or_404(MDTConsensus, mdt_id_pk=mdt_pk, soft_deleted=False)
    patient = case.patient
    lock_info = case.get_lock_status(request.user)
    is_priv = is_admin_or_subadmin(request.user)
    can_close_nd = can_mdt_mark_not_done(request.user)  # Consultants, SubAdmin, Admin!
    can_resched = can_cancel_reschedule_mdt(request.user)

    if request.method == 'POST':
        action = request.POST.get('action', 'save')

        # 1. Mark MDT Not Done (Consultants, Admin, SubAdmin)
        if action == 'mark_not_done':
            if not can_close_nd:
                messages.error(request, 'Only Consultants, SubAdmin, or Admin can mark an MDT as Not Done.')
                return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)
            reason = request.POST.get('not_done_reason', '').strip()
            reason_id = request.POST.get('close_reason_lookup') or None
            if not reason and not reason_id:
                messages.error(request, 'A reason is required to mark an MDT as Not Done.')
                return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)
            r_obj = MDTCloseReason.objects.filter(pk=reason_id).first() if reason_id else None
            full_reason = reason or (r_obj.name if r_obj else '')
            case.status = 'Not Done'
            case.close_reason_lookup = r_obj
            case.not_done_reason = full_reason
            case.not_done_by = request.user.username
            case.not_done_on = timezone.now()
            case.last_modified_by = request.user.username
            case.save()
            log_action(request.user, 'MDT_NOT_DONE', 'tblMDTConsensus', case.mdt_id, 'Closed as Not Done', reason=full_reason)
            messages.success(request, f'MDT {case.mdt_id} closed as Not Done. You may now raise a new MDT if needed.')
            return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)

        # 2. Defer / Reschedule / Cancel (with reason; preserves original raised_at!)
        if action in ('defer', 'reschedule', 'cancel'):
            if not can_resched:
                messages.error(request, 'Permission denied for Defer/Reschedule/Cancel.')
                return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)
            reason = request.POST.get('status_change_reason', '').strip()
            if not reason:
                messages.error(request, f'A reason is required to {action} this MDT.')
                return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)
            if action == 'reschedule':
                new_dt, _, err = _validate_mdt_date(request.POST.get('new_mdt_date'), request.user)
                if err:
                    messages.error(request, err)
                    return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)
                case.date_mdt_planned = new_dt
                case.status = 'Rescheduled'
            elif action == 'defer':
                case.status = 'Deferred'
            else:
                case.status = 'Cancelled'
            case.status_change_reason = reason
            case.last_modified_by = request.user.username
            case.save()
            log_action(request.user, f'MDT_{action.upper()}', 'tblMDTConsensus', case.mdt_id, f'Status -> {case.status}', reason=reason)
            messages.success(request, f'MDT {case.mdt_id} updated to {case.status}.')
            return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)

        if not lock_info['can_edit']:
            messages.error(request, 'This MDT record is locked.')
            return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)

        was_approved = case.status == 'Approved'
        prev_snap = _snapshot(case) if was_approved else None

        case.purpose_id = request.POST.get('purpose') or case.purpose_id
        case.priority_id = request.POST.get('priority') or case.priority_id
        case.phase_tag_id = request.POST.get('phase_tag') or case.phase_tag_id
        case.encounter_id = request.POST.get('encounter') or None
        case.date_mdt_conducted = request.POST.get('date_mdt_conducted') or case.date_mdt_conducted
        case.clinical_question = request.POST.get('clinical_question', '').strip() or None
        case.clinical_summary = request.POST.get('clinical_summary', '').strip() or None
        case.mdt_discussion = request.POST.get('mdt_discussion', '').strip() or None
        case.consensus = request.POST.get('consensus', '').strip() or None
        case.followup_actions = request.POST.get('followup_actions', '').strip() or None
        case.recommendation_action = request.POST.get('recommendation_action', '').strip()
        case.attendees_text = request.POST.get('attendees_text', '').strip() or None
        case.last_modified_by = request.user.username

        if action == 'schedule' and case.status == 'Draft':
            case.status = 'Scheduled'
        elif action == 'discussed' and case.is_open:
            case.status = 'Discussed / Awaiting Approval'
        elif action == 'approve':
            if not can_mdt_approve(request.user):
                messages.error(request, 'Only Consultants, SubAdmin, or Admin can approve MDT consensus.')
                return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)
            if not case.consensus:
                messages.error(request, 'Please enter MDT Consensus / Recommendation before approving.')
                return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)
            case.status = 'Approved'
            case.date_mdt_conducted = case.date_mdt_conducted or timezone.localdate()
            case.approved_by = request.user.username
            case.approved_on = timezone.now()

        case.save()
        case.attendee_users.set(request.POST.getlist('attendee_users'))
        case.panel_members.set(request.POST.getlist('panel_members'))

        if was_approved:
            new_snap = _snapshot(case)
            changed = [k for k in new_snap if prev_snap.get(k) != new_snap.get(k)]
            if changed:
                last_v = case.versions.order_by('-version_number').first()
                vnum = (last_v.version_number + 1) if last_v else 1
                edit_reason = request.POST.get('edit_reason', '').strip() or 'Post-approval update'
                MDTConsensusVersion.objects.create(
                    consensus=case, version_number=vnum, edited_by=request.user.username,
                    edit_reason=edit_reason, previous_data=prev_snap, new_data=new_snap, changed_fields=changed,
                )
                log_action(request.user, 'MDT_REVISION', 'tblMDTConsensus', case.mdt_id, f'Revision v{vnum}: {changed}', reason=edit_reason)
        else:
            log_action(request.user, 'UPDATE', 'tblMDTConsensus', case.mdt_id, f'Updated MDT ({case.status})')

        messages.success(request, f'MDT {case.mdt_id} saved ({case.status}).')
        return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)

    quorum = case.get_quorum_analysis()
    return render(request, 'mdt/consensus_form.html', {
        'patient': patient,
        'case': case,
        'lock_info': lock_info,
        'quorum': quorum,
        'purposes': DiscussionPurpose.objects.filter(is_active=True),
        'priorities': MDTPriority.objects.filter(is_active=True),
        'close_reasons': MDTCloseReason.objects.filter(is_active=True),
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'encounters': patient.encounters.filter(soft_deleted=False),
        'all_users': User.objects.filter(is_active=True).select_related('profile__department').order_by('first_name', 'username'),
        'selected_user_ids': list(case.attendee_users.values_list('id', flat=True)),
        'panel_members': MDTPanelMember.objects.filter(is_active=True).select_related('department'),
        'selected_panel_ids': list(case.panel_members.values_list('member_id', flat=True)),
        'versions': case.versions.all(),
        'can_approve': can_mdt_approve(request.user),
        'can_mark_not_done': can_close_nd,
        'can_reschedule': can_resched,
        'is_priv': is_priv,
        'today': timezone.localdate(),
    })


@login_required
def mdt_by_date_view(request):
    today = timezone.localdate()
    bucket = request.GET.get('bucket', '').strip()
    date_str = request.GET.get('date', '').strip()
    status_filter = request.GET.get('status', '').strip()
    priority_filter = request.GET.get('priority', '').strip()
    purpose_filter = request.GET.get('purpose', '').strip()
    dept_filter = request.GET.get('dept', '').strip()
    q = request.GET.get('q', '').strip()

    qs = MDTConsensus.objects.filter(soft_deleted=False).select_related(
        'patient', 'purpose', 'phase_tag', 'priority', 'disease_episode', 'diagnosis__primary_site',
    )
    if bucket == 'today':
        qs = qs.filter(date_mdt_planned=today)
    elif bucket == 'upcoming':
        qs = qs.filter(date_mdt_planned__gt=today, status__in=OPEN_MDT_STATUSES)
    elif bucket == 'overdue':
        qs = qs.filter(date_mdt_planned__lt=today, status__in=OPEN_MDT_STATUSES)
    elif bucket == 'urgent':
        qs = qs.filter(priority__code='URGENT', status__in=OPEN_MDT_STATUSES)
    elif bucket == 'awaiting_approval':
        qs = qs.filter(status='Discussed / Awaiting Approval')

    if date_str:
        qs = qs.filter(date_mdt_planned=date_str)
    if status_filter:
        qs = qs.filter(status=status_filter)
    if priority_filter:
        qs = qs.filter(priority_id=priority_filter)
    if purpose_filter:
        qs = qs.filter(purpose_id=purpose_filter)
    if dept_filter:
        qs = qs.filter(raised_by_dept=dept_filter)
    if q:
        qs = qs.filter(Q(mdt_id__icontains=q) | Q(patient__mr_no__icontains=q) | Q(patient__pt_name__icontains=q))

    base_open = MDTConsensus.objects.filter(status__in=OPEN_MDT_STATUSES, soft_deleted=False)
    return render(request, 'mdt/mdt_by_date.html', {
        'cases': qs[:250],
        'bucket': bucket,
        'date_filter': date_str,
        'status_filter': status_filter,
        'priority_filter': priority_filter,
        'purpose_filter': purpose_filter,
        'dept_filter': dept_filter,
        'q': q,
        'priorities': MDTPriority.objects.filter(is_active=True),
        'purposes': DiscussionPurpose.objects.filter(is_active=True),
        'departments': Department.objects.filter(is_active=True),
        'statuses': MDTStatusLookup.objects.filter(is_active=True),
        'schedule': MDTDefaultSchedule.get_settings(),
        'open_count': base_open.count(),
        'today_count': MDTConsensus.objects.filter(date_mdt_planned=today, soft_deleted=False).count(),
        'overdue_count': base_open.filter(date_mdt_planned__lt=today).count(),
        'urgent_count': base_open.filter(priority__code='URGENT').count(),
        'awaiting_count': base_open.filter(status='Discussed / Awaiting Approval').count(),
    })


@login_required
def mdt_schedule_settings_view(request):
    if not is_admin_or_subadmin(request.user):
        messages.error(request, 'Only Admin/SubAdmin can modify MDT schedule settings.')
        return redirect('mdt_by_date')
    sched = MDTDefaultSchedule.get_settings()
    if request.method == 'POST':
        sched.meeting_weekday = int(request.POST.get('meeting_weekday', sched.meeting_weekday))
        lt = request.POST.get('lock_time', '').strip()
        if lt and ':' in lt:
            h, m = lt.split(':')[:2]
            sched.lock_time = time(int(h), int(m))
        sched.quorum_min_specialties = max(1, int(request.POST.get('quorum_min_specialties', 3)))
        sched.notes = request.POST.get('notes', '').strip() or None
        sched.updated_by = request.user.username
        sched.save()
        log_action(request.user, 'UPDATE', 'tblMDTDefaultSchedule', 1, f'Updated MDT cut-off to {sched.lock_time}')
        messages.success(request, 'MDT schedule & cut-off settings updated.')
        return redirect('mdt_schedule_settings')
    return render(request, 'mdt/mdt_schedule_settings.html', {
        'schedule': sched,
        'weekdays': MDTDefaultSchedule.WEEKDAY_CHOICES,
        'quorum_depts': Department.objects.filter(is_active=True, counts_for_quorum=True),
    })


@login_required
def live_presentation_view(request, mdt_pk):
    case = get_object_or_404(MDTConsensus, mdt_id_pk=mdt_pk, soft_deleted=False)
    patient = case.patient
    return render(request, 'mdt/live_presentation.html', {
        'case': case,
        'patient': patient,
        'quorum': case.get_quorum_analysis(),
        'latest_enc': case.encounter or patient.encounters.filter(soft_deleted=False).first(),
        'diagnoses': patient.diagnoses.filter(soft_deleted=False),
        'imaging': patient.imaging_studies.filter(soft_deleted=False)[:5],
        'pathology': patient.pathology_reports.filter(soft_deleted=False)[:5],
        'molecular': patient.molecular_tests.filter(soft_deleted=False)[:5],
        'surgeries': patient.surgeries.filter(soft_deleted=False)[:5],
        'nast': patient.nast_courses.filter(soft_deleted=False)[:5],
        'ebrt': patient.ebrt_courses.filter(soft_deleted=False)[:5],
        'brachy': patient.brachy_courses.filter(soft_deleted=False)[:5],
        'photos': patient.module_photos.filter(soft_deleted=False)[:12],
    })
