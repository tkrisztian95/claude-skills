# The input-validation lens

Every user-editable field is a contract between what the UI accepts, what the
backend stores, and what the user is told. This lens checks each **added or
changed** field in the diff, not the whole form. Have the agent:

1. **List the fields.** Native inputs and their attributes (`required`,
   `maxLength`, `minLength`, `pattern`, `min`, `max`, `step`, `type`), component
   props, and the schema that validates them (zod, yup, valibot, Joi,
   react-hook-form rules, Formik, class-validator, Angular validators, server DTOs).
2. **Check each field against these rules.** Report only the rules that apply to
   the field's type and meaning.
   - **Required and empty** — empty string, whitespace only, `null` after clear.
     Trim before the required check unless whitespace is meaningful.
   - **Length** — a max length on every free-text field; a min length where it has
     meaning. The UI limit matches the backend or DB column limit. If the DB column
     is `varchar(255)` and the UI allows 1000, that is a finding. Count what the
     backend counts: characters, bytes, or UTF-16 units. Emoji differ.
   - **Format / regex** — email, URL, phone, slug, IDs, dates. Check that the regex
     is anchored (`^…$`) and free of catastrophic backtracking (ReDoS). Check that
     it does not reject valid input such as `+` in emails, non-ASCII names, or IDN
     domains. Prefer a vetted validator over a hand-rolled regex.
   - **Numbers and ranges** — min, max, integer vs. decimal, negative, `NaN`,
     empty-to-`0` coercion, locale decimal separators, `step` mismatch.
   - **Contradictions and cross-field rules** — start ≤ end, min ≤ max, confirm
     field equals the original, mutually exclusive options, a field required only
     when another field has a given value, and a value that conflicts with
     existing data (duplicate name, overlapping range). Check that a rule fires
     again when the *other* field changes.
   - **Enumerations** — a select or radio value is checked against the allowed set
     on the server too, not only through the UI options.
   - **Normalization** — trim, case-fold, and Unicode-normalize where the value is
     compared or must be unique. Strip invisible characters from identifiers.
   - **Files** — type checked by content as well as extension, a size limit, a
     count limit.
   - **Server-side mirror** — client-side validation is UX, not security. If the
     backend handler is in the diff or in the repo, confirm it enforces the same
     rules. Missing server enforcement on a field that crosses a trust boundary is
     **Blocking** and also belongs to the security lens. Report it once.
   - **Feedback and accessibility** — the error text is visible and specific, it
     is linked with `aria-describedby`, the field sets `aria-invalid`, and the
     error appears at a sensible time (on blur or submit, not on every keystroke
     of the first entry). Submit is blocked or the errors are shown when the form
     is invalid. Pasted and IME-composed input is validated too.
3. **Check the tests.** For each rule, look for a test at the boundary: max, max
   + 1, empty, and the invalid cross-field pair. A missing boundary test goes to
   **Open questions / coverage**.

Severity: a missing server-side check on a trust boundary, or a UI limit above the
storage limit (data loss or a 500), is **Blocking**. A missing length, format,
range, or cross-field rule is **Should fix**. Error-message wording is a **Nit**.
Return one finding per field per missing rule, e.g. `Should fix |
src/settings/ProfileForm.tsx:58 | displayName has no max length; the users.name
column is varchar(100) | add max(100) to the zod schema and maxLength to the
input`.
