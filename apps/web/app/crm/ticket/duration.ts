/** Day/hour UI values share the server's elapsed-time budget, stored in minutes. */
const durationNumber = (value: number) => value.toLocaleString("fa-IR", { maximumFractionDigits: 2 });
export function durationParts(minutes: number | null | undefined) {
  const totalHours = Math.ceil(Math.max(0, minutes || 0) / 60);
  return { days: Math.floor(totalHours / 24), hours: totalHours % 24 };
}

export function durationLabel(minutes: number | null | undefined, working = false) {
  if (!minutes) return "تعیین نشده";
  if (working) return `${durationNumber(minutes / 60)} ساعت کاری`;
  const days = Math.floor(minutes / 1440);
  const hours = (minutes % 1440) / 60;
  return [days ? `${durationNumber(days)} روز` : "", hours ? `${durationNumber(hours)} ساعت` : ""]
    .filter(Boolean)
    .join(" و ");
}

export function durationError(days: string, hours: string, allowEmpty = false): string | undefined {
  const d = Number(days),
    h = Number(hours);
  if (!Number.isInteger(d) || !Number.isInteger(h) || d < 0 || d > 365 || h < 0 || h > 23 || d * 24 + h > 365 * 24)
    return "روز باید بین صفر و ۳۶۵ و ساعت بین صفر و ۲۳ باشد؛ مجموع مهلت حداکثر ۳۶۵ روز است.";
  if (!allowEmpty && d * 24 + h === 0) return "مهلت انجام باید حداقل یک ساعت باشد.";
}
