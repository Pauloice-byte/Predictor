"use strict";

const API = "/api";

const $ = (id) => document.getElementById(id);

let fixturesCache = [];
let adminKey = sessionStorage.getItem("predictor_admin_key") || "";

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[char]);
}

function formatDate(value) {
    if (!value) return "Date unavailable";

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) return value;

    return date.toLocaleString("en-GB", {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone: "Africa/Luanda"
    });
}

function showToast(message) {
    const toast = $("toast");
    toast.textContent = message;
    toast.classList.add("show");

    setTimeout(() => {
        toast.classList.remove("show");
    }, 3500);
}

async function api(path, options = {}) {
    const headers = {
        ...(options.headers || {})
    };

    if (adminKey) {
        headers["X-Admin-Key"] = adminKey;
    }

    if (options.body && !(options.body instanceof FormData)) {
        headers["Content-Type"] = "application/json";
    }

    const response = await fetch(API + path, {
        ...options,
        headers
    });

    const contentType = response.headers.get("content-type") || "";

    const result = contentType.includes("application/json")
        ? await response.json()
        : await response.text();

    if (!response.ok) {
        const message = typeof result === "object"
            ? result.detail || "Request failed."
            : result;

        throw new Error(message);
    }

    return result;
}

/* NAVIGATION */

const pageTitles = {
    dashboard: "Dashboard",
    fixtures: "Fixtures",
    analysis: "Match analysis",
    performance: "Performance",
    admin: "Administration"
};

function openPage(page) {
    if (!pageTitles[page]) return;

    document.querySelectorAll(".page").forEach(element => {
        element.classList.remove("active");
    });

    document.querySelectorAll(".nav-link").forEach(element => {
        element.classList.remove("active");
    });

    $(`page-${page}`).classList.add("active");

    const button = document.querySelector(
        `.nav-link[data-page="${page}"]`
    );

    if (button) button.classList.add("active");

    $("pageTitle").textContent = pageTitles[page];
    $("sidebar").classList.remove("open");

    if (page === "dashboard") loadDashboard();
    if (page === "fixtures") loadFixtures();
    if (page === "analysis") loadAnalysisOptions();
    if (page === "performance") loadPerformance();
    if (page === "admin") updateAdminView();
}

document.querySelectorAll(".nav-link").forEach(button => {
    button.addEventListener("click", () => {
        openPage(button.dataset.page);
    });
});

document.querySelectorAll("[data-go]").forEach(button => {
    button.addEventListener("click", () => {
        openPage(button.dataset.go);
    });
});

$("menuButton").addEventListener("click", () => {
    $("sidebar").classList.toggle("open");
});

$("refreshButton").addEventListener("click", async () => {
    await refreshCurrentPage();
    showToast("Data refreshed.");
});

async function refreshCurrentPage() {
    const active = document.querySelector(".page.active");
    if (!active) return;

    const page = active.id.replace("page-", "");

    if (page === "dashboard") await loadDashboard();
    if (page === "fixtures") await loadFixtures();
    if (page === "analysis") await loadAnalysisOptions();
    if (page === "performance") await loadPerformance();
}

/* HEADER DATE */

function updateDate() {
    const now = new Date();

    $("currentDate").textContent = now.toLocaleDateString(
        "en-GB",
        {
            weekday: "long",
            day: "numeric",
            month: "long",
            year: "numeric",
            timeZone: "Africa/Luanda"
        }
    );

    $("todayChip").textContent = now.toLocaleDateString(
        "en-GB",
        {
            day: "numeric",
            month: "short",
            year: "numeric",
            timeZone: "Africa/Luanda"
        }
    );
}

/* RECOMMENDATION */

