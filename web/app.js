const state = {
  summary: null,
  prediction: null,
};

const els = {
  apiStatus: document.querySelector("#apiStatus"),
  refreshButton: document.querySelector("#refreshButton"),
  predictForm: document.querySelector("#predictForm"),
  backtestForm: document.querySelector("#backtestForm"),
  dateInput: document.querySelector("#dateInput"),
  countInput: document.querySelector("#countInput"),
  saveInput: document.querySelector("#saveInput"),
  limitInput: document.querySelector("#limitInput"),
  metricsGrid: document.querySelector("#metricsGrid"),
  latestDraw: document.querySelector("#latestDraw"),
  dataRange: document.querySelector("#dataRange"),
  predictionList: document.querySelector("#predictionList"),
  savedPath: document.querySelector("#savedPath"),
  redCharts: document.querySelector("#redCharts"),
  blueCharts: document.querySelector("#blueCharts"),
  recentTable: document.querySelector("#recentTable"),
  backtestResult: document.querySelector("#backtestResult"),
};

function todayIso() {
  const now = new Date();
  const tzOffset = now.getTimezoneOffset() * 60000;
  return new Date(now.getTime() - tzOffset).toISOString().slice(0, 10);
}

function ball(number, color = "red") {
  return `<span class="ball ${color}">${String(number).padStart(2, "0")}</span>`;
}

function balls(numbers, color = "red") {
  return numbers.map((number) => ball(number, color)).join("");
}

async function fetchJson(url) {
  const response = await fetch(url);
  const payload = await response.json();
  if (!response.ok || payload.error) {
    throw new Error(payload.error || `请求失败: ${response.status}`);
  }
  return payload;
}

function setStatus(text, isError = false) {
  els.apiStatus.textContent = text;
  els.apiStatus.classList.toggle("error", isError);
}

function metric(label, value, hint) {
  return `
    <article class="metric">
      <span>${label}</span>
      <strong>${value}</strong>
      <small>${hint}</small>
    </article>
  `;
}

function renderSummary(summary) {
  state.summary = summary;
  els.metricsGrid.innerHTML = [
    metric("历史期数", summary.total_draws, `${summary.date_start} 至 ${summary.date_end}`),
    metric("最新期号", summary.latest.issue, summary.latest.date),
    metric("红球热号", summary.observations.red_hot[0].label, `近 120 期 ${summary.observations.red_hot[0].value} 次`),
    metric("蓝球热号", summary.observations.blue_hot[0].label, `近 120 期 ${summary.observations.blue_hot[0].value} 次`),
  ].join("");

  els.dataRange.textContent = `${summary.date_start} - ${summary.date_end}`;
  els.latestDraw.innerHTML = `
    <div class="latest-meta">
      <strong>${summary.latest.issue}</strong>
      <span>${summary.latest.date}</span>
    </div>
    <div class="balls">${balls(summary.latest.reds, "red")}${ball(summary.latest.blue, "blue")}</div>
  `;

  els.redCharts.innerHTML = [
    chart("近期热红", summary.observations.red_hot, "red"),
    chart("红球遗漏", summary.observations.red_omission, "neutral"),
    chart("模型高分", summary.observations.red_scores, "red"),
  ].join("");

  els.blueCharts.innerHTML = [
    chart("近期热蓝", summary.observations.blue_hot, "blue"),
    chart("蓝球遗漏", summary.observations.blue_omission, "neutral"),
    chart("模型高分", summary.observations.blue_scores, "blue"),
  ].join("");

  els.recentTable.innerHTML = summary.recent_draws
    .map(
      (draw) => `
        <tr>
          <td>${draw.issue}</td>
          <td>${draw.date}</td>
          <td><div class="mini-balls">${balls(draw.reds, "red")}</div></td>
          <td><div class="mini-balls">${ball(draw.blue, "blue")}</div></td>
        </tr>
      `
    )
    .join("");
}

