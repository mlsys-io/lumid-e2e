# Learn Lumid: your first AI scientist

In about an hour you will run four small research loops, read how each was scored, then build and improve one of your own.
You need no keys. Sandboxes come from lum.id, and the models are free.

**Start the guide** with the Guide button at the top right. It shows each step and ticks it off as you go.

## Step 0: check your setup

```lumid:action
label: Check my setup
intent: run_loop
app: onboarding
loop: check_setup
```

## The four examples, easiest first

| Example | What happens | Time | Compute |
|---|---|---|---|
| 1. Solve a consulting case | An AI answers a real case; a grader checks it against the answer key | ~3 min | CPU sandbox |
| 2. Make code faster | An agent edits a numerical routine and scores each version | 10-30 min | CPU sandboxes |
| 3. Tweets to a trading signal | Live tweets are scored on a GPU; another app backtests the trade | ~10 min | GPU sandbox |
| 4. Find a reaction mechanism | An AI chemist drives a simulator on a GPU | 20-40 min | GPU sandbox |

Each one is drawn as the same four boxes: **Observe → Hypothesize → Act → Analyze**.
Analyze is always a separate grader, which the agent cannot see or change.

```lumid:native
key: app-workflows
```

```lumid:ask
prompts:
  - Which example should I run first, and what will I see?
  - Explain the four boxes of a workflow in plain words
  - What does it cost me to run these?
```
