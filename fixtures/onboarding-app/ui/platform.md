# What Lumid gives you

You do not manage machines. You call services. Each one runs under your account, and each run shows its cost.

| You want to | Lumid gives you | In Claude Code, the tool | Where you meet it |
|---|---|---|---|
| run a loop now, or on a schedule | the scheduler | `workflow_run`, `run_get` | every example |
| compare versions | experiments | `experiment_define`, `experiment_get` | chapter 5 |
| run code safely | sandboxes: short-lived computers lent to a run, with or without a GPU | (the app asks for them) | all four examples |
| score work apart from the agent that did it | measurement services (graders) | `measure`, `measure_get` | every Analyze box |
| use another app's service | services, listed on the Services page | `measure_instruments` | the trading example's backtester |
| call a model | lum.id/llm, free and the default. Optional: Claude, if you add your own Claude access token in Studio | (the app calls them) | every example |
| a model inside a grader | Claude, called for you by lum.id (you hold no key); asking the same question twice is answered once and charged once | (the grader calls it) | consulting |
| read tables | the data warehouse (lum.id/data) | `data_catalog`, `data_query` | the trading example |
| read live market and news data | FinData, Lumid's market and news tables in the warehouse | `data_query` | the trading example |
| run big GPU jobs | the research fleet (FlowMesh) | `job_run`, `job_get` | not in this tutorial |
| run a model over many rows of data | Lumilake | `run_lumilake_job` | not in this tutorial |
| keep code and data | xp.io: Lumid's git server. It holds each app's code and the shared datasets | `git` | chapter 4; the consulting cases |
| show a chart or a long answer | artifacts: files a run saves for you to open | `save_artifact` | the consulting and coding examples |

The grader you saw in each example is listed on the **Services** page, with its queue and your recent results.
