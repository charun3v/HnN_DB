"""Role-Based Access Control (RBAC) helpers."""


def get_role_name(user) -> str:
    if not user or not user.is_authenticated:
        return ''
    profile = getattr(user, 'profile', None)
    if profile and profile.role:
        return (profile.role.role_name or '').strip()
    return 'Superuser' if user.is_superuser else ''


def is_admin_user(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    profile = getattr(user, 'profile', None)
    if profile and profile.role:
        r_name = (profile.role.role_name or '').strip().lower()
        if r_name == 'admin':
            return True
        if profile.role.cap_manage_users and profile.role.cap_manage_roles:
            return True
    if user.is_staff:
        if profile and profile.role:
            return (profile.role.role_name or '').strip().lower() == 'admin'
        return True
    return False


def is_admin_or_subadmin(user) -> bool:
    """True strictly for Admin, SubAdmin, or roles granted cap_manage_users."""
    if is_admin_user(user):
        return True
    profile = getattr(user, 'profile', None)
    if profile and profile.role and profile.role.is_active:
        r_name = (profile.role.role_name or '').strip().lower()
        if r_name in ('admin', 'subadmin', 'sub-admin', 'sub admin'):
            return True
        if profile.role.cap_manage_users:
            return True
    return False


def has_capability(user, cap_field: str) -> bool:
    if not user or not user.is_authenticated:
        return False
    if is_admin_user(user):
        return True
    profile = getattr(user, 'profile', None)
    if profile and profile.role and profile.role.is_active:
        return bool(getattr(profile.role, cap_field, False))
    return False


def can_delete_patient(user) -> bool:
    return has_capability(user, 'cap_delete_records')


def can_manage_users(user) -> bool:
    return has_capability(user, 'cap_manage_users')


def can_manage_roles(user) -> bool:
    return has_capability(user, 'cap_manage_roles')


def can_export_data(user) -> bool:
    return has_capability(user, 'cap_export_data')


def can_enter_clinical(user) -> bool:
    return has_capability(user, 'cap_enter_clinical')


def can_enter_investigations(user) -> bool:
    return has_capability(user, 'cap_enter_investigations')


def can_enter_treatment(user) -> bool:
    return has_capability(user, 'cap_enter_treatment')


def can_enter_followup(user) -> bool:
    return has_capability(user, 'cap_enter_followup')


def can_approve_records(user) -> bool:
    return has_capability(user, 'cap_approve')


def can_mdt_approve(user) -> bool:
    return has_capability(user, 'cap_mdt_approve') or is_admin_or_subadmin(user)


def can_mdt_mark_not_done(user) -> bool:
    """Consultants (cap_mdt_approve / cap_mdt_mark_not_done), Admin & SubAdmin can close an MDT as Not Done."""
    return is_admin_or_subadmin(user) or has_capability(user, 'cap_mdt_mark_not_done') or has_capability(user, 'cap_mdt_approve')


def can_raise_mdt(user) -> bool:
    return has_capability(user, 'cap_raise_mdt') or can_enter_clinical(user)


def can_cancel_reschedule_mdt(user) -> bool:
    return is_admin_or_subadmin(user) or has_capability(user, 'cap_cancel_reschedule_mdt') or has_capability(user, 'cap_mdt_approve')


def can_view_treatment_plans(user) -> bool:
    return has_capability(user, 'cap_view_treatment_plans')


def can_create_treatment_plans(user) -> bool:
    return has_capability(user, 'cap_create_treatment_plans') or has_capability(user, 'cap_enter_treatment')


def can_edit_draft_plans(user) -> bool:
    return has_capability(user, 'cap_edit_draft_plans') or can_create_treatment_plans(user)


def can_approve_treatment_plans(user) -> bool:
    return is_admin_or_subadmin(user) or has_capability(user, 'cap_approve_treatment_plans')


def can_revise_treatment_plans(user) -> bool:
    return is_admin_or_subadmin(user) or has_capability(user, 'cap_revise_treatment_plans') or has_capability(user, 'cap_approve_treatment_plans')


def can_manage_templates(user) -> bool:
    return is_admin_or_subadmin(user) or has_capability(user, 'cap_manage_templates')


def can_export_research(user) -> bool:
    return is_admin_or_subadmin(user) or has_capability(user, 'cap_export_research')
