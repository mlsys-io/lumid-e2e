# Where things live

One home for each kind of thing.

| Kind | Its home | In this app |
|---|---|---|
| Code, workflows, pages | the app's git repo on xp.io; `main` is live for you, a version tag publishes | `workflows/`, `commands/`, `ui/` |
| Small input files | `data/` in the app repo | `data/frontiercs/` (the polar_express task) |
| Shared input files | a dataset repo on xp.io, mounted read-only | the consulting casebook, at `data/seed/` |
| Tables | the data warehouse (lum.id/data); FinData is Lumid's live market and news data in it | tweets and Kalshi trades, read with a query |
| What a run writes while it works | your app data folder, outside the repo (`LUMID_APP_DATA`) | each run's work folder |
| Results | the run record (the run page) | scores, costs, the why |
| Long answers and charts | artifacts | the consulting answer, the patch |

Two rules follow from this.
A run never writes into your repo, so git only ever holds what you meant to change.
The stages of one run share the work folder, but a grader gets only what it is handed, so it cannot peek.
