const PAGE_SIZE = 24;

const STATE = {
  skills: [],
  filtered: [],
  visibleCount: PAGE_SIZE,
  search: "",
  category: "All",
  requirement: null,
  tag: null,
  onlyNew: false,
  hideArchived: true,
  sort: "stars",
};

const els = {
  searchInput: document.getElementById("searchInput"),
  themeToggle: document.getElementById("themeToggle"),
  onlyNewToggle: document.getElementById("onlyNewToggle"),
  hideArchivedToggle: document.getElementById("hideArchivedToggle"),
  categoryList: document.getElementById("categoryList"),
  requirementList: document.getElementById("requirementList"),
  tagList: document.getElementById("tagList"),
  skillsGrid: document.getElementById("skillsGrid"),
  loadMoreWrap: document.getElementById("loadMoreWrap"),
  loadMoreBtn: document.getElementById("loadMoreBtn"),
  loadMoreSentinel: document.getElementById("loadMoreSentinel"),
  emptyState: document.getElementById("emptyState"),
  resultCount: document.getElementById("resultCount"),
  lastUpdated: document.getElementById("lastUpdated"),
  sortSelect: document.getElementById("sortSelect"),
  resetFilters: document.getElementById("resetFilters"),
  emptyResetBtn: document.getElementById("emptyResetBtn"),
  mobileFilterBtn: document.getElementById("mobileFilterBtn"),
  sidebar: document.getElementById("sidebar"),
  previewModal: document.getElementById("previewModal"),
  modalBackdrop: document.getElementById("modalBackdrop"),
  closeModal: document.getElementById("closeModal"),
  modalTitle: document.getElementById("modalTitle"),
  modalRepo: document.getElementById("modalRepo"),
  modalContent: document.getElementById("modalContent"),
  modalCopyBtn: document.getElementById("modalCopyBtn"),
  modalGithubBtn: document.getElementById("modalGithubBtn"),
  toast: document.getElementById("toast"),
};

const SUN_ICON = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="5"/><path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/></svg>`;
const MOON_ICON = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>`;

function isNewSkill(firstSeenIso) {
  if (!firstSeenIso) return false;
  const diffMs = Date.now() - new Date(firstSeenIso).getTime();
  return diffMs <= 3 * 24 * 60 * 60 * 1000;
}

function formatDate(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function showToast(msg) {
  els.toast.textContent = msg;
  els.toast.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => els.toast.classList.add("hidden"), 2000);
}

function copyText(text, label = "Copied to clipboard") {
  navigator.clipboard.writeText(text).then(() => showToast(label));
}

function initTheme() {
  const saved = localStorage.getItem("rcs-theme") || "dark";
  document.documentElement.setAttribute("data-theme", saved);
  els.themeToggle.innerHTML = saved === "dark" ? SUN_ICON : MOON_ICON;
}

function toggleTheme() {
  const current = document.documentElement.getAttribute("data-theme");
  const next = current === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  localStorage.setItem("rcs-theme", next);
  els.themeToggle.innerHTML = next === "dark" ? SUN_ICON : MOON_ICON;
}

function buildSidebarFilters() {
  const catCounts = { All: STATE.skills.length };
  const reqSet = new Set();
  const tagCounts = {};

  for (const s of STATE.skills) {
    catCounts[s.category] = (catCounts[s.category] || 0) + 1;
    (s.requirements || []).forEach((r) => reqSet.add(r));
    (s.tags || []).forEach((t) => {
      tagCounts[t] = (tagCounts[t] || 0) + 1;
    });
  }

  els.categoryList.innerHTML = "";
  Object.entries(catCounts).forEach(([cat, count]) => {
    const btn = document.createElement("button");
    btn.className = `filter-item ${STATE.category === cat ? "active" : ""}`;
    btn.innerHTML = `<span>${cat}</span><span class="filter-count">${count}</span>`;
    btn.addEventListener("click", () => {
      STATE.category = cat;
      render();
    });
    els.categoryList.appendChild(btn);
  });

  els.requirementList.innerHTML = "";
  [...reqSet].sort().forEach((req) => {
    const btn = document.createElement("button");
    btn.className = `chip ${STATE.requirement === req ? "active" : ""}`;
    btn.textContent = req;
    btn.addEventListener("click", () => {
      STATE.requirement = STATE.requirement === req ? null : req;
      render();
    });
    els.requirementList.appendChild(btn);
  });

  els.tagList.innerHTML = "";
  Object.entries(tagCounts)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 15)
    .forEach(([tag]) => {
      const btn = document.createElement("button");
      btn.className = `chip ${STATE.tag === tag ? "active" : ""}`;
      btn.textContent = `#${tag}`;
      btn.addEventListener("click", () => {
        STATE.tag = STATE.tag === tag ? null : tag;
        render();
      });
      els.tagList.appendChild(btn);
    });
}

