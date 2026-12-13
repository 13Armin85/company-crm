"""Assistant-only access policy; general report and ticket permissions remain unchanged."""
from dataclasses import replace

from rest_framework.exceptions import PermissionDenied


# Ordered by the next useful action for an individual, rather than organization analytics.
PERSONAL_TITLES = {
    'tickets.overdue': 'کدام کارهایم عقب افتاده‌اند؟',
    'tickets.near_due': 'مهلت کدام کارهایم نزدیک است؟',
    'workflow.inbox': 'چه اقدام‌هایی منتظر من است؟',
    'extensions.pending': 'درخواست‌های تمدید مرتبط با من',
    'daily.missing': 'گزارش روزانه‌ام را ثبت کرده‌ام؟',
    'notifications.pending': 'چه اعلان‌هایی را هنوز نخوانده‌ام؟',
    'tickets.list': 'فهرست کارهای من',
    'tickets.count': 'چند کار دارم؟',
    'tickets.not_started': 'کدام کارهایم هنوز شروع نشده‌اند؟',
    'tickets.no_target': 'کدام کارهایم مهلت ندارند؟',
    'tickets.stale': 'کدام کارهایم نیاز به پیگیری دارند؟',
    'tickets.created': 'کارهای تازهٔ مرتبط با من',
    'tickets.completed': 'کارهای پایان‌یافتهٔ من',
    'tickets.ranking': 'رتبه‌بندی اولویت‌ها بر اساس کارهای من',
    'tickets.deadline_detail': 'جزئیات مهلت کار من',
    'tickets.delay_reason': 'دلیل ثبت‌شدهٔ تأخیر کار من',
    'routing.sent_by_me': 'کارهایی که خودم ارجاع داده‌ام',
    'routing.received': 'ارجاع‌هایی که دریافت کرده‌ام',
    'routing.responses': 'پاسخ ارجاع‌های مرتبط با من',
    'daily.summary': 'وضعیت گزارش روزانهٔ من',
    'daily.items': 'فعالیت‌های ثبت‌شده در گزارش من',
    'daily.keyword': 'جست‌وجو در گزارش‌های خودم',
    'daily.blockers': 'چه موانعی برای کارهایم ثبت کرده‌ام؟',
    'daily.help': 'برای چه کارهایی درخواست کمک کرده‌ام؟',
    'daily.next_steps': 'گام بعدی کارهای من چیست؟',
    'calendar.today': 'برنامهٔ کاری امروز من',
    'calendar.upcoming': 'برنامه و رویدادهای پیش روی من',
    'leave.pending': 'درخواست‌های مرخصی در انتظار من',
    'leave.history': 'سابقهٔ مرخصی خودم',
    'leave.approved': 'مرخصی‌های تأییدشدهٔ خودم',
    'support.activities': 'فعالیت‌های پشتیبانی خودم',
    'support.calls': 'تماس‌های ثبت‌شدهٔ خودم',
    'support.duration': 'زمان ثبت‌شده برای پشتیبانی خودم',
    'search.content': 'جست‌وجو در کارهای خودم',
    'briefing.daily': 'امروز چه چیزی را باید پیگیری کنم؟',
    'dashboard.summary': 'خلاصهٔ وضعیت کارهای من',
    'reports.catalog': 'دستیار دربارهٔ چه کارهای شخصی کمکم می‌کند؟',
    'help.capabilities': 'چه سؤال‌هایی می‌توانم دربارهٔ خودم بپرسم؟',
    'help.navigation': 'از کجا کارهای خودم را پیگیری کنم؟',
    'org.scope_summary': 'دستیار چه اطلاعاتی از من می‌بیند؟',
}


def is_admin(viewer, workspace, request=None):
    mode = bound_mode(viewer, workspace, request)
    if mode is not None:
        return mode == 'admin'
    from .task_policy import is_workspace_administrator
    return bool(is_workspace_administrator(viewer, workspace))


def bind(request, workspace):
    """Set only after assistant entry-point membership/permission checks, never from input."""
    request._crm_assistant_scope = (
        str(workspace.id), str(request.user.id),
        'admin' if is_admin(request.user, workspace) else 'self',
    )


def bound_mode(viewer, workspace, request=None):
    marker = getattr(request, '_crm_assistant_scope', None)
    if (
        isinstance(marker, tuple) and len(marker) == 3
        and marker[:2] == (str(workspace.id), str(viewer.id))
        and marker[2] in {'self', 'admin'}
    ):
        return marker[2]
    return None


def personal(viewer, workspace, request=None):
    return bound_mode(viewer, workspace, request) == 'self'


def authorize(spec, workspace, request):
    if not personal(request.user, workspace, request):
        return spec
    from .assistant_query import normalize
    viewer = request.user
    own_names = {
        str(viewer.id), normalize(viewer.username), normalize(viewer.display_name or ''),
        normalize(f'{viewer.first_name} {viewer.last_name}'),
    }
    if (
        spec.intent not in PERSONAL_TITLES or spec.scope in {'team', 'all'}
        or (spec.intent == 'tickets.ranking' and spec.dimension == 'person')
        or (spec.person and spec.person not in own_names)
    ):
        raise PermissionDenied('دستیار شخصی فقط اطلاعات و اقدام‌های مرتبط با خودتان را بررسی می‌کند.')
    return replace(spec, scope='self')


def capability(intent, workspace, request):
    if personal(request.user, workspace, request):
        if intent.key == 'tickets.ranking':
            return {
                'intent': intent.key, 'title': PERSONAL_TITLES[intent.key],
                'examples': ['رتبه بندی اولویت ها بر اساس تعداد کارهای من'],
            }
        example = intent.examples[1] if intent.key == 'tickets.count' else intent.examples[0]
        if intent.source != 'briefing' and not example.endswith(' من'):
            example += ' من'
        return {'intent': intent.key, 'title': PERSONAL_TITLES[intent.key], 'examples': [example]}
    return {'intent': intent.key, 'title': intent.title, 'examples': list(intent.examples)}
