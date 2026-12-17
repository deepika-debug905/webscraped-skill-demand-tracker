// ============================================================
// Market Intelligence — Job Market & Skill Demand Predictor
// Frontend application logic (Chart.js + Fetch API)
// ============================================================

const API_BASE = window.location.protocol === "file:" ? "http://localhost:8000" : "";

Chart.defaults.color = "#9ca3af";
Chart.defaults.font.family = "'Outfit', sans-serif";
Chart.defaults.font.size = 11;
Chart.defaults.borderColor = "rgba(255,255,255,0.06)";

const PALETTE = ["#3b82f6","#8b5cf6","#10b981","#f59e0b","#ec4899","#06b6d4","#f97316","#84cc16","#e879f9","#38bdf8"];
const LEVEL_COLORS = { Entry: "#f59e0b", Mid: "#3b82f6", Senior: "#8b5cf6", Unspecified: "#6b7280" };

let isLiveAPI = false;
let charts = {};
let jobsPage = 1;
const JOBS_LIMIT = 8;
let lastSqlResults = null;
let meta = null;

const $ = (id) => document.getElementById(id);
const fmtMoney = (v) => v == null ? "—" : "$" + Math.round(v).toLocaleString();

// ---------- helpers ----------
function destroyChart(id) {
    if (charts[id]) { charts[id].destroy(); delete charts[id]; }
}
function makeChart(id, config) {
    destroyChart(id);
    const el = $(id);
    if (!el) return;
    charts[id] = new Chart(el.getContext("2d"), config);
}
function horizBar(id, labels, data, color, title, subtitle) {
    makeChart(id, {
        type: "bar",
        data: { labels, datasets: [{ data, backgroundColor: color || PALETTE[0], borderRadius: 6, barThickness: 14 }] },
        options: {
            indexAxis: "y", responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => ` ${c.parsed.x} jobs` } } },
            scales: { x: { beginAtZero: true, ticks: { precision: 0 } }, y: { grid: { display: false } } },
        },
    });
}
function vertBar(id, labels, datasets, stacked) {
    makeChart(id, {
        type: "bar",
        data: { labels, datasets },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: datasets.length > 1, position: "bottom", labels: { boxWidth: 12 } } },
            scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
        },
    });
}
function lineChart(id, labels, datasets) {
    makeChart(id, {
        type: "line",
        data: { labels, datasets },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } },
            scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
        },
    });
}
function doughnutChart(id, labels, data, colors) {
    makeChart(id, {
        type: "doughnut",
        data: { labels, datasets: [{ data, backgroundColor: colors || PALETTE, borderWidth: 0 }] },
        options: { responsive: true, maintainAspectRatio: false, cutout: "62%",
            plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } } },
    });
}

function currentFilterParams() {
    const p = new URLSearchParams();
    const map = {
        title: "f-title", location: "f-location", company: "f-company",
        industry: "f-industry", experience_level: "f-exp",
        employment_type: "f-emptype", job_category: "f-category",
        skill: "f-skill",
    };
    for (const [param, elId] of Object.entries(map)) {
        const v = $(elId).value;
        if (v) p.set(param, v);
    }
    const min = $("f-minsal").value, max = $("f-maxsal").value;
    if (min) p.set("min_salary", min);
    if (max) p.set("max_salary", max);
    if ($("f-from").value) p.set("date_from", $("f-from").value);
    if ($("f-to").value) p.set("date_to", $("f-to").value);
    return p;
}

function fillSelect(elId, values, allLabel) {
    const el = $(elId);
    el.innerHTML = `<option value="">${allLabel || "All"}</option>`;
    (values || []).forEach(v => {
        const o = document.createElement("option");
        o.value = v; o.textContent = v;
        el.appendChild(o);
    });
}

// ---------- boot ----------
document.addEventListener("DOMContentLoaded", async () => {
    initNavigation();
    initSQLPlayground();
    initResumePredictor();
    await checkApiStatus();
    if (isLiveAPI) {
        await loadMeta();
        wireFilters();
        await refreshAnalytics();
        await loadInsights();
        await loadForecast();
        updateExportLinks();
    } else {
        $("no-data-alert").style.display = "block";
    }
    initJobExplorer();
});

async function checkApiStatus() {
    try {
        const r = await fetch(`${API_BASE}/api/meta`);
        isLiveAPI = r.ok;
    } catch { isLiveAPI = false; }
    if (!isLiveAPI) $("no-data-alert").style.display = "block";
}

