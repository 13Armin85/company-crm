# Reference defaults and opening choice inputs

Saved relation defaults use the field's designer option endpoint
(`condition-options/<field-code>/`) for both searching and resolving a saved
selection. This preserves the configured reference scope and does not require the
destination page to be present in the navigation/catalog. It also avoids one
record-detail request per selected reference. Unsaved fields retain the existing
destination-based preview until a persisted field definition is available.

The endpoint continues enforcing designer/field access, title visibility,
workspace scope and the reference policy. Choosing a default does not grant
permission to browse the destination directory. No municipality identifiers,
names or special input codes are embedded in the implementation.

Single-choice schema inputs use the underlying Combobox's `immediate` behavior
to open on focus, including clicking the text area. The arrow and keyboard remain
available; disabled inputs retain their original behavior. The implementation
does not simulate a second click on the arrow.

Verification includes a municipality reference whose destination is absent from
the catalog, searching/resolving through the configured field endpoint, and an
unsaved reference preview. A browser fixture exercises the real settings dialog,
opening with text/arrow, selection, clearing and Escape at 1280, 390 and 320 px,
with light and dark themes. It uses synthetic data, not production credentials.
