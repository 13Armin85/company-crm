"""Resolve literal mentions only against records and people this viewer may report on."""
import re
from .assistant_query import normalize, parse, QueryError, QuerySpec


def interpret(workspace, request, question, previous=None):
    try: return parse(question,previous)
    except QueryError as original:
        if 'فقط برای مشاهده' in str(original):raise
        from .assistant_adapters import projects_for
        from .report_scope import people_scope
        from plane.db.models import User
        from .daily_reports import policy
        limit=policy(workspace)['sync_row_limit']
        text=normalize(question)
        project_matches=[]
        people_matches=[]
        # A quoted value has an explicit meaning and must not be reinterpreted.
        if re.search(r'[«"]',text):raise original
        for row in projects_for(workspace,request.user,request).values('name','identifier')[:limit]:
            for label in {normalize(row['name']),normalize(row['identifier'])}:
                if label and re.search(rf'(?<!\w){re.escape(label)}(?!\w)',text):
                    project_matches.append((label,row['name']))
        scope=people_scope(request.user,workspace,request=request)
        for row in User.objects.filter(pk__in=scope.user_ids).values('id','display_name','first_name','last_name','username')[:limit]:
            labels={normalize(row['display_name']),normalize(f"{row['first_name']} {row['last_name']}"),normalize(row['username'])}
            labels.update(label.split()[-1] for label in list(labels) if label and len(label.split()[-1])>=4)
            for label in labels:
                if len(label)>2 and re.search(rf'(?<!\w){re.escape(label)}(?!\w)',text):people_matches.append((label,row['id']))
        if len({title for _,title in project_matches})>1 or len({pk for _,pk in people_matches})>1:
            raise QueryError('بیش از یک نام تشخیص داده شد؛ فرد یا پروژهٔ مورد نظر را مشخص کنید.')
        for matches,noun in [(project_matches,'پروژه'),(people_matches,'فرد')]:
            if matches:
                label,value=max(matches,key=lambda item:len(item[0]))
                text=re.sub(rf'(?<!\w)(?:{noun}\s+)?{re.escape(label)}(?!\w)',f'{noun} «{value}»',text)
        if not project_matches and not people_matches:
            if 2<=len(text)<=80 and len(text.split())<=3 and not re.search(r'فیلتر|محرمانه|همه|بدون|فقط|(?<!\w)(?:sql|delete|update|select)(?!\w)',text):
                return QuerySpec('search.content',keyword=text)
            raise original
        bare=re.sub(r'(?:پروژه|فرد) «[^»]+»','',text).strip()
        if not bare:text=('فعالیت افراد ' if people_matches else 'خلاصه پروژه ')+text
        return parse(text,previous)