async function loadMeta() {
    const r = await fetch(`${API_BASE}/api/meta`);
    meta = await r.json();
    fillSelect("f-title", meta.titles, "All Titles");
    fillSelect("f-location", meta.locations, "All Locations");
    fillSelect("f-company", meta.companies, "All Companies");
    fillSelect("f-industry", meta.industries, "All Industries");
    fillSelect("f-exp", meta.experience_levels, "All Levels");
    fillSelect("f-emptype", meta.employment_types, "All Types");
    fillSelect("f-category", meta.categories, "All Categories");
    fillSelect("f-skill", meta.skills, "All Skills");
    // explorer dropdowns
    fillSelect("job-filter-location", meta.locations, "All Locations");
    fillSelect("job-filter-skill", meta.skills, "All Skills");
}

function wireFilters() {
    document.querySelectorAll(".filter-bar select, .filter-bar input").forEach(el => {
        el.addEventListener("change", () => { refreshAnalytics(); updateExportLinks(); });
    });
    $("btn-clear").addEventListener("click", () => {
        document.querySelectorAll(".filter-bar select").forEach(s => s.selectedIndex = 0);
        ["f-minsal", "f-maxsal", "f-from", "f-to"].forEach(id => $(id).value = "");
        refreshAnalytics(); updateExportLinks();
    });
}

function updateExportLinks() {
    const p = currentFilterParams().toString();
    $("btn-export-jobs").href = `${API_BASE}/api/report?type=jobs${p ? "&" + p : ""}`;
    $("btn-export-summary").href = `${API_BASE}/api/report?type=summary`;
    $("btn-export-insights").href = `${API_BASE}/api/report?type=insights`;
    $("btn-export-report").href = `${API_BASE}/api/report?type=html`;
}

// ---------- analytics ----------
async function refreshAnalytics() {
    if (!isLiveAPI) return;
    const p = currentFilterParams().toString();
    try {
        const r = await fetch(`${API_BASE}/api/analytics${p ? "?" + p : ""}`);
        const d = await r.json();
        renderKPIs(d.kpis);
        renderCharts(d);
    } catch (e) {
        console.error("analytics fetch failed", e);
    }
}

function renderKPIs(k) {
    $("kpi-jobs").textContent = k.total_jobs.toLocaleString();
    $("kpi-jobs-sub").textContent = `${k.salary_coverage_pct}% disclose salary`;
    $("kpi-companies").textContent = k.total_companies.toLocaleString();
    $("kpi-avg").textContent = fmtMoney(k.avg_salary);
    $("kpi-avg-sub").textContent = `mean of ${k.salary_coverage_pct}% coverage`;
    $("kpi-median").textContent = fmtMoney(k.median_salary);
    $("kpi-skill").textContent = k.top_skill;
    $("kpi-location").textContent = k.top_location;
}

