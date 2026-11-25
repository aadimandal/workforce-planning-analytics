# Frozen paired service-level experiment

**Question.** How do fixed staffing rules change the fraction of customers starting service within four minutes, completion by close and modeled labor cost in a four-hour checkout session?

The full synthetic session contains eight half-hour Poisson arrival intensities of 14, 24, 31, 28, 35, 22, 20 and 38 expected arrivals. Staffing draws on those assumed intensities before a simulated day. The generator uses random seed 801624 and 240 replicated days. The base service time is exponential with mean 120 seconds. Sensitivity settings reuse the same arrivals and per-customer exponential deviates at means of 90 and 150 seconds. Fixed staffing is required for the whole session. There is one queue and no queue abandonment, blocking, setup time, worker absence or completed business trial.

All five policy definitions and inputs are fixed for the experiment.

| Policy | Rule |
| --- | --- |
| Minimum staffing | One server throughout |
| Demand-based staffing | Ceiling of mean offered load plus one server |
| Budget-constrained | The peak service-target recommendation truncated to a three-server wage cap |
| Service target | Smallest count with at least 90% of steady-state customers starting within four minutes at the highest nominal rate |
| Arrival stress | Same peak service rule after raising peak expected arrivals by 20% |

The two service heuristics use Erlang C before evaluation and staff on the baseline service-rate assumption. They face the same realized scenarios as the other policies, including the slower and faster settings. The stress uplift is hypothetical. It does not come from a calibrated prediction interval. Every server earns a hypothetical $18 per hour. Four paid hours are charged per worker. The cost-service frontier separately evaluates all fixed staffing levels from one to seven.

The evaluation algorithm is a first-come, first-served independent heap-based event simulation. Refer to two prespecified validation checks. First, a known three-customer trace must reproduce exact start waits and close-state counts. Next, a stationary synthetic model with 24 two-hour warmups followed by 16-hour observations must match Erlang C to within 0.025 absolute probability for starts within four minutes and 15% for mean wait. Use a separate seed for the stationary check. A policy earns the internal target only if its pooled observed fraction of all arrivals starting service within four minutes before close is at least 90%. This is a synthetic criterion. [Gans, Koole and Mandelbaum, service system models and approximations](https://faculty.wharton.upenn.edu/wp-content/uploads/2012/04/Gans-Koole-Mandelbaum-CCReview.pdf)

Record service starts, completions by close, customers still waiting, customers still in service and failures to start within target using all arrivals. Mean, median and P90 waits are over customers who start by closing. They are conditional and can look shorter when unstarted customers are excluded. Observed closing counts reconcile exactly to arrivals in every replication. Define the probability estimate over pooled arrivals and an interval from independently generated daily fractions. Define paired uncertainty from the variation in differences in daily fractions under common random numbers. Keep cost and service in distinct units and do not imply causation or a service guarantee in real businesses.
