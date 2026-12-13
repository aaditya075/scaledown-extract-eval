# ScaleDown Extract evaluation

Documents: 40 (0 request errors)
Latency: p50 12.87s, p95 27.04s
Cost: $0.00122 total, $0.000030/doc
Answers with no confidence score: 83

## Field accuracy (threshold 0)
| field | correct | rate |
|---|---|---|
| merchant | 37/40 | 92% |
| date | 21/40 | 52% |
| total | 38/40 | 95% |
| tax | 30/30 | 100% |

## Threshold sweep (scalar fields)
| threshold | precision | recall | wrong | false pos | missed | line-item F1 | decoy fires |
|---|---|---|---|---|---|---|---|
| 0 | 81% | 84% | 24 | 5 | 0 | 100% | 2/80 |
| 0.5 | 83% | 83% | 24 | 1 | 1 | 100% | 2/80 |
| 0.7 | 86% | 80% | 20 | 0 | 10 | 99% | 2/80 |
| 0.8 | 89% | 77% | 14 | 0 | 20 | 99% | 2/80 |
| 0.9 | 90% | 68% | 11 | 0 | 37 | 98% | 2/80 |
| 0.95 | 95% | 60% | 5 | 0 | 55 | 98% | 2/80 |
| 0.99 | 97% | 38% | 2 | 0 | 91 | 90% | 2/80 |

## Calibration: is confidence predictive?
| confidence bin | answers | accuracy |
|---|---|---|
| 0-0.5 | 5 | 20% |
| 0.5-0.8 | 20 | 45% |
| 0.8-0.95 | 35 | 74% |
| 0.95-0.99 | 36 | 92% |
| 0.99-1 | 59 | 97% |