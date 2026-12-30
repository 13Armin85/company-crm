export type Status = "Todo" | "In Progress" | "Review" | "Done" | "Blocked";
export type Priority = "Urgent" | "High" | "Medium" | "Low" | "None";

export interface WorkingClock {
  sampled_at: string;
  seconds: number;
  direction: number;
  windows: [string, string][];
  valid_until: string;
  running: boolean;
}

export interface Workspace {
  id: string;
  name: string;
  slug: string;
  logo?: string;
}
export interface Member {
  id: string;
  membershipId?: string;
  displayName: string;
  email: string;
  timeZone?: string;
  initials: string;
  avatarUrl?: string;
  role: string;
  roles?: { id: string; name: string; system_key?: string }[];
  isActive?: boolean;
  avatarColor: string;
  online?: boolean;
}
export interface Project {
  id: string;
  name: string;
  identifier: string;
  description?: string;
  color?: string;
  progress?: number;
  totalIssues?: number;
  completedIssues?: number;
  members?: Member[];
  memberIds?: string[];
  targetDate?: string;
  updatedAt?: string;
  archivedAt?: string;
  projectLead?: Member;
  projectLeadId?: string;
  createdById?: string;
  createdAt?: string;
}
export interface Issue {
  referralAccess?: {
    refer: boolean;
    refer_with_deadline: boolean;
    replace_referral: boolean;
    has_pending_referral: boolean;
  };
  id: string;
  revision?: number;
  /** Ticket 5: server-side deadline state of this row (absent when the ticket has no target). */
  deadline?: {
    clock?: WorkingClock | null;
    work_clock?: WorkingClock | null;
    state: string;
    target_at: string | null;
    target_text: string;
    target_minutes?: number | null;
    started_at?: string | null;
    clock_target?: string | null;
    stopped_at?: string | null;
    clock_started_at?: string | null;
  } | null;
  /** Ticket 5: انجام‌نشده / در حال انجام / انجام‌شده, computed by the server's single mapping. */
  category?: "todo" | "in_progress" | "done" | "unknown" | null;
  ticketDate?: string | null;
  recordedAfterWork?: boolean;
  ticketType?: { id: string; title: string } | null;
  workNumber?: string;
  sequenceId: number;
  name: string;
  scope: "project" | "workspace";
  projectId?: string;
  projectName?: string;
  projectIdentifier: string;
  status: Status;
  statusCode?: string;
  statusLabel?: string;
  statusColor?: string;
  statusOptions?: { id: string; title: string; status: Status }[];
  priorityCode?: string;
  hiddenFields?: string[];
  readonlyFields?: string[];
  stateId?: string;
  priority: Priority;
  assignee?: Member;
  /** Complete ordered list; assignee remains the primary receiver for existing flows. */
  assignees?: Member[];
  sender?: Member;
  senderId?: string;
  wasAssignedToMe?: boolean;
  hasUnreadNotes?: boolean;
  archived?: boolean;
  dueDate?: string;
  completedAt?: string;
  createdAt?: string;
  updatedAt?: string;
  labels?: string[];
}
export interface NotificationItem {
  ticketExtensionId?: string;
  id: string;
  title: string;
  description: string;
  time: string;
  read: boolean;
  type: "mention" | "assignment" | "update" | "comment" | "security";
  actor?: string;
  projectId?: string;
  entityId?: string;
  preview?: string;
  eventLabel?: string;
  projectName?: string;
  entityName?: string;
  changes?: { label: string; value: string }[];
  actionHref?: string;
  actionLabel?: string;
}

export interface ProjectState {
  id: string;
  semanticCode?: string;
  name: string;
  group: string;
  color: string;
  status: Status;
}

export interface Cycle {
  id: string;
  name: string;
  description?: string;
  startDate?: string;
  endDate?: string;
  progress?: number;
}

export interface ActivityItem {
  id: string;
  message: string;
  actor?: string;
  createdAt?: string;
}

export interface OrganizationRole {
  id: string;
  name: string;
  description: string;
  systemKey?: string;
  isActive: boolean;
  permissionIds: string[];
  userCount?: number;
  createdAt?: string;
  updatedAt?: string;
}

export interface OrganizationPermission {
  category: string;
  isDelegatable: boolean;
  id: string;
  code: string;
  name: string;
  description: string;
  isActive: boolean;
}

export interface OrganizationUnit {
  id: string;
  title: string;
  parentId?: string;
  managerId?: string;
  managerName?: string;
  memberIds: string[];
  isActive: boolean;
  createdAt?: string;
  updatedAt?: string;
}

export interface OrganizationUserProfile {
  id: string;
  membershipId: string;
  firstName: string;
  lastName: string;
  displayName: string;
  username: string;
  email: string;
  isActive: boolean;
  roleIds: string[];
  unitIds: string[];
}

export interface TicketRoutingRule {
  id: string;
  name: string;
  unitId: string;
  unitTitle: string;
  requiredRoleId: string;
  roleName: string;
  isActive: boolean;
}

export interface TicketRoleQueueEntry {
  id: string;
  issueId: string;
  issueName: string;
  issueIdentifier?: string;
  projectId: string;
  projectName: string;
  ruleId: string;
  ruleName: string;
  requiredRoleId: string;
  roleName: string;
  status: "open" | "claimed" | "closed";
  claimedById?: string;
  claimedByName?: string;
  createdAt?: string;
}
