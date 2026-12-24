# Before and after pictures of the control app

This tool takes a picture of every page of the control app, at a phone's width (375 px) and a desk's (1366 px), for the
branch a change will merge into and for the change itself, and writes one page that shows what differs. It runs the app
in fake mode on your computer: no unit is needed, and nothing here is ever installed on one.

## Set up once

You need Node 20.19 or later, or 22.12 or later, on the computer itself (not in the pinned Node image, which can't run
this browser) and the repo's dev venv (see "Checks" in the repo's [`AGENTS.md`](../../AGENTS.md)). Then, in this folder:

```bash
npm ci
npx playwright-core install --only-shell --no-remove chromium
```

The second command downloads a browser with no window to `~/.cache/ms-playwright` (about 280 MB). `--no-remove` keeps
it from deleting browsers that other tools put there. To use another Chromium, set `TM_SHOTS_CHROME` to its path.

## Take the pictures

From the repo's root:

```bash
node tm-control/screenshots/shots.mjs review
```

It pictures `origin/dev` as your branch left it ("before"), then your working tree with whatever isn't committed
("after"), compares the two, and prints a line for each and the path of the report. "Before" is the commit a pull
request is compared with, so a branch that is behind `dev` shows only its own change. For a branch that will merge into
another one, name that one with `--base <branch>`.

```text
before: 112 pictures of 80 page views, 0 issues, 0 origins refused → .tm-control-shots/before/shots.json
after: 112 pictures of 80 page views, 0 issues, 0 origins refused → .tm-control-shots/after/shots.json
22 changed, 0 new, 0 gone, 90 same → .tm-control-shots/index.html
```

Open `index.html` in a browser. While you work on one page, `--only` is quicker, and keeps the other pictures of an
earlier run:

```bash
node tm-control/screenshots/shots.mjs review --only time,time-zone
```

The other two commands are the parts `review` is made of. `take` takes one set of pictures, of the working tree as
"after", or of a commit as "before" with `--ref <commit, branch, or tag>`. `compare` writes the report from the two
sets that are there; with no "before" it is a gallery of "after". `node tm-control/screenshots/shots.mjs --help` lists
every option.

A run uses ports 8290 and 5373, and stops if another program is on either. It looks when it begins, and again before it
starts each server. One run at a time uses an output folder: a second one stops and says so. A run stops only what it
started, and doesn't use the ports or the folder of a fake unit you started yourself.

It runs the code of the tree it pictures, as `npm run dev` would, and `npm ci` with it. Picture only a branch you would
run.

## What it writes

Everything goes in `.tm-control-shots/` at the repo's root, which git ignores:

| Path | What it is |
|---|---|
| `index.html`, `compare.json` | The report, and the same rows as data |
| `before/`, `after/` | The pictures, and `shots.json` with each page's measures and issues |
| `lock` | There while a run is going |
| `work/` | A copy of `tm-control/` for each side with its packages, and the fake unit's state and logs. Delete it at any time: the next run makes it again |

The pictures are in a folder for each state:

| State | What it is |
|---|---|
| `setup` | The five steps of setup, on a unit nobody has claimed |
| `admin` | Each page as an administrator |
| `nobody` | The login page, signed out |
| `viewer` | Each page a viewer can open |
| `steps-new` | Home and Status on a unit with every setup step to do |
| `steps-done` | Home and Status with the steps done |
| `map-live` | Sharing, Location, and Mounting with the public map live |
| `scenes` | A page after a few presses (below) |

A page is taken whole (`full`), and once more with every fold open (`open`) when it has folds.

## Read the report

"Needs a look" comes first: errors a page had, pages that landed on another address, addresses off the machine that a
page asked for directly, and pages that scroll sideways on a phone, with their folds shut or open. The browser refuses
every address off the machine; a redirect or a web socket that leads to one is refused too, but isn't listed.

Then comes each changed picture, with its before, its after, and the difference between them, in which whatever is equal
is black. A page that grew or shrank comes first, then the largest share of the picture that differs. A phone's picture
opens on what a person sees first; scroll inside it for the rest.

Pages that show a clock or a time differ in every run, each by less than 1% of the picture, even when nothing changed:
Date and time and its scene, Home, and the open folds of Software update and Location. For two sides with the same UI
that is all the report should show.

Every page gets the same random numbers on each load, and the fake unit's place has a fixed id, so a page that picks
something at random is always pictured with the same pick.

## Add a page

Add a row to `pages.mjs` with the page's name, its address, and who can open it. `node --test` compares the list with
the app's routes and fails until each one is there, or is listed in `NOT_TAKEN` with the reason. CI runs that test.

## Add a scene

A scene is a page after a few presses: a value picked, a save's result. Add a file to `scenes/`, after the example of
[`time-zone.mjs`](scenes/time-zone.mjs): a name, who is signed in, the address to open, and the steps, with
`await shot('<name>')` for each picture. Each scene starts from a unit just claimed, so it can change what it likes.

`pages.mjs`, `walk.mjs`, and the scenes import nothing. The "before" side is pictured with its own copy of them, because
the buttons they press may have other names there, and that copy runs under your version of the rest. What a scene or
the walk is handed can gain a field, and can't lose or rename one.

## What it doesn't do

- `/welcome` and `/waiting` aren't pictured. They show only while a new operator agreement waits, and fake mode can't
  make that state.
- It doesn't make the pictures in the docs.
- It uses the computer's own fonts, so compare only pictures taken on one computer.
- CI runs the tool's tests and takes no pictures.

## How long it takes

About ten minutes for a full `review`, and one or two for a few pages with `--only`. `.tm-control-shots/` grows to about
830 MB, nearly all of it `work/`.
