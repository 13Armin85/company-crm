"""Bounded keyword retrieval from the same authorized sources as existing reports."""
from . import report_sources as report
from .report_connected import build_records, build_projects
from .report_scope import ticket_rows
from .assistant_query import normalize


def source(keyword):
    words=normalize(keyword).split()
    def matches(title):return all(word in normalize(title) for word in words)
    def build(ctx):
        rows=ticket_rows(ctx.viewer,ctx.workspace,ctx.scope,ctx.request)
        for word in words:rows=rows.filter(name__icontains=word)
        tickets=ctx.cap(rows.order_by('-updated_at','id'))
        numbers=report._ticket_numbers(ctx.workspace,[row.pk for row in tickets])
        results=[{'kind':'تیکت','number':report._number(numbers,row),'title':row.name,'updated_at':row.updated_at,'_link':f'/edit/ticket/{row.pk}'} for row in tickets]
        from .assistant_policy import personal
        if personal(ctx.viewer,ctx.workspace,ctx.request):return results
        for row in build_records(ctx,search=keyword):
            results.append({'kind':row['entity'],'number':row['number'],'title':row['title'],'updated_at':row['updated_at'],'_link':row['_link']})
        for row in build_projects(ctx):
            if matches(row['name']):results.append({'kind':'پروژه','number':row.get('identifier',''),'title':row['name'],'updated_at':row.get('updated_at'),'_link':row['_link']})
        return ctx.cap(results)
    return report.Source(code='assistant_global_search',title='جست‌وجوی اطلاعات قابل مشاهده',description='عنوان تیکت، پروژه و رکوردهای قابل مشاهده',fields=[report.Field('kind','بخش','text'),report.Field('number','شماره','text'),report.Field('title','عنوان','text'),report.Field('updated_at','آخرین تغییر','datetime')],build=build,default={'columns':['kind','number','title','updated_at'],'sort':[{'field':'updated_at','dir':'desc'}]})
