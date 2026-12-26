/** Never expose framework exceptions, field codes or tracebacks to a colleague. */
export function workflowErrorText(value: unknown): string {
  if (typeof value !== "string" || !value.trim())
    return "ادامهٔ فرایند ممکن نشد. مدیر سامانه باید تنظیمات این مرحله را بررسی کند.";
  if (value.includes("عضو فعال پروژه") || value.includes("عضو پروژه"))
    return "مسئول تعیین‌شده عضو پروژهٔ این تیکت نیست. مدیر پروژه باید عضویت او را بررسی کند یا یکی از اعضای مجاز پروژه را به‌عنوان مسئول انتخاب کند.";
  const details = [...value.matchAll(/ErrorDetail\(string=['"]([^'"]+)['"],\s*code=/g)].map((match) => match[1]);
  const text = (details.length ? details.join("\n") : value).trim();
  if (/[A-Za-z]|[{}<>]|\\[a-z]/.test(text))
    return "فرایند در این مرحله متوقف شده است. مدیر سامانه باید مسئول مرحله، دسترسی‌ها و مسیر انتقال به مرحلهٔ بعد را بررسی کند.";
  return text.replace(/\d/g, (digit) => "۰۱۲۳۴۵۶۷۸۹"[Number(digit)]);
}