function renderCharts(d) {
    // 1. Top skills (horizontal bar)
    horizBar("ch-skills", d.top_skills.labels, d.top_skills.counts, PALETTE[0]);

    // 2. Salary histogram
    makeChart("ch-hist", {
        type: "bar",
        data: { labels: d.salary_histogram.labels, datasets: [{ data: d.salary_histogram.counts,
            backgroundColor: "rgba(16,185,129,.75)", borderRadius: 4 }] },
        options: { responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: { y: { beginAtZero: true, ticks: { precision: 0 }, title: { display: true, text: "jobs" } },
                      x: { title: { display: true, text: "salary band (USD)" } } } },
    });

    // 3. Jobs by location
    makeChart("ch-location", {
        type: "bar",
        data: { labels: d.jobs_by_location.labels, datasets: [{ data: d.jobs_by_location.counts,
            backgroundColor: PALETTE[5], borderRadius: 5 }] },
        options: { responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
    });

    // 4. Avg salary by experience
    makeChart("ch-exp", {
        type: "bar",
        data: { labels: d.salary_by_experience.labels, datasets: [{
            data: d.salary_by_experience.avg,
            backgroundColor: d.salary_by_experience.labels.map(l => LEVEL_COLORS[l] || PALETTE[1]),
            borderRadius: 6 }] },
        options: { responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false },
                tooltip: { callbacks: { label: (c) => " avg " + fmtMoney(c.parsed.y) } } },
            scales: { y: { beginAtZero: false, ticks: { callback: v => "$" + (v/1000) + "k" } } } },
    });

    // 5. Jobs by company
    makeChart("ch-company", {
        type: "bar",
        data: { labels: d.jobs_by_company.labels, datasets: [{ data: d.jobs_by_company.counts,
            backgroundColor: PALETTE[3], borderRadius: 5 }] },
        options: { responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
    });

    // 6. Skill comparison
    horizBar("ch-skillcmp", d.skill_comparison.labels, d.skill_comparison.counts, PALETTE[4]);

    // 7. Salary vs experience scatter
    const pts = d.salary_vs_experience;
    makeChart("ch-scatter", {
        type: "scatter",
        data: { datasets: [{
            data: pts.x.map((x, i) => ({ x, y: pts.y[i] })),
            backgroundColor: pts.level.map(l => (LEVEL_COLORS[l] || "#6b7280") + "cc"),
            pointRadius: 5,
        }] },
        options: { responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false },
                tooltip: { callbacks: { label: (c) => {
                    const i = c.dataIndex;
                    return ` ${pts.level[i]} · ${fmtMoney(pts.y[i])} @ ${pts.x[i]}y`;
                } } } },
            scales: {
                x: { title: { display: true, text: "experience (years)" }, min: 0 },
                y: { title: { display: true, text: "avg salary (USD)" },
                     ticks: { callback: v => "$" + (v/1000) + "k" } },
            } },
    });

    // 8. Postings by month
    lineChart("ch-trend", d.postings_by_month.labels, [{
        data: d.postings_by_month.counts, borderColor: PALETTE[5],
        backgroundColor: "rgba(6,182,212,.15)", fill: true, tension: .3, pointRadius: 3,
    }]);

    // 9. Employment type doughnut
    doughnutChart("ch-emptype", d.employment_type.labels, d.employment_type.counts);

    // 10. Skill combinations
    horizBar("ch-combos", d.skill_combinations.labels, d.skill_combinations.counts, PALETTE[2]);

    // 11. Salary by title
    makeChart("ch-title", {
        type: "bar",
        data: { labels: d.salary_by_title.labels, datasets: [{ data: d.salary_by_title.avg,
            backgroundColor: PALETTE[1], borderRadius: 5 }] },
        options: { indexAxis: "y", responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false },
                tooltip: { callbacks: { label: c => " avg " + fmtMoney(c.parsed.x) } } },
            scales: { x: { ticks: { callback: v => "$" + (v/1000) + "k" } }, y: { grid: { display: false } } } },
    });

    // 12. Skill salary premium (floating-ish bar of avg salary, colored by premium sign)
    const sp = d.skill_salary;
    makeChart("ch-premium", {
        type: "bar",
        data: { labels: sp.labels, datasets: [{
            data: sp.avg_salary,
            backgroundColor: sp.premium.map(p => p >= 0 ? "rgba(16,185,129,.8)" : "rgba(239,68,68,.7)"),
            borderRadius: 5 }] },
        options: { indexAxis: "y", responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false },
                tooltip: { callbacks: { label: (c) => {
                    const i = c.dataIndex;
                    return ` avg ${fmtMoney(sp.avg_salary[i])} (${sp.premium[i] >= 0 ? "+" : ""}${fmtMoney(sp.premium[i])} vs mean)`;
                } } } },
            scales: { x: { ticks: { callback: v => "$" + (v/1000) + "k" } }, y: { grid: { display: false } } } },
    });
}

// ---------- insights ----------
async function loadInsights() {
    if (!isLiveAPI) return;
    try {
        const r = await fetch(`${API_BASE}/api/insights`);
        const d = await r.json();
        const grid = $("insights-grid");
        grid.innerHTML = "";
        d.insights.forEach(i => {
            const card = document.createElement("div");
            card.className = "insight-card";
            card.innerHTML = `<div class="insight-type">${i.type.replace(/_/g, " ")}</div>
                <div class="insight-title">${i.title}</div>
                <div class="insight-text">${i.text}</div>`;
            grid.appendChild(card);
        });
    } catch (e) { console.error("insights failed", e); }
}

