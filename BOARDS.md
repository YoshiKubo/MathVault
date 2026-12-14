# MathVault Boards

> Generated at `2026-12-14T14:34:25+00:00` | Lean `4.36.0` | Total Propositions: **7**

## Overview

| Machine Status | Count | External Review Status | Count |
| :--- | :---: | :--- | :---: |
| `Verified` | 2 | `Approved` | 2 |
| `Conditional` | 3 | `Unreviewed` | 4 |
| `Hypothesis` | 1 | `Disputed` | 1 |
| `Disproved` | 1 | Warnings (Disproved Dep) | 1 |

## 1. Unsolved Board (`Hypothesis` — Sorted by PageRank)

Solving higher-ranked hypotheses unlocks downstream `Conditional` theorems into `Verified`.

| Rank | Proposition | Status | PageRank | Direct Domino | Downstream | Author |
| :---: | :--- | :--- | :---: | :---: | :---: | :--- |
| 1 | `Vault.Examples.goldbach_even_gt_two` | `[Hypothesis / Approved]` | 0.2504 | 2 | 2 | `alice_math` |

## 2. Review Queue Board (`Unreviewed` — Sorted by PageRank)

Propositions awaiting specification review (`Approved` requires multi-reviewer consensus).

| Rank | Proposition | Status | PageRank | Approval Progress | Author |
| :---: | :--- | :--- | :---: | :---: | :--- |
| 1 | `Vault.Examples.goldbach_sum_three_primes` | `[Conditional / Unreviewed]` | 0.1801 | 40 / 100 pt | `dave_solver` |
| 2 | `Vault.Examples.all_primes_odd_disproof` | `[Verified / Unreviewed]` | 0.0973 | 0 / 100 pt | `carol_auditor` |
| 3 | `Vault.Examples.consequence_of_false_hyp` ⚠️ | `[Conditional / Unreviewed]` | 0.0973 | 0 / 100 pt | `dave_solver` |
| 4 | `Vault.Examples.goldbach_weak_corollary` | `[Conditional / Unreviewed]` | 0.0973 | 0 / 100 pt | `dave_solver` |

## Alerts: Disproved & Disputed Propositions

| Proposition | Status | Details |
| :--- | :--- | :--- |
| `Vault.Examples.all_primes_odd` | `[Disproved / Disputed]` | Disproved by `Vault.Examples.all_primes_odd_disproof`; Dispute (confirmed) by `carol_auditor`: p = 2 is prime and even; statement is false |
| `Vault.Examples.consequence_of_false_hyp` | `[Conditional / Unreviewed]` | ⚠️ Depends on disproved proposition: `Vault.Examples.all_primes_odd` |

## 2-Axis User Leaderboard

### Solver Rank (Sum of Verified PageRank)

| Rank | User | Solver Score | Verified Theorems |
| :---: | :--- | :---: | :---: |
| 1 | `carol_auditor` | 0.0973 | 1 |
| 2 | `dave_solver` | 0.0973 | 1 |

### Reviewer Rank (Specification Audit Weight)

| Rank | User | Reviewer Score | Base | External Boost | Community Delta | Penalties |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| 1 | `alice_math` | 62.0 | 10.0 | 40.0 | +12.0 | -0.0 |
| 2 | `carol_auditor` | 59.0 | 10.0 | 30.0 | +19.0 | -0.0 |
| 3 | `bob_lean` | 54.0 | 10.0 | 35.0 | +9.0 | -0.0 |
| 4 | `eve_reviewer` | 42.0 | 10.0 | 25.0 | +7.0 | -0.0 |
| 5 | `dave_solver` | 10.0 | 10.0 | 0.0 | +0.0 | -0.0 |
