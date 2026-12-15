import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { ArrowUpLeft } from "lucide-react";
import { categoryUrl } from "../navigation-paths";
import { useNavigationDocument } from "../navigation";
import { toFa } from "../utils";
import { errorMessage, useSlug } from "../api/client";
import { askAssistant } from "./api";
import type { AssistantAnswer } from "./api";
import { AssistantSuggestions } from "./suggestions";
import { AssistantComposer } from "./composer";
import { AssistantEmptyState, isEmptyAnswer } from "./empty-state";
import "../../../styles/assistant.css";

export type WidgetTurn = { id: string; question: string; answer?: AssistantAnswer; error?: string };
export function AssistantChatView({
  turns,
  question,
  pending,
  onChange,
  onAsk,
  fullPath,
}: {
  turns: WidgetTurn[];
  question: string;
  pending: boolean;
  onChange: (value: string) => void;
  onAsk: (value: string) => void;
  fullPath: string;
}) {
  const navigation = useNavigationDocument();
  const messages = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (messages.current) messages.current.scrollTop = messages.current.scrollHeight;
  }, [turns, pending]);
  return (
    <div className="assistant-widget assistant-chat-widget">
      <div ref={messages} className="assistant-widget-messages" role="log" aria-label="گفت‌وگو با جست و جوی هوشمند">
        {!turns.length && (
          <p className="assistant-subtitle">پرسش خود را بنویسید یا یکی از موارد نیازمند پیگیری را انتخاب کنید.</p>
        )}
        {!turns.length && <AssistantSuggestions compact onAsk={onAsk} />}
        {turns.map((turn) => (
          <div key={turn.id} className="assistant-widget-turn">
            <p className="assistant-question">{turn.question}</p>
            {turn.error && <p role="alert">{turn.error}</p>}
            {turn.answer && (
              <div className="assistant-widget-response">
                {isEmptyAnswer(turn.answer.status) ? (
                  <AssistantEmptyState
                    compact
                    status={turn.answer.status}
                    message={turn.answer.answer_fa}
                    suggestions={turn.answer.capabilities}
                    onChoose={onAsk}
                    onEdit={() => {
                      onChange(turn.question);
                      input.current?.focus();
                    }}
                  />
                ) : (
                  <>
                    <strong>{turn.answer.answer_fa}</strong>
                    {turn.answer.metrics?.map((metric) => (
                      <div key={metric.key}>
                        {metric.label}:{" "}
                        <b>
                          {metric.value === null ? "در دسترس نیست" : toFa(metric.value)} {metric.unit}
                        </b>
                      </div>
                    ))}
                    {Boolean(turn.answer.table?.rows.length) && turn.answer.table && (
                      <div className="assistant-table assistant-widget-table">
                        <table>
                          <thead>
                            <tr>
                              {turn.answer.table.columns.map((column) => (
                                <th key={column.key}>{column.label}</th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {turn.answer.table.rows.slice(0, 5).map((row) => (
                              <tr key={row.key}>
                                {turn.answer!.table!.columns.map((column, index) => (
                                  <td key={column.key}>
                                    {index === 0 && row.link ? (
                                      <Link to={categoryUrl(navigation, row.link)}>{row.cells[index] ?? "—"}</Link>
                                    ) : (
                                      (row.cells[index] ?? "—")
                                    )}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                    <div className="assistant-suggestions">
                      {turn.answer.capabilities?.map((item) => (
                        <button
                          type="button"
                          key={item.intent}
                          disabled={pending}
                          onClick={() => onAsk(item.examples[0])}
                        >
                          {item.title}
                        </button>
                      ))}
                    </div>
                  </>
                )}
              </div>
            )}
          </div>
        ))}
        {pending && <p role="status">در حال بررسی پرسش…</p>}
      </div>
      <AssistantComposer
        compact
        value={question}
        onChange={onChange}
        onSubmit={() => onAsk(question)}
        pending={pending}
        inputRef={input}
        footer={
          <Link to={fullPath}>
            صفحهٔ جست و جوی هوشمند <ArrowUpLeft size={14} />
          </Link>
        }
      />
    </div>
  );
}

export function AssistantWidget() {
  const navigation = useNavigationDocument();
  const slug = useSlug() || "";
  const available = Boolean(navigation?.categories.some((category) => category.id === "assistant"));
  const [turns, setTurns] = useState<WidgetTurn[]>([]);
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const context = useRef<string | undefined>(undefined);
  const request = useRef<AbortController | null>(null);
  const sequence = useRef(0);
  useEffect(() => {
    request.current?.abort();
    request.current = null;
    context.current = undefined;
    setTurns([]);
    setQuestion("");
    setPending(false);
    return () => request.current?.abort();
  }, [slug, available]);
  async function ask(text: string) {
    if (!text.trim() || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    const id = String(++sequence.current);
    const next = [...turns, { id, question: text.trim() }].slice(-8);
    setTurns(next);
    setQuestion("");
    setPending(true);
    try {
      const answer = await askAssistant(slug, { question: text.trim(), context: context.current }, controller.signal);
      if (controller.signal.aborted) return;
      context.current = answer.context;
      setTurns([...next.slice(0, -1), { id, question: text.trim(), answer }]);
    } catch (error) {
      if (!controller.signal.aborted)
        setTurns([
          ...next.slice(0, -1),
          { id, question: text.trim(), error: errorMessage(error, "پاسخ دریافت نشد؛ دوباره تلاش کنید.") },
        ]);
    } finally {
      if (request.current === controller) request.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }
  if (!available) return <p className="dashboard-empty-small">جست و جوی هوشمند در محدودهٔ دسترسی شما در دسترس نیست.</p>;
  return (
    <AssistantChatView
      turns={turns}
      question={question}
      pending={pending}
      onChange={setQuestion}
      onAsk={(text) => void ask(text)}
      fullPath={categoryUrl(navigation, "/assistant")}
    />
  );
}
