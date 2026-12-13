"""End-to-end aggregation and board rendering tests."""

from pathlib import Path

from mathvault.aggregator import aggregate_vault
from mathvault.boards import render_markdown_boards, write_outputs
from mathvault.config import load_config
from mathvault.models import MachineStatus, ReviewStatus


def test_seed_data_aggregation_and_render(tmp_path: Path):
    repo_root = Path(__file__).resolve().parents[1]
    cfg = load_config(repo_root / "config" / "mathvault.yaml")

    state = aggregate_vault(
        extracted_path=repo_root / "data" / "extracted_graph.json",
        reviews_path=repo_root / "data" / "reviews.jsonl",
        reviewers_path=repo_root / "data" / "reviewers.yaml",
        attributions_path=repo_root / "data" / "attributions.yaml",
        config=cfg,
        generated_at="2026-12-13T00:00:00+00:00",
    )

    props = state.propositions
    assert props["Vault.Examples.add_comm_self"].machine_status == MachineStatus.VERIFIED
    assert props["Vault.Examples.add_comm_self"].review_status == ReviewStatus.APPROVED
    assert props["Vault.Examples.goldbach_even_gt_two"].machine_status == MachineStatus.HYPOTHESIS
    assert props["Vault.Examples.goldbach_even_gt_two"].review_status == ReviewStatus.APPROVED
    assert props["Vault.Examples.goldbach_even_gt_two"].direct_domino_count == 2
    assert props["Vault.Examples.all_primes_odd"].machine_status == MachineStatus.DISPROVED
    assert props["Vault.Examples.all_primes_odd"].review_status == ReviewStatus.DISPUTED
    assert props["Vault.Examples.consequence_of_false_hyp"].has_disproved_dependency is True

    md = render_markdown_boards(state)
    assert "Unsolved Board" in md
    assert "Review Queue Board" in md
    assert "Solver Rank" in md
    assert "Reviewer Rank" in md
    assert "Vault.Examples.goldbach_even_gt_two" in md

    out_state = tmp_path / "state.json"
    out_md = tmp_path / "BOARDS.md"
    out_docs = tmp_path / "docs"
    write_outputs(state, state_path=out_state, markdown_path=out_md, docs_dir=out_docs)
    assert out_state.exists()
    assert out_md.exists()
    assert (out_docs / "state.json").exists()
