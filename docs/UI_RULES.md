# Fluxion UI rules

Goal: calm, professional tools. Think Figma, Notion, Photoshop. Not a template.
Follow these rules on every page. Change a rule here first, then in code.

## Where things live
- Workspace pages (Create Chart, Live Chart, Live Board, Create Report, Create Board): extend `studio_base.html`. Styles: `static/css/studio.css`, scoped under `body.page-studio`.
- Other pages: extend `base.html`. Styles: `app-theme.css` (`body.page-app`) or `landing.css` (`body.page-landing`).
- Always scope page CSS with a `body.page-*` class. Load `studio.css` LAST.

## Layout of a workspace page
- Slim bar on top (44px): logo menu, page name, status, actions, user menu.
- Page actions live in the bar (`studio_actions` block). Keep the same element ids when you move a button.
- Under the bar: left panel (about 280px), canvas on the right. No footer.
- Panel: one scroll area, made of folding sections. A closed section shows a one-line summary. Section titles have no numbers.
- Run and save buttons (Start stream, Update preview, Save chart) live in the top bar, never at the bottom of a long panel.
- Builder pages (Create Report, Create Board): same shell. Settings panel on the left, chart picker (cards, with search) on the right. Save and Cancel in the bar.
- Main navbar (all other logged-in app pages): 48px, white, 1px bottom border, 8 links (Dashboard, Create chart, My charts, Reports, Boards, Groups, Live charts, Live board). Active link = gray background, not green. Home, About us, Contact us and FAQ live in the avatar menu.
- Phone: panel becomes a drawer. Bottom tab bar stays.

## Colour
- Surfaces are neutral: white panels, light gray canvas (`--st-canvas`).
- Green `#1F9D6E` only for: the one primary button, focus ring, selected state, live status dot.
- No green tinted boxes. No gradients. No colored shadows.
- Hover = light gray background. Never lift or scale.

## Type
- One family: Inter. Sizes: 12px (hints, status), 13px (UI text, labels, inputs), 15px (panel titles).
- Labels: sentence case, 12px, gray. No ALL CAPS. No letter spacing.
- No big page titles inside workspace pages. The bar shows the page name.

## Shape and spacing
- Spacing steps: 4, 8, 12, 16, 24.
- Radius: 6px for controls, 8px for menus and cards.
- 1px borders (`--st-line`). No shadows, except menus and popovers.
- Controls are 28px (buttons) or 30px (inputs, menu rows) high.

## Components
- Section in a panel: title row that folds open and closed (`.ls-head`, `.ls-summary`, `.ls-body`). Closed row shows a one-line summary.
- "About this chart" note: small gray box inside the Chart section. Shared style `.chart-guide` in `studio.css`.
- Rare options go in a fold inside the section (`<details class="ls-more">`). Basic fields stay visible.
- Elements that use the `hidden` attribute stay hidden. `studio.css` forces this, so no component rule can undo it.
- Numbers on sections (1, 2, 3) only when the order really matters.
- Empty state: one short line plus one action.
- Icons: 16px line icons, `stroke-width` 1.8.

## Motion
- Only motion that answers a click (menu opens, section folds). 120ms or less.
- No entrance animations on load. Respect `prefers-reduced-motion`.

## Text that users read (ASD-STE100 style)
- Short active sentences. Simple words. One idea per sentence.
- Buttons say what happens: "Save chart", not "Submit".
- Errors say what went wrong and how to fix it. No apology.
- Keep the same name for a thing on every page (it is "Live board", always).
- Spelling: British (Colour, Customise). Sentence case for labels and buttons.
- One button, one name. "Update preview" redraws the chart. "Save chart" or "Save changes" stores it.
