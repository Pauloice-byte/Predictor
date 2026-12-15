const API = "/api";

const $ = (id) => document.getElementById(id);

let fixturesCache = [];

function adminKey() {
  return sessionStorage.getItem("predictor_admin_key") || "";
}

async function api(path, options = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {})
  };

  if (adminKey()) {
    headers["X-Admin-Key"] = adminKey();
  }

  const response = await fetch(`${API}${path}`, {
    ...options,
    headers
  });

  const text = await response.text();
  let data = null;

  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }

  if (!response.ok) {
    throw new Error(
      data?.detail || `Request failed (${response.status})`
    );
  }

  return data;
}

function showToast(message) {
  const toast = $("toast");
  toast.textContent = message;
  toast.classList.add("show");

  window.setTimeout(() => {
    toast.classList.remove("show");
  }, 2800);
}

function formatDate(value) {
  if (!value) return "—";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return date.toLocaleString("en-GB", {
    timeZone: "Africa/Luanda",
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit"
  });
}

function percent(value) {
  if (value === null || value === undefined) return "—";
  return `${(Number(value) * 100).toFixed(2)}%`;
}

function decimal(value) {
  if (value === null || value === undefined) return "—";
  return Number(value).toFixed(2);
}

function setMessage(elementId, message, error = false) {
  const element = $(elementId);
  element.textContent = message;
  element.style.color = error ? "#ff6b78" : "";
}

async function loadHealth() {
  try {
    await api("/health");
    $("systemStatus").textContent = "System online";
    $("systemStatus").style.color = "#38d9a9";
  } catch {
    $("systemStatus").textContent = "System unavailable";
    $("systemStatus").style.color = "#ff6b78";
  }
}

async function loadPerformance() {
  try {
    const data = await api("/performance");

    $("statTotal").textContent = data.total ?? 0;
    $("statWinRate").textContent =
      `${Number(data.success_rate || 0).toFixed(1)}%`;

    $("statROI").textContent =
      `${Number(data.roi || 0).toFixed(2)}%`;

    $("statNet").textContent =
      Number(data.net_units || 0).toFixed(2);
  } catch (error) {
    console.error("Performance:", error);
  }
}

function renderRecommendation(data) {
  const card = $("recommendationCard");
  const status = $("recommendationStatus");

  if (!data) {
    status.textContent = "Not generated";
    card.innerHTML = `
      <div class="empty-state">
        No recommendation has been generated yet.
      </div>
    `;
    return;
  }

  status.textContent = data.status.replaceAll("_", " ");

  if (data.status === "no_pick") {
    card.innerHTML = `
      <div class="recommendation-top">
        <strong>No qualifying accumulator</strong>
        <span class="pill pill-muted">No bet</span>
      </div>
      <p class="recommendation-note">
        ${escapeHTML(data.note || "No selection met the system rules.")}
      </p>
      <p class="muted">Date: ${escapeHTML(data.recommendation_date)}</p>
    `;
    return;
  }

  const legs = (data.legs || []).map((leg) => `
    <div class="leg">
      <div>
        <strong>
          ${escapeHTML(leg.home_team)} vs ${escapeHTML(leg.away_team)}
        </strong>
        <small>${escapeHTML(leg.kickoff || "")}</small>
      </div>
      <div>
        <strong>
          ${escapeHTML(leg.market)} · ${escapeHTML(leg.selection)}
        </strong>
        <small>Model probability: ${percent(leg.probability)}</small>
      </div>
      <strong class="leg-odds">${decimal(leg.odds)}</strong>
    </div>
  `).join("");

  card.innerHTML = `
    <div class="recommendation-top">
      <strong>
        ${escapeHTML(data.bookmaker || "Bookmaker not specified")}
      </strong>
      <span class="pill">${escapeHTML(data.status)}</span>
    </div>

    <div class="recommendation-legs">
      ${legs || '<p class="muted">No selections recorded.</p>'}
    </div>

    <div class="recommendation-metrics">
      <div class="metric">
        <span>Combined odds</span>
        <strong>${decimal(data.total_odds)}</strong>
      </div>
      <div class="metric">
        <span>Estimated probability</span>
        <strong>${percent(data.estimated_probability)}</strong>
      </div>
      <div class="metric">
        <span>Estimated expected value</span>
        <strong>${percent(data.expected_value)}</strong>
      </div>
    </div>

    <p class="recommendation-note">
      ${escapeHTML(data.note || "")}
    </p>
  `;
}

