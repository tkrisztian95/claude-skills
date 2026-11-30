## Data structure docs

Persisted data shapes (storage keys, TypeScript types, migrations, export
payload) are documented in [docs/data-structure.md](docs/data-structure.md).

**Keep that doc in sync in the same commit** whenever you change any of:

- A storage key (e.g. the `KEYS` const in the storage module).
- A persisted type (the session / plan / record / config shapes).
- A taxonomy or legacy-category mapping.
- A storage migration (any function that rewrites old data on read).
- The export payload shape or its `schemaVersion`.

Rule of thumb: if it affects what is written to or read from persistent storage,
update the doc in the same change.
