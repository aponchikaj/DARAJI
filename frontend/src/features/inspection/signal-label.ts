/** "phash_duplicate:ORD-1002" -> "<label> (ORD-1002)". Unknown codes stay visible as the raw code. */
export function signalLabel(
  signal: string,
  labels: Record<string, string>,
): string {
  const at = signal.indexOf(":");
  const key = at < 0 ? signal : signal.slice(0, at);
  const ref = at < 0 ? "" : signal.slice(at + 1);
  const label = labels[key] ?? key;
  return ref ? `${label} (${ref})` : label;
}