function indexSkills(rawSkills) {
  const now = Date.now();
  const threeDaysMs = 3 * 24 * 60 * 60 * 1000;
  return rawSkills.map((s) => ({
    ...s,
    _isNew: s.first_seen ? now - new Date(s.first_seen).getTime() <= threeDaysMs : false,
    _searchIndex: [
      s.name,
      s.repo,
      s.author,
      s.summary,
      s.category,
      ...(s.tags || []),
    ]
      .join(" ")
      .toLowerCase(),
  }));
}

function getFilteredSkills() {
  const q = STATE.search.trim().toLowerCase();

  const filtered = STATE.skills.filter((s) => {
    if (STATE.hideArchived && s.status === "archived") return false;
    if (STATE.onlyNew && !s._isNew) return false;
    if (STATE.category !== "All" && s.category !== STATE.category) return false;
    if (STATE.requirement && !(s.requirements || []).includes(STATE.requirement)) return false;
    if (STATE.tag && !(s.tags || []).includes(STATE.tag)) return false;
    if (q && !s._searchIndex.includes(q)) return false;
    return true;
  });

  filtered.sort((a, b) => {
    if (STATE.sort === "stars") return (b.stars || 0) - (a.stars || 0);
    if (STATE.sort === "newest") {
      return new Date(b.first_seen || 0) - new Date(a.first_seen || 0);
    }
    return new Date(b.last_updated || 0) - new Date(a.last_updated || 0);
  });

  return filtered;
}

async function openPreview(skill) {
  els.modalTitle.textContent = skill.name;
  els.modalRepo.textContent = skill.repo;
  els.modalGithubBtn.href = skill.url;
  els.modalCopyBtn.onclick = () => copyText(skill.skill_md_url || skill.url, "SKILL.md URL copied");
  els.modalContent.textContent = "Loading SKILL.md...";
  els.previewModal.classList.remove("hidden");

  if (skill.skill_md_url) {
    try {
      const res = await fetch(skill.skill_md_url);
      if (res.ok) {
        els.modalContent.textContent = await res.text();
        return;
      }
    } catch {
      // Fallback to cached snippet below
    }
  }
  els.modalContent.textContent = skill.preview_snippet || "No preview available.";
}

function closeModal() {
  els.previewModal.classList.add("hidden");
}

function createSkillCard(s) {
  const card = document.createElement("article");
  card.className = "card";

  const badges = [];
  if (s._isNew) badges.push('<span class="badge badge-new">New</span>');
  if (s.status === "archived") badges.push('<span class="badge badge-archived">Archived</span>');

  const reqPills = (s.requirements || [])
    .map((r) => `<span class="meta-pill req">${r}</span>`)
    .join("");

  const tagPills = (s.tags || [])
    .slice(0, 3)
    .map((t) => `<span class="meta-pill">#${t}</span>`)
    .join("");

  card.innerHTML = `
      <div>
        <div class="card-header">
          <span class="cat-label"><span class="cat-dot"></span>${s.category}</span>
          <div class="badges">${badges.join("")}</div>
        </div>
        <h2 class="card-title">${s.name}</h2>
        <div class="card-repo">${s.repo}</div>
      </div>

      <p class="card-summary">${s.summary}</p>

      <div class="card-meta">
        ${reqPills}
        ${tagPills}
      </div>

      <div class="card-footer">
        <div class="card-footer-main">
          <div class="card-stats">
            <span class="star-stat">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/></svg>
              ${(s.stars || 0).toLocaleString()}
            </span>
          </div>
          <div class="card-actions">
            <button class="mini-btn preview-btn" title="Preview SKILL.md">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>
              <span>Preview</span>
            </button>
            <a class="mini-btn" href="${s.url}" target="_blank" rel="noopener noreferrer" title="Open repository">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 17 17 7"/><path d="M7 7h10v10"/></svg>
            </a>
          </div>
        </div>
        <div class="card-updated">Updated ${formatDate(s.last_updated)}</div>
      </div>
    `;

  card.querySelector(".preview-btn").addEventListener("click", () => openPreview(s));
  return card;
}

