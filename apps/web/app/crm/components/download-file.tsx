import { useState } from "react";
import type { ReactNode } from "react";
import { api, errorMessage } from "../api";
import { saveDownload } from "../csv";

export function downloadFilename(disposition: string, fallback: string) {
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  if (encoded) {
    try {
      return decodeURIComponent(encoded);
    } catch {
      /* Use the plain filename instead. */
    }
  }
  return (
    disposition.match(/filename="([^"]+)"/i)?.[1] || disposition.match(/filename=([^;]+)/i)?.[1]?.trim() || fallback
  );
}

export function FileDownloadButton({
  path,
  filename,
  children,
}: {
  path: string;
  filename: string;
  children: ReactNode;
}) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  return (
    <>
      <button
        type="button"
        className="button button-secondary"
        disabled={pending}
        aria-busy={pending}
        onClick={async () => {
          if (pending) return;
          setPending(true);
          setError("");
          try {
            const response = await api.get<Blob>(path, { responseType: "blob" });
            if (/application\/json|text\/html/i.test(String(response.headers["content-type"] || "")))
              throw new Error("Invalid export response");
            saveDownload(
              response.data,
              downloadFilename(String(response.headers["content-disposition"] || ""), filename)
            );
          } catch (reason) {
            setError(errorMessage(reason, "دریافت فایل انجام نشد. دوباره تلاش کنید."));
          } finally {
            setPending(false);
          }
        }}
      >
        {pending ? "در حال دریافت…" : children}
      </button>
      {error && <p role="alert">{error}</p>}
    </>
  );
}
