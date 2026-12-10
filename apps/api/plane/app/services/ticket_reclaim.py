from plane.db.models import IssueAssignee, TicketRoutingDecision
from .task_policy import is_workspace_administrator
from .project_responsibility import is_responsible


def can_reclaim(issue, actor, *, allow_current=False):
    if not (is_workspace_administrator(actor, issue.workspace) or (issue.project_id and is_responsible(actor, issue.project))):
        return False
    if not TicketRoutingDecision.objects.filter(issue=issue, referred_by=actor).exists():
        return False
    assigned = set(IssueAssignee.objects.filter(issue=issue).values_list('assignee_id', flat=True))
    if not assigned and issue.assignee_id:
        assigned.add(issue.assignee_id)
    return allow_current or assigned != {actor.id}
