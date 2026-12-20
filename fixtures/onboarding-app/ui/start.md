# Learn Lumid: your first AI scientist

In about an hour you will run four small research loops, read how each was scored, then build and improve one of your own.
You need no keys. lum.id (the account you signed in with) lends each run its computers and its AI model, for free.
One exception: the consulting grader asks Claude, about $0.01 a grade. That comes from the small daily allowance lum.id
gives every account, and each run's page shows what it cost.

**Press "Start the guide"** at the top right of this page. It shows each step and ticks it off as you go.
If you closed it, the same place says "Resume guide".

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
| 3. Tweets to a trading signal | Live tweets are scored on a GPU; another app backtests the trade | ~5 min | a lent GPU (a third of one graphics card, shared with others) |
| 4. Find a reaction mechanism | An AI chemist drives a simulator on a GPU | 20-40 min | a lent GPU (a third of one graphics card, shared with others) |

Examples 3 and 4 run on a GPU that lum.id lends the run, like the other sandboxes. You need no GPU of your own.
If every GPU is busy, the run waits up to about 5 minutes, then says so.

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
