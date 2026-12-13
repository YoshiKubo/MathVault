(function () {
  const STATUS_COLORS = {
    Verified: "#22c55e",
    Conditional: "#f59e0b",
    Hypothesis: "#60a5fa",
    Disproved: "#ef4444",
  };

  let vaultState = null;

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function pill(value) {
    return `<span class="pill ${esc(value)}">${esc(value)}</span>`;
  }

  function statusPair(p) {
    return `${pill(p.machine_status)} ${pill(p.review_status)}`;
  }

  function renderKpis(state) {
    const s = state.summary || {};
    const mc = s.machine_counts || {};
    const rc = s.review_counts || {};
    const cards = [
      ["Total Propositions", s.total_propositions ?? 0],
      ["Verified", mc.Verified ?? 0],
      ["Conditional", mc.Conditional ?? 0],
      ["Hypothesis", mc.Hypothesis ?? 0],
      ["Disproved", mc.Disproved ?? 0],
      ["Approved", rc.Approved ?? 0],
      ["Unreviewed", rc.Unreviewed ?? 0],
      ["Disputed", rc.Disputed ?? 0],
    ];
    document.getElementById("kpi-grid").innerHTML = cards
      .map(
        ([label, val]) =>
          `<div class="kpi-card"><div class="kpi-label">${esc(label)}</div><div class="kpi-value">${esc(val)}</div></div>`
      )
      .join("");
    document.getElementById("meta-info").textContent =
      `Lean ${state.lean_version} · Updated ${state.generated_at}`;
  }

  function renderUnsolved(state) {
    const rows = Object.values(state.propositions)
      .filter((p) => p.machine_status === "Hypothesis")
      .sort((a, b) => b.pagerank - a.pagerank || b.direct_domino_count - a.direct_domino_count);

    if (!rows.length) {
      document.getElementById("unsolved-table").innerHTML = `<p style="padding:16px" class="muted">No open hypotheses.</p>`;
      return;
    }

    document.getElementById("unsolved-table").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>#</th><th>Proposition</th><th>2-Axis Status</th><th>PageRank</th><th>Direct Domino</th><th>Downstream</th><th>Author</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map(
              (p, i) => `
            <tr>
              <td>${i + 1}</td>
              <td><code>${esc(p.name)}</code><div class="type-snippet">${esc(p.type_pretty)}</div></td>
              <td>${statusPair(p)}</td>
              <td>${p.pagerank.toFixed(4)}</td>
              <td><strong>${p.direct_domino_count}</strong></td>
              <td>${p.total_downstream_count}</td>
              <td><code>${esc(p.author)}</code></td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  function renderReviewQueue(state) {
    const rows = Object.values(state.propositions)
      .filter((p) => p.review_status === "Unreviewed")
      .sort((a, b) => b.pagerank - a.pagerank);

    if (!rows.length) {
      document.getElementById("review-queue-table").innerHTML = `<p style="padding:16px" class="muted">Review queue is empty.</p>`;
      return;
    }

    document.getElementById("review-queue-table").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>#</th><th>Proposition</th><th>2-Axis Status</th><th>PageRank</th><th>Approval Progress</th><th>Author</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map((p, i) => {
              const pct = Math.min(100, (p.approval_points / (p.approval_threshold || 100)) * 100);
              const warn = p.has_disproved_dependency
                ? `<span class="warn-badge">Disproved Dep</span>`
                : "";
              return `
              <tr>
                <td>${i + 1}</td>
                <td><code>${esc(p.name)}</code>${warn}<div class="type-snippet">${esc(p.type_pretty)}</div></td>
                <td>${statusPair(p)}</td>
                <td>${p.pagerank.toFixed(4)}</td>
                <td>
                  <div>${p.approval_points.toFixed(0)} / ${p.approval_threshold.toFixed(0)} pt</div>
                  <div class="progress-bar"><div class="progress-fill" style="width:${pct}%"></div></div>
                </td>
                <td><code>${esc(p.author)}</code></td>
              </tr>`;
            })
            .join("")}
        </tbody>
      </table>`;
  }

  function renderAllProps(state) {
    const q = (document.getElementById("search-input").value || "").toLowerCase();
    const fm = document.getElementById("filter-machine").value;
    const fr = document.getElementById("filter-review").value;

    const rows = Object.values(state.propositions)
      .filter((p) => {
        if (fm && p.machine_status !== fm) return false;
        if (fr && p.review_status !== fr) return false;
        if (q && !p.name.toLowerCase().includes(q) && !p.type_pretty.toLowerCase().includes(q)) return false;
        return true;
      })
      .sort((a, b) => b.pagerank - a.pagerank);

    document.getElementById("all-props-table").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Proposition</th><th>2-Axis Status</th><th>PageRank</th><th>Dependencies</th><th>Author / Solver</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map((p) => {
              const warn = p.has_disproved_dependency
                ? `<span class="warn-badge">Disproved Dep: ${esc(p.disproved_dependencies.join(", "))}</span>`
                : "";
              const dispute =
                p.review_status === "Disputed"
                  ? `<div class="type-snippet" style="color:#fda4af">Dispute (${esc(p.dispute_state)}): ${esc(p.dispute_reason)}</div>`
                  : "";
              return `
              <tr>
                <td><code>${esc(p.name)}</code>${warn}<div class="type-snippet">${esc(p.type_pretty)}</div>${dispute}</td>
                <td>${statusPair(p)}</td>
                <td>${p.pagerank.toFixed(4)}</td>
                <td>${p.dependencies.length ? p.dependencies.map((d) => `<code>${esc(d)}</code>`).join("<br>") : '<span class="muted">None</span>'}</td>
                <td><code>${esc(p.author)}</code>${p.solver && p.solver !== p.author ? ` / <code>${esc(p.solver)}</code>` : ""}</td>
              </tr>`;
            })
            .join("")}
        </tbody>
      </table>`;
  }

  function renderGraph(state) {
    const svg = document.getElementById("dep-graph");
    const props = Object.values(state.propositions);
    if (!props.length) {
      svg.innerHTML = "";
      return;
    }

    // Layered topological placement
    const depth = {};
    props.forEach((p) => (depth[p.name] = 0));
    for (let iter = 0; iter < props.length; iter++) {
      state.edges.forEach(([src, dst]) => {
        if ((depth[src] ?? 0) <= (depth[dst] ?? 0)) {
          depth[src] = (depth[dst] ?? 0) + 1;
        }
      });
    }

    const layers = {};
    props.forEach((p) => {
      const d = depth[p.name] || 0;
      if (!layers[d]) layers[d] = [];
      layers[d].push(p);
    });

    const maxDepth = Math.max(...Object.keys(layers).map(Number), 0);
    const width = 880;
    const height = 520;
    const pos = {};

    Object.entries(layers).forEach(([dStr, list]) => {
      const d = Number(dStr);
      const y = maxDepth === 0 ? height / 2 : 70 + (d / Math.max(maxDepth, 1)) * (height - 140);
      list.sort((a, b) => b.pagerank - a.pagerank);
      list.forEach((p, idx) => {
        const x = ((idx + 1) / (list.length + 1)) * (width - 80) + 40;
        pos[p.name] = { x, y };
      });
    });

    const defs = `
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="22" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#64748b" />
        </marker>
      </defs>`;

    const edgesSvg = state.edges
      .map(([src, dst]) => {
        const a = pos[src];
        const b = pos[dst];
        if (!a || !b) return "";
        return `<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="#475569" stroke-width="1.8" marker-end="url(#arrow)" />`;
      })
      .join("");

    const nodesSvg = props
      .map((p) => {
        const pt = pos[p.name];
        const r = 14 + Math.min(18, p.pagerank * 80);
        const fill = STATUS_COLORS[p.machine_status] || "#94a3b8";
        const short = p.name.split(".").pop();
        return `
          <g class="graph-node" data-name="${esc(p.name)}" style="cursor:pointer">
            <circle cx="${pt.x}" cy="${pt.y}" r="${r}" fill="${fill}" fill-opacity="0.88" stroke="#0f172a" stroke-width="2" />
            <text x="${pt.x}" y="${pt.y + r + 14}" fill="#e2e8f0" font-size="11" text-anchor="middle">${esc(short)}</text>
          </g>`;
      })
      .join("");

    svg.innerHTML = defs + edgesSvg + nodesSvg;

    svg.querySelectorAll(".graph-node").forEach((el) => {
      el.addEventListener("click", () => {
        const p = state.propositions[el.getAttribute("data-name")];
        if (!p) return;
        document.getElementById("node-inspector").innerHTML = `
          <h3><code>${esc(p.name)}</code></h3>
          <p>${statusPair(p)}</p>
          <p><strong>PageRank:</strong> ${p.pagerank.toFixed(4)}</p>
          <p><strong>Author:</strong> <code>${esc(p.author)}</code></p>
          <p><strong>Type:</strong></p>
          <pre style="white-space:pre-wrap;font-size:0.8rem;background:#0b1220;padding:8px;border-radius:6px">${esc(p.type_pretty)}</pre>
          <p><strong>Direct Domino:</strong> ${p.direct_domino_count} | <strong>Downstream:</strong> ${p.total_downstream_count}</p>
          <p><strong>Approval:</strong> ${p.approval_points.toFixed(0)} / ${p.approval_threshold.toFixed(0)} pt</p>
          ${p.disproved_by ? `<p class="warn-badge">Disproved by ${esc(p.disproved_by)}</p>` : ""}
          ${p.has_disproved_dependency ? `<p class="warn-badge">Depends on disproved proposition</p>` : ""}
        `;
      });
    });
  }

  function renderLeaderboard(state) {
    const users = Object.values(state.users);
    const solvers = users
      .filter((u) => u.verified_count > 0 || u.solver_score > 0)
      .sort((a, b) => b.solver_score - a.solver_score || b.verified_count - a.verified_count);

    const reviewers = [...users].sort(
      (a, b) => b.reviewer_score - a.reviewer_score || b.external_boost - a.external_boost
    );

    document.getElementById("solver-table").innerHTML = solvers.length
      ? `<table><thead><tr><th>#</th><th>User</th><th>Solver Score</th><th>Verified</th></tr></thead><tbody>
          ${solvers
            .map(
              (u, i) =>
                `<tr><td>${i + 1}</td><td><code>${esc(u.username)}</code></td><td>${u.solver_score.toFixed(4)}</td><td>${u.verified_count}</td></tr>`
            )
            .join("")}
        </tbody></table>`
      : `<p style="padding:16px" class="muted">No verified theorems yet.</p>`;

    document.getElementById("reviewer-table").innerHTML = `
      <table><thead><tr><th>#</th><th>User</th><th>Reviewer Score</th><th>Boost</th><th>Delta</th><th>Penalties</th></tr></thead><tbody>
        ${reviewers
          .map(
            (u, i) => `
          <tr>
            <td>${i + 1}</td>
            <td><code>${esc(u.username)}</code>${u.credentials.length ? `<div class="type-snippet">${esc(u.credentials.join(", "))}</div>` : ""}</td>
            <td><strong>${u.reviewer_score.toFixed(1)}</strong></td>
            <td>${u.external_boost.toFixed(1)}</td>
            <td>${u.community_delta >= 0 ? "+" : ""}${u.community_delta.toFixed(1)}</td>
            <td>-${u.penalties.toFixed(1)}</td>
          </tr>`
          )
          .join("")}
      </tbody></table>`;
  }

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    });
  });

  ["search-input", "filter-machine", "filter-review"].forEach((id) => {
    document.getElementById(id).addEventListener("input", () => {
      if (vaultState) renderAllProps(vaultState);
    });
  });

  fetch("./state.json")
    .then((r) => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    })
    .then((state) => {
      vaultState = state;
      renderKpis(state);
      renderUnsolved(state);
      renderReviewQueue(state);
      renderAllProps(state);
      renderGraph(state);
      renderLeaderboard(state);
    })
    .catch((err) => {
      document.getElementById("meta-info").textContent = `Failed to load state.json: ${err.message}`;
    });
})();