// ---------- forecast ----------
async function loadForecast() {
    if (!isLiveAPI) return;
    try {
        const r = await fetch(`${API_BASE}/api/forecast`);
        const d = await r.json();
        $("forecast-sub").textContent = d.method;
        $("forecast-caveat").textContent = "⚠ " + d.caveat;

        // Chart: history lines per top skill; forecast point appended as an
        // extra (unsorted-then-resorted) month label per skill.
        const skills = d.skills.slice(0, 6);
        const allMonths = [...new Set(skills.flatMap(s => d.history[s.skill]?.months || []))].sort();

        // Collect forecast months so labels include them
        const monthSet = new Set(allMonths);
        skills.forEach(s => {
            const h = d.history[s.skill];
            const lastM = h && h.months[h.months.length - 1];
            if (lastM && s.forecast_next_month != null) monthSet.add(nextMonth(lastM));
        });
        const extLabels = [...monthSet].sort();

        const finalDatasets = skills.map((s, i) => {
            const h = d.history[s.skill] || { months: [], postings: [] };
            const mMap = {};
            h.months.forEach((m, idx) => mMap[m] = h.postings[idx]);
            const lastM = h.months[h.months.length - 1];
            const fcM = (lastM && s.forecast_next_month != null) ? nextMonth(lastM) : null;
            if (fcM) mMap[fcM] = s.forecast_next_month;
            return {
                label: s.skill + (s.trend ? ` (${s.trend})` : ""),
                data: extLabels.map(m => mMap[m] ?? null),
                borderColor: PALETTE[i % PALETTE.length],
                backgroundColor: "transparent", tension: .3, spanGaps: false,
                pointRadius: 3,
            };
        });
        lineChart("ch-forecast", extLabels, finalDatasets);

        // Forecast detail table
        const rows = d.skills.map(s => `<tr>
            <td>${s.skill}</td><td>${s.months_observed}</td>
            <td>${s.slope_per_month ?? "—"}</td><td>${s.r_squared ?? "—"}</td>
            <td>${s.last_value ?? "—"}</td><td>${s.forecast_next_month ?? "—"}</td>
            <td>${s.trend}</td></tr>`).join("");
        $("forecast-table").innerHTML = `<table class="sql-results-table">
            <thead><tr><th>Skill</th><th>Months</th><th>Δ/month</th><th>R²</th>
            <th>Last</th><th>Next-mo est.</th><th>Trend</th></tr></thead>
            <tbody>${rows}</tbody></table>`;
    } catch (e) { console.error("forecast failed", e); }
}

function nextMonth(ym) {
    const [y, m] = ym.split("-").map(Number);
    const d = new Date(y, m, 1); // m is 1-based -> Date month index m gives next month
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

// ---------- navigation ----------
function initNavigation() {
    document.querySelectorAll(".tab-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
            btn.classList.add("active");
            document.querySelectorAll(".tab-view").forEach(v => v.style.display = "none");
            const t = btn.dataset.tab;
            $("view-" + t).style.display = "block";
            if (t === "explorer") loadJobsExplorer();
        });
    });
}

// ---------- job explorer ----------
function initJobExplorer() {
    let debounce;
    $("job-search-input").addEventListener("input", () => {
        clearTimeout(debounce);
        debounce = setTimeout(() => { jobsPage = 1; loadJobsExplorer(); }, 350);
    });
    ["job-filter-location", "job-filter-skill", "job-filter-exp"].forEach(id =>
        $(id).addEventListener("change", () => { jobsPage = 1; loadJobsExplorer(); }));
}

async function loadJobsExplorer() {
    if (!isLiveAPI) return;
    const p = new URLSearchParams({ page: jobsPage, limit: JOBS_LIMIT });
    const search = $("job-search-input").value.trim();
    if (search) p.set("search", search);
    const loc = $("job-filter-location").value; if (loc) p.set("location", loc);
    const sk = $("job-filter-skill").value; if (sk) p.set("skill", sk);
    const ex = $("job-filter-exp").value; if (ex) p.set("experience_level", ex);

    try {
        const r = await fetch(`${API_BASE}/api/jobs?${p}`);
        const d = await r.json();
        renderJobsList(d);
    } catch (e) { console.error(e); }
}

