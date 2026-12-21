# Instructions for GitHub Copilot

Follow [`AGENTS.md`](../AGENTS.md) at the root of this repository. It holds the full rules; this file repeats the ones that matter most in a review, because some editors' Copilot code review reads only this file.

Point out a change that:

- adds camera images, video clips, plate reads, real passwords, API keys, tokens, or a dev Pi's name or address;
- turns on Frigate's object detection, snapshots, or recording by default, or sends more off the device than before;
- calls a public Overpass server, Nominatim, or another volunteer-run OpenStreetMap service;
- renames something another component reads (a camera, zone, or radar name, an endpoint, a JSON field, a file path) on one side only;
- edits an existing database migration instead of adding one;
- changes something the docs describe without updating those pages in the same pull request;
- adds comments saying that AI wrote the code.

Describe a weakness that would give someone a way into a device to the author privately, never in a public comment ([`SECURITY.md`](../SECURITY.md)).
