# References

## Related work

Lin combines demand forecasting with appointment scheduling and service-access targets. Bürgy and colleagues formulate employee scheduling under short demand shifts and allow extensions to scheduled shifts. These studies provide context for using forecasts to make capacity decisions and evaluating staffing against both access and cost.

- Lin, C. K. Y. (2019). Dynamic appointment scheduling with forecasting and priority-specific access time service level standards. *Computers & Industrial Engineering, 135*, 970–986. [DOI](https://doi.org/10.1016/j.cie.2019.06.049)
- Bürgy, R., Michon-Lacaze, H., & Desaulniers, G. (2019). Employee scheduling with short demand perturbations and extensible shifts. *Omega, 89*, 177–192. [DOI](https://doi.org/10.1016/j.omega.2018.10.009)
- Schütze, C., Cleophas, C., & Tarafdar, M. (2020). Revenue management systems as symbiotic analytics systems: Insights from a field study. *Business Research, 13*, 1007–1031. This study examines the role of human judgment in a system that forecasts demand and recommends capacity decisions. [DOI](https://doi.org/10.1007/s40685-020-00121-1)

## Forecasting and validation

- Friedman, J. H. (2001). Greedy function approximation: A gradient boosting machine. *The Annals of Statistics, 29*(5), 1189–1232. The paper develops the gradient boosting framework. [DOI](https://doi.org/10.1214/aos/1013203451)
- Koenker, R., & Bassett, G., Jr. (1978). Regression quantiles. *Econometrica, 46*(1), 33–50. This is a foundational reference for quantile estimation and its asymmetric loss. [DOI](https://doi.org/10.2307/1913643)
- Tashman, L. J. (2000). Out-of-sample tests of forecasting accuracy: An analysis and review. *International Journal of Forecasting, 16*(4), 437–450. The paper discusses using multiple forecast origins and later periods to evaluate forecast accuracy. [DOI](https://doi.org/10.1016/S0169-2070%2800%2900065-0)
- scikit-learn developers. *HistGradientBoostingRegressor*. The estimator documentation describes histogram-based boosting and the supported loss functions, including quantile loss. [API reference](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.HistGradientBoostingRegressor.html)

## Optimization and experimental policy evaluation

- Dantzig, G. B. (1954). A comment on Edie’s “Traffic delays at toll booths.” *Journal of the Operations Research Society of America, 2*(3), 339–341. An early formulation links staffing tours and period-by-period coverage. [DOI](https://doi.org/10.1287/opre.2.3.339)
- Virtanen, P., et al. (2020). SciPy 1.0: Fundamental algorithms for scientific computing in Python. *Nature Methods, 17*, 261–272. The interface used for mixed-integer linear programming calls the HiGHS solver. [DOI](https://doi.org/10.1038/s41592-019-0686-2) · [SciPy mixed-integer optimization reference](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html)
- Huangfu, Q., & Hall, J. A. J. (2018). Parallelizing the dual revised simplex method. *Mathematical Programming Computation, 10*(1), 119–142. This is the academic citation requested by the HiGHS project. The HiGHS software documentation separately describes its mixed-integer solver. [DOI](https://doi.org/10.1007/s12532-017-0130-5) · [HiGHS project](https://highs.dev/)
- Sutton, R. S., & Barto, A. G. (2018). *Reinforcement learning: An introduction* (2nd ed.). MIT Press. This provides background for the exploratory policy comparison. [Publisher record](https://mitpress.mit.edu/9780262039246/reinforcement-learning/)
