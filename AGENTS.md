# BlogPy Project Ground Rules

## 1. CSS & Precompiled Tailwind
- `static/css/tailwind.css` is precompiled and is NOT rebuilt automatically on template edits.
- Never rely on uncompiled Tailwind utility classes (such as `py-1.5`, `gap-2.5`, `gap-5`, `p-0`, `pl-10`, `top-20`, `line-clamp-3`, `shrink-0`, `sm:grid-cols-2`, or `rounded-full` on buttons) for layout-critical spacing, padding, clamping, or sticky positioning.
- Always add explicit component classes in `static/css/styles.css` for new UI components.
- Any custom class in `static/css/styles.css` that sets `display: flex` / `inline-flex` / `grid` / `block` overrides Tailwind's `.hidden`; always pair it with `.<class>.hidden { display: none; }` when toggled with `.hidden`.

## 2. Theme Tokens & Light/Dark Contrast
- Every UI change must work cleanly in **both dark mode and light mode** using existing CSS tokens (`--color-surface`, `--color-surface-container-high`, `--color-on-surface`, `--color-on-surface-variant`, `--color-outline-variant`).
- Never use `#F5A500` as text on light backgrounds; use `var(--color-accent-ink)` (`#b45309` in light mode, `#F5A500` in dark mode) for amber text, links, flairs, and icons.
- Pair `#F5A500` solid fills with `#392700` / `#402b00` dark text.
- On Home (`/` inside `.dispatches-section`), cards must use `background-color: var(--color-background)` (crisp white in light mode, `#0a0a0b` in dark mode) inside the same section container rather than creating a separate `--color-surface-container-high` band.
- Align multi-card Bento columns flush at the bottom using `h-full` on the stacked column and `flex-1` on its cards, and include post subtitles + metadata footers on Home summary cards.

## 3. Buttons, Inputs & Controls
- Keep secondary actions (`Reply`, `Pin`, `Lock`, `Delete`, `Mark as Answer`) as minimal text links (`.community-action-link`), not boxed buttons.
- Use `.x-btn-pill`, `.x-btn-follow`, `.posts-feed-pill`, and `.x-input-clean` for consistent pill buttons and flush-left borderless inputs.
- Give native `<select>` elements at least `2.1rem` right padding so the dropdown arrow never overlaps option text.

## 4. Community, Series & Author Conventions
- Display **only `@username`** (never both full `name` and `@username`) in Community feed rows, threads, and replies.
- On Community thread pages, place the author header (`avatar`, `@username`, date) at the **top** above the title, wrap only the post body text in `.community-body-box`, and render text via `| community_format` (never nest `<a>` inside `<a>`).
- Keep Series navigation (`Part X of Y` + Previous/Next Part) on `/post/<slug>` with a `Series · Part X` badge on post cards; do not add a standalone `/series` page or navbar link.

## 5. Performance & Verification
- Avoid N+1 queries (`selectinload` or batched `IN (...)` + `GROUP BY`).
- Keep initial page loads (`/`, `/profile`) lean by deferring secondary tabs and non-critical feeds to `/api/...` endpoints on demand.
- Keep notifications lazy-loaded via `/api/notifications` (no per-request `COUNT(*)` in `main.py`), return only unread items, and clear both the numbered badge and dropdown list on Mark all read.
- Verify UI changes in the live browser (cache bypassed) across both dark mode and light mode.
