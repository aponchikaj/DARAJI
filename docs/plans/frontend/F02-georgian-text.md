# F02 Georgian text Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every Georgian string renders as uppercase Mtavruli in Google Sans, from one dictionary, with `lang="ka"`.

**Architecture:** Strings live as Mkhedruli in `src/lib/strings.ts`. `mtavruli()` converts with `toUpperCase()` (Unicode maps U+10D0-10FA to U+1C90-1CBA). `<Ka>` renders a span with `lang="ka"` and the `.ka` class (font + letter-spacing). Backend Georgian text (`reasons_ka`, `findings_ka`, errors) goes through the same `<Ka>`.

**Tech Stack:** Google Fonts CSS API, Vitest.

**Spec:** `CLAUDE.md` "Georgian UI text"; ClickUp F02.

## Global Constraints

- CSS `text-transform: uppercase` does not convert Mkhedruli: never rely on it.
- English keeps the project font (Geist).

---

### Task 1: `mtavruli()` helper

**Files:**
- Create: `frontend/src/lib/ka.ts`, `frontend/src/lib/ka.test.ts`

- [ ] **Step 1: Failing test**

```ts
// frontend/src/lib/ka.test.ts
import { describe, expect, it } from "vitest";
import { mtavruli } from "./ka";

describe("mtavruli", () => {
  it("maps Mkhedruli to Mtavruli", () => expect(mtavruli("დარაჯი")).toBe("ᲓᲐᲠᲐᲯᲘ"));
  it("leaves Latin, digits and punctuation", () => expect(mtavruli("TBC 189 ₾, ok")).toBe("TBC 189 ₾, OK"));
  it("is idempotent", () => expect(mtavruli(mtavruli("ფასი"))).toBe("ᲤᲐᲡᲘ"));
});
```

- [ ] **Step 2:** `cd frontend && npx vitest run src/lib/ka.test.ts` -> FAIL (module not found).
- [ ] **Step 3: Implement**

```ts
// frontend/src/lib/ka.ts
/** Mkhedruli -> Mtavruli. The only conversion path (CSS text-transform does not convert Georgian). */
export function mtavruli(text: string): string {
  return text.toUpperCase();
}

/** True when the string has Georgian letters (Mkhedruli or Mtavruli). */
export function hasGeorgian(text: string): boolean {
  return /[Ⴀ-ჿᲐ-Ჿ]/.test(text);
}
```

Note: `toUpperCase()` also upper-cases Latin. Keep Latin product names out of `mtavruli()` (render them in their own span) unless upper case is wanted.

- [ ] **Step 4:** rerun -> PASS. Commit.

### Task 2: Font, `.ka` class, `<Ka>` component, string dictionary

**Files:**
- Modify: `frontend/index.html` (font link), `frontend/src/index.css`
- Create: `frontend/src/components/ka.tsx`, `frontend/src/lib/strings.ts`

- [ ] **Step 1: Font link** in `index.html` `<head>`:

```html
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Google+Sans:wght@400..700&display=swap" rel="stylesheet" />
```

Set `<html lang="ka">` only if most text is Georgian; otherwise keep `en` and mark nodes.

- [ ] **Step 2: CSS** in `index.css`:

```css
@theme inline {
  --font-ka: "Google Sans", var(--font-sans);
}
.ka {
  font-family: var(--font-ka);
  letter-spacing: 0.04em;
}
```

- [ ] **Step 3: Component**

```tsx
// frontend/src/components/ka.tsx
import type { ComponentProps } from "react";
import { mtavruli } from "@/lib/ka";
import { cn } from "@/lib/utils";

type Props = Omit<ComponentProps<"span">, "children"> & { children: string; as?: "span" | "p" | "h1" | "h2" | "h3" | "label" };

export function Ka({ children, as: Tag = "span", className, ...rest }: Props) {
  return (
    <Tag lang="ka" className={cn("ka", className)} {...rest}>
      {mtavruli(children)}
    </Tag>
  );
}
```

- [ ] **Step 4: Dictionary** `src/lib/strings.ts`: `export const S = { nav: { agent: "აგენტი", review: "განხილვა", audit: "აუდიტი" }, state: { HELD: "თანხა დაბლოკილია", ... all 12 OrderState values }, rule: { P1: "თანხის ლიმიტი", ..., P10: "ერთი აქტიური გადახდა" }, ... } as const`. State labels are used by F09, rule labels by F07. Copy comes from DS10; fill the keys now with working text.
- [ ] **Step 5:** Swap F01 nav labels to `<Ka>{S.nav.agent}</Ka>`.
- [ ] **Step 6: Browser check** `npm run dev`; DevTools > Rendered Fonts on a `<Ka>` node shows "Google Sans", no tofu boxes; screenshot for DS04.
- [ ] **Step 7:** build + lint + test, commit `Frontend: Mtavruli helper, Google Sans Georgian, string dictionary`.
