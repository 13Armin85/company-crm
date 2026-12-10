"""Workspace-scoped access history; stores names and policy snapshots, never secrets."""
import json
from functools import wraps
from django.db import transaction
from plane.db.models import OrganizationRole, User, WorkspaceMember, UserOrganizationRole, OrganizationUnit, OrganizationUnitMember, UserPermissionException, Project

KINDS = {'role': 'نقش', 'user': 'کاربر', 'unit': 'واحد سازمانی', 'exception': 'دسترسی مستقیم', 'project': 'مسئولان پروژه'}
ACTIONS = {
    'role.permissions': 'تغییر مجوزهای نقش', 'role.delete': 'حذف نقش',
    'user.roles': 'تغییر نقش‌های کاربر', 'user.profile': 'تغییر دسترسی و عضویت کاربر',
    'user.create': 'افزودن کاربر', 'user.remove': 'برداشتن عضویت کاربر', 'user.leave': 'خروج از شرکت',
    'user.exception': 'ثبت دسترسی مستقیم', 'user.exception_edit': 'ویرایش دسترسی مستقیم', 'user.exception_remove': 'حذف دسترسی مستقیم',
    'unit.create': 'ایجاد واحد سازمانی', 'unit.edit': 'تغییر اعضا و مدیر واحد', 'unit.delete': 'حذف واحد', 'unit.delegates': 'تغییر جانشینان',
    'project.responsibles_changed': 'تغییر مسئولان پروژه', 'invitation.updated': 'تغییر دعوت‌نامه',
    'project.members': 'تغییر دسترسی اعضای پروژه',
}


def kind_for(action):
    return 'exception' if action.startswith('user.exception') else action.split('.')[0]


def snapshot(workspace, kind, identifier):
    if not identifier:
        return None
    if kind == 'role':
        row = OrganizationRole.all_objects.filter(workspace=workspace, pk=identifier).first()
        if not row:
            return None
        return {'name': row.name, 'active': row.is_active and row.deleted_at is None,
            'permissions': {p.permission.code: p.permission.name for p in row.role_permissions.filter(permission__is_active=True).select_related('permission')},
            'users': {str(r.user_id): r.user.display_name for r in UserOrganizationRole.objects.filter(workspace=workspace, role=row, is_active=True).select_related('user')}}
    if kind == 'user':
        row = User.objects.filter(pk=identifier).first()
        if not row:
            return None
        member = WorkspaceMember.all_objects.filter(workspace=workspace, member=row, deleted_at__isnull=True).first()
        return {'name': row.display_name or row.username, 'active': bool(member and member.is_active and row.is_active),
            'roles': {str(r.role_id): r.role.name for r in UserOrganizationRole.objects.filter(workspace=workspace, user=row, is_active=True).select_related('role')},
            'units': {str(r.unit_id): r.unit.title for r in OrganizationUnitMember.objects.filter(unit__workspace=workspace, user=row, is_active=True).select_related('unit')}}
    if kind == 'exception':
        row = UserPermissionException.objects.filter(workspace=workspace, pk=identifier).select_related('user', 'permission').first()
        if not row:
            return None
        return {'name': row.permission.name, 'user_id': str(row.user_id), 'user_name': row.user.display_name,
            'permission': row.permission.code, 'effect': row.effect, 'active': row.is_active,
            'starts_at': row.starts_at.isoformat() if row.starts_at else None, 'ends_at': row.ends_at.isoformat() if row.ends_at else None}
    if kind == 'project':
        row = Project.all_objects.filter(workspace=workspace, pk=identifier).first()
        if not row:
            return None
        from plane.db.models import ProjectMember
        members = list(ProjectMember.objects.filter(project=row, is_active=True, member__isnull=False).select_related('member'))
        return {'name': row.name, 'responsibles': {str(u.id): u.display_name for u in row.responsibles.all()},
            'members': {str(m.member_id): m.member.display_name for m in members if m.role >= 15},
            'guests': {str(m.member_id): m.member.display_name for m in members if m.role < 15},
            'project_admins': {str(m.member_id): m.member.display_name for m in members if m.role == 20}}
    if kind == 'unit':
        row = OrganizationUnit.all_objects.filter(workspace=workspace, pk=identifier).select_related('manager').first()
        if not row:
            return None
        return {'name': row.title, 'active': row.is_active and row.deleted_at is None,
            'manager': {str(row.manager_id): row.manager.display_name} if row.manager_id else {},
            'members': {str(r.user_id): r.user.display_name for r in OrganizationUnitMember.objects.filter(unit=row, is_active=True).select_related('user')},
            'delegates': {str(r.user_id): r.user.display_name for r in row.delegates.filter(is_active=True).select_related('user')}}
    return None


def capture_access_change(kind, argument, *, action=None):
    """Capture before mutation, including hard deletes, inside the existing API policy."""
    def decorate(handler):
        @wraps(handler)
        def wrapped(view, request, *args, **kwargs):
            from plane.db.models import Workspace
            with transaction.atomic():
                workspace = Workspace.objects.select_for_update().filter(slug=kwargs.get('slug')).first()
                identifier = kwargs.get(argument)
                if kind == 'membership' and workspace:
                    member = WorkspaceMember.objects.filter(workspace=workspace, pk=identifier).first()
                    identifier = member.member_id if member else None
                resolved = 'user' if kind == 'membership' else kind
                if workspace and identifier:
                    cache = getattr(request, '_crm_access_before', {})
                    cache[(resolved, str(identifier))] = snapshot(workspace, resolved, identifier)
                    request._crm_access_before = cache
                result = handler(view, request, *args, **kwargs)
                if action and workspace and identifier and 200 <= result.status_code < 300:
                    from .access_mutations import audit_access
                    audit_access(request, workspace, action, identifier)
                return result
        return wrapped
    return decorate


def audit_payload(request, workspace, action, identifier, changes):
    kind = kind_for(action)
    cache = getattr(request, '_crm_access_before', {})
    before = cache.get((kind, str(identifier)))
    after = snapshot(workspace, kind, identifier) if action in ACTIONS else None
    return {'version': 2, 'action': action, 'object_id': str(identifier), 'changes': changes,
        'actor': {'id': str(request.user.id), 'name': request.user.display_name or request.user.username},
        'subject': {'kind': kind, 'id': str(identifier), 'name': (after or before or {}).get('name', str(identifier))},
        'before': before, 'after': after, 'before_known': (kind, str(identifier)) in cache or action.endswith('.create') or action == 'user.exception' or (action == 'role.permissions' and request.method == 'POST')}


def event_payload(row, actors):
    try:
        data = json.loads(row.body or '{}')
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict) or data.get('action') not in ACTIONS:
        return None
    actor_id = row.token_identifier.rsplit(':', 1)[-1]
    actor = data.get('actor') or {'id': actor_id, 'name': actors.get(actor_id, 'کاربر حذف‌شده')}
    return {'id': str(row.id), 'created_at': row.created_at.isoformat(), 'action': data['action'], 'title': ACTIONS[data['action']],
        'actor': actor, 'subject': data.get('subject') or {'kind': kind_for(data['action']), 'id': data.get('object_id'), 'name': data.get('object_id')},
        'before': data.get('before'), 'after': data.get('after'), 'before_known': data.get('before_known', False), 'changes': data.get('changes') or {}}
