namespace Vault.Examples

/-- Lightweight primality predicate in core Nat so examples compile fast without heavy imports. -/
def IsPrime (p : Nat) : Prop :=
  p ≥ 2 ∧ ∀ d : Nat, 2 ≤ d → d < p → p % d ≠ 0

/-- 1. Verified: clean proof with zero sorry and zero custom axioms. -/
theorem add_comm_self (n : Nat) : n + n = 2 * n := by
  omega

/-- 2. Hypothesis: open conjecture (Goldbach's conjecture) left as sorry. -/
theorem goldbach_even_gt_two :
    ∀ n : Nat, n ≥ 4 → n % 2 = 0 → ∃ p q : Nat, IsPrime p ∧ IsPrime q ∧ n = p + q := by
  sorry

/-- 3. Conditional: proved cleanly modulo `goldbach_even_gt_two`. -/
theorem goldbach_sum_three_primes :
    ∀ n : Nat, n ≥ 7 → n % 2 = 1 →
      ∃ p q r : Nat, IsPrime p ∧ IsPrime q ∧ IsPrime r ∧ n = p + q + r := by
  intro n hn hodd
  have h2 : IsPrime 2 := by
    refine ⟨by omega, ?_⟩
    intro d hd1 hd2
    omega
  have h3 : IsPrime 3 := by
    refine ⟨by omega, ?_⟩
    intro d hd1 hd2
    have : d = 2 := by omega
    subst this
    decide
  have heven : (n - 3) % 2 = 0 := by omega
  have hge : n - 3 ≥ 4 := by omega
  obtain ⟨p, q, hp, hq, hpq⟩ := goldbach_even_gt_two (n - 3) hge heven
  exact ⟨p, q, 3, hp, hq, h3, by omega⟩

/-- 4. Conditional (multi-hop domino): depends on `goldbach_sum_three_primes`. -/
theorem goldbach_weak_corollary :
    ∀ n : Nat, n ≥ 9 → n % 2 = 1 →
      ∃ p q r : Nat, IsPrime p ∧ IsPrime q ∧ IsPrime r ∧ n = p + q + r := by
  intro n hn hodd
  exact goldbach_sum_three_primes n (by omega) hodd

/-- 5. Hypothesis (false): a false claim intended to demonstrate Disproved handling. -/
theorem all_primes_odd : ∀ p : Nat, IsPrime p → p % 2 = 1 := by
  sorry

/-- 6. Disproof of `all_primes_odd` using counterexample p = 2 (`<Target>_disproof` convention). -/
theorem all_primes_odd_disproof : ¬ (∀ p : Nat, IsPrime p → p % 2 = 1) := by
  intro h
  have h2 : IsPrime 2 := by
    refine ⟨by omega, ?_⟩
    intro d hd1 hd2
    omega
  have hodd := h 2 h2
  omega

/-- 7. Conditional depending on a Disproved hypothesis (triggers warning). -/
theorem consequence_of_false_hyp : IsPrime 2 → 2 % 2 = 1 := by
  intro hp
  exact all_primes_odd 2 hp

/-- 8. Temporary CI verification lemma (PR test). -/
theorem add_zero_right (n : Nat) : n + 0 = n := by
  omega

end Vault.Examples