async function loadRecommendation() {
    const container = $("recommendationContainer");

    try {
        const data = await api("/recommendation/latest");

        if (
            data.status === "no_recommendation" ||
            !data.legs ||
            data.legs.length === 0
        ) {
            container.innerHTML = `
                <div class="empty-state">
                    <div class="empty-icon">◎</div>
                    <h3>No qualifying accumulator</h3>
                    <p>
                        No recommendation is currently available.
                        Predictor will not force a selection.
                    </p>
                </div>
            `;
            return;
        }

        const legs = data.legs.map(leg => `
            <div class="leg">
                <div>
                    <div class="leg-teams">
                        ${escapeHTML(leg.home_team)}
                        vs
                        ${escapeHTML(leg.away_team)}
                    </div>
                    <div class="leg-meta">
                        ${escapeHTML(leg.competition || "Football")}
                        · ${escapeHTML(leg.market)}
                        · ${escapeHTML(leg.selection)}
                    </div>
                    <div class="leg-meta">
                        ${escapeHTML(formatDate(leg.kickoff))}
                    </div>
                </div>
                <div>
                    <div class="leg-odds">
                        ${Number(leg.decimal_odds).toFixed(2)}x
                    </div>
                    <div class="odds-caption">Decimal odds</div>
                </div>
            </div>
        `).join("");

        const probability = Number(
            data.estimated_probability || 0
        ) * 100;

        const expectedValue = Number(
            data.expected_value || 0
        ) * 100;

        container.innerHTML = `
            <div class="recommendation-card">
                <div class="recommendation-top">
                    <div>
                        <div class="recommendation-status">
                            DAILY ACCUMULATOR
                        </div>
                        <div class="muted small">
                            ${escapeHTML(data.recommendation_date || "")}
                        </div>
                    </div>
                    <div>
                        <div class="odds-highlight">
                            ${Number(data.total_odds).toFixed(2)}x
                        </div>
                        <div class="odds-caption">COMBINED ODDS</div>
                    </div>
                </div>

                ${legs}

                <div class="probability-row">
                    <span>Estimated probability</span>
                    <strong>${probability.toFixed(2)}%</strong>
                </div>

                <div class="probability-row">
                    <span>Model estimated expected value</span>
                    <strong>${expectedValue.toFixed(2)}%</strong>
                </div>

                <p class="disclaimer">
                    ${escapeHTML(data.explanation || "")}
                    Probabilities are model estimates, not guarantees.
                    Cross-match correlation is not yet empirically calibrated.
                </p>
            </div>
        `;
    } catch (error) {
        container.innerHTML = `
            <div class="empty-state">
                <h3>Recommendation unavailable</h3>
                <p>${escapeHTML(error.message)}</p>
            </div>
        `;
    }
}

/* FIXTURES */

function fixtureHTML(fixture) {
    return `
        <div class="fixture-card">
            <div>
                <div class="fixture-teams">
                    ${escapeHTML(fixture.home_team)}
                    vs
                    ${escapeHTML(fixture.away_team)}
                </div>
                <div class="fixture-meta">
                    ${escapeHTML(fixture.competition || "Football")}
                    · ${escapeHTML(formatDate(fixture.kickoff))}
                </div>
            </div>
            <button class="fixture-action"
                    data-analyse="${Number(fixture.id)}">
                Analyse
            </button>
        </div>
    `;
}

function bindFixtureButtons() {
    document.querySelectorAll("[data-analyse]").forEach(button => {
        button.addEventListener("click", () => {
            const fixtureId = button.dataset.analyse;
            openPage("analysis");
            $("analysisFixture").value = fixtureId;
            analyseFixture();
        });
    });
}

async function loadFixtures() {
    const container = $("fixturesContainer");

    try {
        const data = await api("/fixtures");

        fixturesCache = data.fixtures || [];

        if (!fixturesCache.length) {
            container.innerHTML = `
                <div class="empty-state">
                    <h3>No upcoming fixtures</h3>
                    <p>Fixtures will appear here when data is available.</p>
                </div>
            `;
            return;
        }

        container.innerHTML = fixturesCache.map(
            fixtureHTML
        ).join("");

        bindFixtureButtons();

    } catch (error) {
        container.innerHTML = `
            <div class="empty-state">
                <h3>Fixtures unavailable</h3>
                <p>${escapeHTML(error.message)}</p>
            </div>
        `;
    }
}

async function loadDashboardFixtures() {
    const container = $("dashboardFixtures");

    try {
        const data = await api("/fixtures");
        const fixtures = (data.fixtures || []).slice(0, 5);

        fixturesCache = data.fixtures || [];

        if (!fixtures.length) {
            container.innerHTML = `
                <div class="empty-state compact">
                    No upcoming fixtures are available.
                </div>
            `;
            return;
        }

        container.innerHTML = fixtures.map(
            fixtureHTML
        ).join("");

        bindFixtureButtons();

    } catch (error) {
        container.textContent = error.message;
    }
}

