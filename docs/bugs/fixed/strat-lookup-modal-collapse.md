# Fixed bug: STRAT lookup modal collapsed into a thin strip

## Symptoms

Clicking the top-right `Review STRAT` action showed only the ticket field in a
thin, nearly full-width strip. The modal title, description, and actions were
not rendered.

## Cause

PatternFly 6's `Modal` uses composed `ModalHeader`, `ModalBody`, and
`ModalFooter` children. The implementation passed legacy `title` and `actions`
props, which were forwarded as inert DOM attributes. Its default width also
filled the viewport for this layout.

## Fix

Use the PatternFly 6 modal composition, add an explicit accessible title and
description, and constrain the lookup dialog to `min(640px, calc(100vw - 32px))`.

## Verification

- Playwright at 1440x1000: dialog text includes the title, description, ticket
  input, `Open STRAT`, and `Cancel`; rendered bounds are 640x251px and centered.
- Screenshot: `/tmp/strat-review-modal-fixed.png`
- `npm run build` from `src/frontend`: passed.
