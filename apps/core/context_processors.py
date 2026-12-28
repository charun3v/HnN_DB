from core.permissions import (
    is_admin_user,
    is_admin_or_subadmin,
    can_delete_patient,
    can_manage_users,
    can_export_data,
    can_manage_roles,
    can_mdt_mark_not_done,
)


def app_branding(request):
    role_obj = None
    is_admin = False
    is_subadmin = False
    can_del = False
    can_users = False
    can_exp = False
    can_roles = False
    can_mark_nd = False

    if request.user.is_authenticated:
        try:
            role_obj = request.user.profile.role
        except Exception:
            pass
        is_admin = is_admin_user(request.user)
        is_subadmin = is_admin_or_subadmin(request.user)
        can_del = can_delete_patient(request.user)
        can_users = can_manage_users(request.user)
        can_exp = can_export_data(request.user)
        can_roles = can_manage_roles(request.user)
        can_mark_nd = can_mdt_mark_not_done(request.user)

    pending_approvals_count = 0
    open_mdt_count = 0
    if is_admin:
        try:
            from core.models import UserProfile
            pending_approvals_count = UserProfile.objects.filter(is_approved=False).count()
        except Exception:
            pass

    if request.user.is_authenticated:
        try:
            from mdt.models import MDTConsensus
            open_mdt_count = MDTConsensus.objects.filter(status__in=['Draft', 'Scheduled'], soft_deleted=False).count()
        except Exception:
            pass

    return {
        'APP_DEPARTMENT': 'Head & Neck Oncology Database & MDT',
        'APP_INSTITUTION': 'Kidwai Memorial Institute of Oncology',
        'APP_TITLE': 'Head & Neck Oncology Database & MDT - Kidwai Memorial Institute of Oncology',
        'APP_VERSION': 'v1.0 (Django 5.2)',
        'CURRENT_ROLE': role_obj,
        'IS_ADMIN': is_admin,
        'IS_ADMIN_OR_SUBADMIN': is_subadmin,
        'CAN_DELETE_PATIENT': can_del,
        'CAN_MANAGE_USERS': can_users,
        'CAN_EXPORT_DATA': can_exp,
        'CAN_MANAGE_ROLES': can_roles,
        'CAN_MDT_MARK_NOT_DONE': can_mark_nd,
        'PENDING_APPROVALS_COUNT': pending_approvals_count,
        'OPEN_MDT_COUNT': open_mdt_count,
    }
