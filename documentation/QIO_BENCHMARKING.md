# QIO Benchmarking

Quantum-inspired optimisation (QIO) benchmarking compares classical and quantum-inspired heuristics
on abstract QUBO problems. **All methods run on classical CPUs. No quantum hardware is used and no
quantum advantage is claimed or implied.**

## Problem

Minimise E(x) = xᵀQx, x ∈ {0,1}ⁿ (Q symmetric; the diagonal holds linear terms). Each instance is
identified by the SHA-384 of Q (`instance_sha384`).

| Class | Generator | Feasibility check |
|---|---|---|
| qubo-random | dense/sparse random symmetric Q | — |
| maxcut | Erdős–Rényi graph, edge probability p | — |
| partition | number partitioning as a QUBO | — |
| knapsack | weights/values with penalty slack encoding | capacity respected |
| assignment | one-hot assignment with penalty | each row/column assigned once |

## Methods

| Method | Family | Notes |
|---|---|---|
| exhaustive | classical (exact) | n ≤ 22; proves the optimum |
| greedy-1flip | classical | 1-flip local search with restarts |
| simulated-annealing | classical | Metropolis single-flip, geometric schedule |
| tabu-search | classical | 1-flip tabu with aspiration |
| sqa-pimc | quantum-inspired | simulated quantum annealing, path-integral Monte Carlo (Trotter slices) |
| simulated-bifurcation | quantum-inspired | ballistic SB (Goto et al., 2021) |

## Protocol

1. Create a benchmark definition (problem class, n, seed) — stored with its instance hash.
2. Submit a run: methods, repetitions (1–50), base seed, per-run time limit (0.05–60 s).
3. Each repetition uses seed = base seed + repetition, so runs are reproducible.
4. Measured per run: objective, feasibility, wall time, thread CPU time, preprocessing time,
   peak Python memory (tracemalloc), iterations. All timings are MEASURED on the host shown in the
   run's environment record (Python, NumPy, CPU).
5. Summary per method: best/mean/std objective, mean/median/std wall time, CPU time, feasibility
   rate, reference hit rate, mean gap, and Student-t 95 % confidence intervals (SciPy) for mean
   objective and mean wall time when there are ≥ 2 repetitions. The reference is the exhaustive optimum when n ≤ 20,
   otherwise the best observed value across methods (labelled "no proven optimum").
6. The ranking is by mean objective then wall time and carries the statement: *"Ranking reflects
   this instance, these parameters and this hardware only. No quantum advantage is claimed;
   quantum-inspired methods ran on classical CPU."*

## Interpreting results

* A quantum-inspired method that matches or beats a classical heuristic on one instance is an
  observation about that instance and parameter setting, not evidence of general superiority.
* Tune all methods with comparable effort before comparing; record parameters (stored per run).
* Use the navigation QUBO (SCIENTIFIC_RESEARCH_METHODOLOGY §Navigation) as an example where a
  penalty formulation is often infeasible compared with exact shortest-path algorithms.

## Verification

VV-015 (`backend/tests/test_vv_research.py`) checks that runs are comparable (same instance hash,
seeds recorded, exhaustive optimum reached by exact search on small n, statements present) and that
invalid inputs are rejected. The E2E suite checks the UI renders classical baselines and contains
no claim of demonstrated quantum advantage.
