const COMMANDS = {
  browser: {
    status: "KursorAI · browser_task",
    prompt: '"Open a new tab in Chrome and search the latest AI news."',
    tool: 'browser_task(action="new_tab_search", query="latest AI news")',
    detail:
      "Focuses your already-open Chrome window and opens a clean new tab — never spawns duplicate browser instances.",
  },
  dual: {
    status: "KursorAI · Dual-Monitor Targeting",
    prompt: '"Click the Log On button on my second monitor."',
    tool: 'click_element(target="Log On", monitor=2)  # MonitorTile mapping',
    detail:
      "Maps asymmetric screen layouts to exact native pixels with automatic cross-monitor fallback grounding.",
  },
  sap: {
    status: "KursorAI · SAP GUI Workflow",
    prompt: '"Open FBL5N in SAP and fill the company code and date fields."',
    tool: 'sap_action(action="run_tcode", value="FBL5N") → fill_form(fields=[...])',
    detail:
      "Executes Ctrl+/ T-codes cleanly and fills every field sequentially so values never collide in one box.",
  },
  code: {
    status: "KursorAI · Heavy Task Delegation",
    prompt: '"Write a Python automation script and paste it into Notepad."',
    tool: 'delegate_heavy_task(preferred_model="gemini-4-hydrogen", paste_into_active_window=True)',
    detail:
      "Routes coding & long-form tasks to Hydrogen / Flash with automatic failover and pastes straight into your editor.",
  },
};

// Interactive Command Tabs
const tabs = document.querySelectorAll(".tab");
const simStatus = document.getElementById("simStatus");
const simPrompt = document.getElementById("simPrompt");
const simTool = document.getElementById("simTool");
const simDetail = document.getElementById("simDetail");

tabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    const key = tab.dataset.cmd;
    const item = COMMANDS[key];
    if (!item) return;
    tabs.forEach((t) => {
      t.classList.remove("active");
      t.setAttribute("aria-selected", "false");
    });
    tab.classList.add("active");
    tab.setAttribute("aria-selected", "true");
    simStatus.textContent = item.status;
    simPrompt.textContent = item.prompt;
    simTool.textContent = item.tool;
    simDetail.textContent = item.detail;
  });
});

// Settings Table Filter
const filterBtns = document.querySelectorAll(".filter-btn");
const rows = document.querySelectorAll("#settingsTable tbody tr");

filterBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    const cat = btn.dataset.filter;
    filterBtns.forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    rows.forEach((row) => {
      row.classList.toggle("hidden", cat !== "all" && row.dataset.cat !== cat);
    });
  });
});

// Copy pip command button
document.querySelectorAll(".copy-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const target = document.getElementById(btn.dataset.copyTarget);
    if (!target) return;
    try {
      await navigator.clipboard.writeText(target.textContent.trim());
      const prev = btn.textContent;
      btn.textContent = "Copied!";
      setTimeout(() => (btn.textContent = prev), 1600);
    } catch {
      btn.textContent = "Select & Copy";
    }
  });
});

// Smooth Scroll Reveal
const observer = new IntersectionObserver(
  (entries) => {
    entries.forEach((entry) => {
      if (entry.isIntersecting) {
        entry.target.classList.add("in");
        observer.unobserve(entry.target);
      }
    });
  },
  { threshold: 0.1 }
);
document.querySelectorAll(".reveal").forEach((el) => observer.observe(el));