async function loadRecommendation() {
  try {
    const data = await api("/recommendation/latest");
    renderRecommendation(data);
  } catch (error) {
    $("recommendationCard").innerHTML = `
      <div class="empty-state">
        Could not load recommendation: ${escapeHTML(error.message)}
      </div>
    `;
  }
}

function renderFixtures(fixtures) {
  const body = $("fixturesBody");

  if (!fixtures.length) {
    body.innerHTML = `
      <tr><td colspan="5" class="empty-cell">
        No fixtures available.
      </td></tr>
    `;
    return;
  }

  body.innerHTML = fixtures.map((fixture) => `
    <tr>
      <td>${escapeHTML(fixture.league_name)}</td>
      <td>
        <strong>
          ${escapeHTML(fixture.home_team)}
          vs
          ${escapeHTML(fixture.away_team)}
        </strong>
      </td>
      <td>${formatDate(fixture.kickoff)}</td>
      <td>${escapeHTML(fixture.status)}</td>
      <td>
        <button
          class="button button-outline button-small"
          data-analysis="${fixture.id}"
        >
          Analyse
        </button>
      </td>
    </tr>
  `).join("");

  body.querySelectorAll("[data-analysis]").forEach((button) => {
    button.addEventListener("click", () => {
      showAnalysis(button.dataset.analysis);
    });
  });
}

async function loadFixtures() {
  try {
    fixturesCache = await api("/fixtures?days=7");
    renderFixtures(fixturesCache);

    $("fixtureCount").textContent =
      `${fixturesCache.length} fixtures`;

    populateFixtureSelects();
  } catch (error) {
    $("fixturesBody").innerHTML = `
      <tr><td colspan="5" class="empty-cell">
        ${escapeHTML(error.message)}
      </td></tr>
    `;
  }
}

function populateFixtureSelects() {
  const options = fixturesCache.map((fixture) => `
    <option value="${fixture.id}">
      ${escapeHTML(fixture.home_team)} vs
      ${escapeHTML(fixture.away_team)}
      · ${escapeHTML(fixture.league_name)}
    </option>
  `).join("");

  for (const id of ["oddsFixture", "resultFixture"]) {
    const select = $(id);
    if (!select) continue;

    select.innerHTML =
      '<option value="">Select fixture</option>' + options;
  }
}

async function showAnalysis(fixtureId) {
  try {
    const data = await api(`/fixtures/${fixtureId}/analysis`);

    if (!data.available) {
      showToast(data.reason || "Insufficient data.");
      return;
    }

    const markets = data.probabilities;

    const lines = Object.entries(markets).map(([market, values]) => {
      const selections = Object.entries(values).map(
        ([selection, probability]) =>
          `${selection}: ${(probability * 100).toFixed(1)}%`
      ).join(" | ");

      return `${market}: ${selections}`;
    });

    alert(
      `${data.home_team} vs ${data.away_team}\n\n` +
      `Expected goals: ` +
      `${data.expected_goals.home_expected_goals.toFixed(2)} - ` +
      `${data.expected_goals.away_expected_goals.toFixed(2)}\n\n` +
      lines.join("\n\n")
    );
  } catch (error) {
    showToast(error.message);
  }
}

async function loadHistory() {
  try {
    const history = await api("/history?limit=50");
    const container = $("historyList");

    if (!history.length) {
      container.innerHTML =
        '<div class="empty-state">No recommendations recorded yet.</div>';
      return;
    }

    container.innerHTML = history.map((item) => `
      <article class="history-item">
        <div>
          <strong>${escapeHTML(item.recommendation_date)}</strong>
          <small>
            ${item.legs?.length || 0} selections ·
            Odds ${decimal(item.total_odds)}
          </small>
        </div>
        <strong class="status-${escapeHTML(item.status)}">
          ${escapeHTML(item.status.replaceAll("_", " "))}
        </strong>
      </article>
    `).join("");
  } catch (error) {
    $("historyList").innerHTML = `
      <div class="empty-state">${escapeHTML(error.message)}</div>
    `;
  }
}

async function refreshAll() {
  await Promise.all([
    loadHealth(),
    loadPerformance(),
    loadRecommendation(),
    loadFixtures(),
    loadHistory()
  ]);
}

