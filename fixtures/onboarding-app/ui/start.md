# Your first AI scientist

Run four small research loops, see how each is scored, then build and improve your own.
You need only your lum.id sign-in. lum.id lends each run its computers and its model.

**Press "Start the guide"** at the top right. It walks you through every step and ticks each one off.

## The idea

Every example is the same loop of four boxes:

1. **Observe**: gather what is known.
2. **Hypothesize**: decide what to try.
3. **Act**: do it, on a computer lum.id lends the run.
4. **Analyze**: a separate grader scores it. The agent cannot see or change the grader.

To improve a loop, you run two versions side by side. This is an **experiment**, and it ends in a verdict.

## First: check your setup

```lumid:action
label: Check my setup
intent: run_loop
app: onboarding
loop: check_setup
```

## The four examples, easiest first

| Example | Time |
|---|---|
| Solve a consulting case | about 2 min |
| Turn tweets into a trading signal (GPU) | about 5 min |
| Make code faster | 15 to 30 min |
| Find a reaction mechanism (GPU) | 15 to 30 min |

```lumid:native
key: app-workflows
```

## If something goes wrong

The run page says what happened, in words.

- **No money left for sandboxes today**: close sandboxes you no longer use, or try after 00:00 UTC.
- **A score of 0**: read the reason under the score. It names what failed.
- **Every GPU was busy**: the tweets example uses the free model instead. Run again later for the GPU.

```lumid:ask
prompts:
  - Which example should I run first?
  - My last run failed. What happened?
```
