---
name: linear
description: "Use when the user wants to create, update, comment on, move, search or look up Linear issues, or work on a Linear issue starts (moves it to the team's started status). To plan and build an issue use `pickup`, which calls this skill. Works through the Linear MCP server tools. Supplies a body structure (What, Why, Acceptance Criteria) because Linear's own templates are not applied to issues made through the API. Examples: \"Create a Linear issue for this\", \"File a ticket for the login bug\", \"Write a card for X\", \"Make a Linear issue for this\", \"Update ENG-123\", \"Move it to In Progress\", \"Comment on the issue\", \"Find the Linear ticket for X\"."
---

# Linear

Read and write Linear issues through the Linear MCP server. Refer to its tools
by short name: `list_issues`, `get_issue`, `save_issue`, `list_comments`,
`save_comment`, `list_issue_labels`, `list_issue_statuses`, `list_teams`. The
prefix in front of the name depends on how the server is installed (for example
`mcp__linear__save_issue`). Use the tool that ends in the short name.

If no Linear tool is available, say so and ask the user to connect the Linear
MCP server. Do not fall back to another tracker.

## Configuration

This skill is org-agnostic. If the repo has a `.claude/linear.md`, read it. It
may hold:

- **Default team**: the team to use when the request does not name one.
- **Routing table**: which team and project an area of work belongs to.
- **Label groups in use**: for example a type group or an area group, and which
  labels each contains.
- **Body template**: only when a team's template differs from the default one
  in this skill.
