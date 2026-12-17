# Probe levels: code, harness or local server

A probe must run where the problem would show. A unit test that passes says
nothing about a redirect loop, a broken layout or a missing header. This file
says how to pick the level for a claim, what the repo must offer, and how to run
the app locally without touching anything shared.

## The three levels

| Level | What runs | Examples |
| ----- | --------- | -------- |
| `code` | one function or module, called directly | a unit test, a small script |
| `harness` | several real parts together, through a setup the repo already has | an integration or end-to-end suite (Playwright, Cypress), an in-process HTTP client, Storybook, an emulator, a built CLI run on a fixture, a plugin or add-in loaded into its host |
| `server` | the app itself, started locally | the dev server plus `curl`, or a browser on `localhost` |

## Pick the level

Three things decide it, in this order.

**1. Where would the problem show?** Pick the lowest level at which the claimed
symptom is visible.

| The claim is about | Level |
| ------------------ | ----- |
| a return value, a parser, a calculation, a missing guard, a type | `code` |
| a query, a migration, a transaction, a job or queue handler | `harness`, on a local or throwaway database |
| a route's status, headers, cookies, redirects, middleware order, auth on an endpoint, CORS | `harness` if the repo has an in-process client that goes through the real middleware, else `server` |
| what the user sees or does: layout, focus, form validation, navigation, hydration, a console error | `harness` if the end-to-end suite or a story covers the page, else `server` with a browser |
| start-up, config, env defaults, the build output, a bundled asset | `server`, or the real build command |
| a CLI's flags, output or exit code | `harness`: run the built command on a fixture |
| a race or a timing problem between requests | `server` or `harness` with parallel requests |

**2. What can the repo run?** Look for the setup once, before you ask the user,
and read it at `$head`: `AGENTS.md`, `CLAUDE.md`, the README and
`CONTRIBUTING.md` (how to run it locally), `package.json` scripts, `Makefile`,
`justfile` or `Taskfile`, `docker-compose*.yml`, `.devcontainer/`,
`playwright.config.*`, `cypress.config.*`, `.storybook/`, and the CI workflow
(how CI starts the app for its own tests). Prefer a harness the repo already has
over a server you start by hand. Never add a new test framework to the project
to get a probe.

**3. Is it safe to start here?** Start the app only when everything it connects
to is local, a stub or a throwaway container. Check the default config and
`.env.example`, never the real `.env`. If the app needs a shared database, a
real credential, a paid API or a device, don't start it: use the next lower
level that still shows the symptom, or return `UNSURE`.

No runnable setup, a docs-only PR, or a claim that `code` settles: stay at
`code`. Starting a server to check a pure function only costs time.

## When the level can't run

Say which level was needed, what you tried and why it did not start. Then use
the next lower level, with one limit:

- a lower-level probe that shows the problem directly still counts as `PROVEN`;
- a lower-level probe that stays green does **not** disprove the claim. The
  problem could sit in the part that did not run. The verdict is `UNSURE`.

An app that fails to start is not a red probe either, unless the claim is that
it fails to start. Check base: an app that does not start there has a setup
problem, not a problem from this PR.

## Run setup

Write what you found as a short block. It goes to every verifier that needs
`harness` or `server`:

```
Run setup (from <file:line>, read at <head>):
install: <command>
start: <command>           port: <how to set it>
ready when: <URL that answers, or log line>
data: <in-memory | seed command | throwaway container>
harness: <command for one test, or none>
must stay off: <services it would call that are not local>
```

Write `unknown` for a line you could not find. Never invent a command.