async function login() {
  const key = $("adminKey").value.trim();

  if (!key) {
    setMessage("loginMessage", "Enter the administrator key.", true);
    return;
  }

  try {
    const response = await fetch(`${API}/admin/verify`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Admin-Key": key
      }
    });

    const data = await response.json();

    if (!response.ok || !data.authenticated) {
      throw new Error(data.detail || "Authentication failed.");
    }

    sessionStorage.setItem("predictor_admin_key", key);
    updateAdminView();
    setMessage("loginMessage", "Administration unlocked.");
  } catch (error) {
    sessionStorage.removeItem("predictor_admin_key");
    setMessage("loginMessage", error.message, true);
  }
}

function updateAdminView() {
  const unlocked = Boolean(adminKey());

  $("adminLogin").classList.toggle("hidden", unlocked);
  $("adminPanel").classList.toggle("hidden", !unlocked);
  $("adminStatus").textContent = unlocked ? "Unlocked" : "Locked";
}

async function adminAction(path, buttonId, messageId, label) {
  const button = $(buttonId);
  const original = button.textContent;

  button.disabled = true;
  button.textContent = "Working...";

  try {
    const result = await api(path, { method: "POST" });
    setMessage(
      messageId,
      `${label} completed: ${JSON.stringify(result)}`
    );
    showToast(`${label} completed.`);
    await refreshAll();
  } catch (error) {
    setMessage(messageId, error.message, true);
    showToast(error.message);
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

async function submitForm(event, path, successMessage) {
  event.preventDefault();

  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form).entries());

  try {
    if (values.fixture_id) {
      values.fixture_id = Number(values.fixture_id);
    }

    if (values.league_id) {
      values.league_id = Number(values.league_id);
    }

    if (values.season) {
      values.season = Number(values.season);
    }

    if (values.decimal_odds) {
      values.decimal_odds = Number(values.decimal_odds);
    }

    if (values.home_goals !== undefined) {
      values.home_goals = Number(values.home_goals);
    }

    if (values.away_goals !== undefined) {
      values.away_goals = Number(values.away_goals);
    }

    const result = await api(path, {
      method: "POST",
      body: JSON.stringify(values)
    });

    showToast(successMessage);
    form.reset();

    if (form.id === "oddsForm") {
      form.elements.bookmaker.value = "PremierBet";
    }

    setMessage("adminMessage", JSON.stringify(result));
    await refreshAll();
  } catch (error) {
    setMessage("adminMessage", error.message, true);
    showToast(error.message);
  }
}

function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;"
  })[char]);
}

function setLuandaDate() {
  $("todayDate").textContent = new Date().toLocaleDateString(
    "en-GB",
    {
      timeZone: "Africa/Luanda",
      day: "2-digit",
      month: "short",
      year: "numeric"
    }
  );

  $("footerYear").textContent = new Date().getFullYear();
}

$("refreshButton").addEventListener("click", refreshAll);
$("loginButton").addEventListener("click", login);

$("logoutButton").addEventListener("click", () => {
  sessionStorage.removeItem("predictor_admin_key");
  updateAdminView();
  setMessage("loginMessage", "Administration locked.");
});

$("syncButton").addEventListener("click", () => {
  adminAction(
    "/admin/sync",
    "syncButton",
    "adminMessage",
    "Data synchronisation"
  );
});

$("runButton").addEventListener("click", () => {
  adminAction(
    "/admin/run-daily",
    "runButton",
    "adminMessage",
    "Daily recommendation"
  );
});

$("fixtureForm").addEventListener("submit", (event) => {
  submitForm(
    event,
    "/admin/fixtures",
    "Fixture saved."
  );
});

$("oddsForm").addEventListener("submit", (event) => {
  submitForm(
    event,
    "/admin/odds",
    "Odds saved."
  );
});

$("resultForm").addEventListener("submit", (event) => {
  const fixtureId = event.currentTarget.elements.fixture_id.value;

  if (!fixtureId) {
    event.preventDefault();
    showToast("Select a fixture.");
    return;
  }

  submitForm(
    event,
    `/admin/fixtures/${fixtureId}/result`,
    "Match result saved."
  );
});

setLuandaDate();
updateAdminView();
refreshAll();