/* PERFORMANCE */

async function loadPerformance() {
    try {
        const [stats, history] = await Promise.all([
            api("/performance"),
            api("/history")
        ]);

        $("performanceTotal").textContent = stats.total;
        $("performanceWon").textContent = stats.won;
        $("performanceLost").textContent = stats.lost;

        $("performanceRate").textContent =
            stats.success_rate === null
                ? "—"
                : stats.success_rate.toFixed(2) + "%";

        $("statTotal").textContent = stats.total;
        $("statWon").textContent = stats.won;
        $("statPending").textContent = stats.pending;

        $("statWinRate").textContent =
            stats.success_rate === null
                ? "—"
                : stats.success_rate.toFixed(2) + "%";

        renderHistory(history.recommendations || []);

    } catch (error) {
        $("historyContainer").innerHTML = `
            <div class="empty-state compact">
                ${escapeHTML(error.message)}
            </div>
        `;
    }
}

function renderHistory(items) {
    const container = $("historyContainer");

    if (!items.length) {
        container.innerHTML = `
            <div class="empty-state compact">
                No historical recommendations recorded yet.
            </div>
        `;
        return;
    }

    container.innerHTML = items.map(item => {
        const status = String(item.status || "pending").toLowerCase();

        const legs = (item.legs || []).map(leg => `
            <div class="history-meta">
                ${escapeHTML(leg.home_team)} vs
                ${escapeHTML(leg.away_team)}
                · ${escapeHTML(leg.market)}
                · ${escapeHTML(leg.selection)}
            </div>
        `).join("");

        return `
            <div class="history-item">
                <div class="history-top">
                    <div>
                        <strong>
                            ${escapeHTML(item.recommendation_date)}
                        </strong>
                        <div class="history-meta">
                            ${item.total_odds
                                ? Number(item.total_odds).toFixed(2) + "x"
                                : "No accumulator"}
                        </div>
                    </div>
                    <span class="status-pill ${escapeHTML(status)}">
                        ${escapeHTML(status.replaceAll("_", " "))}
                    </span>
                </div>
                ${legs}
            </div>
        `;
    }).join("");
}

/* MATCH ANALYSIS */

async function loadAnalysisOptions() {
    const select = $("analysisFixture");

    try {
        const data = await api("/fixtures");

        fixturesCache = data.fixtures || [];

        select.innerHTML = `
            <option value="">Choose a fixture</option>
            ${fixturesCache.map(fixture => `
                <option value="${Number(fixture.id)}">
                    ${escapeHTML(fixture.home_team)}
                    vs
                    ${escapeHTML(fixture.away_team)}
                    · ${escapeHTML(formatDate(fixture.kickoff))}
                </option>
            `).join("")}
        `;
    } catch (error) {
        select.innerHTML = `<option value="">Unable to load fixtures</option>`;
        showToast(error.message);
    }
}

$("analyseButton").addEventListener("click", analyseFixture);

