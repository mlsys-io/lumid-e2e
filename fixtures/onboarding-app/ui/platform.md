# What Lumid gives you

You do not manage machines. You call services, and each one runs as you, on your budget.

| You want to | Lumid gives you | In Claude Code, the tool | Used in |
|---|---|---|---|
| run a loop now, or on a schedule | the scheduler | `workflow_run`, `run_get` | every example |
| compare versions | experiments | `experiment_define`, `experiment_get` | chapter 4 |
| run code safely | sandboxes, lent per run (CPU now, GPU per run) | (the app asks for them) | examples 1-4 |
| score work apart from the doer | measurement services | `measure`, `measure_get` | every Analyze box |
| use another app's service | services, listed on the Services page | `measure_instruments` | example 3's backtester |
| call a model | lum.id/llm (free), lum.id/claude (with a token) | (the app calls them) | every example |
| read tables | the data warehouse | `data_catalog`, `data_query` | example 3 |
| read live market and news data | FinData, inside the warehouse | `data_query` | example 3 |
| run big GPU jobs | the research fleet | `job_run`, `job_get` | not in this tutorial |
| run LLM pipelines over data | Lumilake | `run_lumilake_job` | not in this tutorial |
| keep code and data | xp.io git repos and datasets | `git` | chapter 3, example 1's cases |
| show a chart or a long answer | artifacts | `save_artifact` | examples 1-2 |

The grader you saw in each example is listed on the **Services** page, with its queue and your recent results.
