from datetime import date, time
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.utils import timezone

from patients.models import Patient
from core.models import PhaseTag, Department
from core.permissions import is_admin_or_subadmin, can_mdt_approve, can_mdt_mark_not_done
from core.audit import log_action
from mdt.models import MDTConsensus, MDTConsensusVersion, DiscussionPurpose, MDTPanelMember, MDTDefaultSchedule


@login_required
def mdt_launch_view(request, mr_no):
    """
    Target of the 'MDT' button across ALL forms.
    Enforces: if an incomplete MDT ('Draft' or 'Scheduled') is already open for this patient,
    open it first so it must be completed (Approved) or marked 'Not Done' (Admin/SubAdmin).
    """
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    open_case = patient.open_mdt
    if open_case:
        messages.warning(
            request,
            f"An incomplete MDT ({open_case.mdt_id} — {open_case.status}) is already open for this patient. "
            f"Please complete it first, or Admin/SubAdmin can mark it 'Not Done' with a reason.",
        )
        return redirect('mdt_detail', mdt_pk=open_case.mdt_id_pk)
    return redirect('mdt_create', mr_no=mr_no)


@login_required
def mdt_patient_history_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    cases = patient.mdt_cases.filter(soft_deleted=False).select_related('purpose', 'phase_tag', 'encounter')
    return render(request, 'mdt/mdt_patient_history.html', {
        'patient': patient,
        'cases': cases,
        'open_mdt': patient.open_mdt,
    })