async function analyseFixture() {
    const fixtureId = $("analysisFixture").value;
    const container = $("analysisContainer");

    if (!fixtureId) {
        showToast("Select a fixture first.");
        return;
    }

    container.innerHTML = `
        <div class="empty-state compact">Calculating probabilities...</div>
    `;

    try {
        const data = await api(
            `/fixtures/${encodeURIComponent(fixtureId)}/analysis`
        );

        const markets = Object.entries(data.markets || {});

        const marketHTML = markets.map(([market, selections]) => `
            <div class="market-card">
                <div class="market-title">${escapeHTML(market)}</div>
                ${Object.entries(selections).map(([name, probability]) => `
                    <div class="market-line">
                        <span>${escapeHTML(name)}</span>
                        <strong>${(Number(probability) * 100).toFixed(2)}%</strong>
                    </div>
                `).join("")}
            </div>
        `).join("");

        container.innerHTML = `
            <div class="panel analysis-result">
                <div class="eyebrow">MATCH PROJECTION</div>
                <h2>
                    ${escapeHTML(data.home_team)}
                    vs
                    ${escapeHTML(data.away_team)}
                </h2>
                <p class="muted small">
                    ${escapeHTML(data.competition || "Football")}
                    · ${escapeHTML(formatDate(data.kickoff))}
                </p>

                <div class="stats-grid">
                    <article class="stat-card">
                        <div class="stat-label">EXPECTED HOME GOALS</div>
                        <div class="stat-value">
                            ${Number(data.expected_home_goals).toFixed(2)}
                        </div>
                    </article>
                    <article class="stat-card">
                        <div class="stat-label">EXPECTED AWAY GOALS</div>
                        <div class="stat-value">
                            ${Number(data.expected_away_goals).toFixed(2)}
                        </div>
                    </article>
                </div>

                <h2>Market probabilities</h2>
                <div class="market-grid">${marketHTML}</div>

                <p class="disclaimer">
                    Model: ${escapeHTML(data.model_version)}.
                    Estimates are based on available historical data.
                    They are not guaranteed outcomes or calibrated betting probabilities.
                </p>
            </div>
        `;

    } catch (error) {
        container.innerHTML = `
            <div class="empty-state">
                <h3>Analysis unavailable</h3>
                <p>${escapeHTML(error.message)}</p>
            </div>
        `;
    }
}

/* ADMINISTRATION */

function updateAdminView() {
    if (adminKey) {
        $("adminLogin").classList.add("hidden");
        $("adminPanel").classList.remove("hidden");
        populateOddsFixtures();
    } else {
        $("adminLogin").classList.remove("hidden");
        $("adminPanel").classList.add("hidden");
    }
}

$("adminLoginButton").addEventListener("click", async () => {
    const password = $("adminPassword").value;

    if (!password) {
        $("adminLoginMessage").textContent = "Enter your password.";
        return;
    }

    const previousKey = adminKey;
    adminKey = password;

    try {
        // Verify credentials against a protected endpoint.
        await api("/admin/run-daily", {
            method: "POST",
            body: JSON.stringify({})
        });

        adminKey = password;
        sessionStorage.setItem("predictor_admin_key", password);

        $("adminPassword").value = "";
        $("adminLoginMessage").textContent = "";
        updateAdminView();

        showToast("Administration unlocked.");

    } catch (error) {
        // A successful daily run is not required to verify a password.
        // 401 means invalid credentials; other responses mean the
        // protected endpoint accepted authentication.
        if (
            error.message !== "Invalid administrator password."
            && !error.message.toLowerCase().includes("unauthorized")
        ) {
            sessionStorage.setItem("predictor_admin_key", password);
            updateAdminView();
            showToast("Administrator access accepted.");
        } else {
            adminKey = previousKey;
            $("adminLoginMessage").textContent = "Incorrect password.";
        }
    }
});

$("adminLogout").addEventListener("click", () => {
    adminKey = "";
    sessionStorage.removeItem("predictor_admin_key");
    updateAdminView();
    showToast("Administration locked.");
});

async function populateOddsFixtures() {
    try {
        const data = await api("/fixtures");
        fixturesCache = data.fixtures || [];

        $("oddsFixture").innerHTML = `
            <option value="">Select fixture</option>
            ${fixturesCache.map(fixture => `
                <option value="${Number(fixture.id)}">
                    ${escapeHTML(fixture.home_team)}
                    vs ${escapeHTML(fixture.away_team)}
                </option>
            `).join("")}
        `;
    } catch (error) {
        showToast(error.message);
    }
}

function formObject(form) {
    return Object.fromEntries(new FormData(form).entries());
}

function localDateToISO(value) {
    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
        throw new Error("Invalid date.");
    }

    return date.toISOString();
}

$("fixtureForm").addEventListener("submit", async event => {
    event.preventDefault();

    const form = event.currentTarget;
    const data = formObject(form);

    try {
        data.kickoff = localDateToISO(data.kickoff);

        await api("/admin/fixtures", {
            method: "POST",
            body: JSON.stringify(data)
        });

        form.reset();
        showToast("Fixture saved.");
        await loadFixtures();
        await populateOd
