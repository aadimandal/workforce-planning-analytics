# Service-level and cost comparison

In the synthetic checkout experiment, three staff cost $216 per four-hour session and met a 90% service target under the nominal service-time assumption. At the slower service-time assumption, the same staffing level fell to 76.98%. Four staff cost $288 and still met 90%. These are modeled customer starts within four minutes and before closing from the same 50,804 generated arrivals across 240 sessions.

| Mean service time | One server · $72 | Three servers · $216 | Four servers · $288 | Mean paired gain from four vs. three, with 95% interval |
| --- | ---: | ---: | ---: | ---: |
| 90 seconds | 11.89% | 99.21% | 99.90% | 0.68 points (0.51–0.85) |
| 120 seconds | 6.31% | 93.09% | 99.35% | 6.14 points (5.39–6.88) |
| 150 seconds | 4.03% | 76.98% | 96.22% | 18.78 points (17.23–20.34) |

Percentages in the staffing columns are pooled over customer arrivals. Paired gains average the day-level difference. Both the nominal demand-based and budget-constrained rules selected three servers. Both the service-target and 20%-higher-arrival rules selected four. The five rules produced three distinct decisions and the 20% uplift supplied no incremental evidence about choosing four over the nominal service rule. At 120 seconds, the fourth server reduced the pooled wait P90 among customers who started by closing from 167.3 to 33.2 seconds. The count waiting at closing fell from 611 to 143 and completions increased from 49,611 to 50,074. From the total of 50,804, 582 customers were still in service with three servers and 587 with four. There was no modeled abandonment. A closing tail persists with all staffing levels because some arrivals occur right before closing.

The independent service simulation reproduced a hand-computed three-customer case. On a separate stationary check with 23,089 observed synthetic post-warmup arrivals, 93.71% started service within four minutes, versus 93.99% from the Erlang C formula. Mean wait among customers who started before the simulation's close was 53.74 seconds, versus 53.33 seconds for stationary Erlang C. Both comparisons pass the prespecified tolerances. [Frozen paired protocol](queue-protocol.md) · [Independent simulator](../../examples/edelman_research_queue.py)

## Product-path replay

The synthetic restaurant application run independently reconciled wages, paid hours and the queue's closing states at each cashier cap. At two cashiers, the $210 modeled plan had a 120-second mean wait but two of six arrivals strictly exceeded the configured threshold. The $255 three-cashier scenario reduced mean wait to 60 seconds with no modeled threshold exceedance. At one cashier, the $165 plan had a 300-second mean wait and four of six arrivals exceeded the threshold. Those cases use the same restaurant demand and service assumption. On the separate hypothetical café preview, three baristas at $342 met its stated simulated wait criterion while retaining an average 3.92 uncompleted arrivals at closing. [Product replay source](../../examples/benchmark_queue_service.py)

These tests show that an average wait can hide service-target misses and that plausible service rates can change the staffing decision. The queue in the new experiment evaluates fixed staffing rules outside the production optimizer. The price and service models are assumptions and the intervals describe replication uncertainty conditional on those assumptions. The business effect of extra staffing, arrival non-Poisson behavior, heterogeneous servers, and abandonment remain open empirical questions.

Receipts `outputs/local-evidence/edelman-research-and-impact/adaptive/service-summary.json`, `queue-frozen-protocol.sha256`, and `application-queue-replay.json` are reproducible locally.

```sh
python -m examples.edelman_research_queue --out outputs/local-evidence/edelman-research-and-impact/adaptive/service-summary.json
python -m examples.benchmark_queue_service --out outputs/local-evidence/edelman-research-and-impact/adaptive/application-queue-replay.json
```
