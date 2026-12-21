# Issue tracking for artificialanalysis.ai parser

Rules for TASKS.md usage are at the bottom of the file.

## Unverified proposals

## Ordered backlog

- [*] Fix the scraper's first-party host matching: "Alibaba" vs "Alibaba Cloud", "Z AI"
  vs "Zai", "Amazon" vs "Amazon Bedrock" and "Microsoft" vs "Microsoft Azure" fail to
  match, so the cheapest third-party host is picked instead.

- [*] Refresh the curated Frontier/Notable model lists and family colours in
  `intelligence-vs-cost.html` when new releases arrive.
  - Depends on: [5]

## Scheduled

- [*] Task [4] and Kandev task 2feedf9a-4272-4569-aaaa-f7af919e5f3c tried to fix this.
  It now works correctly on Chromium, but the `Models` drop-down doesn't open on
  Firefox. Also, there needs to be a way to select/deselect all models for a provider
  with just one or two clicks. And the set of selected models needs to be present in the
  URL as well, preferably in a condensed value.

## In Progress

- [~] [9] Restore the December daily refresh after the models leaderboard
      dropped its release list
      <!-- hai:{"id":"simple-5089a951-015e-4fc8-a639-40d3a6e5e7c0","createdAt":"2026-12-21T05:45:48.980Z","updatedAt":"2026-12-21T05:45:48.980Z"} -->

- [~] [8] Show the last successful models scrape and elapsed time on the
      intelligence vs cost chart
      <!-- hai:{"id":"simple-56eb64e7-2c78-4114-8dbe-aff8588eb570","createdAt":"2026-12-07T19:52:58.684Z","updatedAt":"2026-12-07T19:52:58.684Z"} -->

## Completed / Accepted

- [x] [7] Restore the November 14 daily refresh after provider rows lost model
      identities.
      <!-- hai:{"id":"simple-24650dd4-1d8d-4022-832a-708466a40b29","createdAt":"2026-11-14T11:41:43.707Z","updatedAt":"2026-11-15T13:21:51.497Z"} -->

- [x] [6] Restore daily model refresh after Artificial Analysis changed its data
      feeds.
      <!-- hai:{"id":"simple-962cb77c-7d58-4f25-b0f9-8163a0e4002c","createdAt":"2026-11-11T04:50:42.316Z","updatedAt":"2026-11-11T15:54:43.519Z"} -->

- [ ] [*] Task [4] tried to condense provider and model drop-downs into a good model
  selection UI. It utterly failed, and we lost
  `docs/tasks/4-provider-model-drop-down.md` as well. Recover it e.g. from session logs.
  We want something similar to Artificial Analysis model selector. This is a demanding
  task, use the most competent model.

- [ ] [1] Add provider and model selectors with clear-all and grouped visibility toggles.

- [ ] [2] Fix the renamed Terminal-Bench v4.0 field that left the chart and table empty.

- [ ] [3] Include more coding benchmarks based on the coding benchmark research.

- [ ] [*] Add Terminal-Bench v4.0 as a selectable benchmark

- [ ] [*] Restore the Coding Pareto graph and table with SciCode

- [ ] [*] Move the Full screen button to the chart top-right, include filters in full-screen
  mode, and use the full window height

- [ ] [*] Adjust max response time using horizontal scrolling on a touchpad

- [ ] [*] In a GitHub workflow, regenerate `models.json` daily and commit any changes to
  `master`

- [ ] [*] Add Pareto chart Y-axis zoom

- [x] [4] Condense provider/model selection into drop-down menus.

- [x] [5] Rebuild the cost vs intelligence chart in the style of slopalytics.com, keeping
  our scraper, speed slider, benchmark selector and API/subscription plans.

[1]: docs/tasks/1-provider-and-model-selectors.md
[2]: docs/tasks/2-terminal-bench-field-parsing.md
[3]: docs/tasks/3-additional-coding-benchmarks.md
[4]: docs/tasks/4-provider-model-drop-down.md
[5]: docs/tasks/5-slopalytics-cost-chart.md
[*]: TASKS.md

---

[6]: docs/tasks/6-restore-daily-model-refresh-after-artificial-analysis-changed-its-data.md

<!-- hai:reserved-numbers:1,2,3,4,5,6,7,8,9 -->

[7]: docs/tasks/7-restore-the-november-14-daily-refresh-after-provider-rows-lost-model-i.md

[8]: docs/tasks/8-show-the-last-successful-models-scrape-and-elapsed-time-on-the-intelli.md

[9]: docs/tasks/9-restore-the-december-daily-refresh-after-the-models-leaderboard-droppe.md