function updateLoadMoreUI() {
  const remaining = STATE.filtered.length - STATE.visibleCount;
  if (remaining > 0) {
    els.loadMoreWrap.classList.remove("hidden");
    els.loadMoreBtn.textContent = `Load more (${remaining} remaining)`;
  } else {
    els.loadMoreWrap.classList.add("hidden");
  }
}

function appendNextBatch() {
  if (STATE.visibleCount >= STATE.filtered.length) return;
  const nextSlice = STATE.filtered.slice(STATE.visibleCount, STATE.visibleCount + PAGE_SIZE);
  const frag = document.createDocumentFragment();
  for (const s of nextSlice) {
    frag.appendChild(createSkillCard(s));
  }
  els.skillsGrid.appendChild(frag);
  STATE.visibleCount += nextSlice.length;
  updateLoadMoreUI();
}

function render(resetPagination = true) {
  buildSidebarFilters();
  if (resetPagination) {
    STATE.filtered = getFilteredSkills();
    STATE.visibleCount = Math.min(PAGE_SIZE, STATE.filtered.length);
  }

  const list = STATE.filtered;
  els.resultCount.textContent = `Showing ${list.length} skill${list.length === 1 ? "" : "s"}`;
  els.skillsGrid.innerHTML = "";

  if (list.length === 0) {
    els.emptyState.classList.remove("hidden");
    els.loadMoreWrap.classList.add("hidden");
    return;
  }
  els.emptyState.classList.add("hidden");

  const frag = document.createDocumentFragment();
  for (let i = 0; i < STATE.visibleCount; i++) {
    frag.appendChild(createSkillCard(list[i]));
  }
  els.skillsGrid.appendChild(frag);
  updateLoadMoreUI();
}

function resetAllFilters() {
  STATE.search = "";
  STATE.category = "All";
  STATE.requirement = null;
  STATE.tag = null;
  STATE.onlyNew = false;
  STATE.hideArchived = true;
  els.searchInput.value = "";
  els.onlyNewToggle.checked = false;
  els.hideArchivedToggle.checked = true;
  render();
}

