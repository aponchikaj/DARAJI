// Password coaching: length beats symbols. Checks tick live while typing.
export type PasswordCheck = { id: "length" | "long" | "mixed"; ok: boolean };

export function passwordChecks(pw: string): PasswordCheck[] {
  return [
    { id: "length", ok: pw.length >= 8 },
    { id: "long", ok: pw.length >= 12 },
    { id: "mixed", ok: /[a-zA-Z]/.test(pw) && /[^a-zA-Z]/.test(pw) },
  ];
}

/** 0..3, the number of checks passed. */
export function passwordScore(pw: string): number {
  return passwordChecks(pw).filter((c) => c.ok).length;
}
