import { useWorkspaceAccess } from "../api";
import { Navigate, useNavigate, useParams } from "react-router";
import { Button, PageHeader } from "../components";
import { EngineRecordForm } from "./record-form";
import { TicketCorePanel } from "../ticket/ticket-panel";

const pages: Record<string, { title: string; path: string }> = {
  ticket: { title: "کار", path: "/issues" },
  task: { title: "کار", path: "/my-work" },
  project: { title: "پروژه", path: "/projects" },
  leave: { title: "عدم حضور", path: "/absences" },
};
export default function NativeFormPage() {
  const { code = "", recordId = "" } = useParams(),
    navigate = useNavigate();
  const { data: access } = useWorkspaceAccess();
  const page = pages[code];
  if (!page) return <Navigate to="/" replace />;
  const back = () => navigate(code === "ticket" && access?.is_admin !== true ? "/my-work" : page.path);
  return (
    <div className="panel native-form-page">
      <PageHeader
        title={`فرم ${page.title}`}
        actions={
          (code === "ticket" || code === "task") && recordId ? undefined : (
            <Button variant="secondary" onClick={back}>
              بازگشت
            </Button>
          )
        }
      />
      {(code === "ticket" || code === "task") && recordId && <TicketCorePanel id={recordId} />}
      <EngineRecordForm code={code} id={recordId} onSaved={back} onCancel={back} />
    </div>
  );
}
