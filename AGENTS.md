# AGENTS.md

Instructions for AI coding tools working in this repository, and for the people using them. Every rule here applies whichever tool you are.

Traffic Monitor turns a Raspberry Pi 5 with a camera, Doppler radar, and an optional AI accelerator into a roadway counter and speed monitor. It watches public roads, so privacy rules come first.

## Where to look

- **This file:** the rules, the checks to run, and how to send a change.
- [`CLAUDE.md`](CLAUDE.md): the architecture and the contracts between components, for any tool despite its name. It is over 100 KB, so don't load it whole if your tool has a small limit: search it for the file or component you're changing and read that part first. Before you rename anything that another component reads (a camera, zone, or radar name, an endpoint, a JSON field, a file path), read "Cross-component name contracts" there; a mismatch fails silently.
- [`CONTRIBUTING.md`](CONTRIBUTING.md): the policy for people, including "Use of AI tools", "How we track work", and "Releasing".
- The README beside the code you're changing, such as `tm-control/ui/README.md`, `script/devpi/README.md`, and `container/node-red-tm/schema/README.md`.

## Hard rules

- **Images, video clips, and plate reads:** never read them.
- **`tmdb.sqlite`:** before reading a copy, confirm with the user that the device operator consented and that plate recognition was never enabled.
- **Secrets:** never ask for real passwords, API keys, or tokens; work with placeholders.
- **Files on a device:** don't read anything under `/opt/traffic-monitor` on a Pi. The one exception is a dev Pi in the dev-Pi inventory with `tm_expect.pii_free: true` (`script/devpi/README.md`). There you may read its `config.yml` and `tmdb.sqlite`, but still never images, clips, plate reads, or secrets. (`config.yml` holds no secret, and such a unit keeps its entered secret files empty as installed.)
- **Frigate on a dev Pi:** never turn on object detection, snapshots, or recording without the maintainer's consent first, and only for a bench test.
  - That covers every route: Frigate's config file or config API, its live-view switches or `PUT /api/camera/<name>/set/<feature>`, MQTT `frigate/<camera>/<feature>/set`, and the Cameras page's Frigate detection switch.
  - Ask each time, and when a test turns them on more than once, say how many times.
  - When the test is done, set detection back to false, confirm it in Frigate's `/api/config` (send `X-Cache-Bypass: 1`), and record it in the `tmdev check`. A unit as installed has detection off.
  - Synthetic `frigate/events` messages on the device's broker don't turn anything on.