## Rules

Here are the rules for TASKS.md usage:

### Unverified proposals

- Bullets under `## Unverified proposals` are ideas that nobody has reviewed yet. They
  are not candidates for scheduling: a heartbeat never picks from this section. Antti
  reviews a proposal and moves it into `## Ordered backlog`, or deletes it.
- Before adding a proposal, read the whole section. Drop an exact duplicate. Merge a
  similar existing proposal with the new one into a single revision that combines the
  ideas of both.

### Invariant: one heading per issue

At any time, each issue's bullet must be under exactly one `##` heading (for example
`## Ordered backlog` or `## In Progress`). It must never be under two headings at the
same time.

- Before you commit any change to TASKS.md, read the whole file and check that no bullet
  appears under two headings.

### TASKS.md maintenance sessions

- In `## Completed / Accepted`, `- [ ] [N] summary` or `- [ ] [*] summary`
  means completed work awaiting user acceptance. `- [x] [N] summary` or
  `- [x] [*] summary` means the user has accepted it. Only user acceptance
  changes `[ ]` to `[x]`; completion, tests and deployment do not.
- Move newly completed issues into `## Completed / Accepted` with `[ ]`.
- During the next maintenance run, remove only `[x]` issues from this section,
  plus their unused description files and reference-style links. Keep `[ ]`
  issues and any files or links still referenced by another issue.
- Each issue must retain either
    - a numbered reference-style link (e.g. `[1]`) to a description file, or
    - `[*]` to indicate no description file is needed for a simple task.
- Link references are listed between `## Completed / Accepted` and `## Rules`.
- Keep simple tasks inline with `[*]`. Extract long descriptions into
  `docs/tasks/N-issue-description.md`, preserving requirements, rationale, examples, and
  acceptance criteria; leave a concise summary and `[N]` link here.
- Reuse an existing task number and description file when available. For a new
  description, choose the next unused positive integer after the highest existing task
  number. Match the reference label to the filename prefix, and check both this tracker
  and `docs/tasks/` before assigning it.
- Verify status changes against repository history and available task-workflow evidence
  before moving issues.
- Any completed tasks which haven't yet been moved from `## In Progress` to
  `## Completed / Accepted` should be moved there.
- Any in progress tasks which haven't yet been moved from `## Ordered backlog` or
  `## Scheduled` to `## In Progress` should be moved there.
- Ensure there are no duplicate sections, and that they are in the correct order:
  `## Unverified proposals` -> `## Ordered backlog` -> `## Scheduled` ->
  `## In Progress` -> `## Completed / Accepted` -> `## Rules`.

### Modifying issues

- Ensure dependencies between issues are correctly updated.
- State dependencies using
    - indented `- Depends on: [N]` bullets in TASKS.md, and
    - YAML frontmatter in description files.
- Ensure backlog order respects dependencies.
- When you move an issue, preserve its identifier, text and line wrapping.
  Change only the status checkbox when completion or user acceptance requires it.
  This keeps moves identifiable in Git and reduces avoidable conflicts.

### Workflow for new issue completion

1. Choose issue and schedule work (typically by a heartbeat)

- Pick the first backlog issue with no dependency to any uncompleted issue.
- Move it under `## Scheduled` in `TASKS.md` and remove it from `## Ordered backlog` in
  the `master` branch and commit.

2. Work on the issue (typically by a task workflow)

- Rebase the worktree feature branch on `master` before moving the issue, and keep it
  rebased afterwards.
- Move the issue under `## In Progress` in `TASKS.md` in the worktree branch, ensure
  it's not in `## Ordered backlog`, and commit.
- Create or update, review and refine a plan in docs/tasks/<N-issue-description>.md in
  `master` if more description is needed than nicely fits in a bullet point. If you
  created a plan document, link to it using a new `[N]` reference-style link.
- Commit the description file (if any) in `master`.
- Implement the plan, and lint, test, review and refine the implementation in the
  worktree feature branch.

3. Merge and deploy (typically by last steps of a task workflow)

- Merge the rebased branch on `master`, and remove the worktree and branch.
- Move the issue from `## In Progress` to `## Completed / Accepted` in TASKS.md with `[ ]`,
  pending user acceptance, and commit.
- Do any deployment steps if defined in the general development workflow.

When TASKS.md conflicts during a rebase or merge:

- Use `master`'s version of every section as the base.
- Apply again only the move of your own issue.
- Never restore, add again or re-word another issue's bullet from your side of the
  conflict.
- After resolving the conflict, read the whole file and ensure that each bullet is under
  exactly one `##` heading.
