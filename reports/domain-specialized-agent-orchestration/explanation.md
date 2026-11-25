# Constrained local explanation

The deterministic path renders only authoritative facts and uses zero model requests on all six cases. Two exact queries always use that path, including when optional explanation is enabled. The other four may ask one installed local model to choose and order existing evidence IDs. The renderer never accepts model-composed prose, monetary values, formulas, scope or assumptions.

The cases derive from the fresh synthetic studio receipt and independent bounded frontier calculation. They cover exact wage-minimum and cancellation-pay retrieval, why a hard budget failed, required release authorization, whether the repair total already includes cancellation pay, and what conditional synthetic wage–edit results support. The runner hashes both receipts and verifies that the two studio entry paths reconcile before using their financial values. Integer cents govern all individual wages and cancellation amounts.

A typed schema allows one list of evidence IDs. The verifier rejects unknown, duplicated, irrelevant or incomplete selections, including omitted coverage and evidence assumptions. A valid candidate changes only the order of exactly the facts the deterministic answer already supplies. Invalid selections fall back to deterministic rendering. Tests check that adding an unsupported financial claim, substituting a true but inapplicable number, omitting the synthetic/full-coverage condition or duplicating a fact cannot change the shown answer. The expected fact sets are developer-authored and available to the verifier, so the probe establishes ordering only within these defined questions. It does not establish open-ended explanation or reader preference.

The deterministic receipt completed all six cases, and the focused safeguards passed three tests. A live pass scores four bounded requests per installed model and separately includes two zero-call exact cases. Startup warmup is separate from scored query calls. The live receipt reports verification acceptance, output order versus deterministic order, latency and provider-measured token counts. Additional calls only produce ordering variants. Deterministic rendering remains the default unless a future reader study shows material explanatory value. [Runner](../../examples/domain_orchestration_explain.py) · [Verification tests](../../tests/test_domain_orchestration_explain.py)

```sh
python -m examples.domain_orchestration_explain --deterministic-only
python -m examples.domain_orchestration_explain --base-url http://127.0.0.1:11434
python -m pytest tests/test_domain_orchestration_explain.py -q
```

The local receipt is `outputs/local-evidence/domain-specialized-agent-orchestration/explanation.json`. The commands use the fresh fixture receipts in the same directory. The daemon must report cloud disabled and the models must already be installed locally.

## Live result

All three installed models were tested. Qwen2.5 proposed zero acceptable orders in four cases, Qwen3 one and Gemma one. The two accepted orders matched deterministic output. The 10 rejected orders triggered an unchanged deterministic fallback. Median provider elapsed time was about 587, 1,114 and 380 ms respectively. Model candidates could add neither a new fact nor a number. Exact retrieval cases remained at zero calls. The trial supports keeping deterministic explanation on the normal path.