function chart(title, rows, color) {
  const max = rows.reduce((value, row) => Math.max(value, Number(row.value)), 0) || 1;
  const fillClass = color === "blue" ? "blue-fill" : color === "neutral" ? "neutral-fill" : "";
  return `
    <div>
      <div class="chart-title">
        <span>${title}</span>
        <span>Top ${rows.length}</span>
      </div>
      <div class="bar-list">
        ${rows
          .map((row) => {
            const width = Math.max(5, (Number(row.value) / max) * 100);
            return `
              <div class="bar-row">
                <span class="bar-label">${row.label}</span>
                <span class="bar-track"><span class="bar-fill ${fillClass}" style="width:${width}%"></span></span>
                <span class="bar-value">${row.value}</span>
              </div>
            `;
          })
          .join("")}
      </div>
    </div>
  `;
}

function renderPredictions(payload) {
  state.prediction = payload;
  els.savedPath.textContent = payload.saved ? "已保存" : "未保存";
  els.predictionList.classList.remove("empty-state");
  els.predictionList.innerHTML = payload.predictions
    .map(
      (item) => `
        <article class="prediction-card">
          <span class="rank">${item.rank}</span>
          <div class="prediction-main">
            <div class="balls">${balls(item.reds, "red")}${ball(item.blue, "blue")}</div>
            <div class="reasons">
              ${item.reasons.map((reason) => `<span class="reason">${reason}</span>`).join("")}
            </div>
          </div>
          <span class="score">${Number(item.score).toFixed(3)}</span>
        </article>
      `
    )
    .join("");
}

function renderBacktest(payload) {
  const distribution = payload.distribution.map((row) => `${row.hits}个=${row.count}`).join(" / ");
  els.backtestResult.classList.remove("muted-box");
  els.backtestResult.innerHTML = `
    <div class="backtest-grid">
      <div class="backtest-stat">
        <strong>${payload.red_3plus}/${payload.limit}</strong>
        <span>红球 3+ 命中</span>
      </div>
      <div class="backtest-stat">
        <strong>${payload.blue_hits}/${payload.limit}</strong>
        <span>蓝球命中</span>
      </div>
    </div>
    <p class="backtest-line">${distribution}</p>
  `;
}

async function loadSummary() {
  setStatus("读取中");
  const summary = await fetchJson("/api/summary");
  renderSummary(summary);
  setStatus("已连接");
}

async function generatePrediction() {
  const params = new URLSearchParams({
    date: els.dateInput.value || todayIso(),
    count: els.countInput.value || "5",
    save: els.saveInput.checked ? "true" : "false",
  });
  els.predictionList.className = "prediction-list empty-state";
  els.predictionList.textContent = "正在计算";
  const payload = await fetchJson(`/api/predict?${params.toString()}`);
  renderPredictions(payload);
}

async function runBacktest() {
  const params = new URLSearchParams({
    limit: els.limitInput.value || "30",
    count: els.countInput.value || "5",
  });
  els.backtestResult.className = "backtest-result muted-box";
  els.backtestResult.textContent = "正在回测";
  const payload = await fetchJson(`/api/backtest?${params.toString()}`);
  renderBacktest(payload);
}

function setBusy(element, busy) {
  element.disabled = busy;
}

els.predictForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = els.predictForm.querySelector("button");
  setBusy(button, true);
  try {
    await generatePrediction();
    setStatus("已生成");
  } catch (error) {
    setStatus(error.message, true);
    els.predictionList.className = "prediction-list empty-state";
    els.predictionList.textContent = error.message;
  } finally {
    setBusy(button, false);
  }
});

els.backtestForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = els.backtestForm.querySelector("button");
  setBusy(button, true);
  try {
    await runBacktest();
    setStatus("回测完成");
  } catch (error) {
    setStatus(error.message, true);
    els.backtestResult.className = "backtest-result muted-box";
    els.backtestResult.textContent = error.message;
  } finally {
    setBusy(button, false);
  }
});

els.refreshButton.addEventListener("click", async () => {
  try {
    await loadSummary();
    await generatePrediction();
  } catch (error) {
    setStatus(error.message, true);
  }
});

async function boot() {
  els.dateInput.value = todayIso();
  try {
    await loadSummary();
    await generatePrediction();
  } catch (error) {
    setStatus(error.message, true);
  }
  if (window.lucide) {
    window.lucide.createIcons();
  }
}

boot();
