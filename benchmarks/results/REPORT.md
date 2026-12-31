# Hybrid-Use Engine v0.2 Benchmark Scorecard (16 Tasks)

| Mode | Pass Rate | Wilson 95% CI | LLM Rounds | Est. Tokens | Vision Fallbacks | Write Retries | Focus Preserved |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Baseline (Raw DOM Sequential) | 18.8% (3/16) | [6.6%, 43.0%] | 28 | 7222 | 0 | 0 | YES |
| Hybrid-NoDiff (Ablation) | 93.8% (15/16) | [71.7%, 98.9%] | 18 | 1374 | 1 | 1 | NO |
| **Hybrid-Full (v0.2)** | 100.0% (16/16) | [80.6%, 100.0%] | 18 | 1361 | 1 | 1 | YES |

## Baseline 8-Bucket Failure Attribution (Linger Taxonomy)
```json
{
  "routing": 2,
  "wait_timing": 2,
  "state_loss": 2,
  "model_reasoning": 7
}
```