const FALLBACK_DATA = {
  metadata: { last_updated: "2026-12-20T00:00:00Z" },
  skills: [
    {
      id: "anthropics-skills-pdf",
      name: "PDF Processing Skill",
      repo: "anthropics/skills",
      author: "anthropics",
      url: "https://github.com/anthropics/skills/tree/main/skills/pdf",
      skill_md_url: "https://raw.githubusercontent.com/anthropics/skills/main/skills/pdf/SKILL.md",
      summary: "Comprehensive PDF manipulation skill for extracting text, tables, merging, splitting, and filling forms reliably.",
      category: "Data & Documents",
      tags: ["pdf", "extraction", "documents", "automation"],
      requirements: ["Python"],
      stars: 12400,
      first_seen: "2026-12-19T00:00:00Z",
      last_updated: "2026-12-19T12:00:00Z",
      status: "active",
      preview_snippet: "---\nname: pdf\ndescription: Comprehensive PDF manipulation toolkit.\n---\n# PDF Skill\nUse pypdf or pdfplumber to inspect and extract structured content..."
    },
    {
      id: "community-osint-recon",
      name: "Domain & OSINT Recon",
      repo: "example-user/claude-osint-skill",
      author: "example-user",
      url: "https://github.com/example-user/claude-osint-skill",
      skill_md_url: "https://raw.githubusercontent.com/example-user/claude-osint-skill/main/SKILL.md",
      summary: "Structured passive reconnaissance workflow for domains, DNS records, WHOIS metadata, and public certificate transparency logs.",
      category: "Security & OSINT",
      tags: ["osint", "dns", "recon", "cybersecurity"],
      requirements: ["CLI"],
      stars: 420,
      first_seen: "2026-12-18T10:00:00Z",
      last_updated: "2026-12-19T08:30:00Z",
      status: "active",
      preview_snippet: "---\nname: osint-recon\ndescription: Passive domain and infrastructure intelligence gathering.\n---\n# OSINT Recon\n1. Query crt.sh for subdomains\n2. Inspect DNS TXT/MX records..."
    },
    {
      id: "community-deep-research",
      name: "Deep Literature Synthesizer",
      repo: "example-lab/claude-research-synthesizer",
      author: "example-lab",
      url: "https://github.com/example-lab/claude-research-synthesizer",
      skill_md_url: "https://raw.githubusercontent.com/example-lab/claude-research-synthesizer/main/SKILL.md",
      summary: "Multi-step academic and web research workflow that cross-checks citations, extracts claims, and outputs structured Markdown briefs.",
      category: "Research",
      tags: ["research", "citations", "synthesis", "academic"],
      requirements: ["MCP"],
      stars: 890,
      first_seen: "2026-12-10T00:00:00Z",
      last_updated: "2026-12-15T14:20:00Z",
      status: "active",
      preview_snippet: "---\nname: deep-research\ndescription: Systematic literature review and claim verification.\n---\n# Deep Literature Synthesizer\nAlways verify primary sources before summarizing..."
    }
  ]
};

async function init() {
  initTheme();

  try {
    const res = await fetch("data/skills.json");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    STATE.skills = indexSkills(data.skills || []);
    els.lastUpdated.textContent = `Synced ${formatDate(data.metadata?.last_updated)}`;
  } catch (err) {
    console.warn("Using fallback data (open via HTTP server or GitHub Pages for live JSON):", err);
    STATE.skills = indexSkills(FALLBACK_DATA.skills);
    els.lastUpdated.textContent = `Synced ${formatDate(FALLBACK_DATA.metadata.last_updated)}`;
  }

  if ("IntersectionObserver" in window && els.loadMoreSentinel) {
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting) appendNextBatch();
      },
      { rootMargin: "200px" }
    );
    observer.observe(els.loadMoreSentinel);
  }

  render();
}

let searchTimer;
els.searchInput.addEventListener("input", (e) => {
  clearTimeout(searchTimer);
  const val = e.target.value;
  searchTimer = setTimeout(() => {
    STATE.search = val;
    render();
  }, 120);
});

els.loadMoreBtn.addEventListener("click", appendNextBatch);

els.onlyNewToggle.addEventListener("change", (e) => {
  STATE.onlyNew = e.target.checked;
  render();
});

els.hideArchivedToggle.addEventListener("change", (e) => {
  STATE.hideArchived = e.target.checked;
  render();
});

els.sortSelect.addEventListener("change", (e) => {
  STATE.sort = e.target.value;
  render();
});

els.themeToggle.addEventListener("click", toggleTheme);
els.resetFilters.addEventListener("click", resetAllFilters);
els.emptyResetBtn.addEventListener("click", resetAllFilters);
els.mobileFilterBtn.addEventListener("click", () => els.sidebar.classList.toggle("open"));
els.closeModal.addEventListener("click", closeModal);
els.modalBackdrop.addEventListener("click", closeModal);

document.addEventListener("keydown", (e) => {
  if (e.key === "/" && document.activeElement !== els.searchInput) {
    e.preventDefault();
    els.searchInput.focus();
  } else if (e.key === "Escape") {
    closeModal();
  }
});

init();
