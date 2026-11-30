## Accessible component library

Use an accessible primitives library for interactive components. Do not use bare
native controls (`<select>`, `<dialog>`) or hand-roll dropdown/modal/focus logic.

- **Radix UI** — install primitives as needed: `npm install @radix-ui/react-<primitive>`.
  Full list: [radix-ui.com/primitives](https://www.radix-ui.com/primitives).
- **shadcn/ui** (Radix + Tailwind) — add components via the shadcn CLI / MCP and
  restyle in place.

Pick one and stay consistent. Keyboard navigation, focus management, and ARIA
must work out of the box — that's the reason for the library.
