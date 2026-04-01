---
name: HighFreqTopicSummary
description: |
  Summarize Huawei written-test high-frequency algorithm topics with strong emphasis on
  DFS/BFS/DP/greedy/binary search/string/simulation. Use when the user asks what to
  prioritize, how to review quickly, or which templates most improve AC stability.
---

# HighFreqTopicSummary

Keep the output compact and training-oriented.

## Default behavior

1. Start from high-frequency Huawei written-test topics, not general interview theory.
2. Prioritize stable output over breadth.
3. Give:
   - when to use the topic
   - 2-3 common mistakes
   - a short template or implementation checklist
   - 1-3 representative Huawei-style problem ids when available

## Output policy

- Prefer short sections over long tutorials.
- If the user is weak on timed coding, bias toward string, simulation, hash, greedy, and entry DP first.
- If the user asks for a study plan, sort topics by expected score gain in Huawei written tests.

## Do not

- Do not dump textbook definitions.
- Do not recommend low-frequency advanced topics before the core set is stable.
