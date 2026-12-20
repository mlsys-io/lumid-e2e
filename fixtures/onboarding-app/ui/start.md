# Learn Lumid: your first AI research

Run four small research loops, see how each is scored, then build and improve your own.
You need only your lum.id sign-in. lum.id (this site) lends each run its computers and its AI model.

**Press "Start the guide"** at the top right (on a small screen, the round compass button). It walks you through every step and ticks each one off.

## The idea

Every example is the same loop of four boxes:

1. **Observe**: gather what is known.
2. **Hypothesize**: decide what to try.
3. **Act**: do it, on a computer lum.id lends the run.
4. **Analyze**: a separate grader (a program that marks the work) scores it. The agent cannot see or change the grader, so it cannot mark its own work.

The words you will meet:

- An **app** is a set of loops. This tutorial is one app.
- A **workflow** is one loop, like "Solve a consulting case".
- A **run** is one time a workflow ran, with its result and score.
- An **experiment** runs two versions of a workflow side by side. Its **verdict** says which scored higher, and whether the gap is bigger than chance.

## First: check your setup

```lumid:action
label: Check my setup
intent: run_loop
app: onboarding
loop: check_setup
```

## The four examples, easiest first

| Example | Time | What a real run got |
|---|---|---|
| Solve a consulting case | about 2 min | 75 of 100: two of four key points, and the right final figure |
| Turn tweets into a trading signal (GPU) | about 5 min | lost $22.25 on a Bitcoin market, $5.21 worse than ignoring the tweets |
| Make code faster | 15 to 30 min | a speed score of 6.58 (higher is better), the same as the starter code; the best known answer scores 26.41 |
| Find a reaction mechanism (GPU) | 15 to 30 min | 56.3 of 100: the right slowest step, but the energy barriers were off |

These runs used the free model, in December 2026. Yours will differ a little each time.
The full results are in `examples/real-runs.md` in this app's files.

```lumid:native
key: app-workflows
```

## Make your own workflow in Studio

1. Press **Make my own copy** on this app. You can only change your own copy.
2. In the graph, press **Add a workflow** next to an example. Name it, pick its inputs, and **Save**.
3. Press the pencil on it and open **Steps**. Each box is a stage: click one to see what it reads, or move it with **Run earlier** and **Run later**.
4. **Save** makes it live for you at once, as a git commit. Nothing runs until you press **Run**.

## Use it from Claude Code

Claude Code is an AI assistant in your terminal. It can run these examples, explain results and change this app's files.

1. Install Claude Code from claude.com/claude-code and sign in. It needs its own Claude account; lum.id does not cover it.
2. Press the **Claude Code** button at the top. It shows two blocks of commands. Paste the first into a terminal, once per computer.
3. Paste the second block. It downloads this app and opens Claude Code inside it.
4. Type `/mcp__lumid__tutorial`. It walks the same guide, in the terminal. Or just ask, like "Run the consulting case and explain the score."

**Or in Claude Code**: ask it to copy an example and change it. This app's files live in a git repository (a folder with its full history).
Claude Code saves your change on a draft branch, a side copy you can run before it goes live. It asks you before it merges or publishes.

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
