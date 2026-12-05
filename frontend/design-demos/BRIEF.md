# Home prototype brief (shared by all 3 directions)

Product: read /Users/l4zare/Desktop/DARAJI/PRODUCT.md and the "AI" table in /Users/l4zare/Desktop/DARAJI/README.md. Facts only; never invent customers, testimonials, usage numbers or press.

Output: ONE self-contained HTML file (inline CSS/JS) in /Users/l4zare/Desktop/DARAJI/frontend/design-demos/. Scripts only from cdn.jsdelivr.net/npm or cdnjs: gsap@3 + ScrollTrigger, lenis@1 (smooth scroll). Fonts from Google Fonts: Geist + Geist Mono (English), Google Sans (Georgian, use lang="ka" on Georgian text).

Hard constraints (user decisions):
- Mostly LIGHT backgrounds. Buttons and controls DARK (ink). One accent max besides status colors.
- Copy in English (real product copy, specific nouns: preAuth hold, mandate, P1-P10, MCP shop, hash chain, ₾ amounts like 1,249 ₾). Brand mark "DARAJI" + Georgian "დარაჯი" somewhere visible.
- Do NOT imitate TBC Bank or any real shop branding. Shops are "Shop A (honest)" and "Shop B (lies)" or invented neutral names.
- Sections, in order: header (logo, nav: How it works, The agent, Rules, Test lab; Log in text link; dark "Try the agent" button), hero, the problem (fake sale discounts, fake stock, broken deliveries), how it works (mandate -> agent shops via MCP -> policy check -> money HELD (TBC preAuth) -> delivery photo -> vision check -> pay / 15% partial / refund) as a ScrollTrigger scene driven by scroll, safety (LLM never moves money; P1-P10 rules), honest vs lying shop (show the agent catching a fake discount: claimed -40%, real -8% vs 30-day median), TEST LAB section (scenario cards: Honest buy, Fake stock, Prompt injection, Declined card, Bad delivery photo + a small live-looking chat preview with tool-call steps; CTA "Open the Test lab"), FAQ (accordion), footer.
- Motion: Lenis smooth scroll; reveals on scroll; at least one signature scroll-driven scene; hover + press feedback on buttons/cards; ALL motion off under prefers-reduced-motion. Animate transform/opacity only.
- Responsive: works at 375px (no horizontal scroll, 44px targets) and 1440px+. Looks crisp at 4K (vector, no bitmap).
- Quality: no purple gradients, no emoji icons, no icon-in-colored-tile cards, no 3 identical cards rows as the main idea, no eyebrow-label-above-every-heading, no lorem. Inline SVG icons with one stroke width (or none).
- Keep it under ~900 lines. When done, take a screenshot at 1440x900 and 390x844 (use `npx playwright screenshot --viewport-size=1440,900 --full-page file://... out.png` or a short node playwright script) into design-demos/shots/<name>-desktop.png and -mobile.png, look at them, fix the 3 worst problems, reshoot.
- Report: file path, screenshot paths, a one-line description of the direction and its trade-off.
