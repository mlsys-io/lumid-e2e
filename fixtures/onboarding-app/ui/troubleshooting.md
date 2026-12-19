# When something goes wrong

Every failure says in words what happened, on the run page. These are the common ones.

| You see | What it means | What to do |
|---|---|---|
| "lum.id could not give this run a sandbox: … already have 3 running" | you hit your sandbox limit | wait for a run to end, then run again |
| "… budget … used up" | today's sandbox or model budget is spent | try tomorrow, or ask for a higher limit |
| "no GPU sandbox was available … scoring with the free model instead" | every GPU was busy for about 5 minutes (the trading example) | the run still finishes; run again later for the GPU path |
| "… because no GPU sandbox was available (the GPU image for this example is not ready yet …)" | lum.id is still building the trading example's GPU image, so the free model scored the tweets | nothing; the run still finishes. Try again later for the GPU path |
| "the GPU image for this example is not ready yet; try again later" | lum.id is still building the chemistry example's GPU image | run the other examples meanwhile, and try again later |
| a score of 0 in the coding example | the agent's patch failed the evaluator | read the why; the free models often do this, Claude usually does better |
| "tweet collection stopped on …" | you chose `market_day: latest`, and FinData's tweet feed paused | use the default fixed dates (`tweets_from`, `tweets_to`) instead |
| "the tweets would know the outcome" | the market day you named is not after the tweets | name a later `market_day`, or leave it on auto |
| "Run the whole workflow, not this stage alone" | a stage was run by itself | press Run on the workflow, not on one box |
| a check in Check my setup is a cross | that service did not answer for you | the line says which; try again in a few minutes |

```lumid:ask
prompts:
  - My last run failed. What happened and what should I do?
  - Why did my run score 0?
```
