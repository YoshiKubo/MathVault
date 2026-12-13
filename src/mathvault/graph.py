"""Dependency graph, machine-status resolution, PageRank, and domino impact."""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx

from mathvault.config import MathVaultConfig
from mathvault.models import ExtractedProposition, MachineStatus


@dataclass(slots=True)
class GraphAnalysisResult:
    graph: nx.DiGraph
    edges: list[tuple[str, str]]
    machine_statuses: dict[str, MachineStatus]
    pageranks: dict[str, float]
    dependents: dict[str, list[str]]
    unresolved_hypotheses: dict[str, list[str]]
    disproved_dependencies: dict[str, list[str]]
    disproved_by: dict[str, str]
    unauthorized_axioms: dict[str, list[str]]
    direct_domino_counts: dict[str, int]
    total_downstream_counts: dict[str, int]


def _compute_pagerank(
    graph: nx.DiGraph,
    alpha: float,
    max_iter: int,
    tol: float,
) -> dict[str, float]:
    """Pure-Python power-iteration PageRank on a NetworkX DiGraph (no NumPy/SciPy needed)."""
    n = graph.number_of_nodes()
    if n == 0:
        return {}
    if graph.number_of_edges() == 0:
        uniform = 1.0 / n
        return {node: uniform for node in graph.nodes}

    nodes = list(graph.nodes)
    x: dict[str, float] = {node: 1.0 / n for node in nodes}
    dangling_nodes = [node for node in nodes if graph.out_degree(node) == 0]
    out_degree = {node: graph.out_degree(node) for node in nodes}

    for _ in range(max_iter):
        xlast = x
        x = {node: (1.0 - alpha) / n for node in nodes}
        danglesum = alpha * sum(xlast[node] for node in dangling_nodes) / n
        for node in nodes:
            x[node] += danglesum

        for src in nodes:
            deg = out_degree[src]
            if deg == 0:
                continue
            share = alpha * xlast[src] / deg
            for dst in graph.successors(src):
                x[dst] += share

        err = sum(abs(x[node] - xlast[node]) for node in nodes)
        if err < n * tol:
            return x
    return x


def analyze_graph(
    propositions: list[ExtractedProposition],
    config: MathVaultConfig,
) -> GraphAnalysisResult:
    """Resolve machine statuses, dependency edges, PageRank scores, and domino counts."""
    by_name = {p.name: p for p in propositions}
    allowed = set(config.lean.allowed_axioms)

    graph = nx.DiGraph()
    for prop in propositions:
        graph.add_node(prop.name)

    edges: list[tuple[str, str]] = []
    dependents: dict[str, list[str]] = {p.name: [] for p in propositions}

    for prop in propositions:
        for dep in prop.dependencies:
            if dep in by_name and dep != prop.name:
                # Edge points from dependent -> dependency so depended-on nodes gain PageRank.
                graph.add_edge(prop.name, dep)
                edges.append((prop.name, dep))
                dependents[dep].append(prop.name)

    for dep_list in dependents.values():
        dep_list.sort()

    # Unauthorized axioms audit (note: sorryAx is expected on Hypothesis and its dependents)
    unauthorized_axioms: dict[str, list[str]] = {}
    for prop in propositions:
        bad = sorted(
            ax for ax in prop.axioms if ax != "sorryAx" and ax not in allowed
        )
        unauthorized_axioms[prop.name] = bad

    # Precompute transitive dependencies for each node (reachable via graph edges)
    trans_deps: dict[str, set[str]] = {}
    for name in by_name:
        trans_deps[name] = nx.descendants(graph, name)

    # Pass 1: identify valid disproofs (themselves free of sorry and unauthorized axioms)
    disproved_by: dict[str, str] = {}
    for prop in propositions:
        if not prop.disproof_of or not prop.disproof_type_valid:
            continue
        target = prop.disproof_of
        if target not in by_name:
            continue
        chain = {prop.name} | trans_deps[prop.name]
        chain_clean = all(
            not by_name[n].has_direct_sorry and not unauthorized_axioms[n]
            for n in chain
        )
        if chain_clean:
            disproved_by[target] = prop.name

    # Pass 2: assign primary statuses (Disproved / Hypothesis / provisionally Clean)
    raw_hypotheses: set[str] = {
        p.name for p in propositions if p.has_direct_sorry and p.name not in disproved_by
    }

    machine_statuses: dict[str, MachineStatus] = {}
    unresolved_hypotheses: dict[str, list[str]] = {p.name: [] for p in propositions}
    disproved_dependencies: dict[str, list[str]] = {p.name: [] for p in propositions}

    for prop in propositions:
        name = prop.name
        if name in disproved_by:
            machine_statuses[name] = MachineStatus.DISPROVED
            continue
        if prop.has_direct_sorry:
            machine_statuses[name] = MachineStatus.HYPOTHESIS
            continue
        if unauthorized_axioms[name]:
            # Treat unauthorized axiom usage as unresolved/unverified conditional state
            machine_statuses[name] = MachineStatus.CONDITIONAL
            continue

        dep_hyps = sorted(d for d in trans_deps[name] if d in raw_hypotheses)
        dep_disproved = sorted(d for d in trans_deps[name] if d in disproved_by)
        unresolved_hypotheses[name] = dep_hyps
        disproved_dependencies[name] = dep_disproved

        if dep_hyps or dep_disproved:
            machine_statuses[name] = MachineStatus.CONDITIONAL
        else:
            machine_statuses[name] = MachineStatus.VERIFIED

    # Compute PageRank
    pageranks = _compute_pagerank(
        graph,
        alpha=config.pagerank.alpha,
        max_iter=config.pagerank.max_iter,
        tol=config.pagerank.tol,
    )

    # Compute domino impact for each Hypothesis
    direct_domino_counts: dict[str, int] = {p.name: 0 for p in propositions}
    total_downstream_counts: dict[str, int] = {p.name: 0 for p in propositions}

    for hyp in raw_hypotheses:
        downstream = [
            n
            for n, status in machine_statuses.items()
            if status == MachineStatus.CONDITIONAL and hyp in unresolved_hypotheses[n]
        ]
        total_downstream_counts[hyp] = len(downstream)
        direct_domino_counts[hyp] = sum(
            1
            for n in downstream
            if unresolved_hypotheses[n] == [hyp] and not disproved_dependencies[n]
        )

    return GraphAnalysisResult(
        graph=graph,
        edges=sorted(edges),
        machine_statuses=machine_statuses,
        pageranks=pageranks,
        dependents=dependents,
        unresolved_hypotheses=unresolved_hypotheses,
        disproved_dependencies=disproved_dependencies,
        disproved_by=disproved_by,
        unauthorized_axioms=unauthorized_axioms,
        direct_domino_counts=direct_domino_counts,
        total_downstream_counts=total_downstream_counts,
    )
