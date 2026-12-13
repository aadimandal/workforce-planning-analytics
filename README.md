# Workforce Planning Analytics

## Demand Forecasting and Workforce Optimization

*Turning booking history into practical staffing decisions.*

Purdue University · MS Business Analytics and Information Management · Fall 2026 Industry Practicum

A sports training business needed a repeatable way to anticipate demand and size trainer shifts. Demand varies by half-hour and day. Short staffing can limit access to sessions, while excess staffing increases paid time. We used booking-derived workload forecasts and constrained shift optimization to compare coverage and modeled wages. Managers retain authority over assignments and schedule approval.

### What the project delivered

The completed research focused on **one pilot facility**. We prepared a consistent half-hour workload measure, estimated workload over four weeks, translated protection levels into trainer requirements, generated feasible shifts and evaluated staffing and operating scenarios. The planning workflow supports managers as they review weekly changes and retain existing commitments.

Historical replay showed that coverage improved with more protective staffing options, alongside higher modeled wages. The selected forecasting model missed its intended protection levels. The alternatives increased empirical forecast coverage, with higher modeled wages and unresolved selection criteria. Reinforcement learning showed insufficient incremental value in the tested comparisons. Exact historical outcome values and underlying records are held for authorized review. [Historical findings](docs/results.md) · [Research methodology](docs/methodology.md) · [Validation](docs/forecasting_evaluation.md)

### Recommendations

Begin a supervised pilot with Balanced / Cost-efficient as the reference. Retain the current weekday operating window while measuring customer access. Evaluate qualified salaried director coverage and a shorter paid guarantee before making a permanent staffing commitment. Recalibrate forecasts with earlier errors, validate on later weeks and record actual attendance, staffing and payroll during the pilot. [Strategic analysis](docs/strategic_analysis.md)

### Reproduce the synthetic demonstration

The included generic Streamlit demo uses synthetic data and a seven-day, role-level example. It demonstrates data preparation, model evaluation, staffing optimization and Excel export. The completed client application uses a separate registration-only quantile model and four-week workflow. [Scope and exact commands](docs/reproduce.md)

```bash
git clone https://github.com/aadimandal/workforce-planning-analytics.git
cd workforce-planning-analytics
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
python -m streamlit run app.py --server.address 127.0.0.1
```

Repository access is required. During local review, use the supplied candidate checkout or clone its local branch. To build and preview the documentation from the same checkout:

```bash
python -m pip install -r requirements-docs.txt
python -m mkdocs build --strict
python -m mkdocs serve
```

### Project record

[Project website source](docs/index.md) · [Data preparation](docs/data_preparation.md) · [Shift optimization](docs/scheduling_methodology.md) · [Limitations](docs/limitations.md) · [References](docs/references.md) · [AI-use disclosure](#ai-use-disclosure)

**Team** · Cole Richard Bailey, Omkar Kulkarni, Aaditya Mandal, Nivedita Sudhir Patil. **Faculty advisor** · Professor Prateek Jaiswal. [Contributions](docs/team.md)

### AI-use disclosure

OpenAI Codex supported repository preparation, technical writing, verification of calculations, and editing of figures and presentation materials. Earlier project documentation also records AI assistance with drafting README text and figure scripts.

The practicum team is responsible for the code, verification and interpretation. The synthetic reproduction and the underlying research evidence provide the basis for the reported results.
