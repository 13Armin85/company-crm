# Dropdown placement and intelligent-search widget

## Placement

CRM option controls use Headless UI anchoring and portals. Opening a control does
not lock the document scrollbar. Explicit viewport padding keeps the floating
panel clear of screen edges, including narrow and short landscape viewports.

`useStableOptionsPanel` reserves an option viewport when its DOM node mounts.
Searching, asynchronous responses and empty/error states update its contents
without changing the reserved height. Headless UI still follows the trigger and
limits available space during scrolling and resizing; CSS provides internal
scrolling and a stable scrollbar gutter. The hook installs no resize observers,
event listeners or state updates.

Shared single-choice, multiple-choice, member and schema controls use this
behavior, as does the table-tab picker. Contained option lists and inline table
settings retain their normal document layout. Selected chips appear below the
multiple-choice trigger so selecting a value cannot push an open trigger down.
The Persian calendar reserves six week rows so month changes retain its size.
Action menus retain content-based height and use explicit viewport padding.

Searchable single-choice controls open through Headless UI's `immediate` option,
without synthesizing a click on the arrow button. The active CRM menus were
audited; unrelated legacy dropdown components were not changed.

## Widget

The intelligent-search dashboard widget separates its toolbar, scrollable
conversation and fixed composer. It provides personal starter questions, compact
answer metrics, a single link to the full page and a new-conversation action.
Starting a new conversation aborts the active request and clears its context.
Existing assistant access rules, queries and answer rendering are preserved.

## Verification

- Type checking, formatting and lint passed for the changed code.
- Seven existing frontend suites passed (82 tests); the assistant suite then
  passed with two additional starter/pending accessibility cases (19 tests).
- An Edge browser fixture using the real shared controls passed at 1280×900,
  390×844, 320×568 and 844×390 in light and dark themes. Checks covered placement
  bounds and geometry during search, empty results, asynchronous loading and
  errors, member selection, multiple selection, tab search and calendar changes.
- Widget browser checks covered suggestion submission, pending feedback, answer
  rendering, clearing the composer and starting a new conversation. No uncaught
  browser errors or horizontal document overflow occurred in those scenarios.

Browser fixtures used synthetic responses, not live user records. This is shared
control coverage, not a claim that every screen and possible interaction was
exercised.
