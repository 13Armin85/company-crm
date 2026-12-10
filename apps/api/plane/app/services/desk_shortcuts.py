import re
from urllib.parse import unquote, urlsplit
from django.db import transaction
from django.http import Http404
from rest_framework.exceptions import ValidationError
from plane.db.models import SurfaceConfiguration, Workspace, Project


def allowed_path(request, workspace, value):
    if not isinstance(value, str) or len(value) > 2000:
        return False
    decoded = unquote(value)
    if not decoded.startswith('/') or decoded.startswith('//') or '\\' in decoded or any(ord(c) < 32 for c in decoded):
        return False
    parts = urlsplit(value)
    if parts.scheme or parts.netloc:
        return False
    if any(segment in {'.', '..'} for segment in unquote(parts.path).split('/')):
        return False
    path = re.sub(r'^/sections/[a-z][a-z0-9-]{0,39}(?=/|$)', '', parts.path) or '/'
    from .navigation import navigation_payload
    cache = getattr(request, '_desk_allowed_roots', {})
    if workspace.pk not in cache:
        document = navigation_payload(request, workspace)
        cache[workspace.pk] = [row['path'] for category in document['categories'] for row in category['items']] + [f'/entities/{row["code"]}' for row in document['entities']]
        request._desk_allowed_roots = cache
    roots = cache[workspace.pk]
    compare = re.sub(r'^/edit/([^/]+)/', r'/entities/\1/', path)
    if not any(compare == root or (root not in {'/', '/entities', '/settings'} and compare.startswith(root+'/')) for root in roots):
        return False
    match = re.match(r'^/projects/([0-9a-f-]{36})(?:/|$)', path)
    if match:
        from .project_visibility import visible_projects
        return visible_projects(Project.objects.filter(workspace=workspace), request.user, workspace.slug).filter(pk=match[1]).exists()
    match = re.match(r'^/(?:entities|edit)/([a-zA-Z0-9_-]+)/([0-9a-f-]{36})(?:/|$)', path)
    if match:
        from .entity_records import get_record
        from plane.db.models import EntityType
        from rest_framework.exceptions import NotFound, PermissionDenied
        entity = EntityType.objects.filter(workspace=workspace, code=match[1], is_active=True).first()
        if entity is None:
            return False
        try:
            get_record(entity, request.user, match[2], request)
        except (Http404, NotFound, PermissionDenied):
            return False
    return True


def saved_shortcuts(request, workspace):
    row = SurfaceConfiguration.objects.filter(workspace=workspace, code=f'desk-shortcuts-{request.user.id}').first()
    values = (row.definition if row else {}).get('items', [])
    return [item for item in values if isinstance(item, dict) and allowed_path(request, workspace, item.get('to'))]


def change_shortcut(request, workspace, *, remove=False):
    path = request.data.get('to')
    if not isinstance(path, str) or (not remove and not allowed_path(request, workspace, path)):
        raise ValidationError({'to': 'این صفحه قابل افزودن به میز کار نیست یا دسترسی آن را ندارید.'})
    title = request.data.get('title', '')
    if not remove and (not isinstance(title, str) or not title.strip() or len(title) > 100 or any(ord(c) < 32 for c in title)):
        raise ValidationError({'title': 'نام میانبر باید بین ۱ تا ۱۰۰ نویسه باشد.'})
    with transaction.atomic():
        Workspace.objects.select_for_update().get(pk=workspace.pk)
        row, _ = SurfaceConfiguration.objects.get_or_create(workspace=workspace, code=f'desk-shortcuts-{request.user.id}', defaults={'definition': {'items': []}})
        items = [item for item in row.definition.get('items', []) if isinstance(item, dict) and item.get('to') != path]
        if not remove:
            if len(items) >= 50:
                raise ValidationError('حداکثر ۵۰ میانبر می‌توانید ذخیره کنید.')
            items.append({'to': path, 'title': title.strip()})
        row.definition = {'items': items}
        row.save(update_fields=['definition', 'updated_at'])
    return saved_shortcuts(request, workspace)
