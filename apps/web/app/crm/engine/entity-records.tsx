import { Navigate, useLocation, useParams } from "react-router";
import { useWorkspaceAccess } from "../api";
import { Skeleton } from "../components";
import { EntityViewsPage } from "./view-page";
import { canBrowseAllWork } from "../access/permission-map";

export function primaryTablePath(code: string, canViewAll: boolean): string | null {
  return (
    (
      {
        ticket: canViewAll ? "/issues" : "/my-work",
        task: "/my-work",
        project: "/projects",
        user: "/team",
        unit: "/organization",
        leave: "/absences",
      } as Record<string, string>
    )[code] || null
  );
}

export default function EntityRecordsPage() {
  const { code = "" } = useParams();
  const location = useLocation();
  const { data: access, isLoading } = useWorkspaceAccess();
  const path = primaryTablePath(code, Boolean(access && canBrowseAllWork(access.can)));
  if (!path) return <EntityViewsPage />;
  if (isLoading || !access) return <Skeleton rows={4} />;
  return <Navigate to={`${path}${location.search}`} replace />;
}
