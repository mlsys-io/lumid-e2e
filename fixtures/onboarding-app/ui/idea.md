# The idea

## A workflow is a research loop

| Stage | What it does | In the consulting example |
|---|---|---|
| **Observe** | gather what is known | read the case and the facts an interviewer would share |
| **Hypothesize** | decide what to try | plan the answer's structure |
| **Act** | do it | write the answer, checking the maths in a sandbox |
| **Analyze** | measure it, apart from the doer | a grader scores the answer against the answer key |

The grader is a **measurement service**. It runs apart from the agent, so the agent cannot mark its own work.

## You improve a loop with experiments

A **version** is one way of running a workflow: another prompt, model or rule.
An **experiment** runs versions side by side and gives a **verdict**: which one scored higher, and whether the gap is bigger than the noise.
AI can draft the next version for you; the experiment decides whether it is better.

## The nouns

- **App**: a git repo of workflows, pages and code. This tutorial is one.
- **Workflow**: one research loop, drawn as boxes.
- **Run**: one go of a workflow, with its result and cost.
- **Service**: something an app offers others, like a grader or a backtester.

## Three ways in, one app

Studio (this website), Claude Code (your terminal), and git all show the same app.
Files change through git; actions (run, measure, compare) go through Lumid's tools.

Next: the page **What Lumid gives you**, in this app's menu.
