/**
 * app.js – Valid Person Finder frontend logic
 */

const API_BASE = "http://localhost:8000";

const form = document.getElementById("search-form");
const submitBtn = document.getElementById("submit-btn");
const btnText = submitBtn.querySelector(".btn-text");
const btnLoader = submitBtn.querySelector(".btn-loader");

const resultSection = document.getElementById("result-section");
const successCard = document.getElementById("success-card");
const notFoundCard = document.getElementById("not-found-card");

// ── Helpers ──────────────────────────────────────────────────────────────

function setLoading(on) {
    btnText.hidden = on;
    btnLoader.hidden = !on;
    submitBtn.disabled = on;
}

function showOnly(card) {
    successCard.hidden = (card !== "success");
    notFoundCard.hidden = (card !== "not-found");
    resultSection.hidden = false;
}

function confidenceColor(pct) {
    if (pct >= 70) return "var(--success)";
    if (pct >= 40) return "var(--warning)";
    return "var(--danger)";
}

function initials(name) {
    return name.split(" ").map(w => w[0]).join("").slice(0, 2).toUpperCase();
}

// ── Render success ────────────────────────────────────────────────────────

function renderSuccess(data) {
    const pct = Math.round(data.confidence * 100);
    const color = confidenceColor(pct);

    // Avatar
    document.getElementById("result-avatar").textContent = initials(data.full_name);

    // Name + title
    document.getElementById("result-name").textContent = data.full_name;
    document.getElementById("result-title").textContent = data.title;

    // Confidence badge
    const badge = document.getElementById("confidence-badge");
    badge.textContent = `${pct}% confident`;
    badge.style.color = color;
    badge.style.borderColor = color;
    badge.style.background = color + "1a";   // 10% opacity

    // Meta
    const urlEl = document.getElementById("result-source-url");
    urlEl.href = data.source_url;
    urlEl.textContent = data.source_url.length > 50
        ? data.source_url.slice(0, 50) + "…"
        : data.source_url;

    document.getElementById("result-source-type").textContent =
        data.source_type.replace("_", " ");

    document.getElementById("result-source-count").textContent =
        data.all_sources.length + " URL(s)";

    // Confidence bar
    const fill = document.getElementById("confidence-fill");
    fill.style.width = "0%";
    fill.style.background = `linear-gradient(90deg, ${color}, var(--accent2))`;
    setTimeout(() => { fill.style.width = pct + "%"; }, 60);
    document.getElementById("confidence-pct").textContent = pct + "%";

    // Agent log
    const logEl = document.getElementById("agent-log-list");
    logEl.innerHTML = "";
    (data.agent_log || []).forEach(line => {
        const li = document.createElement("li");
        li.textContent = line;
        logEl.appendChild(li);
    });

    showOnly("success");
}

// ── Render not-found ──────────────────────────────────────────────────────

function renderNotFound(error) {
    document.getElementById("not-found-msg").textContent =
        error?.message || "No person found for the given company and designation.";
    showOnly("not-found");
}

// ── Form submit ───────────────────────────────────────────────────────────

form.addEventListener("submit", async (e) => {
    e.preventDefault();

    const company = document.getElementById("company").value.trim();
    const designation = document.getElementById("designation").value.trim();

    if (!company || !designation) return;

    setLoading(true);
    resultSection.hidden = true;

    try {
        const resp = await fetch(`${API_BASE}/find-person`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ company, designation }),
        });

        if (!resp.ok) {
            const err = await resp.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${resp.status}`);
        }

        const payload = await resp.json();

        if (payload.success && payload.data) {
            renderSuccess(payload.data);
        } else {
            renderNotFound(payload.error);
        }

    } catch (err) {
        renderNotFound({ message: `Error: ${err.message}` });
    } finally {
        setLoading(false);
    }
});