@login_required
def mdt_create_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    open_case = patient.open_mdt
    if open_case:
        messages.warning(request, f"Complete open MDT {open_case.mdt_id} first (or Admin/SubAdmin mark 'Not Done').")
        return redirect('mdt_detail', mdt_pk=open_case.mdt_id_pk)

    if request.method == 'POST':
        planned_date = request.POST.get('date_mdt_planned') or date.today()
        status = request.POST.get('status', 'Draft')
        if status not in ('Draft', 'Scheduled'):
            status = 'Draft'
        case = MDTConsensus.objects.create(
            patient=patient,
            encounter_id=request.POST.get('encounter') or None,
            phase_tag_id=request.POST.get('phase_tag') or None,
            purpose_id=request.POST.get('purpose') or None,
            date_mdt_planned=planned_date,
            clinical_summary=request.POST.get('clinical_summary', '').strip() or None,
            status=status,
            entered_by=request.user.username,
        )
        log_action(request.user, 'INSERT', 'tblMDTConsensus', case.mdt_id, f'Opened MDT case for {patient.mr_no}')
        messages.success(request, f'MDT case {case.mdt_id} created.')
        return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)

    latest_enc = patient.encounters.filter(soft_deleted=False).first()
    return render(request, 'mdt/mdt_create.html', {
        'patient': patient,
        'purposes': DiscussionPurpose.objects.filter(is_active=True),
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'encounters': patient.encounters.filter(soft_deleted=False),
        'latest_enc': latest_enc,
        'today': date.today(),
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

    if request.method == 'POST':
        action = request.POST.get('action', 'save')

        # Mark Not Done (Admin / SubAdmin only with required reason)
        if action == 'mark_not_done':
            if not can_mdt_mark_not_done(request.user):
                messages.error(request, 'Only Admin or SubAdmin can mark an MDT as Not Done.')
                return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)
            reason = request.POST.get('not_done_reason', '').strip()
            if not reason:
                messages.error(request, 'A reason is required to mark an MDT as Not Done.')
                return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)
            case.status = 'Not Done'
            case.not_done_reason = reason
            case.not_done_by = request.user.username
            case.not_done_on = timezone.now()
            case.last_modified_by = request.user.username
            case.save()
            log_action(request.user, 'MDT_NOT_DONE', 'tblMDTConsensus', case.mdt_id, f'Marked Not Done', reason=reason)
            messages.success(request, f'MDT {case.mdt_id} marked as Not Done. You may now open a new MDT if needed.')
            return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)

        if not lock_info['can_edit']:
            messages.error(request, 'This MDT record is locked.')
            return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)

        was_approved = case.status == 'Approved'
        prev_snap = _snapshot(case) if was_approved else None

        case.purpose_id = request.POST.get('purpose') or case.purpose_id
        case.phase_tag_id = request.POST.get('phase_tag') or case.phase_tag_id
        case.encounter_id = request.POST.get('encounter') or None
        case.date_mdt_planned = request.POST.get('date_mdt_planned') or case.date_mdt_planned
        case.date_mdt_conducted = request.POST.get('date_mdt_conducted') or case.date_mdt_conducted
        case.clinical_summary = request.POST.get('clinical_summary', '').strip() or None
        case.mdt_discussion = request.POST.get('mdt_discussion', '').strip() or None
        case.consensus = request.POST.get('consensus', '').strip() or None
        case.followup_actions = request.POST.get('followup_actions', '').strip() or None
        case.attendees_text = request.POST.get('attendees_text', '').strip() or None
        case.last_modified_by = request.user.username

        if action == 'schedule' and case.status == 'Draft':
            case.status = 'Scheduled'
        elif action == 'approve':
            if not can_mdt_approve(request.user):
                messages.error(request, 'You do not have permission to approve MDT consensus.')
                return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)
            if not case.consensus:
                messages.error(request, 'Please enter MDT Consensus / Recommendation before approving.')
                return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)
            case.status = 'Approved'
            case.date_mdt_conducted = case.date_mdt_conducted or date.today()
            case.approved_by = request.user.username
            case.approved_on = timezone.now()

        case.save()
        case.attendee_users.set(request.POST.getlist('attendee_users'))
        case.panel_members.set(request.POST.getlist('panel_members'))

        # Version history if editing an already-Approved consensus
        if was_approved:
            new_snap = _snapshot(case)
            changed = [k for k in new_snap if prev_snap.get(k) != new_snap.get(k)]
            if changed:
                last_v = case.versions.order_by('-version_number').first()
                vnum = (last_v.version_number + 1) if last_v else 1
                edit_reason = request.POST.get('edit_reason', '').strip() or 'Post-approval update by Admin/SubAdmin'
                MDTConsensusVersion.objects.create(
                    consensus=case, version_number=vnum, edited_by=request.user.username,
                    edit_reason=edit_reason, previous_data=prev_snap, new_data=new_snap, changed_fields=changed,
                )
                log_action(request.user, 'MDT_REVISION', 'tblMDTConsensus', case.mdt_id, f'Saved revision v{vnum}: {changed}', reason=edit_reason)
        else:
            log_action(request.user, 'UPDATE', 'tblMDTConsensus', case.mdt_id, f'Updated MDT ({case.status})')

        messages.success(request, f'MDT {case.mdt_id} updated ({case.status}).')
        return redirect('mdt_detail', mdt_pk=case.mdt_id_pk)

    quorum = case.get_quorum_analysis()
    return render(request, 'mdt/consensus_form.html', {
        'patient': patient,
        'case': case,
        'lock_info': lock_info,
        'quorum': quorum,
        'purposes': DiscussionPurpose.objects.filter(is_active=True),
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'encounters': patient.encounters.filter(soft_deleted=False),
        'all_users': User.objects.filter(is_active=True).select_related('profile__department').order_by('first_name', 'username'),
        'selected_user_ids': list(case.attendee_users.values_list('id', flat=True)),
        'panel_members': MDTPanelMember.objects.filter(is_active=True).select_related('department'),
        'selected_panel_ids': list(case.panel_members.values_list('member_id', flat=True)),
        'versions': case.versions.all(),
        'can_approve': can_mdt_approve(request.user),
        'can_mark_not_done': can_mdt_mark_not_done(request.user),
        'is_priv': is_priv,
    })


@login_required
def mdt_by_date_view(request):
    date_str = request.GET.get('date', '').strip()
    status_filter = request.GET.get('status', '').strip()
    qs = MDTConsensus.objects.filter(soft_deleted=False).select_related('patient', 'purpose', 'phase_tag')
    if date_str:
        qs = qs.filter(date_mdt_planned=date_str)
    if status_filter:
        qs = qs.filter(status=status_filter)
    return render(request, 'mdt/mdt_by_date.html', {
        'cases': qs[:200],
        'date_filter': date_str,
        'status_filter': status_filter,
        'schedule': MDTDefaultSchedule.get_settings(),
        'open_count': MDTConsensus.objects.filter(status__in=['Draft', 'Scheduled'], soft_deleted=False).count(),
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
        log_action(request.user, 'UPDATE', 'tblMDTDefaultSchedule', 1, 'Updated MDT schedule & quorum settings')
        messages.success(request, 'MDT schedule settings updated.')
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
