# SonarCloud / SonarQube config for this repo

The `sonar-gate` skill reads this file to map Sonar project keys to local
paths, so it doesn't have to ask every time.

- **Organization**: `your-org`   (for reference; the CLI uses the org from `sonar auth login` or `$SONARQUBE_CLI_ORG`)
- **Server**: `https://sonarcloud.io`   (a SonarQube Server URL for self-hosted; the CLI uses its login or `$SONARQUBE_CLI_SERVER`)

## Projects

One row per analysed project. A single-project repo has one row with `.` as the
path; a monorepo lists one row per package that Sonar analyses.

| Project key                | Local path          |
| -------------------------- | ------------------- |
| `your-org_repo`            | `.`                 |

Monorepo example:

| Project key                | Local path          |
| -------------------------- | ------------------- |
| `your-org_repo-frontend`   | `packages/frontend` |
| `your-org_repo-backend`    | `packages/backend`  |

## Excluded / generated paths

Don't edit generated code. List paths excluded in `sonar-project.properties` (or
otherwise off-limits) so the skill skips them:

- `path/to/generated/`

## Notes

- The project key is the full Sonar key (often `<org>_<repo>` or
  `<org>_<repo>-<pkg>`), **not** the repo name. Find it in the project's Sonar URL
  or via `sonar list projects --format table`.
- Auth is per-machine: run `sonar auth login -s <server> -o your-org` in a
  terminal (browser flow), or export `SONARQUBE_CLI_TOKEN` (a user token) with
  `SONARQUBE_CLI_ORG` / `SONARQUBE_CLI_SERVER`. Never put a token in this file.
