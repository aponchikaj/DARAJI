---
name: ui-component-libraries
description: Use when choosing or combining React UI component libraries for a new page, section or app (shadcn/ui, Magic UI, Aceternity UI, React Bits, Animate UI, Motion-Primitives, Cult UI, affectUI, Libraries.dev, 21st.dev), when the user asks "which component library should I use", wants animated landing sections, AI chat/agent UI, animated text or backgrounds, to animate existing shadcn components, or to browse a large catalog. Routes to the per-library skill and its verified install command.
---

# UI component libraries router

Pick the library, then load its skill and follow it. Every library below installs **source into your project** through the shadcn CLI (except Libraries.dev, which is npm packages). All namespaces listed are in the shadcn built-in registry index (checked 2026-12-03), so `npx shadcn@latest add @ns/<item>` works without editing `components.json` on shadcn CLI 3+. Run `npx shadcn@latest init` once per project first.

## Comparison

| Library | Best for | Stack | Install | Skill |
| --- | --- | --- | --- | --- |
| shadcn/ui | Base primitives: forms, dialogs, tables, app shell, theming | Tailwind v4, Radix or Base UI | `npx shadcn@latest add <name>` | `anthropic-skills:shadcn` (synced) |
| Magic UI | Light landing polish: marquees, shiny/shimmer buttons, globe, number ticker, bento, grid patterns | Tailwind, motion | `npx shadcn@latest add @magicui/<slug>` | `magic-ui` (official) |
| Aceternity UI | Dramatic hero and marketing effects: beams, aurora, spotlight, 3D cards, scroll showcases | Tailwind v4, motion | `npx shadcn@latest add @aceternity/<slug>` | `aceternity-ui` |
| React Bits | Animated text, WebGL/canvas backgrounds, cursor effects, micro-interactions | JS/TS x CSS/Tailwind; gsap, motion, three, ogl per item | `npx shadcn@latest add @react-bits/<Name>-TS-TW` | `react-bits` |
| Animate UI | Animating existing shadcn/Radix/Base UI/React Aria components, animated icons, motion tokens | motion, `@animate-ui/react` | `npx @animate-ui/cli@latest animate <component\|all>` | `animate-ui` (official) |
| Motion-Primitives | Subtle micro-motion: text effects, animated numbers, morphing dialog, tab highlight, progressive blur | Tailwind, motion, lucide-react | `npx shadcn@latest add @motion-primitives/<slug>` | `motion-primitives` |
| Cult UI | Distinctive, tactile app UI on shadcn tokens: dynamic island, halo controls, texture buttons, mockups, shader heroes | Tailwind v4, shadcn tokens, motion | `npx shadcn@latest add @cult-ui/<name>` | `cult-ui` |
| affectUI | AI product/agent screens: tool calls, approvals, thinking, traces, cost views; no-Tailwind projects | React 19, self-styled single files | `npx shadcn@latest add @affectui/<slug>` | `affect-ui` |
| Libraries.dev | Small AI effects: thinking orbs, bot avatars, border beam, voice glow/ring, liquid metal, image-gen reveal | npm packages, React (some SwiftUI / RN ports) | `npm install <package>` (e.g. `thinking-orbs`) | `libraries-dev` (official) |
| 21st.dev | Browsing/searching 12,000+ community components (including the libraries above) | React + Tailwind, shadcn-compatible | `npx shadcn@latest add "https://21st.dev/r/<user>/<slug>"` or `21st add <user>/<slug>` | `21st-cli-use` (official) |

## Decision guide

1. **Base app UI** (forms, tables, dialogs, settings, dashboards) -> shadcn/ui. Start here for almost every app.
2. **Animate what shadcn already gave you** (dialog, dropdown, tabs, accordion, checks) -> Animate UI codemod, not a new library.
3. **Landing page sections**:
   - restrained polish, social proof, CTAs -> Magic UI
   - one big showpiece hero or scroll story -> Aceternity UI
   - animated headline text or WebGL background -> React Bits
4. **Micro-motion inside product UI** (numbers, text swaps, morphing popovers) -> Motion-Primitives.
5. **Product UI with personality** while staying on shadcn tokens -> Cult UI.
6. **AI chat / agent product**:
   - full components and screens (composer, tool calls, approvals, traces) -> affectUI
   - single effects on top (thinking state, bot avatar, voice visualizer, glowing input) -> Libraries.dev
   - both together is fine: affectUI for structure, Libraries.dev for the one living element.
7. **Nothing fits, or you want options to compare** -> search 21st.dev (it also mirrors Magic UI, Aceternity, Motion-Primitives).

## Rules for mixing

- One motion language per page: pick one primary effects library for a page; do not stack Aceternity beams, Magic UI particles and React Bits backgrounds in one viewport.
- One showpiece effect per viewport. Everything else stays still or subtle.
- Keep shadcn tokens as the single source of color, radius and font; restyle imported components to the tokens, not the other way round.
- Always respect `prefers-reduced-motion`; several libraries leave it to you.
- Never write a library component from memory. Install it, then read the installed file's props.
- Client-only components (`motion`, canvas, WebGL) go in `"use client"` files in Next.js App Router.
- The user's design workflow (CLAUDE.md: impeccable, huashu-design, ux-master, grill-me) still applies; this router only picks building blocks.

## MCP options (not installed; user decides)

- shadcn MCP (covers every `@namespace` in `components.json`): `npx shadcn@latest mcp init --client claude`
- Magic UI MCP: `npx @magicuidesign/cli@latest install claude`
- 21st MCP (API key from https://21st.dev/mcp): `npx @21st-dev/cli@latest init --client claude`
- affectUI MCP: `claude mcp add --transport http affectui https://www.affectui.com/api/mcp`
