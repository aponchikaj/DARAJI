// Money and date formatting for ka / en, done by hand: Intl locale data for ka-GE is missing in
// some browsers (falls back to "GEL 300.00" / "December 12"), so the output never depends on it.

type Locale = "ka" | "en";

const MONTHS_EN = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];
const MONTHS_KA = [
  "იანვარი",
  "თებერვალი",
  "მარტი",
  "აპრილი",
  "მაისი",
  "ივნისი",
  "ივლისი",
  "აგვისტო",
  "სექტემბერი",
  "ოქტომბერი",
  "ნოემბერი",
  "დეკემბერი",
];
const NBSP = " ";

/** ka: 1189.5 -> "1 189,50 ₾"; en: "1,189.50 ₾" (non-breaking spaces) */
export function formatGel(amount: number, locale: Locale = "ka"): string {
  const [int, dec] = Math.abs(amount).toFixed(2).split(".");
  const [group, point] = locale === "en" ? [",", "."] : [NBSP, ","];
  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, group);
  return `${amount < 0 ? "-" : ""}${grouped}${point}${dec}${NBSP}₾`;
}

/** "2026-12-12" (or an ISO timestamp, local time) -> ka "12 დეკემბერი, 2026", en "12 December 2026" */
export function formatDay(iso: string, locale: Locale = "ka"): string {
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return locale === "en"
    ? `${d.getDate()} ${MONTHS_EN[d.getMonth()]} ${d.getFullYear()}`
    : `${d.getDate()} ${MONTHS_KA[d.getMonth()]}, ${d.getFullYear()}`;
}

/** Last 12 characters of a JWT signature: enough to tell two signatures apart on screen. */
export function shortSig(jwt: string): string {
  const sig = jwt.split(".")[2] ?? jwt;
  return sig.slice(-12);
}

/** Fills {key} placeholders in a UI string: fill("Hi, {name}", { name: "Nino" }). */
export function fill(template: string, vars: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m));
}
