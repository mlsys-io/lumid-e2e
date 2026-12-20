# The idea

## What you need

Only your lum.id sign-in. No API key, no credit card, no GPU of your own.
Lumid lends the computers, the models and the data. Each run shows what it cost.

## A workflow is a research loop

| Stage | What it does | In the consulting example |
|---|---|---|
| **Observe** | gather what is known | read the case and the facts an interviewer would share |
| **Hypothesize** | decide what to try | plan the answer's structure |
| **Act** | do it | write the answer, checking the maths in a sandbox |
| **Analyze** | score it, apart from the agent that did the work | a grader scores the answer against the answer key |

A **sandbox** is a short-lived computer Lumid lends a run. It is ended when the run ends.
The **grader** scores the work. Lumid calls a grader a measurement, because it measures how good the work is.
It runs apart from the agent, so the agent cannot mark its own work.

## You improve a loop with experiments

A **version** is one way of running a workflow: another prompt, model or rule.
An **experiment** runs versions side by side and ends in a **verdict**.
The verdict says which version scored higher, and whether the gap is bigger than the run-to-run noise
(the same version scores a little differently each time, so a small gap may be luck).
AI can draft the next version for you; the experiment decides whether it is better.
You read verdicts on Studio's **Experiments** page.

## The nouns

- **App**: a git repo of workflows, pages and code. This tutorial is one.
- **Workflow**: one research loop, drawn as boxes. Each is one file, `workflows/<name>.yaml`.
- **Run**: one go of a workflow, with its result and cost.
- **Service**: something an app offers others, like a grader or a backtester.

## Three ways in, one app

- **Studio**: this website.
- **Claude Code**: an AI assistant in your terminal. The guide sets it up for you.
- **git**: the tool that keeps the app's files and their history.

All three show the same app. Files change through git; actions (run, measure, compare) go through Lumid's tools.

## The guide

The guide on the right has five chapters:
1. The idea (this page).
2. Set up: sign in and connect Claude Code. No keys.
3. Run four research loops: a consulting case, a coding task, a trading signal and a chemistry search.
4. Make your own workflow: copy an example, change it on a git branch, run that branch.
5. Improve it with AI: AI drafts a new version, and an experiment compares it with the old one.

Next: the page **What Lumid gives you**, in this app's menu.
