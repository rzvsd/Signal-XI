"""Static operator dashboard shell."""

from __future__ import annotations


OPERATOR_DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Signal XI Operator</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #101216;
      --panel: #181b21;
      --panel-soft: #20242c;
      --text: #f2f4f8;
      --muted: #a9b0bd;
      --line: #323844;
      --ready: #3fbf7f;
      --warn: #f0b84d;
      --blocked: #f06464;
      --missing: #8792a3;
      --accent: #7cc7ff;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font: 14px/1.45 system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    header, main { max-width: 1180px; margin: 0 auto; padding: 16px; }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      border-bottom: 1px solid var(--line);
    }
    h1 { margin: 0; font-size: 20px; font-weight: 700; letter-spacing: 0; }
    h2 { margin: 0 0 10px; font-size: 15px; letter-spacing: 0; }
    .auth { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; justify-content: flex-end; }
    input, button {
      height: 34px;
      border: 1px solid var(--line);
      background: var(--panel-soft);
      color: var(--text);
      border-radius: 6px;
      padding: 0 10px;
      font: inherit;
    }
    button { cursor: pointer; min-width: 82px; }
    button:hover { border-color: var(--muted); }
    .grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
    .wide { grid-column: span 2; }
    section {
      min-width: 0;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 14px;
    }
    .status-row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin-top: 8px; }
    .pill {
      display: inline-flex;
      align-items: center;
      min-height: 24px;
      border-radius: 999px;
      padding: 2px 9px;
      background: var(--panel-soft);
      border: 1px solid var(--line);
      color: var(--muted);
      font-size: 12px;
      white-space: nowrap;
    }
    .pill.ready { color: var(--ready); }
    .pill.warn { color: var(--warn); }
    .pill.blocked, .pill.error { color: var(--blocked); }
    .pill.missing { color: var(--missing); }
    .action { border-color: var(--accent); color: var(--accent); }
    .ev-row { background: rgba(63, 191, 127, 0.08); }
    .ev-label { color: var(--ready); font-weight: 700; }
    .toolbar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-bottom: 10px; }
    select {
      height: 34px;
      border: 1px solid var(--line);
      background: var(--panel-soft);
      color: var(--text);
      border-radius: 6px;
      padding: 0 10px;
      font: inherit;
      min-width: 280px;
    }
    .hit { color: var(--ready); font-weight: 700; }
    .miss { color: var(--blocked); font-weight: 700; }
    dl { display: grid; grid-template-columns: 150px minmax(0, 1fr); gap: 6px 10px; margin: 0; }
    dt { color: var(--muted); }
    dd { margin: 0; min-width: 0; overflow-wrap: anywhere; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th, td { text-align: left; border-top: 1px solid var(--line); padding: 7px 6px; vertical-align: top; }
    th { color: var(--muted); font-weight: 600; }
    .muted { color: var(--muted); }
    .error-text { color: var(--blocked); }
    pre {
      overflow: auto;
      max-height: 360px;
      margin: 0;
      padding: 10px;
      background: #0b0d10;
      border: 1px solid var(--line);
      border-radius: 6px;
      font-size: 12px;
    }
    @media (max-width: 900px) {
      header { align-items: flex-start; flex-direction: column; }
      .auth { width: 100%; justify-content: flex-start; }
      input { flex: 1; min-width: 190px; }
      .grid { grid-template-columns: 1fr; }
      .wide { grid-column: span 1; }
    }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>Signal XI Operator</h1>
      <div id="subtitle" class="muted">Read-only production dashboard</div>
    </div>
    <div class="auth">
      <input id="key" type="password" autocomplete="off" placeholder="Operator API key">
      <button id="load" type="button">Refresh</button>
      <button id="run-now" class="action" type="button">Run now</button>
      <button id="clear" type="button">Clear</button>
    </div>
  </header>
  <main>
    <div id="message" class="status-row"></div>
    <div class="grid" aria-live="polite">
      <section>
        <h2>Run State</h2>
        <dl id="run-state"></dl>
      </section>
      <section>
        <h2>Readiness Checks</h2>
        <div id="readiness"></div>
      </section>
      <section>
        <h2>Artifacts</h2>
        <div id="artifacts"></div>
      </section>
      <section class="wide">
        <h2>Signal Digest</h2>
        <div id="digest"></div>
      </section>
      <section class="wide">
        <h2>All Games</h2>
        <div id="all-games"></div>
      </section>
      <section class="wide">
        <h2>Round History</h2>
        <div class="toolbar">
          <select id="round-select" aria-label="Historical round selector"></select>
          <button id="load-round" type="button">Load round</button>
        </div>
        <div id="round-history"></div>
      </section>
      <section>
        <h2>Model Health</h2>
        <div id="model"></div>
      </section>
      <section class="wide">
        <h2>Historical Performance</h2>
        <div id="performance"></div>
      </section>
      <section class="wide">
        <h2>Ensemble Optimizer</h2>
        <div id="optimizer"></div>
      </section>
      <section class="wide">
        <h2>Latest Production Run</h2>
        <pre id="production-run">{}</pre>
      </section>
      <section>
        <h2>Data Quality</h2>
        <div id="quality"></div>
      </section>
    </div>
  </main>
  <script>
    let operatorKey = sessionStorage.getItem("signalXiOperatorKey") || "";
    const keyInput = document.getElementById("key");
    keyInput.value = operatorKey;

    function setMessage(text, kind) {
      document.getElementById("message").innerHTML =
        text ? `<span class="pill ${kind || ""}">${escapeHtml(text)}</span>` : "";
    }

    function escapeHtml(value) {
      return String(value ?? "").replace(/[&<>"']/g, (char) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
      }[char]));
    }

    function artifact(payload, name) {
      return (payload.artifacts && payload.artifacts[name]) || { status: "MISSING", payload: null };
    }

    function statusClass(value) {
      const lowered = String(value || "").toLowerCase();
      if (lowered.includes("ready") || lowered.includes("pass")) return "ready";
      if (lowered.includes("warn") || lowered.includes("lean")) return "warn";
      if (lowered.includes("missing")) return "missing";
      if (lowered.includes("blocked") || lowered.includes("error") || lowered.includes("fail")) return "blocked";
      return "";
    }

    function renderDefinitionList(target, rows) {
      document.getElementById(target).innerHTML = rows.map(([key, value]) =>
        `<dt>${escapeHtml(key)}</dt><dd>${escapeHtml(value)}</dd>`
      ).join("");
    }

    function renderArtifactTable(payload) {
      const rows = Object.entries(payload.artifacts || {}).map(([name, item]) =>
        `<tr><td>${escapeHtml(name)}</td><td><span class="pill ${statusClass(item.status)}">${escapeHtml(item.status)}</span></td><td>${escapeHtml(item.path || "")}</td></tr>`
      ).join("");
      document.getElementById("artifacts").innerHTML = `<table><thead><tr><th>Name</th><th>Status</th><th>Path</th></tr></thead><tbody>${rows}</tbody></table>`;
    }

    function renderChecks(readiness) {
      const checks = readiness.checks || [];
      if (!checks.length) {
        document.getElementById("readiness").innerHTML = '<span class="muted">No readiness checks available.</span>';
        return;
      }
      document.getElementById("readiness").innerHTML = checks.map((check) =>
        `<div class="status-row"><span class="pill ${statusClass(check.status)}">${escapeHtml(check.status)}</span><span>${escapeHtml(check.check)}</span><span class="muted">${escapeHtml(check.summary || "")}</span></div>`
      ).join("");
    }

    function renderDigest(digest) {
      const staking = digest.staking || {};
      const board = digest.board_counts || {};
      const paper = digest.paper_settlement && digest.paper_settlement.after && digest.paper_settlement.after.summary || {};
      renderDefinitionList("digest", [
        ["Production", digest.production_status || digest.run_status || "unknown"],
        ["Total predictions", board.total_predictions ?? ""],
        ["Value candidates", board.value_candidates ?? ""],
        ["Stake decisions", staking.decision_count ?? ""],
        ["Total stake", staking.total_stake ?? ""],
        ["Paper P/L", paper.profit_loss ?? ""],
        ["Paper ROI", paper.roi ?? ""]
      ]);
    }

    function selectionLabel(row, selection) {
      if (selection === "HOME") return row.home_team || "Home";
      if (selection === "AWAY") return row.away_team || "Away";
      if (selection === "DRAW") return "Draw";
      return selection || "";
    }

    function shortNumber(value) {
      if (value === null || value === undefined || value === "") return "";
      const number = Number(value);
      return Number.isFinite(number) ? number.toFixed(3) : value;
    }

    function marketCell(game, market) {
      const data = game.market_predictions && game.market_predictions[market];
      if (!data || !data.probabilities) return '<span class="muted">n/a</span>';
      const selection = data.top_selection || Object.keys(data.probabilities).sort((a, b) => data.probabilities[b] - data.probabilities[a])[0];
      return `${escapeHtml(selection)}<br><span class="muted">${shortNumber(data.probabilities[selection])}</span>`;
    }

    function renderAllGames(digest) {
      const games = digest.all_games || [];
      if (!games.length) {
        document.getElementById("all-games").innerHTML = '<span class="muted">No games in the latest board yet.</span>';
        return;
      }
      const rows = games.map((game) => {
        const isValue = !!game.is_value_candidate;
        const signal = isValue ? "EV" : "No bet";
        return `<tr class="${isValue ? "ev-row" : ""}">
          <td><strong>${escapeHtml(game.match_label || game.canonical_match_id)}</strong><br><span class="muted">${escapeHtml(game.kickoff_utc || "")}</span></td>
          <td><span class="${isValue ? "ev-label" : "muted"}">${signal}</span><br><span class="muted">${escapeHtml(game.signal_label || game.recommendation_flag || "")}</span></td>
          <td>${escapeHtml(selectionLabel(game, game.top_selection))}<br><span class="muted">${shortNumber(game.top_probability)}</span></td>
          <td>${marketCell(game, "OU_2_5")}</td>
          <td>${marketCell(game, "BTTS")}</td>
          <td>${shortNumber(game.home_expected_goals)} - ${shortNumber(game.away_expected_goals)}</td>
          <td>${shortNumber(game.edge_selected)}</td>
          <td>${escapeHtml(game.decimal_odds || "")}</td>
          <td>${escapeHtml(game.stake_amount || "")}</td>
        </tr>`;
      }).join("");
      document.getElementById("all-games").innerHTML =
        `<table><thead><tr><th>Match</th><th>Signal</th><th>1X2</th><th>O/U 2.5</th><th>GG/NG</th><th>xG</th><th>Edge</th><th>Odds</th><th>Stake</th></tr></thead><tbody>${rows}</tbody></table>`;
    }

    function yesNo(value) {
      return value ? '<span class="hit">hit</span>' : '<span class="miss">miss</span>';
    }

    function renderRoundBacktest(payload) {
      if (!payload || payload.run_status !== "READY") {
        document.getElementById("round-history").innerHTML =
          `<span class="muted">${escapeHtml(payload && payload.reason || "No round loaded yet.")}</span>`;
        return;
      }
      const metrics = payload.metrics || {};
      const rows = (payload.matches || []).map((game) => `
        <tr>
          <td><strong>${escapeHtml(game.home_team)}</strong></td>
          <td><strong>${escapeHtml(game.away_team)}</strong></td>
          <td>${escapeHtml(game.score)}</td>
          <td>${escapeHtml(game.kickoff_utc || "")}</td>
          <td>${escapeHtml(game.pred_1x2)} ${shortNumber(game.pred_1x2_prob)}<br><span class="muted">actual ${escapeHtml(game.actual_1x2)} / ${yesNo(game.correct_1x2_lean)}</span></td>
          <td>${escapeHtml(game.picker_decision_1x2)}<br><span class="muted">${escapeHtml(game.picker_rejection_1x2 || "")}</span></td>
          <td>${escapeHtml(game.pred_ou_2_5)} ${shortNumber(game.pred_ou_2_5_prob)}<br><span class="muted">actual ${escapeHtml(game.actual_ou_2_5)} / ${yesNo(game.correct_ou_2_5)}</span></td>
          <td>${escapeHtml(game.pred_gg_ng)} ${shortNumber(game.pred_gg_ng_prob)}<br><span class="muted">actual ${escapeHtml(game.actual_gg_ng)} / ${yesNo(game.correct_gg_ng)}</span></td>
          <td>${shortNumber(game.home_xg_proxy)} - ${shortNumber(game.away_xg_proxy)}</td>
          <td>${escapeHtml(game.train_matches_before_kickoff)}</td>
        </tr>
      `).join("");
      document.getElementById("round-history").innerHTML = `
        <div class="status-row">
          <span class="pill ready">Walk-forward</span>
          <span class="pill">1X2 ${percent(metrics["1x2_lean_accuracy"])}</span>
          <span class="pill">O/U ${percent(metrics.ou_2_5_accuracy)}</span>
          <span class="pill">GG/NG ${percent(metrics.gg_ng_accuracy)}</span>
          <span class="pill">1X2 bets ${escapeHtml(metrics["1x2_picker_bets"] ?? "")}</span>
          <span class="pill">ROI ${percent(metrics.roi)}</span>
        </div>
        <p class="muted">${escapeHtml(payload.leakage_policy || "")}</p>
        <p class="muted">${escapeHtml(payload.odds_note || "")}</p>
        <table><thead><tr><th>Home</th><th>Away</th><th>Score</th><th>Kickoff</th><th>1X2 lean</th><th>1X2 picker</th><th>O/U 2.5</th><th>GG/NG</th><th>xG</th><th>Train rows</th></tr></thead><tbody>${rows}</tbody></table>
      `;
    }

    async function loadRoundList() {
      const headers = operatorKey ? { "x-signal-xi-key": operatorKey } : {};
      const select = document.getElementById("round-select");
      try {
        const response = await fetch("/operator/rounds?limit=16", { headers });
        if (!response.ok) return;
        const payload = await response.json();
        select.innerHTML = (payload.rounds || []).map((round) =>
          `<option value="${escapeHtml(round.round_id)}">${escapeHtml(round.label)} (${escapeHtml(round.match_count)} games)</option>`
        ).join("");
        if (select.value) await loadSelectedRound();
      } catch (error) {
        document.getElementById("round-history").innerHTML = `<span class="error-text">${escapeHtml(error.message)}</span>`;
      }
    }

    async function loadSelectedRound() {
      operatorKey = keyInput.value;
      if (operatorKey) sessionStorage.setItem("signalXiOperatorKey", operatorKey);
      const headers = operatorKey ? { "x-signal-xi-key": operatorKey } : {};
      const roundId = document.getElementById("round-select").value;
      if (!roundId) return;
      document.getElementById("round-history").innerHTML = '<span class="muted">Loading round backtest...</span>';
      try {
        const response = await fetch(`/operator/round-backtest?round_id=${encodeURIComponent(roundId)}`, { headers });
        if (!response.ok) {
          document.getElementById("round-history").innerHTML = `<span class="error-text">HTTP ${response.status}</span>`;
          return;
        }
        renderRoundBacktest(await response.json());
      } catch (error) {
        document.getElementById("round-history").innerHTML = `<span class="error-text">${escapeHtml(error.message)}</span>`;
      }
    }

    function renderQuality(quality) {
      const summary = quality.summary || {};
      renderDefinitionList("quality", [
        ["Run status", quality.run_status || "missing"],
        ["Production scope", quality.production_scope_status || ""],
        ["Total matches", summary.total_matches ?? ""],
        ["Finished", summary.finished_matches ?? ""],
        ["Missing odds", summary.missing_odds ?? ""],
        ["Missing stats", summary.missing_finished_stats ?? ""]
      ]);
    }

    function renderModel(model) {
      const metrics = model.metrics || {};
      renderDefinitionList("model", [
        ["Status", model.status || "missing"],
        ["Training matches", metrics.training_match_count ?? ""],
        ["Stored predictions", metrics.stored_prediction_count ?? ""],
        ["Edge count", metrics.edge_count ?? ""],
        ["Notes", (model.notes || []).join("; ")]
      ]);
    }

    function metricValue(metrics, prefix) {
      const key = Object.keys(metrics || {}).find((name) => name.startsWith(prefix));
      return key ? metrics[key] : "";
    }

    function percent(value) {
      if (value === null || value === undefined || value === "") return "";
      const number = Number(value);
      return Number.isFinite(number) ? `${(number * 100).toFixed(1)}%` : value;
    }

    function renderPerformance(performance) {
      const markets = performance.markets || {};
      const labels = { "1X2": "1X2", "OU_2_5": "Over/Under 2.5", "BTTS": "GG/NG" };
      const rows = Object.entries(markets).map(([market, data]) => {
        const best = data.best_model || "";
        const production = data.production_model || "";
        const metrics = best && data.metrics ? data.metrics[best] || {} : {};
        const productionMetrics = data.production_metrics || {};
        return `<tr>
          <td><strong>${escapeHtml(labels[market] || market)}</strong></td>
          <td>${escapeHtml(production)}</td>
          <td>${percent(productionMetrics.accuracy_secondary)}</td>
          <td>${escapeHtml(best)}</td>
          <td>${percent(metrics.accuracy_secondary)}</td>
          <td>${escapeHtml(metrics.sample_size ?? "")}</td>
          <td>${shortNumber(metricValue(metrics, "brier_"))}</td>
          <td>${shortNumber(metrics.log_loss)}</td>
        </tr>`;
      }).join("");
      if (!rows) {
        document.getElementById("performance").innerHTML = '<span class="muted">No historical performance report yet.</span>';
        return;
      }
      document.getElementById("performance").innerHTML =
        `<table><thead><tr><th>Market</th><th>Production model</th><th>Production correct</th><th>Best benchmark</th><th>Best correct</th><th>Tested games</th><th>Brier</th><th>Log loss</th></tr></thead><tbody>${rows}</tbody></table>`;
    }

    function renderOptimizer(optimizer, acceptedStrategies) {
      const markets = optimizer.markets || {};
      const labels = { "1X2": "1X2", "OU_2_5": "Over/Under 2.5", "BTTS": "GG/NG" };
      const rows = Object.entries(markets).map(([market, data]) => {
        const best = data.best || {};
        const baseline = data.baseline || {};
        const acceptance = data.acceptance || {};
        const selected = data.selection_optimizer && data.selection_optimizer.best || {};
        const lean = data.accuracy_lean && data.accuracy_lean.selected && data.accuracy_lean.selected.holdout || {};
        return `<tr>
          <td><strong>${escapeHtml(labels[market] || market)}</strong></td>
          <td><span class="pill ${statusClass(acceptance.status)}">${escapeHtml(acceptance.status || "")}</span></td>
          <td>${escapeHtml(data.epochs_evaluated ?? "")}</td>
          <td>${escapeHtml(data.tested_games ?? "")}</td>
          <td>${percent(baseline.accuracy)}</td>
          <td>${percent(best.accuracy)}</td>
          <td>${escapeHtml(selected.selected_bets ?? "")}</td>
          <td>${percent(selected.winrate)}</td>
          <td>${percent(selected.roi)}</td>
          <td>${escapeHtml(lean.selected_bets ?? "")}</td>
          <td>${percent(lean.winrate)}</td>
          <td>${percent(lean.roi)}</td>
          <td>${shortNumber(best.brier)}</td>
          <td>${shortNumber(best.log_loss)}</td>
        </tr>`;
      });
      const lockedMarkets = acceptedStrategies.markets || {};
      Object.entries(lockedMarkets).forEach(([market, data]) => {
        if (markets[market]) return;
        rows.push(`<tr>
          <td><strong>${escapeHtml(labels[market] || market)}</strong></td>
          <td><span class="pill ready">LOCKED_ACCEPTED</span></td>
          <td class="muted">locked</td>
          <td>${escapeHtml(data.available_games ?? "")}</td>
          <td class="muted">-</td>
          <td class="muted">-</td>
          <td>${escapeHtml(data.selected_bets ?? "")}</td>
          <td>${percent(data.winrate)}</td>
          <td>${percent(data.roi)}</td>
          <td class="muted">-</td>
          <td class="muted">-</td>
          <td class="muted">-</td>
          <td class="muted">-</td>
          <td class="muted">-</td>
        </tr>`);
      });
      const htmlRows = rows.join("");
      if (!htmlRows) {
        document.getElementById("optimizer").innerHTML = '<span class="muted">No optimizer run yet.</span>';
        return;
      }
      document.getElementById("optimizer").innerHTML =
        `<table><thead><tr><th>Market</th><th>Status</th><th>Epochs</th><th>Games</th><th>Baseline correct</th><th>Best correct</th><th>Value selected</th><th>Value correct</th><th>Value ROI</th><th>Lean selected</th><th>Lean correct</th><th>Lean ROI</th><th>Brier</th><th>Log loss</th></tr></thead><tbody>${htmlRows}</tbody></table>`;
    }

    function render(payload) {
      const readiness = artifact(payload, "readiness").payload || {};
      const production = artifact(payload, "production_run").payload || {};
      const digest = artifact(payload, "signal_digest").payload || {};
      const performance = artifact(payload, "performance").payload || {};
      const optimizer = artifact(payload, "ensemble_optimizer").payload || {};
      const acceptedStrategies = artifact(payload, "accepted_strategies").payload || {};
      const model = artifact(payload, "model_health").payload || {};
      const quality = artifact(payload, "data_quality").payload || {};

      renderDefinitionList("run-state", [
        ["Generated", payload.generated_at || ""],
        ["Readiness", readiness.run_status || "missing"],
        ["Production run", production.run_status || "missing"],
        ["Digest", digest.run_status || "missing"],
        ["Model", model.status || "missing"],
        ["Data quality", quality.production_scope_status || quality.run_status || "missing"]
      ]);
      renderChecks(readiness);
      renderArtifactTable(payload);
      renderDigest(digest);
      renderAllGames(digest);
      renderModel(model);
      renderPerformance(performance);
      renderOptimizer(optimizer, acceptedStrategies);
      renderQuality(quality);
      document.getElementById("production-run").textContent = JSON.stringify(production, null, 2);
      setMessage("State refreshed", "ready");
      loadRoundList();
    }

    async function loadState() {
      operatorKey = keyInput.value;
      if (operatorKey) sessionStorage.setItem("signalXiOperatorKey", operatorKey);
      const headers = operatorKey ? { "x-signal-xi-key": operatorKey } : {};
      setMessage("Loading state...", "");
      try {
        const response = await fetch("/operator/state", { headers });
        if (!response.ok) {
          setMessage(`State request failed: HTTP ${response.status}`, "blocked");
          return;
        }
        render(await response.json());
      } catch (error) {
        setMessage(`State request failed: ${error.message}`, "blocked");
      }
    }

    async function runNow() {
      operatorKey = keyInput.value;
      if (operatorKey) sessionStorage.setItem("signalXiOperatorKey", operatorKey);
      const headers = operatorKey ? { "x-signal-xi-key": operatorKey } : {};
      setMessage("Running Signal XI now. This can take a little while...", "warn");
      try {
        const response = await fetch("/operator/run-now?bankroll=1000&limit=100", {
          method: "POST",
          headers
        });
        if (!response.ok) {
          setMessage(`Run now failed: HTTP ${response.status}`, "blocked");
          return;
        }
        const payload = await response.json();
        setMessage(`Run now finished: ${payload.run_status}`, statusClass(payload.run_status));
        await loadState();
      } catch (error) {
        setMessage(`Run now failed: ${error.message}`, "blocked");
      }
    }

    document.getElementById("load").addEventListener("click", loadState);
    document.getElementById("run-now").addEventListener("click", runNow);
    document.getElementById("load-round").addEventListener("click", loadSelectedRound);
    document.getElementById("clear").addEventListener("click", () => {
      operatorKey = "";
      keyInput.value = "";
      sessionStorage.removeItem("signalXiOperatorKey");
      setMessage("Operator key cleared from this browser session.", "missing");
    });
  </script>
</body>
</html>
"""
