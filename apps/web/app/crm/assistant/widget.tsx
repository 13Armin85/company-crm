import { Link } from "react-router";
import { ArrowUpLeft } from "lucide-react";
import { categoryUrl } from "../navigation-paths";
import { useNavigationDocument } from "../navigation";
import { toFa } from "../utils";
import { ErrorState } from "../error-state";
import { useAssistantSummary } from "./api";
import "../../../styles/assistant.css";

export function AssistantWidget() {
  const navigation = useNavigationDocument();
  const path = categoryUrl(navigation, "/assistant");
  const available = Boolean(navigation?.categories.some((category) => category.id === "assistant"));
  const summary = useAssistantSummary(available);
  if (!available) return <p className="dashboard-empty-small">دستیار در محدودهٔ دسترسی شما در دسترس نیست.</p>;
  return (
    <div className="assistant-widget">
      {summary.isPending && <p role="status">در حال دریافت خلاصهٔ امروز…</p>}
      {summary.isError && <ErrorState message="خلاصهٔ امروز دریافت نشد." onRetry={() => void summary.refetch()} />}
      {!summary.isError && summary.data && (
        <dl>
          {summary.data.metrics.map((metric) => (
            <div key={metric.key}>
              <dt>{metric.label}</dt>
              <dd>{metric.value === null ? "در دسترس نیست" : toFa(metric.value)}</dd>
            </div>
          ))}
          {!summary.data.metrics.length && <div>شاخصی در محدودهٔ دسترسی شما در دسترس نیست.</div>}
        </dl>
      )}
      <Link to={path} className="button button-secondary">
        گفت‌وگو با دستیار <ArrowUpLeft aria-hidden="true" size={16} />
      </Link>
    </div>
  );
}