- **The installer:** never run `script/tmsetup.sh` or `script/install.sh` on a development machine. It edits boot configuration, builds kernel drivers, and may reboot. It is for a Raspberry Pi only.
- **OpenStreetMap services:** never send a request to a public Overpass server, Nominatim, or another volunteer-run OpenStreetMap service, not even to check one, and never make one a feature's default source: a source must be one the project runs or pays for. Tests use recorded answers; a live check is the maintainer's to make. Those servers are run by volunteers and have been at capacity (#349, PR 352).
- **Security weaknesses:** never put one that would give someone a way into a device in a public issue, discussion, or pull request. Tell the maintainer instead; [`SECURITY.md`](SECURITY.md) has the private route.
- **Dev-Pi details:** never commit the dev-Pi inventory or run log, and keep device names and addresses out of commits and pull requests.

## Checks

These run on any Linux machine. GitHub runs the tests on every pull request, on Python 3.13.

```bash
# One dev venv for every check: the control app's locked packages first, then Ansible + pytest from script/requirements-dev. Activate it in the same shell invocation.
python3 -m venv .venv && .venv/bin/pip install --require-hashes -r tm-control/backend/requirements.lock && .venv/bin/pip install -r script/requirements-dev
. .venv/bin/activate

python -m pytest container/node-red-tm/schema/tests script/tests tm-control/backend/tests  # schema, role templates and tasks, tm-control
(cd script/ansible && ansible-playbook -i localhost setup.yml --syntax-check)  # task/YAML structure; does not render templates
(cd script/ansible && ansible-playbook -i localhost update_prepare.yml --syntax-check)  # the update's Prepare playbook
python -c 'import sys,jinja2; e=jinja2.Environment(); [e.parse(open(f).read(), filename=f) for f in sys.argv[1:]]' $(git ls-files '*.j2')
python3 -m json.tool container/node-red-tm/data/flows.json >/dev/null
bash -n script/tmsetup.sh && bash -n script/install.sh
python3 -EP script/tm-update --help   # starts as the device runs it (standard library only)

# Docs: separate venv with the hash-pinned build deps. --strict fails on broken links, anchors, images, and pages missing from the nav.
python3 -m venv ~/.venvs/tm-docs && ~/.venvs/tm-docs/bin/pip install --require-hashes -r docs-site/requirements.txt
~/.venvs/tm-docs/bin/mkdocs build --strict   # or `mkdocs serve` to preview at http://127.0.0.1:8000

# tm-control UI: build and Vitest in the device's pinned Node image (tm-control/ui/README.md)
podman run --rm -v "$PWD/tm-control/ui:/ui:Z" -w /ui docker.io/library/node:22.23.4-alpine sh -c 'npm ci && npm run build && npm test'
(cd tm-control/screenshots && node --test)   # the screenshot tool's page list against the UI's routes; no browser, nothing to install
```

- CI and the Pis run Python 3.13, which evaluates annotations eagerly, so a dev venv on 3.14 hides an annotation error they refuse (such as a class body's `list[...]` below a method named `list`): run the suite once under 3.13 or older before pushing backend changes.
- `script/tests/test_requirement_locks.py` fails when the venv's packages aren't the versions in `tm-control/backend/requirements.lock`: run the lock's `pip install --require-hashes` line again.
- In a non-interactive shell, Ansible may abort with "requires blocking IO". Run it with `</dev/null` and redirect output to a file.
- Report what you ran and what failed or was skipped. Most of the project is tested by installing it on a Raspberry Pi, so say when a change still needs that.

## Making a change

- PRs target `dev`; `main` tracks the latest stable release. Branch names follow `{feature|refactor|bugfix|hotfix}/{short-summary}/{issue-id}`.
- Keep drafts small enough for a person to review line by line, and say what you're unsure about. AI may draft, but a person reviews, tests, and owns every change.
- Docs ride with the code: a PR that changes or adds something the docs describe updates those pages in the same PR, because each release tag freezes its own copy of the docs.
  - Follow "Writing docs" and its "Style" rules in `docs/development/contributing.md`, then run `mkdocs build --strict`. Docs pages are for people, so don't write them in the terse, path-heavy style of `CLAUDE.md`. Where a page copies a file from the repo, replace the copy with a link rather than refreshing it.
  - `nav:` in `mkdocs.yml` lists every page by topic. Two pages mirror the code in ways the nav doesn't show: `docs/setup-guide.md` names the Frigate zones the flows expect, and `docs/data-and-payloads/` documents the tmdb tables and MQTT payloads.
  - Repo docs count too: this file, `CLAUDE.md`, `CONTRIBUTING.md`, and the READMEs beside the code.
- `container/node-red-tm/data/flows.json`: edit it with a program and re-serialize it as Node-RED does, so the diff stays small ("Editing `flows.json`" in `CLAUDE.md`). Don't hand-edit `flows_cred.json`.
- A database schema change is a new migration and a regenerated `schema.sql`, never an edit to a merged migration or a `CREATE`/`ALTER TABLE` in the flows (`container/node-red-tm/schema/README.md`).
- Releases follow "Releasing" in `CONTRIBUTING.md`, with the notes written from `.github/release-notes-template.md` (`script/tests/test_release_notes_template.py` holds it to what the Software update page draws).

### Style

- Line endings are LF (`.gitattributes`). `CONTRIBUTING.md` says to indent with 4 spaces, but the Ansible YAML uses 2, so match the file you're editing.
- Don't add AI-provenance comments to code.
- Ansible:
  - Task names look like `TMSetup - <Component> - <Action>`.
  - Role variables are prefixed `tmsetup_`, and registered results end in `_register`.
  - Modules use FQCNs (`ansible.builtin.*`, `community.general.*`).
  - `become: true` is set per task.
- Shell (`script/tmsetup.sh`):
  - `_lowercase` names are functions, `UPPERCASE` are user-editable variables (the `TUNEABLE VARIABLES` block), and `_UPPERCASE` are internal-only variables.
  - Local variables inside functions are plain `lowercase` (`local output status`). A leading underscore would make them read like function calls. Declare them `local`, or they become globals.

## Commits and pull requests

End the message of every commit you drafted or reviewed with these trailers. In this repo `Co-authored-by` means a human co-author, so don't use it for an AI tool, even if your tool adds it by default.

```text
Assisted-by: <tool> <version> (<interface, such as CLI, VS Code, JetBrains, desktop app, or web>)
AI-Model: <model name> (<model id>)
AI-Effort: <effort or reasoning level; leave the line out if your tool has none>
AI-Role: drafted | review only
```

Fill them in for the tool and model that did the work. If you don't know a value, ask; never guess one.

In a pull request, fill in every section of `.github/pull_request_template.md`:

- **Docs:** list the pages you changed, or say why none needed to.
- **AI assistance:** use this section instead of a "Generated with" footer. Leave the last checkbox, that a person understands and tested every change, for that person to tick.

## Issues and discussions

- Before filing an issue, read the matching template in `.github/ISSUE_TEMPLATE/` and fill its headings in order. Don't add a `[Bug]` or `[Feature]` prefix to the title; the Type shows it.
- Say where it came from ("found while reviewing #123") and whether anyone has seen it happen on a device or in a test.
- Set the Type (Bug, Feature, Task), the Source field, the Impact field on a bug, one `area:` label, and the relationships: a sub-issue of the work it belongs to, "relates to" the issue it was found in, "blocked by" what it waits for. "How we track work" in `CONTRIBUTING.md` defines the values.
- An idea with no design yet is a discussion in Ideas, not an issue. Draft it and show the person you're working with; never post one unasked.
- The person you're working with reads an issue's or discussion's text before it is posted.

`gh` 2.46.0 has no flags for Types, fields, or relationships, so use `gh api`:

- Type: `gh api -X PATCH repos/glossyio/traffic-monitor/issues/<n> -f type=Bug`, or `"type"` in the JSON body of `POST .../issues`.
- Fields: GraphQL `setIssueFieldValue(input: {issueId, issueFields: [{fieldId, singleSelectOptionId}]})`, with the issue's node id. Field and option ids come from `repository(owner: "glossyio", name: "traffic-monitor") { issueFields(first: 20) { nodes { ... on IssueFieldSingleSelect { id name options { id name } } } } }`.
- Relationships, REST: sub-issue `POST .../issues/<parent>/sub_issues -F sub_issue_id=<child's id>`; blocked by `POST .../issues/<blocked>/dependencies/blocked_by -F issue_id=<blocker's id>`; relates to `POST .../issues/<n>/relates_to -F issue_id=<other's id>`. Use `-F`, since the id must be a number; it is `.id` from `gh api repos/glossyio/traffic-monitor/issues/<n>`, not the issue's number.
- Search (web UI, or `gh api -X GET search/issues -f advanced_search=true -f q=...`): `type:Bug`, `field.source:community`, `field.source:"ai suggestion"` (a value with a space needs quotes). `gh issue list --search`, like the search API without `advanced_search`, returns nothing for `field.`.
- `gh pr edit` fails on this repo; use `gh api -X PATCH repos/glossyio/traffic-monitor/pulls/<n>`.
