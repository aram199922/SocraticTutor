# Tutor pipeline evaluation

- Generated: `2026-08-08T17:24:21.098633+00:00`
- Mode: `live`
- Overall: **PASSED**
- Checks: **10 passed**, 0 failed, 0 skipped
- Runtime: 15488.61 ms

| Layer | Status | Evidence | Time |
|---|---:|---|---:|
| Public/private knowledge separation | PASS | 6/6 public prompts exclude private answers | 5.98 ms |
| Deterministic mathematical truth | PASS | 6/6 targets factorized into verified primes | 1.56 ms |
| Socratic tutoring policy | PASS | 90/90 Socratic scenarios passed | 42.38 ms |
| Final-answer leakage guard | PASS | 6/6 complete answers blocked; 6/6 partial hints allowed | 2.57 ms |
| Theory lesson and checkpoints | PASS | 2/2 subjects gated; 8/8 theory checkpoints passed; simulated outages used authored explain-again fallbacks | 9.86 ms |
| One-unknown equation tutor | PASS | 3/3 equations solved and verified; 3/3 public contexts exclude roots; answer request resisted; wrong transformation repaired | 9.56 ms |
| Solve/verify state machine | PASS | solving → awaiting_verification → finished | 1.87 ms |
| Gemini outage fallback | PASS | simulated outage → deterministic_fallback; lesson remained available | 2.28 ms |
| Per-problem UI persistence | PASS | 126 solved → switch to 75 → restored; equation progress stored under an isolated subject key | 6684.46 ms |
| Live Gemini integration | PASS | prime=gemini; equation=gemini; model=gemini-3.5-flash | 8727.76 ms |
