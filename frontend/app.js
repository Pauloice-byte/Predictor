
const API = "/api";
const $ = (id) => document.getElementById(id);

let fixturesCache = [];
let activePage = "dashboard";

function adminKey() {
  return sessionStorage.getItem("predictor_admin_key") || "";
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };

  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  if (adminKey()) headers["X-Admin-Key"] = adminKey();

  const response = await fetch(`${API}${path}`, {
    ...options,
    headers,
  });

  const raw = await response.text();
  let data = null;

  try {
    data = raw ? JSON.parse(raw) : null;
  } catch {
    data = { detail: raw };
  }

  if (!response.ok) {
    throw new Error(data?.detail || `Request failed (${response.status})`);
  }

  return data;
}

function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;",
  })[char]);
}

function toast(message) {
  const element = $("toast");
  if (!element) return;

  element.textContent = message;
  element.classList.add("show");
  window.setTimeout(() => element.classList.remove("show"), 2800);
}

function message(id, value, error = false) {
  const element = $(id);
  if (!element) return;

  element.textContent = value || "";
  element.style.color = error ? "#ff6b78" : "";
}

function dateText(value) {
  if (!value) return "—";

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;

  return date.toLocaleString("en-GB", {
    timeZone: "Africa/Luanda",
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function percent(value) {
  if (value === null || value === undefined) return "—";
  return `${(Number(value) * 100).toFixed(1)}%`;
}

function odds(value) {
  if (value === null || value === undefined) return "—";
  return Number(value).toFixed(2);
}

function showPage(page) {
  activePage = page;

  document.querySelectorAll(".page").forEach((section) => {
    section.classList.toggle("active", section.id === `page-${page}`);
  });

  document.querySelectorAll(".nav-link").forEach((button) => {
    button.classList.toggle("active", button.dataset.page === page);
  });

  const titles = {
    dashboard: "Dashboard",
    fixtures: "Fixtures",
    analysis: "Match analysis",
    performance: "Performance",
    admin: "Administration",
  };

  $("pageTitle").textContent = titles[page] || "Predictor";
  $("sidebar")?.classList.remove("open");
}

function setDates() {
  const now = new Date();
  const formatted = now.toLocaleDateString("en-GB", {
    timeZone: "Africa/Luanda",
    weekday: "long",
    day: "2-digit",
    month: "long",
    year: "numeric",
  });

  if ($("currentDate")) $("currentDate").textContent = formatted;
  if ($("todayChip")) $("todayChip").textContent = formatted;
}

async function loadHealth() {
  try {
    const data = await api("/health");
    const status = $("systemStatus");

    if (status) {
      status.textContent = data.status === "ok" ? "System online" : "System issue";
    }
  } catch (error) {
    console.error("Health check:", error);
  }
}

async function loadPerformance() {
  try {
    const data = await api("/performance");

    if ($("statTotal")) $("statTotal").textContent = data.total ?? 0;
    if ($("statWinRate")) $("statWinRate").textContent =
      `${Number(data.success_rate || 0).toFixed(1)}%`;
    if ($("statWon")) $("statWon").textContent = data.won ?? 0;
    if ($("statPending")) $("statPending").textContent = data.pending ?? 0;

    if ($("performanceTotal")) $("performanceTotal").textContent = data.total ?? 0;
    if ($("performanceWon")) $("performanceWon").textContent = data.won ?? 0;
    if ($("performanceLost")) $("performanceLost").textContent = data.lost ?? 0;
    if ($("performanceRate")) $("performanceRate").textContent =
      `${Number(data.success_rate || 0).toFixed(1)}%`;
  } catch (error) {
    console.error("Performance:", error);
  }
}

function renderRecommendation(data) {
  const container = $("recommendationContainer");
  if (!container) return;

  if (!data) {
    container.innerHTML = `
      <div class="empty-state">
        <h3>No recommendation generated</h3>
        <p>Today's analysis has not been completed.</p>
      </div>`;
    return;
  }

  if (data.status === "no_pick") {
    container.innerHTML = `
      <div class="panel">
        <div class="recommendation-top">
          <strong>No qualifying accumulator</strong>
          <span class="pill pill-muted">NO PICK</span>
        </div>
        <p>${escapeHTML(data.note || "No selection met the rules.")}</p>
        <small>${escapeHTML(data.recommendation_date || "")}</small>
      </div>`;
    return;
  }

  const legs = (data.legs || []).map((leg) => `
    <div class="leg">
      <div>
        <strong>${escapeHTML(leg.home_team)} vs ${escapeHTML(leg.away_team)}</strong>
        <small>${dateText(leg.kickoff)}</small>
      </div>
      <div>
        <strong>${escapeHTML(leg.market)} · ${escapeHTML(leg.selection)}</strong>
        <small>Model probability: ${percent(leg.probability)}</small>
      </div>
      <strong>${odds(leg.odds)}</strong>
    </div>
  `).join("");

  container.innerHTML = `
    <div class="panel">
      <div class="recommendation-top">
        <strong>${escapeHTML(data.bookmaker || "Bookmaker")}</strong>
        <span class="pill">${escapeHTML(data.status)}</span>
      </div>
      <div class="recommendation-legs">${legs}</div>
      <div class="recommendation-metrics">
        <div class="metric"><span>Combined odds</span><strong>${odds(data.total_odds)}</strong></div>
        <div class="metric"><span>Estimated probability</span><strong>${percent(data.estimated_probability)}</strong></div>
        <div class="metric"><span>Expected value</span><strong>${percent(data.expected_value)}</strong></div>
      </div>
      <p class="recommendation-note">${escapeHTML(data.note || "")}</p>
    </div>`;
}

async function loadRecommendation() {
  try {
    renderRecommendation(await api("/recommendation/latest"));
  } catch (error) {
    $("recommendationContainer").innerHTML =
      `<div class="empty-state">${escapeHTML(error.message)}</div>`;
  }
}

function fixtureCard(fixture) {
  return `
    <article class="fixture-card panel">
      <div class="fixture-meta">
        ${escapeHTML(fixture.league_name)} · ${dateText(fixture.kickoff)}
      </div>
      <div class="fixture-teams">
        <strong>${escapeHTML(fixture.home_team)}</strong>
        <span>vs</span>
        <strong>${escapeHTML(fixture.away_team)}</strong>
      </div>
      <div class="fixture-actions">
        <span>${escapeHTML(fixture.status)}</span>
        <button class="secondary-button" data-analyse="${fixture.id}">Analyse</button>
      </div>
    </article>`;
}

function bindAnalysisButtons(root) {
  root.querySelectorAll("[data-analyse]").forEach((button) => {
    button.addEventListener("click", () => {
      const id = button.dataset.analyse;
      showPage("analysis");
      $("analysisFixture").value = id;
      showAnalysis(id);
    });
  });
}

function renderFixtureLists() {
  const dashboard = $("dashboardFixtures");
  const all = $("fixturesContainer");

  if (!fixturesCache.length) {
    if (dashboard) dashboard.innerHTML =
      '<div class="empty-state compact">No upcoming fixtures found.</div>';
    if (all) all.innerHTML =
      '<div class="empty-state">No upcoming fixtures found.</div>';
    return;
  }

  const cards = fixturesCache.map(fixtureCard).join("");

  if (dashboard) {
    dashboard.innerHTML = fixturesCache.slice(0, 5).map(fixtureCard).join("");
    bindAnalysisButtons(dashboard);
  }

  if (all) {
    all.innerHTML = cards;
    bindAnalysisButtons(all);
  }
}

function populateSelects() {
  const options = fixturesCache.map((fixture) => `
    <option value="${fixture.id}">
      ${escapeHTML(fixture.home_team)} vs ${escapeHTML(fixture.away_team)}
      · ${escapeHTML(fixture.league_name)}
    </option>
  `).join("");

  for (const id of ["analysisFixture", "oddsFixture"]) {
    const select = $(id);
    if (!select) continue;

    const first = id === "analysisFixture"
      ? "Choose a fixture"
      : "Select fixture";

    select.innerHTML = `<option value="">${first}</option>${options}`;
  }
}

async function loadFixtures() {
  try {
    fixturesCache = await api("/fixtures?days=7");
    renderFixtureLists();
    populateSelects();
  } catch (error) {
    $("fixturesContainer").innerHTML =
      `<div class="empty-state">${escapeHTML(error.message)}</div>`;
  }
}

async function showAnalysis(fixtureId) {
  const container = $("analysisContainer");
  if (!container || !fixtureId) return;

  container.innerHTML = '<div class="empty-state">Analysing match...</div>';

  try {
    const data = await api(`/fixtures/${fixtureId}/analysis`);

    if (!data.available) {
      container.innerHTML = `
        <div class="panel">
          <h3>Analysis unavailable</h3>
          <p>${escapeHTML(data.reason || "Insufficient data.")}</p>
        </div>`;
      return;
    }

    const expected = data.expected_goals || {};
    const marketRows = Object.entries(data.probabilities || {}).map(
      ([market, selections]) => `
        <div class="analysis-market">
          <h3>${escapeHTML(market.replaceAll("_", " "))}</h3>
          <div class="analysis-probabilities">
            ${Object.entries(selections).map(([name, value]) => `
              <div><span>${escapeHTML(name)}</span><strong>${percent(value)}</strong></div>
            `).join("")}
          </div>
        </div>`
    ).join("");

    container.innerHTML = `
      <div class="panel">
        <h2>${escapeHTML(data.home_team)} vs ${escapeHTML(data.away_team)}</h2>
        <p class="muted">${escapeHTML(data.league || "")}</p>
        <div class="recommendation-metrics">
          <div class="metric"><span>Home expected goals</span><strong>${Number(expected.home_expected_goals).toFixed(2)}</strong></div>
          <div class="metric"><span>Away expected goals</span><strong>${Number(expected.away_expected_goals).toFixed(2)}</strong></div>
          <div class="metric"><span>Forecast model</span><strong>TimesFM 2.5</strong></div>
        </div>
        ${marketRows}
        <p class="muted">Model: ${escapeHTML(data.model_version || "")}</p>
      </div>`;
  } catch (error) {
    container.innerHTML =
      `<div class="empty-state">${escapeHTML(error.message)}</div>`;
  }
}

async function loadHistory() {
  const container = $("historyContainer");
  if (!container) return;

  try {
    const history = await api("/history?limit=50");

    if (!history.length) {
      container.innerHTML =
        '<div class="empty-state compact">No recommendations recorded yet.</div>';
      return;
    }

    container.innerHTML = history.map((item) => `
      <article class="history-item">
        <div>
          <strong>${escapeHTML(item.recommendation_date)}</strong>
          <small>${item.legs?.length || 0} selections · Odds ${odds(item.total_odds)}</small>
        </div>
        <strong class="status-${escapeHTML(item.status)}">
          ${escapeHTML(item.status.replaceAll("_", " "))}
        </strong>
      </article>
    `).join("");
  } catch (error) {
    container.innerHTML =
      `<div class="empty-state">${escapeHTML(error.message)}</div>`;
  }
}

async function refreshAll() {
  await Promise.allSettled([
    loadHealth(),
    loadPerformance(),
    loadRecommendation(),
    loadFixtures(),
    loadHistory(),
  ]);
}

function updateAdminView() {
  const unlocked = Boolean(adminKey());
  $("adminLogin")?.classList.toggle("hidden", unlocked);
  $("adminPanel")?.classList.toggle("hidden", !unlocked);
}

async function login() {
  const key = $("adminPassword").value.trim();

  if (!key) {
    message("adminLoginMessage", "Enter the administrator key.", true);
    return;
  }

  try {
    const response = await fetch(`${API}/admin/verify`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Admin-Key": key,
      },
    });

    const data = await response.json();

    if (!response.ok || !data.authenticated) {
      throw new Error(data.detail || "Authentication failed.");
    }

    sessionStorage.setItem("predictor_admin_key", key);
    updateAdminView();
    message("adminLoginMessage", "Administration unlocked.");
    toast("Administration unlocked.");
  } catch (error) {
    sessionStorage.removeItem("predictor_admin_key");
    message("adminLoginMessage", error.message, true);
  }
}

async function postForm(path, values) {
  return api(path, {
    method: "POST",
    body: JSON.stringify(values),
  });
}

function formValues(form) {
  return Object.fromEntries(new FormData(form).entries());
}

async function saveFixture(event) {
  event.preventDefault();

  const form = event.currentTarget;
  const values = formValues(form);

  try {
    await postForm("/admin/fixtures", {
      league_id: 999999,
      league_name: values.competition || "Manual fixture",
      season: new Date(values.kickoff).getFullYear(),
      home_team: values.home_team,
      away_team: values.away_team,
      kickoff: new Date(values.kickoff).toISOString(),
    });

    form.reset();
    toast("Fixture saved.");
    await refreshAll();
  } catch (error) {
    toast(error.message);
  }
}

async function saveHistorical(event) {
  event.preventDefault();

  const form = event.currentTarget;
  const values = formValues(form);

  try {
    const created = await postForm("/admin/fixtures", {
      league_id: 999999,
      league_name: values.competition || "Manual historical result",
      season: new Date(values.match_date).getFullYear(),
      home_team: values.home_team,
      away_team: values.away_team,
      kickoff: `${values.match_date}T12:00:00Z`,
    });

    await postForm(`/admin/fixtures/${created.id}/result`, {
      home_goals: Number(values.home_goals),
      away_goals: Number(values.away_goals),
    });

    form.reset();
    toast("Historical result saved.");
    await refreshAll();
  } catch (error) {
    toast(error.message);
  }
}

async function saveOdds(event) {
  event.preventDefault();

  const form = event.currentTarget;
  const values = formValues(form);

  try {
    await postForm("/admin/odds", {
      fixture_id: Number(values.fixture_id),
      market: values.market,
      selection: values.selection,
      decimal_odds: Number(values.decimal_odds),
      bookmaker: values.bookmaker,
    });

    form.reset();
    form.elements.bookmaker.value = "PremierBet";
    toast("Odds saved.");
    await refreshAll();
  } catch (error) {
    toast(error.message);
  }
}

function parseCSVLine(line) {
  const cells = [];
  let current = "";
  let quoted = false;

  for (let i = 0; i < line.length; i++) {
    const char = line[i];

    if (char === '"' && line[i + 1] === '"' && quoted) {
      current += '"';
      i++;
    } else if (char === '"') {
      quoted = !quoted;
    } else if (char === "," && !quoted) {
      cells.push(current.trim());
      current = "";
    } else {
      current += char;
    }
  }

  cells.push(current.trim());
  return cells;
}

async function importCSV(event) {
  event.preventDefault();

  const file = event.currentTarget.elements.file.files[0];
  if (!file) return;

  try {
    const lines = (await file.text()).split(/\r?\n/).filter(Boolean);
    if (lines.length < 2) throw new Error("CSV has no data rows.");

    const headers = parseCSVLine(lines[0]).map((h) => h.toLowerCase());
    const index = (name) => headers.indexOf(name);

    const required = [
      "match_date", "home_team", "away_team", "home_goals", "away_goals"
    ];

    for (const name of required) {
      if (index(name) < 0) throw new Error(`Missing CSV column: ${name}`);
    }

    let saved = 0;

    for (const line of lines.slice(1)) {
      const cells = parseCSVLine(line);
      if (cells.length < headers.length) continue;

      const get = (name) => cells[index(name)];
      const result = await postForm("/admin/fixtures", {
        league_id: 999999,
        league_name: get("competition") || "CSV historical result",
        season: new Date(get("match_date")).getFullYear(),
        home_team: get("home_team"),
        away_team: get("away_team"),
        kickoff: `${get("match_date")}T12:00:00Z`,
      });

      await postForm(`/admin/fixtures/${result.id}/result`, {
        home_goals: Number(get("home_goals")),
        away_goals: Number(get("away_goals")),
      });

      saved++;
    }

    event.currentTarget.reset();
    toast(`${saved} historical results imported.`);
    await refreshAll();
  } catch (error) {
    toast(`CSV import failed: ${error.message}`);
  }
}

async function runDaily() {
  const button = $("runDailyButton");
  button.disabled = true;

  try {
    const result = await api("/admin/run-daily", { method: "POST" });
    message("dailyRunMessage", JSON.stringify(result));
    toast("Daily analysis completed.");
    await refreshAll();
  } catch (error) {
    message("dailyRunMessage", error.message, true);
    toast(error.message);
  } finally {
    button.disabled = false;
  }
}

document.querySelectorAll("[data-page]").forEach((button) => {
  button.addEventListener("click", () => showPage(button.dataset.page));
});

document.querySelectorAll("[data-go]").forEach((button) => {
  button.addEventListener("click", () => showPage(button.dataset.go));
});

$("refreshButton")?.addEventListener("click", refreshAll);
$("adminLoginButton")?.addEventListener("click", login);
$("adminLogout")?.addEventListener("click", () => {
  sessionStorage.removeItem("predictor_admin_key");
  updateAdminView();
  message("adminLoginMessage", "Administration locked.");
});
$("analyseButton")?.addEventListener("click", () => {
  showAnalysis($("analysisFixture").value);
});
$("fixtureForm")?.addEventListener("submit", saveFixture);
$("historicalForm")?.addEventListener("submit", saveHistorical);
$("oddsForm")?.addEventListener("submit", saveOdds);
$("csvForm")?.addEventListener("submit", importCSV);
$("runDailyButton")?.addEventListener("click", runDaily);
$("menuButton")?.addEventListener("click", () => {
  $("sidebar")?.classList.toggle("open");
});

setDates();
updateAdminView();
refreshAll();
