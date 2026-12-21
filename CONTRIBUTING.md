# Contributing

Thank you for your interest in contributing! We need volunteer contributors like you to help grow this project.

You can find us at https://trafficmonitor.zulipchat.com/ for discussions, questions, and immediate community-based assistance. 

Important resources:
- Use GitHub Issues to [report bugs](https://github.com/glossyio/traffic-monitor/issues/new?template=bug_report.md) and make [feature requests](https://github.com/glossyio/traffic-monitor/issues/new?template=feature_request.md).
- Use [GitHub Discussions](https://github.com/glossyio/traffic-monitor/discussions/new/choose) to ask questions, get support, and share ideas.
- [Traffic Monitor Zulip Chat](https://trafficmonitor.zulipchat.com/) to connect with other contributors and chat for community support.
- Report security problems privately, never in a public issue: see [SECURITY.md](SECURITY.md).

## How we track work

Every issue has a **Type**:

- **Bug:** something doesn't work the way the docs say it should.
- **Feature:** a change with a direction chosen.
- **Task:** a ready-to-build piece of a larger feature, or docs, tests, and cleanup.

Two fields say where an issue came from and what it costs to leave:

| Field | Value | Meaning |
|---|---|---|
| Source | Community | A contributor, user, or customer raised it, even when a maintainer wrote it up |
| | Maintainer | From a maintainer's own use, testing, or plans |
| | Dev follow-up | Seen while building, testing, or reviewing another change, and left out of that pull request |
| | AI suggestion | Raised by an AI assistant from reading code or docs; nobody has seen it happen yet. It changes to Dev follow-up once someone does |
| Impact (bugs only) | High | Wrong or lost data, a security or privacy exposure, or a device that can't be used |
| | Medium | Something fails or misleads, and there's a way around it |
| | Low | Cosmetic, rare, or seen only in development |

A problem that gives someone a way in is reported privately first; see [SECURITY.md](SECURITY.md).

`area:` labels say which part of the product an issue is about, and `security` and `privacy` mark hardening and privacy work. A feature built over several pull requests is a parent issue with a sub-issue for each piece. The one open milestone holds what must be in the next release.

Ideas with no design yet go to [Discussions → Ideas](https://github.com/glossyio/traffic-monitor/discussions/categories/ideas), not issues. An idea isn't a commitment; when one is picked up, it becomes an issue and the discussion links to it.

What's open to take:

- Issues labeled `help wanted` or `good first issue` are open to anyone. Comment that you're working on one.
- Small fixes, such as typos and broken links, are welcome any time, with or without an issue.
- For anything else, comment on the issue first, so we can agree on the approach before you build it.
- An issue assigned to someone is taken. Many open issues are the maintainers' own reminders for work in progress.

## Testing

Most of the project is tested by installing it on a Raspberry Pi. The database schema, the installer's templates and tasks, and the control app (`tm-control`) have automated tests that run on any machine with Python 3.12 or newer. Every pull request runs them on GitHub, along with the control app's web page tests and a check that the pull request doesn't add a dependency with a known high or critical vulnerability. You can run the same tests yourself before you push. Set up the dev environment once, from the repo root:

    python3 -m venv .venv
    .venv/bin/pip install --require-hashes -r tm-control/backend/requirements.lock
    .venv/bin/pip install -r script/requirements-dev

The first `pip` line installs the control app's packages at the exact versions a device runs. The second adds Ansible and the test tools. Run both again when `tm-control/backend/requirements.lock`, `script/requirements`, or `script/requirements-dev` changes. If the environment holds another version of one of the control app's packages, a test fails, names the package, and gives the command to run.

Then run the tests:

    .venv/bin/python -m pytest container/node-red-tm/schema/tests script/tests tm-control/backend/tests

Some tests need a tool your machine may not have, such as Podman, Node.js, or git, and skip without it; `pytest -rs` lists the skips and why. On GitHub the same tests fail instead, so a check that didn't run can't pass there unnoticed. To run them that way yourself, set `TM_TESTS_REQUIRE_TOOLS=1`.

The control app's web pages have their own tests, run with npm; see [tm-control/ui/README.md](tm-control/ui/README.md).

Add new development tools to `script/requirements-dev` so everyone uses the same environment. When you add or change a package in `tm-control/backend/requirements.txt` or `script/requirements`, or in Node-RED's `package.json`, remake its lock in the same pull request; [Pinned versions](docs/development/dev-environment.md#pinned-versions) says how. After you remake the control app's lock, install it into your environment with the first `pip` line above; after a change to `script/requirements`, run the second. Help us extend testing to the rest of the project!

To deploy to a bench Pi from your dev machine and keep a log of what you tested on it, see [script/devpi/README.md](script/devpi/README.md).

## Submitting changes

Please send a [GitHub Pull Request to this repo](https://github.com/glossyio/traffic-monitor/compare/dev...bugfix/yourfix) to the `dev` branch with a clear list of what you have done (read more about [pull requests](http://help.github.com/pull-requests/)). Please follow our coding conventions (below) and make sure all of your commits are atomic (one feature per commit), or we will squash commits.

If your change affects something the docs describe, such as installing, setup, configuration, the dashboards, or the data, update those pages in [`docs/`](docs/) in the same pull request. Each release publishes its own copy of the docs at [docs.trafficmonitor.ai](https://docs.trafficmonitor.ai/), so docs sent in a later pull request can miss the release they describe. [Writing docs](docs/development/contributing.md#writing-docs) covers the style rules and how to preview your changes and check the build.

Always write a clear log message for your commits. One-line messages are fine for small changes, but bigger changes should look like this:

    $ git commit -m "A brief summary of the commit
    > 
    > A paragraph describing what changed and its impact."

## Use of AI tools

The Traffic Monitor is built and maintained by people. You may use AI coding assistants, such as Claude Code or GitHub Copilot, to draft, review, or explain code and documentation, but a person reviews, tests, and owns every change:

- **Give your tool the rules.** They are in [AGENTS.md](AGENTS.md). Most coding tools read it by themselves; attach or paste it if yours doesn't, such as a chat window. Reading it doesn't mean the tool followed it, so check.
- **You own what you submit.** Read, understand, and test every AI-drafted line before you commit it, and be ready to explain any change in review as if you had written it yourself. We appreciate your contributions and ask questions because we are interested and care about the work, not to question your integrity or purpose.
- **Protect privacy when sharing device data.** Our privacy-by-design promise covers how we build the software, too:
  - Never share images, video clips, or license plate reads.
  - `tmdb.sqlite` is [de-identified](docs/data-and-payloads/data-overview.md#privacy) with default settings (its location is rounded to about 1 km), so you may use it with AI tools if the device operator explicitly consents. If plate recognition was ever enabled, the database holds plate numbers and is no longer de-identified, so don't share it.
  - Use placeholders for secrets; AI tools never need real passwords, API keys, or tokens. That covers everything in `.env` files, the secrets in `/etc/traffic-monitor/secrets/`, and any that turn up in logs.
  - Blank or round the `deployment` latitude, longitude, and heading in `config.yml` before you share it, because they give the device's location. The `deployment` table in `tmdb.sqlite` holds them rounded (two decimal places, about 1 km, by default), but the copy of the database that an upgrade leaves in `db/backup/` can hold exact ones.
- **Respect the license.** Contributions are licensed under GPL-3.0. Don't submit AI output that copies third-party code you can't license that way. We understand this is ironic considering how LLMs have been trained, but we want to state it for best effort.
- **Keep AI markers out of the code.** Skip "generated by AI" comments; the commit history is the record (see below).
- **Label AI-assisted commits** with the trailers below, and tick the AI-assistance box in the pull request template. A commit without an `Assisted-by` trailer is your statement that no AI tool drafted or reviewed it.

End the commit message with these trailers, filled in for your tool:

    Assisted-by: Claude Code 2.1.287 (CLI)
    AI-Model: Claude Opus 5.5 (claude-opus-5-5)
    AI-Effort: max
    AI-Role: drafted

- `Assisted-by`: the tool, its version, and the interface you used (CLI, VS Code, JetBrains, desktop app, or web).
- `AI-Model`: the model's name and ID.
- `AI-Effort`: the effort or reasoning setting, if your tool has one; otherwise leave the line out.
- `AI-Role`: `drafted` if the commit contains AI-written content, or `review only` if the AI only reviewed or advised.

In Claude Code, `claude --version` prints the version and `/model` shows the model and effort level. Keep `Co-authored-by` for human co-authors. To list the AI-assisted changes to a file, run `git log --grep='^Assisted-by:' -- <path>`.

Maintainers: when squash-merging, keep these trailers at the end of the final commit message.

## Coding conventions
See our current code to help you get the hang of it:
- Indent with 4 spaces
- This is open source software. Consider the people who will read your code, and make it look nice for them.
- We use Linux line endings (see [GitHub Docs - About line endings](https://docs.github.com/en/get-started/getting-started-with-git/configuring-git-to-handle-line-endings))

## Branching strategy / git workflow
Contributors submit PRs against `dev`. 

When a user performs a `git clone`, it will pull down the `main` branch, which shall be tied to the latest stable release. We still recommend you use tagged releases for production deployments.

![Git flow branching strategy diagram](static/img/gitflow-trans-dark.drawio.png)

### Releasing

Maintainers: a release is more than a tag. A device that updates from the Software update page installs what these steps leave on `main` (Stable) and on `dev` (Development), so do them in order. [Who decides what a device installs](https://github.com/glossyio/traffic-monitor/blob/dev/docs/development/software-update.md#who-decides-what-a-device-installs) lists the rules that protect those branches.

1. **Can the page install this release?** An update skips the time zone, the Wi-Fi tasks, the detector driver installs, and package downloads at the switch (see "What the switch does" in [the update's contributor page](https://github.com/glossyio/traffic-monitor/blob/dev/docs/development/software-update.md#what-the-switch-does)). A release that needs one of those on a device that is already installed says so under "Before you update" in its notes and links [the installer's page](https://docs.trafficmonitor.ai/latest/build-your-own-device-diy/update-with-the-installer/), or leaves `1` out of `contracts` in `script/update.json`. A device that tries a release without contract 1 ends the run as `needs_manual_update`, and its page says to use the installer.
2. **Make the release commit through a pull request to `dev`.** Take `-dev` off the version in both places that hold it: `tmsetup_tm_version` in `script/ansible/roles/tmsetup/vars/main.yml` and `tm_version` in `script/update.json` (a test fails when they differ). Wait for the checks. A device refuses a Stable release whose tree's version isn't its tag's, so a version that still ends in `-dev` can't be installed.
3. **Move `main` forward** with `git fetch origin && git push origin origin/dev:main`. GitHub marks the release PR as merged when the push lands. Don't use the PR's merge button: every merge method adds a commit to `main` that `dev` doesn't have, which also keeps the release tag out of `dev`'s history. A device installs a Stable release only when its commit is on `main`.
4. **Tag that commit** `v` plus exactly the version (`v0.8.1` for `0.8.1`: three numbers, nothing after them), and push the tag. A device refuses a release whose tag doesn't name the commit it was offered or whose version isn't its tag's, and the page's check refuses a latest release whose tag isn't `v` and three numbers. The tag also publishes the docs' copy for that version.
5. **Publish the GitHub release** for the tag, with notes from [`.github/release-notes-template.md`](.github/release-notes-template.md): published, not a draft, not a pre-release, and set as the latest release. The latest release is what a device on Stable is offered. Do this after steps 3 and 4, because a device that is offered a release whose tag isn't on `main` yet refuses it.
6. **Write the notes for every device that checks.** Keep the template's three headings, in order. Use text, lists, bold, code, and links only: a device shows an image, an HTML tag, or a table as the text it was typed as, and a screenshot pasted into GitHub's editor becomes an `<img>` tag, so link a docs page that has the picture instead. Start every link with `https://` and send it only to this repository on GitHub or to `docs.trafficmonitor.ai`, and make the link's words say where it goes. A device shows the first 20,000 characters. If you want GitHub's generated list of changes, put it after the three parts.
7. **Open `dev` for the next version.** The first commit after the release sets both version values to the next version with `-dev` on the end, such as `0.9.0-dev`.
8. **Look at the rules** that protect `main`, `dev`, and release tags (Settings, Rules, Rulesets, or <https://github.com/glossyio/traffic-monitor/rules>) against the list in [the update's contributor page](https://github.com/glossyio/traffic-monitor/blob/dev/docs/development/software-update.md#who-decides-what-a-device-installs), and at who has write access. Anyone who can change those branches or publish a release decides what devices install.
9. **Try it.** On a device that runs the release before, **Check for updates** on Stable offers the new release, and its notes read well on the page.

## Git naming convention / branch naming
Shall:
- Include a short descriptive summary in imperative present tense
- Use Hyphens for separating words

Should:
- Include the work type:
  - `feature` for new functionality
  - `refactor` for update to existing functionality
  - `bugfix` for corrections to existing functionality
  - `hotfix` for critical fix to main
- Include corresponding ticket/story id (e.g. from Jira, GitHub issue, etc.)

Suggested Format:   
`{work-type}/{short-summary}/{story-issue-ticket-id}`

Example:
```git
git checkout -b feature/oauth-migration/ATL-244
```
## Thank you!
Thank you for your interest and contributions!