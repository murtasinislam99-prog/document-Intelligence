# Evaluation report

Synthetic data, 60 invoices, one layout, rule-based extractor unless an API key was set.
Scores are NOT representative of real-world invoices. 9 values per document.

| Format | Docs | Success | Field accuracy | Avg seconds |
|---|---|---|---|---|
| .pdf | 10 | 100% | 100.0% | 0.003 |
| .png | 10 | 100% | 95.6% | 0.335 |
| .jpg | 10 | 100% | 93.3% | 0.261 |
| .tiff | 10 | 100% | 97.8% | 0.349 |
| .xlsx | 10 | 100% | 100.0% | 0.005 |
| .csv | 10 | 100% | 100.0% | 0.001 |

Overall: success 100.0%, failure 0.0%, field accuracy 97.8%, total time 9.5s.
Three deliberately corrupted files are tested separately and excluded from these rates.
