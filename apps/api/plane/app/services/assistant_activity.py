"""Evidence for workload and activity trends; counts are not productivity scores."""
from datetime import timedelta
from django.db.models import Q
from plane.db.models import User, IssueAssignee, UserOrganizationRole
from . import report_sources as report
from .report_scope import ticket_rows
from .ticket_core import clock_running, clock_finished, deadline_states


def source():
    def build(ctx):
        people=ctx.requested_people('person')
        if people is None:people=ctx.scope.user_ids
        users=ctx.cap(User.objects.filter(pk__in=people,is_active=True,is_bot=False).order_by('display_name','id'))
        start,end=ctx.moment_range() if ctx.date_from else (ctx.now-timedelta(days=7),ctx.now)
        end=min(end,ctx.now)
        previous=start-(end-start)
        issues=ctx.cap(ticket_rows(ctx.viewer,ctx.workspace,ctx.scope,ctx.request).filter(Q(completed_at__isnull=True)|Q(completed_at__gte=previous)).select_related('state'))
        states=deadline_states(issues,ctx.workspace,ctx.now)
        assignments={}
        for issue,user in IssueAssignee.objects.filter(issue_id__in=[row.pk for row in issues],assignee_id__in=people).values_list('issue_id','assignee_id'):
            assignments.setdefault(issue,set()).add(user)
        administrators=set(UserOrganizationRole.objects.filter(workspace=ctx.workspace,is_active=True,role__system_key='admin',role__is_active=True).values_list('user_id',flat=True))
        stats={user.pk:{'person':report._person(user),'open':0,'doing':0,'overdue':0,'recent':0,'previous':0,'administrator':user.pk in administrators,'_link':None} for user in users}
        for issue in issues:
            for identifier in assignments.get(issue.pk,set()) or {issue.created_by_id}:
                row=stats.get(identifier)
                if row is None:continue
                if not clock_finished(issue):row['open']+=1
                if clock_running(issue):row['doing']+=1
                if states.get(issue.pk)=='overdue':row['overdue']+=1
                if issue.completed_at:
                    if start<=issue.completed_at<end:row['recent']+=1
                    elif previous<=issue.completed_at<start:row['previous']+=1
        for row in stats.values():
            row['declined']=row['previous']>=2 and row['recent']<row['previous']
            row['change']=row['recent']-row['previous']
        return list(stats.values())
    return report.Source(code='assistant_people_activity',title='فعالیت ثبت‌شدهٔ افراد',description='کارهای جاری و مقایسهٔ کارهای پایان‌یافته در دو بازهٔ هم‌اندازه',fields=[
        report.Field('person','فرد','person'),report.Field('open','کار باز','number'),report.Field('doing','در حال انجام','number'),report.Field('overdue','دیرکرده','number'),report.Field('recent','پایان‌یافته در بازه','number'),report.Field('previous','پایان‌یافته در بازهٔ قبل','number'),report.Field('change','تغییر تعداد','number'),report.Field('declined','کاهش ثبت‌شده','bool'),report.Field('administrator','مدیر سامانه','bool')],build=build,default={'columns':['person','open','doing','overdue','recent','previous','change'],'sort':[{'field':'overdue','dir':'desc'}]})
