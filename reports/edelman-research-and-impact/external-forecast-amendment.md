# Retail source ambiguity amendment

Filed November 25, 2026 after the first end-to-end invocation scored the Seoul source and stopped during retail data validation, before producing any retail forecasts. The workbook contains qualifying invoice identifiers with distinct timestamps even though the UCI data dictionary describes an invoice number as uniquely assigned per transaction.

The primary retail target remains one count per qualifying invoice. Resolve raw timestamp disagreement using the earliest qualifying timestamp per identifier, treating it as the first observed event. Count and report both invoice-level conflicts and the subset that fall into different hourly buckets. This source rule is independent of any retail forecast score and leaves Seoul and the frozen methodology unchanged. Preserve the failed attempt and rerun both datasets from scratch. [UCI Online Retail data dictionary](https://archive.ics.uci.edu/dataset/352/online+retail).
