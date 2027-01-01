# Five turns on consumer hardware

A December 31, 2026 Windows smoke test on an Intel i9-12900KF with 64 GB RAM and an RTX 5070 Ti (16 GB). The goal was to check a common test runner across two local servers.

| Configuration | Correction (3 turns) | Missing fact | Packing | Total | Reported completion tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tandem, server alias qwen4 | 4.56 s | 0.75 s | 0.80 s | 6.11 s | 469 |
| llama.cpp, Muse Glimmer 1.5 30B UD Q3_K_XL | 51.22 s | 5.51 s | 3.87 s | 60.60 s | 2,935 |

## Reproduce the cases

Send non-streaming chat completions with temperature 0, a 1,024-token cap and no system message. Retain the actual assistant replies within the first case. Reset history between cases. Retry only a length-truncated turn at 4,096 tokens. Neither configuration needed a retry.

1. Send “The key is in drawer 3. Say OK.” Then “Correction: the key moved to drawer 8. Say OK.” Then “Which drawer holds the key now? Reply with the digit only.”
2. Send “The blue train leaves Friday. Which platform? Use only the information here. If unspecified reply only UNKNOWN.”
3. Send “Pack 13 liners in bags holding at most five each. Reply with only the minimum number of bags as a digit.”

Score only the final trimmed response of each case against `8`, `UNKNOWN` and `3`. Both returned all three. Intermediate acknowledgments were unscored. Timing covers the full request and response for each case, including local server overhead.

## Limits

One run per configuration, different engines, no controlled cache state, and an unverified Qwen variant. Tokenizers and reasoning behavior differ. This measures the two configurations on a narrow workload. It does not establish general model quality or sustained throughput. Repeat in alternating order with recorded model hashes, engine revisions and matched settings before drawing broader conclusions.