function renderJobsList(d) {
    const container = $("jobs-list-container");
    container.innerHTML = "";
    if (!d.jobs.length) {
        container.innerHTML = '<div style="color:var(--text-secondary);text-align:center;padding:30px">No jobs match the current filters.</div>';
    }
    d.jobs.forEach((job, idx) => {
        const card = document.createElement("div");
        card.className = "job-item-card";
        card.innerHTML = `
            <div class="job-item-header">
                <div>
                    <div class="job-item-title">${esc(job.title)}</div>
                    <div class="job-item-company">${esc(job.company)} · ${esc(job.industry || "")}</div>
                </div>
            </div>
            <div class="job-item-meta">
                <span>${esc(job.location)}</span>
                <span>${esc(job.employment_type || "")}</span>
                <span>${esc(job.experience_level || "")} · ${job.experience_years ?? "?"}y</span>
                <span class="job-item-salary">${job.salary_avg ? fmtMoney(job.salary_avg) : "Salary n/a"}</span>
            </div>
            <div class="job-item-skills">${(job.skills || []).map(s => `<span class="skill-badge">${esc(s)}</span>`).join("")}</div>`;
        card.addEventListener("click", () => {
            document.querySelectorAll(".job-item-card").forEach(c => c.classList.remove("active"));
            card.classList.add("active");
            renderJobDetail(job);
        });
        container.appendChild(card);
        if (idx === 0) { card.click(); }
    });

    $("jobs-pagination-info").textContent = `Showing ${(d.page - 1) * d.limit + 1}–${Math.min(d.page * d.limit, d.total_records)} of ${d.total_records} jobs`;
    const btns = $("jobs-pagination-buttons");
    btns.innerHTML = "";
    const mk = (label, page, disabled) => {
        const b = document.createElement("button");
        b.className = "btn btn-sm"; b.textContent = label; b.disabled = disabled;
        b.onclick = () => { jobsPage = page; loadJobsExplorer(); };
        btns.appendChild(b);
    };
    mk("← Prev", d.page - 1, d.page <= 1);
    mk(`Page ${d.page}/${d.total_pages}`, d.page, true);
    mk("Next →", d.page + 1, d.page >= d.total_pages);
}

function renderJobDetail(job) {
    const desc = (job.description || "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
    $("job-detail-panel").innerHTML = `
        <div class="job-detail-header">
            <h3>${esc(job.title)}</h3>
            <div class="job-detail-company">${esc(job.company)}</div>
        </div>
        <div class="job-detail-meta-grid">
            <div class="detail-meta-item"><div class="detail-meta-label">Location</div><div class="detail-meta-value">${esc(job.location)}</div></div>
            <div class="detail-meta-item"><div class="detail-meta-label">Type</div><div class="detail-meta-value">${esc(job.employment_type || "—")}</div></div>
            <div class="detail-meta-item"><div class="detail-meta-label">Experience</div><div class="detail-meta-value">${job.experience_level} (${job.experience_years ?? "?"} yrs)</div></div>
            <div class="detail-meta-item"><div class="detail-meta-label">Category</div><div class="detail-meta-value">${esc(job.job_category || "—")}</div></div>
            <div class="detail-meta-item"><div class="detail-meta-label">Salary Range</div><div class="detail-meta-value salary">${job.salary_min ? fmtMoney(job.salary_min) + " – " + fmtMoney(job.salary_max) : "Not disclosed"}</div></div>
            <div class="detail-meta-item"><div class="detail-meta-label">Posted</div><div class="detail-meta-value">${job.posted_date || "—"}</div></div>
        </div>
        <div class="job-detail-section">
            <h4>Required Skills</h4>
            <div class="job-item-skills">${(job.skills || []).map(s => `<span class="skill-badge">${esc(s)}</span>`).join("") || '<span style="color:var(--text-secondary);font-size:.85rem">None extracted</span>'}</div>
        </div>
        <div class="job-detail-section">
            <h4>Description</h4>
            <div class="job-detail-desc">${esc(desc.slice(0, 2500))}${desc.length > 2500 ? "…" : ""}</div>
        </div>`;
}

function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// ---------- SQL playground ----------
const SQL_PRESETS = {
    industry: "SELECT c.industry, COUNT(*) AS openings, ROUND(AVG(j.salary_avg)) AS avg_salary FROM jobs j JOIN companies c ON j.company_id=c.company_id WHERE j.salary_avg IS NOT NULL GROUP BY c.industry ORDER BY openings DESC;",
    skills: "SELECT s.name AS skill, COUNT(*) AS jobs FROM skills s JOIN job_skills js ON s.skill_id=js.skill_id GROUP BY s.name ORDER BY jobs DESC LIMIT 15;",
    exp: "SELECT experience_level, COUNT(*) AS openings, ROUND(AVG(salary_avg)) AS avg_salary, ROUND(AVG(experience_years),1) AS avg_years FROM jobs WHERE salary_avg IS NOT NULL GROUP BY experience_level ORDER BY avg_salary;",
    combolock: "SELECT s1.name AS skill_a, s2.name AS skill_b, COUNT(*) AS co_occurrences FROM job_skills a JOIN job_skills b ON a.job_id=b.job_id AND a.skill_id<b.skill_id JOIN skills s1 ON a.skill_id=s1.skill_id JOIN skills s2 ON b.skill_id=s2.skill_id GROUP BY skill_a, skill_b ORDER BY co_occurrences DESC LIMIT 15;",
    monthly: "SELECT strftime('%Y-%m', posted_date) AS month, COUNT(*) AS postings FROM jobs WHERE posted_date IS NOT NULL GROUP BY month ORDER BY month;",
    entry: "SELECT COALESCE(l.name,'Unknown') AS location, COUNT(*) AS entry_jobs, ROUND(AVG(j.salary_avg)) AS avg_salary FROM jobs j LEFT JOIN locations l ON j.location_id=l.location_id WHERE j.experience_level='Entry' GROUP BY location ORDER BY entry_jobs DESC;",
};

function initSQLPlayground() {
    document.querySelectorAll(".sql-preset-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            $("sql-query-input").value = SQL_PRESETS[btn.dataset.q] || "";
        });
    });
    $("btn-run-sql").addEventListener("click", runSql);
    $("sql-query-input").addEventListener("keydown", e => {
        if ((e.ctrlKey || e.metaKey) && e.key === "Enter") runSql();
    });
}