- **Customer-facing label** (optional): see [Customer-facing note](#customer-facing-note-optional).

A routing table looks like this:

| Area | Team | Project |
| ---- | ---- | ------- |
| `<area name>` | `<team key>` | `<project name>` |

With no file, work out the team for each request from the repo, the branch and
the conversation. Ask when it is unclear. Never guess a team.

## Why this skill supplies a template

Linear's own issue templates are applied by its UI. They are not applied to
issues created through the API or the MCP tools. An issue an agent creates has
no structure unless this skill gives it one. Use the body structure below.

## Choose the action

- Describes new work, or says "file", "create", "write a card" -> **Create**
- Names an identifier (`ENG-123`) with changes -> **Update**
- "Comment" with an identifier -> **Comment**
- "Move", "start", "close" with an identifier -> **Change status**
- "Find", "search", "is there a ticket for" -> **Search**
- Only an identifier -> **View**
- Unclear -> ask what the user wants

## Create an issue

1. **Search first.** Call `list_issues` with a `query` built from the key words
   of the request, in the target team when it is known. If a likely duplicate
   exists, show it and ask whether to use it. Do not create a second one.
2. **Pick the team and project** from `.claude/linear.md`, or ask. Never pick
   a completed project (see [Completed projects](#completed-projects)).
3. **Look up what exists.** Call `list_issue_labels` and `list_issue_statuses`
   for that team. Use only labels, statuses, projects and teams that already
   exist. Never create one unless the user asks.
4. **Draft the issue** with the body structure below.
5. **Show the draft**: title, team, project, labels and body. Write only after
   the user approves (see [Consent](#consent)).
6. **Create it** with `save_issue` (omit `id`). A team is required.
7. **Report** as described in [After writing](#after-writing).

If the same request also starts the work ("file a ticket and fix it", "create
and start"), create the issue in the team's started status with `assignee` set
to `"me"`, and report it in one line (see
[Start work on an issue](#start-work-on-an-issue)). The draft still needs
approval; only the start state needs no extra question.

## Body structure

Write the description in Markdown, for a human reader. Use short sentences and
the same term for the same thing. Use these sections unless
`.claude/linear.md` gives a different template for the team:

```markdown
## What

One or two sentences: the change or the problem.

## Why

The reason it matters, and who it affects.

## Acceptance Criteria

- A behavior someone can check on its own.
- Another behavior someone can check on its own.
```

Rules for acceptance criteria:

- Use bullets. One bullet is one check.
- Each bullet is independently verifiable. A reader can say yes or no to it
  without reading the other bullets.
- Describe the observable result, not the way to build it.

Put long agent detail in a collapsed section at the end: file lists, a plan,
reproduction logs. It must not crowd the part a person reads. A collapsible
section opens with `+++` and its title, and closes with `+++` on its own line:

```markdown
+++ Agent notes

Details for agents go here.

+++
```

## Labels, priority and other fields

- Labels and statuses belong to a team and differ between teams. Look them up
  for the issue's team each time.
- Apply a type label (bug, feature, chore) only when the type is obvious.
  Otherwise leave it off and say so.
- Leave priority, assignee, cycle and estimate unset unless the user gives
  them.
- When you set labels on an existing issue, use `addLabels` and `removeLabels`
  to change single labels. The `labels` field replaces the whole set and drops
  the others.

### Completed projects

Do not add an issue to a completed or canceled project unless the user
explicitly names that project for the issue. A closed project is finished
work: a new issue there reopens it or hides the new work from planning.

- Before you set `project` on a create or an update, read the project's
  status (`get_project`, or the status in `list_projects`).
- If it is completed or canceled, leave `project` empty, or propose an active
  project from the routing table, and ask.
- This also applies to a follow-up issue. Do not copy the project of the
  parent or related issue when that project is completed.
- A routing table entry that points to a completed project is not explicit
  consent. Ask, and say that the table may be out of date.

## Customer-facing note (optional)

Do this only when `.claude/linear.md` defines a customer-facing label. If it
defines none, skip this section entirely.

When a change is visible to customers, also apply that label and add a short
`Impact note` section to the body. Write it from the customer's point of view:
what they can now do, in plain words, with no internal names (no service,
repo or team names).

## Consent

Creating, editing, commenting and changing status are outward actions. Show the
draft first: for a create, the title, team, labels and body; for an edit or a
comment, the exact change. Write only after the user approves.

One exception, which mirrors the `jira` skill: when the user starts work on an
issue, move it to the team's started status and say so in one line. See
[Start work on an issue](#start-work-on-an-issue).

## After writing

Report:

- the identifier (`ENG-123`),
- the URL,
- the labels applied,
- in one line, any judgment call you made (the team, a label, leaving the type
  off), so the user can correct it.

## Other operations

### View

Call `get_issue` with the identifier. It does **not** return the comments. Call
`list_comments` with the issue to read them. Comments may hold decisions the
description lacks.

### Update

Call `save_issue` with `id` and only the fields that change. To change part of
a long description, pass `patch` instead of sending the whole text again. Do
not move the issue into a completed project (see
[Completed projects](#completed-projects)). Show the change and wait for
approval first.

### Comment

Call `save_comment` with the issue and a short Markdown body. Show the comment
and wait for approval first. Do not post a comment only to restate the
description.

### Change status

Call `list_issue_statuses` for the issue's team and use a name from that list.
Do not assume a status exists. Show the move and wait for approval, except for
the start-of-work move below.

### Search

Call `list_issues` with `query` for keywords. Add `team`, `state`, `label`,
`project` or `assignee` to narrow it. Results are paginated: when
`hasNextPage` is true, pass the returned cursor to get the next page before
you say nothing matched.

### Start work on an issue

When the user wants the issue built, use the `pickup` skill if it is installed:
it checks the issue against the code and agrees a plan first, then comes back
here for the move.

<!-- shared:ticket-start -->
- **Move the ticket when work starts.** When work on a ticket begins (a
  branch or worktree for it, its first commit, or its PR), read the ticket's
  current state. If it is still not started (Backlog, Todo, Triage, Open),
  move it to the tracker's started state: In Progress, or In Review when the
  PR is ready for review. Assign it to the user if it has no assignee. For a
  tracker with no states, such as a plain GitHub issue, assigning it is the
  move. Do not ask first; say it in one line: "Moved PROJ-12 to In Progress
  (work started)." Reading first matters: a repo connected to the tracker may
  already have moved it on PR open, and a ticket must never go backwards
  (In Review to In Progress) or skip to Done. Leave it as is when its project
  is read-only or the user said to leave it.
- **File work that starts now in the started state.** A ticket created for
  work that starts in the same request ("file a ticket and fix it") is
  created in progress and assigned to the user, not left in the backlog.
<!-- /shared:ticket-start -->

Once work on the ticket starts in this session (status `no PR`):

<!-- shared:rename-suggest -->
- **Suggest a session name in the fixed format.** Parallel sessions are found
  by name, so after this step the name should say the work, what the session
  does now and how far it got: `<Project> - <TICKET> <task> (<phase>,
  <status>)`, for example `shop-api - ABC-123 fix login redirect
  (self-review, draft PR #42)`. Phase is 1-3 words, usually `planning`,
  `implementing`, `testing`, `debugging`, `self-review`, `fixing review`,
  `fixing CI` or `rebasing`; leave it out once the PR is merged or closed, or
  when the session only waits. Status is one of `no PR`, `draft PR #N`,
  `PR #N in review`, `PR #N merged`, `PR #N closed`; leave the ticket out
  when there is none. A session that goes on after its PR, with a follow-up
  or a second PR, keeps the earlier ones behind the status: `(implementing,
  no PR, after #42)`, then `(self-review, draft PR #45, after #42)`. The
  script may lead the name with a bucket tag such as
  `[work]` or `[personal]`; keep it. If the `rename-suggest` skill is
  installed, build the name with its script (`rename_suggest.py suggest --phase "<phase>" --task
  "<2-5 words>"`) instead of typing it, and run `apply` only when the user
  says yes. Otherwise write the line by hand. Claude cannot run `/rename`:
  end the reply with one line the user can copy, such as "Rename this
  session? `/rename shop-api - ABC-123 fix login redirect (self-review, draft
  PR #42)`". Skip it when the current name already ends with this phase and
  status. Suggest it once per status; do not repeat it when ignored.
<!-- /shared:rename-suggest -->

In Linear, "not started" means a status of type backlog, unstarted or triage.
Read the issue with `get_issue`, then call `list_issue_statuses` for its team
and pick the status of type started (usually named In Progress). Move it with
`save_issue` and set `assignee` to `"me"` when it has none.

A team may have more than one started status. Use the status named In
Progress, or the one named In Review when the PR is ready for review. When
none has the name you need, ask the user.
