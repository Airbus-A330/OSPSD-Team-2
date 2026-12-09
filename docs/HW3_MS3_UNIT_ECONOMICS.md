# Kickoff Handoff MS3 unit economics

The team recorded **$0 in charges as of December 2** while using free Render web services, free Render PostgreSQL, and course model access. The post-close Usage capture accounts for four accepted agent requests in the full December 2–6 UTC window. Launch-week model metering, hosting and database invoices, and the unique active-user denominator are unavailable. A measured launch-week cost per active user cannot be reported. [Operations cost record](OPERATIONS.md#milestone-2-cost-record) · [Traction report](HW3_MS3_TRACTION_REPORT.md)

## Pilot costs and model estimate

| Component | Team evidence | Cost basis |
| --- | --- | --- |
| Model | The deployed agent takes its model name from `AGENT_MODEL`. The retained evaluation used another model in a controlled environment and supplies no production token bill. | For a pricing example, use standard GPT-5.4 mini rates of $0.75 per million uncached input tokens and $4.50 per million output tokens. These rates are illustrative. |
| Hosting | The Blueprint declares two free web services, one for web/API and one for agent orchestration. | $0 in-plan compute. The free allowance and idle behavior affect availability. A paid example uses two $7/month Starter services, or $14/month. |
| Database | The Blueprint declares one shared free Render PostgreSQL instance. | $0 on the documented free pilot tier within limits. A paid example uses $6/month for compute and $0.30/month for 1 GB of storage. |

[Deployment Blueprint](../infra/render.template.yaml) · [Model configuration](../agent_service/main.py) · [OpenAI standard model rates](https://developers.openai.com/api/docs/models/gpt-5.4-mini) · [Render compute rates](https://render.com/articles/render-vs-replit) · [Render storage and free-tier limits](https://render.com/articles/how-much-does-cloud-application-hosting-cost-for-small-businesses)

Assume one accepted agent request consumes 10,000 uncached input tokens and 1,000 output tokens **across all its model calls**. At the example rates, the cost is `10,000 × $0.75 / 1,000,000 + 1,000 × $4.50 / 1,000,000 = $0.012` per request. Applying that assumption to the four captured requests gives **$0.048 in modeled token cost**. This models that request count only. The calculation does not establish the deployed model, launch-week charges, or observed tokens per request.

## Cost per active lead and possible pricing

For this monthly model, an active lead is a distinct account with at least one accepted agent request that month. Assume four requests per active lead per month, for **$0.048 of model cost per lead**. The request frequency and lead counts below are planning assumptions. They are independent of the four-request launch snapshot.

| Monthly active leads | Hosting per lead | Database per lead | Model per lead | Total per lead |
| ---: | ---: | ---: | ---: | ---: |
| 5 | $2.80 | $1.26 | $0.048 | $4.11 |
| 25 | $0.56 | $0.252 | $0.048 | $0.86 |
| 100 | $0.14 | $0.063 | $0.048 | $0.25 |

The table allocates $20.30/month of always-on hosting and database costs equally across active leads. It excludes taxes, model tools, provider fees, bandwidth overages, support, and payment fees. Under these assumptions, a **$3/month price per active lead** would leave $2.14 per lead at 25 monthly active leads before those exclusions. Seven paying leads cover the modeled costs. Five do not. A free course pilot and a $3 paid offer are pricing hypotheses. The team has no willingness-to-pay evidence, and the pricing decision requires an outside team-lead interview or offered-price test.

## Largest design cost

At pilot volume, the biggest modeled choice is **keeping both the web/API and agent services always on**. Their combined $14 monthly hosting cost exceeds the $6.30 database line and about $1.20 in modeled monthly token cost at 25 active leads. The fixed cost buys faster availability. The largest variable design lever is the amount of model work per request. Manual Kickoff uses the existing approval flow without a model call, and a longer agent loop increases the modeled token cost. Doubling tokens at the same mix and request count raises the model line from $0.048 to $0.096 per active lead per month. Compare these options using metered tokens and confirmed outcomes before committing to pricing or infrastructure changes. [Manual and Assistant flows](UI_WORKSPACE_REVIEW.md)
