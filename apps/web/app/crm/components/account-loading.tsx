import loadingAnimation from "@/app/assets/loading/account-loading.gif";
import loadingStill from "@/app/assets/loading/account-loading.png";

export function AccountLoading() {
  return (
    <main className="access-loading account-loading" role="status" aria-label="در حال بارگذاری" aria-busy="true">
      <picture>
        <source media="(prefers-reduced-motion: reduce)" srcSet={loadingStill} />
        <img className="account-loading-image" src={loadingAnimation} width={40} height={40} alt="" />
      </picture>
    </main>
  );
}
