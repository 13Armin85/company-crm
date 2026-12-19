import { UserRoundCheck } from "lucide-react";

export function AccountLoading() {
  return (
    <main className="access-loading account-loading" role="status" aria-live="polite" aria-busy="true">
      <div className="account-loading-icon" aria-hidden="true">
        <span className="account-loading-ring" />
        <UserRoundCheck size={26} strokeWidth={1.7} />
      </div>
      <p>در حال بررسی حساب…</p>
    </main>
  );
}
