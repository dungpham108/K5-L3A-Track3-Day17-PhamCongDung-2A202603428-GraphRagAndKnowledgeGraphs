# Benchmark results

25 questions · generator = MODEL_STRONG (`gemini-3.5-flash-lite`) · judge = same model, judge cost excluded

prices (USD per 1M tokens in / out, as recorded per row): strong 0.3 / 2.5 · fast 0.25 / 1.5

| system | accuracy | gold-page recall | latency (s) | LLM calls | tokens in / out | cost / q (USD) | errors |
|---|---|---|---|---|---|---|---|
| closed_book | 36% | 0% | 1.60 | 1.0 | 41 / 76 | 0.0002 | 0 |
| flat | 94% | 93% | 1.62 | 1.0 | 1051 / 63 | 0.0005 | 0 |
| agentic | 98% | 92% | 47.82 | 2.2 | 2052 / 120 | 0.0008 | 0 |
| wiki | 64% | 94% | 1.49 | 1.0 | 1560 / 42 | 0.0006 | 0 |
| graph | 78% | 93% | 1.58 | 1.0 | 2750 / 49 | 0.0009 | 0 |
| hybrid | 84% | 98% | 1.55 | 1.0 | 2878 / 52 | 0.0010 | 0 |
| global | 40% | 90% | 1.39 | 1.0 | 2070 / 22 | 0.0007 | 0 |

## Accuracy by question type

| type | closed_book | flat | agentic | wiki | graph | hybrid | global |
|---|---|---|---|---|---|---|---|
| aggregation (n=2) | 25% | 75% | 100% | 50% | 50% | 75% | 0% |
| conflict (n=1) | 0% | 50% | 50% | 100% | 50% | 50% | 50% |
| cross_component (n=3) | 17% | 83% | 100% | 33% | 67% | 67% | 0% |
| multi_hop (n=4) | 38% | 100% | 100% | 88% | 62% | 88% | 38% |
| single_hop (n=13) | 42% | 100% | 100% | 58% | 88% | 88% | 46% |
| unanswerable (n=2) | 50% | 100% | 100% | 100% | 100% | 100% | 100% |

## One-off indexing cost

| index | LLM calls | tokens in / out | LLM time (s) | cost (USD) |
|---|---|---|---|---|
| wiki | 132 | 189201 / 45194 | 1459.6 | 0.1422 |
| graph | 110 | 127119 / 26538 | 215.9 | 0.1045 |
| global | 14 | 16406 / 6223 | 37.0 | 0.0205 |

## Per-question scores

| id | type | closed_book | flat | agentic | wiki | graph | hybrid | global |
|---|---|---|---|---|---|---|---|---|
| q01 | single_hop | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q02 | single_hop | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q03 | single_hop | 1.0 | 1.0 | 1.0 | 0.0 | 1.0 | 1.0 | 1.0 |
| q04 | single_hop | 0.5 | 1.0 | 1.0 | 0.0 | 1.0 | 1.0 | 0.0 |
| q05 | single_hop | 0.5 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q06 | multi_hop | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q07 | aggregation | 0.5 | 0.5 | 1.0 | 1.0 | 0.0 | 0.5 | 0.0 |
| q08 | single_hop | 1.0 | 1.0 | 1.0 | 0.0 | 1.0 | 1.0 | 0.0 |
| q09 | cross_component | 0.5 | 0.5 | 1.0 | 0.0 | 1.0 | 1.0 | 0.0 |
| q10 | cross_component | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 0.0 |
| q11 | conflict | 0.0 | 0.5 | 0.5 | 1.0 | 0.5 | 0.5 | 0.5 |
| q12 | single_hop | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 0.0 |
| q13 | single_hop | 0.0 | 1.0 | 1.0 | 0.5 | 0.0 | 0.0 | 0.0 |
| q14 | cross_component | 0.0 | 1.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| q15 | single_hop | 0.5 | 1.0 | 1.0 | 0.0 | 1.0 | 1.0 | 0.5 |
| q16 | single_hop | 0.0 | 1.0 | 1.0 | 0.5 | 1.0 | 1.0 | 0.5 |
| q17 | multi_hop | 0.5 | 1.0 | 1.0 | 0.5 | 0.0 | 1.0 | 0.0 |
| q18 | multi_hop | 0.5 | 1.0 | 1.0 | 1.0 | 0.5 | 0.5 | 0.0 |
| q19 | single_hop | 0.5 | 1.0 | 1.0 | 1.0 | 0.5 | 0.5 | 1.0 |
| q20 | single_hop | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 0.0 |
| q21 | aggregation | 0.0 | 1.0 | 1.0 | 0.0 | 1.0 | 1.0 | 0.0 |
| q22 | single_hop | 0.5 | 1.0 | 1.0 | 0.5 | 1.0 | 1.0 | 0.0 |
| q23 | multi_hop | 0.5 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 0.5 |
| q24 | unanswerable | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q25 | unanswerable | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |

Prices come from PRICE_* in .env at run time (placeholders unless you set them); indexing cost is priced when the index is built. Latency = max(wall time, recorded LLM time): cache hits replay the original call latency.
