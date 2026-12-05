// Georgian text helpers. Georgian is stored and rendered as Mkhedruli (ა-ჰ) in Google Sans.

/** True when the string has Georgian letters. */
export function hasGeorgian(text: string): boolean {
  return /[Ⴀ-ჿᲐ-Ჿⴀ-⴯]/.test(text);
}
