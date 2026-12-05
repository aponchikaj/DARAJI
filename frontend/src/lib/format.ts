// Georgian number and date formatting, done by hand: Intl locale data for ka-GE is missing in
// some browsers (falls back to "GEL 300.00" / "December 12"), so the output never depends on it.

const MONTHS = [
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

/** 1189.5 -> "1 189,50 ₾" (non-breaking spaces) */
export function formatGel(amount: number): string {
  const [int, dec] = Math.abs(amount).toFixed(2).split(".");
  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, NBSP);
  return `${amount < 0 ? "-" : ""}${grouped},${dec}${NBSP}₾`;
}

/** "2026-12-12" (or an ISO timestamp, shown in local time) -> "12 დეკემბერი, 2026" */
export function formatDay(iso: string): string {
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${d.getDate()} ${MONTHS[d.getMonth()]}, ${d.getFullYear()}`;
}

/** Last 12 characters of a JWT signature: enough to tell two signatures apart on screen. */
export function shortSig(jwt: string): string {
  const sig = jwt.split(".")[2] ?? jwt;
  return sig.slice(-12);
}
