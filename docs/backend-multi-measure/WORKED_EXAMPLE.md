# Morning prep driven by lunch demand

The synthetic restaurant configuration defines Morning Prep (08:00–10:00), Lunch Service (11:00–14:00) and Dinner Service (17:00–21:00). Downtown has all three periods. North reuses Lunch Service and Dinner Service. The gaps have no ordinary coverage demand. The prep cook costs $20/hour and one cook must span the full prep period.

Start the API from the repository root using the installation instructions in the main README. In another terminal run the example.

```powershell
python examples/preview_restaurant.py
```

The example creates a fresh workspace, submits the [restaurant configuration](../../configs/examples/restaurant_periods.json) as a proposal and previews it without applying it. It downloads the schedule using its workspace session and prints the local file path. Use `--workbook FILE.xlsx` to choose the output path and `--api http://127.0.0.1:PORT` to select another running server.

The supplied hypothetical lunch quantities are 80 sandwiches and 40 salads. Each has an exact product-code group. Bottled drinks contribute to packing and are excluded from the prep rule by its choice of measures. The two prep terms reference the same-date Lunch Service after Morning Prep. Their volumes sum to 120 before the ratio is applied. At 60 items per cook, each of the four prep buckets needs two cooks. Core counts toward that total. The solve yields four paid hours, $80 labor cost and zero shortage. It returns the actual number of full-span shifts, which may exceed the mandatory one under equal-cost solutions.

During lunch, cashiers respond to **distinct receipts** per bucket. Packers respond to eligible sandwich, salad and drink units. A receipt with three different product lines counts once for cashier workload. The raw-upload integration test runs this example from source rows through observation preparation, activation, chronological selection, P90 forecast, optimization and an Excel download. It also changes the cook rate, reuses the dataset, then changes product classification and verifies that the former dataset is blocked.
