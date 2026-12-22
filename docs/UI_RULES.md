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
- Phone: panel becomes a drawer. Bottom tab bar stays.

## Navbar
- One flat 48px bar on every page: app pages (`body.page-app`), info, auth and landing.
- App rules are at the end of `app-theme.css`. Public rules are in `public-navbar.css`. It is the same block with the body class swapped for `page-info`, `page-auth` and `page-landing`. `base.html` loads it after the page CSS and before `mobile-nav.css`.
- Logged in: app links on the right. The 4 public links (Home, About us, Contact us, FAQ) are in the avatar menu.
- Logged out: the 4 public links stay in the bar. "Log in" is a text button. "Sign up" is the one green button.
- Phone (900px and below): bottom tab bar (Dashboard, Create, Charts, Reports, Boards, Live). Groups and Live board are in the avatar menu with class `nv-phone-only`. That class is hidden on desktop. The active tab has a 2px green top line.
- `navbar.js` asks the browser which menu items are shown. No breakpoint is in the JS. `tools/test_mobile.py` checks this.
- Active link = gray background, not green.

## Colour
- Surfaces are neutral: white panels, light gray canvas (`--st-canvas`).
- Green `#1F9D6E` only for: the one primary button, focus ring, selected state, live status dot.
- No tinted boxes, except the landing card tones below. No gradients. No coloured shadows.
- Hover = light gray background. No tilt, glow, lift or scale.

### Card tones on landing
| Card | Tone |
|---|---|
| Hero window | deep green `#1A362C` |
| Facts strip | soft green `#E6F5EF` |
| Demo controls | soft green. Demo chart stage: white |
| Feature cards (all 19) | white `#FFFFFF`, border `#E3E9E6` (owner choice, do not tone them) |
| Live data card | `#10201A` on a `#1A362C` section |
| Groups mock window | white |
| FAQ item | white. Open item: soft green |
| Final CTA | solid `#1A362C` |
Other tones: soft grey `#F1F4F2`, brand green `#157A56`. Feature tones live in `--t-*` variables in `landing-interactive.css`. To change all cards, change those variables.

## Type
- One family: Inter. It loads once in `base.html` (weights 400 to 800). The footer wordmark (SVG) uses Inter 800.
- Sizes: 12px (hints, status), 13px (UI text, labels, inputs), 15px (panel titles). Marketing pages (landing, auth) may be a little bigger.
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
- Two exceptions on landing: the Groups demo tabs and the chart-type strip.
- No entrance animations on load. Respect `prefers-reduced-motion`.

## Text that users read (ASD-STE100 style)
- Short active sentences. Simple words. One idea per sentence.
- Buttons say what happens: "Save chart", not "Submit".
- Errors say what went wrong and how to fix it. No apology.
- Keep the same name for a thing on every page (it is "Live board", always).
- Spelling: British (Colour, Customise). Sentence case for labels and buttons.
- One button, one name. "Update preview" redraws the chart. "Save chart" or "Save changes" stores it.
- Account words: "Log in", "Sign up", "Log out" (verbs, two words). "login" is one word only as a noun.
- Do not use contractions: "Do not", not "Don't".

## Calculated fields (chart builder)
- Panel block "Calculated fields (optional)", above the X axis. The person picks an operation and values. No formula text.
- A new field shows in the axis dropdowns like a normal column. Filters list real columns only.
- Maximum 5 fields. A field can use an earlier field. Fields are saved in the chart config, not in the dataset.
- Server checks every operation (`charts/calc.py`, no `eval`). Code: `static/js/calc_fields.js`.
- "Change file" (next to "View file") opens the dataset picker again. Hidden when you edit a saved chart.

## Group detail
- 4 tabs: Chat, Shared, People, Settings. A tab with more than one page shows a second row.
  - Shared: Shared charts, Reports, Boards, Live boards, Media.
  - People: Members, Activity, Invite people (admins).
  - Settings: Group details, Danger zone (owner). Admin and owner only.
- Panels keep their `data-panel` names. Links like `#media` and `#danger` still work.
- Files: `group_ui.js`, `group_tabs.css`. The unread badge is on the top Chat tab.

## Forms
- Labels and placeholders live in `accounts/forms.py`. `StyledFormMixin` applies `labels`. Labels are sentence case.

## CSS method
- Do not rewrite old CSS. Append a flat block at the END of the page CSS file, with the same selectors. It wins by order.
- Bump `?v=` on the `<link>` when a cached CSS or JS file changes.
- `mobile-nav.css` uses the prefix `html body[class] ...`. Match it when you override it.
- Edit commands for files: find and replace, or a zip with whole files. Never "change line 50".

## Gotchas
- Landing: `landing_interactive.js` adds the class `lf-in` to the OUTER `.lf-card`. Old `.lf-in` box rules then hit the outer card. Always write `.lf-card > .lf-in` for the inner box. The outer card is a bare wrapper.
- A class that looks unused may be built in code. Do not delete it until you check. Known: `alert-*` (Django message tags), `gr-role-*`, `gr-perm-*`, `notification-*`, `gm-icon-*`.
- `base.css` is the old dark theme. Do not trust unscoped `.btn`, `.card` and `h1` rules in it.

## Tools (folder `tools/`)
- `check_all.ps1`: main checks. Run before each push. It does not list every `test_*.py` file.
- `check.ps1`: runs all `test_*.py` with time per file. `check.ps1 group` runs only matching files.
- `css_audit.py`: read only. Lists unlinked files, dead rules and odd fonts. Writes `css_audit.txt`. Delete that file after.
- `css_prune.py`: removes rules for a fixed list of dead classes (`DEAD` in the script). Use `--dry` first.
- `ui_fonts.py`: changes any old font to Inter. Use `--dry` first.
- Commit before you run a script that edits files. Git is the backup.

## Not done, on purpose
- Landing sections removed earlier: board mock, steps, flow, use cases. Their CSS is kept (`lx-board`, `lx-steps`, `lx-flow`, `lx-trio`, `lx-use`) in case they come back.
- Later: `Ctrl+K` palette, undo and redo in the builders, dark mode.