async function runSql() {
    const q = $("sql-query-input").value.trim();
    const status = $("sql-status");
    if (!q) return;
    status.className = "sql-status-bar";
    status.textContent = "Executing…";
    try {
        const r = await fetch(`${API_BASE}/api/sql/query`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ query: q }),
        });
        const d = await r.json();
        if (!d.success && d.error) {
            status.className = "sql-status-bar error";
            status.textContent = "Error: " + d.error;
            return;
        }
        lastSqlResults = d;
        renderSqlTable(d.columns, d.data);
        status.className = "sql-status-bar ok";
        status.textContent = `Success — ${d.row_count} rows in ${r.ok ? "" : ""}${(performance.now()).toFixed(0)}ms`;
        $("btn-export-sql-csv").style.display = "inline-flex";
    } catch (e) {
        status.className = "sql-status-bar error";
        status.textContent = "Request failed: " + e.message;
    }
}

function renderSqlTable(columns, rows) {
    const table = $("sql-results-table");
    if (!columns || !columns.length) { table.innerHTML = ""; return; }
    table.innerHTML = `<thead><tr>${columns.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead>` +
        `<tbody>${rows.map(r => `<tr>${columns.map(c => `<td>${esc(formatCell(r[c]))}</td>`).join("")}</tr>`).join("")}</tbody>`;
}

function formatCell(v) {
    if (v === null || v === undefined) return "NULL";
    if (typeof v === "number" && v > 10000 && v < 10000000) return fmtMoney(v);
    return v;
}

$("btn-export-sql-csv")?.addEventListener("click", () => {
    if (!lastSqlResults) return;
    const cols = lastSqlResults.columns;
    const csv = [cols.join(",")]
        .concat(lastSqlResults.data.map(r => cols.map(c => `"${String(r[c] ?? "").replace(/"/g, '""')}"`).join(",")))
        .join("\n");
    const blob = new Blob([csv], { type: "text/csv" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "sql_results.csv";
    a.click();
});

// ---------- resume estimator ----------
function initResumePredictor() {
    $("btn-match").addEventListener("click", async () => {
        const text = $("resume-input").value.trim();
        const exp = parseInt($("experience-input").value || "0", 10);
        if (!text) { alert("Paste some resume text first."); return; }
        try {
            const r = await fetch(`${API_BASE}/api/predict-salary`, {
                method: "POST", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ resume_text: text, experience_years: exp }),
            });
            const d = await r.json();
            $("match-score").textContent = (d.match_percent ?? 0) + "%";
            $("predicted-salary").textContent = fmtMoney(d.estimated_salary);
            const list = $("gap-skills-list");
            list.innerHTML = (d.skills_analysis || []).map(s => `
                <li class="gap-item ${s.matched ? "matched" : ""}">
                    <span class="gap-skill">${esc(s.skill)}</span>
                    <span class="gap-value ${s.matched ? "matched" : ""}">${s.matched ? "✓" : "+" + fmtMoney(s.value_addition) + "/yr est."}</span>
                </li>`).join("");
        } catch (e) {
            alert("Estimator unavailable: " + e.message);
        }
    });
}
