# SonarCloud / SonarQube config for this repo

The `sonar-list`, `sonar-fix`, and `sonar-fix-pr` skills read this file to map
Sonar project keys to local paths, so they don't have to ask every time.

- **Organization**: `your-org`   (or export `$SONAR_ORG` instead of writing it here)
- **Host**: `https://sonarcloud.io`   (a SonarQube Server URL for self-hosted)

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
otherwise off-limits) so the skills skip them:

- `path/to/generated/`

## Notes

- The project key is the full Sonar key (often `<org>_<repo>` or
  `<org>_<repo>-<pkg>`), **not** the repo name. Find it in the project's Sonar URL
  or via `sonar list projects -o your-org`.
- Auth is per-machine via the keychain: `sonar auth login -s <host> -o your-org`.
  Never put a token in this file.
