/* ==========================================================================
   KursorAI — Interactive Landing Page Engine (Zero Dependencies)
   ========================================================================== */

(() => {
  "use strict";

  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const canHover = window.matchMedia("(hover: hover) and (pointer: fine)").matches;

  const COMMANDS = {
    browser: {
      status: "KursorAI · browser_task",
      prompt: '"Open a new tab in Chrome and search the latest AI news."',
      tool: 'browser_task(action="new_tab_search", query="latest AI news")',
      detail:
        "Focuses your already-open Chrome window and opens a clean new tab — never spawns duplicate browser instances.",
      trace: [
        "Mic 16 kHz",
        "Focus existing Chrome",
        "Ctrl+T + address bar",
        "Done · Win32 SendInput",
      ],
    },
    dual: {
      status: "KursorAI · Dual-Monitor Targeting",
      prompt: '"Click the Log On button on my second monitor."',
      tool: 'click_element(target="Log On", monitor=2)  # MonitorTile mapping',
      detail:
        "Maps asymmetric screen layouts to exact native pixels with automatic cross-monitor fallback grounding.",
      trace: [
        "Composite MSS frame",
        "MonitorTile lookup",
        "Norm → native pixel",
        "Click · cross-check OK",
      ],
    },
    sap: {
      status: "KursorAI · SAP GUI Workflow",
      prompt: '"Open FBL5N in SAP and fill the company code and date fields."',
      tool: 'sap_action(action="run_tcode", value="FBL5N") → fill_form(fields=[...])',
      detail:
        "Executes Ctrl+/ T-codes cleanly and fills every field sequentially so values never collide in one box.",
      trace: [
        "Focus SAP Logon",
        "Ctrl+/ → /nFBL5N",
        "Sequential fill_form",
        "Ready for F8 Execute",
      ],
    },
    code: {
      status: "KursorAI · Heavy Task Delegation",
      prompt: '"Write a Python automation script and paste it into Notepad."',
      tool: 'delegate_heavy_task(preferred_model="gemini-4-hydrogen", paste_into_active_window=True)',
      detail:
        "Routes coding & long-form tasks to Hydrogen / Flash with automatic failover and pastes straight into your editor.",
      trace: [
        "Detect heavy task",
        "Route → Hydrogen",
        "Failover → 3.8 Flash",
        "Paste into active app",
      ],
    },
  };

  /* ------------------------------------------------------------------------
     1. Accessible Live Toast
     ------------------------------------------------------------------------ */
  const toastEl = document.getElementById("toast");
  const toastMsg = document.getElementById("toastMsg");
  let toastTimer = null;

  function showToast(message) {
    if (!toastEl || !toastMsg) return;
    clearTimeout(toastTimer);
    toastMsg.textContent = message;
    toastEl.hidden = false;
    toastEl.classList.remove("is-leaving");
    toastEl.classList.add("is-entering");

    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        toastEl.classList.remove("is-entering");
      });
    });

    toastTimer = setTimeout(() => {
      toastEl.classList.add("is-leaving");
      setTimeout(() => {
        toastEl.hidden = true;
        toastEl.classList.remove("is-leaving");
      }, 280);
    }, 2400);
  }

  /* ------------------------------------------------------------------------
     2. Copy to Clipboard Helper (pip bar + .env keys)
     ------------------------------------------------------------------------ */
  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
  }

  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const target = document.getElementById(btn.dataset.copyTarget);
      if (!target) return;
      const label = btn.querySelector(".copy-label");
      try {
        await copyText(target.textContent.trim());
        btn.classList.add("is-copied");
        if (label) label.textContent = "Copied";
        showToast("pip install command copied");
        setTimeout(() => {
          btn.classList.remove("is-copied");
          if (label) label.textContent = "Copy";
        }, 1800);
      } catch {
        showToast("Select the command manually to copy");
      }
    });
  });

  document.querySelectorAll(".key-copy").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const key = btn.dataset.copyText || btn.textContent.trim();
      try {
        await copyText(key);
        showToast(`Copied ${key}`);
      } catch {
        showToast(`Key: ${key}`);
      }
    });
  });

  /* ------------------------------------------------------------------------
     3. Scroll Progress Hairline, Header State & Scroll-Spy Active Nav
     ------------------------------------------------------------------------ */
  const siteHeader = document.getElementById("siteHeader");
  const scrollProgress = document.getElementById("scrollProgress");
  let scrollTicking = false;

  function updateScrollChrome() {
    const y = window.scrollY;
    if (siteHeader) siteHeader.classList.toggle("is-scrolled", y > 24);
    if (scrollProgress && !prefersReducedMotion.matches) {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      const ratio = max > 0 ? Math.min(1, Math.max(0, y / max)) : 0;
      scrollProgress.style.transform = `scaleX(${ratio})`;
    }
    scrollTicking = false;
  }

  window.addEventListener(
    "scroll",
    () => {
      if (!scrollTicking) {
        scrollTicking = true;
        requestAnimationFrame(updateScrollChrome);
      }
    },
    { passive: true }
  );
  updateScrollChrome();

  const navLinks = Array.from(document.querySelectorAll(".nav-links a[href^='#']"));
  const sectionMap = navLinks
    .map((a) => ({ link: a, el: document.querySelector(a.getAttribute("href")) }))
    .filter((item) => item.el);

  if (sectionMap.length && "IntersectionObserver" in window) {
    const spy = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            navLinks.forEach((a) => a.classList.remove("is-active"));
            const hit = sectionMap.find((m) => m.el === entry.target);
            if (hit) hit.link.classList.add("is-active");
          }
        });
      },
      { rootMargin: "-30% 0px -55% 0px", threshold: 0 }
    );
    sectionMap.forEach((item) => spy.observe(item.el));
  }

  /* ------------------------------------------------------------------------
     4. Mobile Navigation Drawer (Esc close + body lock)
     ------------------------------------------------------------------------ */
  const menuToggle = document.getElementById("menuToggle");
  const mobileDrawer = document.getElementById("mobileDrawer");

  function setDrawerOpen(open) {
    if (!menuToggle || !mobileDrawer) return;
    menuToggle.setAttribute("aria-expanded", String(open));
    mobileDrawer.classList.toggle("is-open", open);
    mobileDrawer.setAttribute("aria-hidden", String(!open));
    document.body.style.overflow = open ? "hidden" : "";
  }

  if (menuToggle && mobileDrawer) {
    menuToggle.addEventListener("click", () => {
      const isOpen = menuToggle.getAttribute("aria-expanded") === "true";
      setDrawerOpen(!isOpen);
    });
    mobileDrawer.querySelectorAll("[data-close-drawer], a").forEach((el) => {
      el.addEventListener("click", () => setDrawerOpen(false));
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && mobileDrawer.classList.contains("is-open")) {
        setDrawerOpen(false);
        menuToggle.focus();
      }
    });
  }

  /* ------------------------------------------------------------------------
     5. Live Animated Preview Play / Pause (honors reduced motion)
     ------------------------------------------------------------------------ */
  const demoToggle = document.getElementById("demoToggle");
  const demoToggleLabel = document.getElementById("demoToggleLabel");
  const demoStateBadge = document.getElementById("demoStateBadge");
  const demoGif = document.getElementById("demoGif");
  const demoCanvas = document.getElementById("demoFreezeCanvas");
  const demoFallback = document.getElementById("demoFallbackImg");
  const demoViewport = demoGif ? demoGif.closest(".window-viewport") : null;

  function setDemoPaused(paused) {
    if (!demoToggle || !demoViewport) return;
    demoToggle.setAttribute("aria-pressed", String(paused));
    demoToggle.setAttribute(
      "aria-label",
      paused ? "Play animated preview" : "Pause animated preview"
    );
    if (demoToggleLabel) demoToggleLabel.textContent = paused ? "Play preview" : "Pause preview";
    if (demoStateBadge) {
      demoStateBadge.textContent = paused ? "Paused" : "Playing";
      demoStateBadge.classList.toggle("is-paused", paused);
    }

    if (paused) {
      let drewCanvas = false;
      if (demoCanvas && demoGif && demoGif.complete && demoGif.naturalWidth > 0) {
        try {
          demoCanvas.width = demoGif.naturalWidth;
          demoCanvas.height = demoGif.naturalHeight;
          const ctx = demoCanvas.getContext("2d");
          if (ctx) {
            ctx.drawImage(demoGif, 0, 0);
            demoCanvas.toDataURL(); // test taint
            demoCanvas.classList.add("has-frame");
            drewCanvas = true;
          }
        } catch {
          drewCanvas = false;
        }
      }
      if (!drewCanvas && demoFallback) {
        if (demoCanvas) demoCanvas.classList.remove("has-frame");
        demoFallback.hidden = false;
      } else if (demoFallback) {
        demoFallback.hidden = true;
      }
      demoViewport.classList.add("is-paused");
    } else {
      demoViewport.classList.remove("is-paused");
      if (demoFallback) demoFallback.hidden = true;
    }
  }

  if (demoToggle) {
    demoToggle.addEventListener("click", () => {
      const currentlyPaused = demoToggle.getAttribute("aria-pressed") === "true";
      setDemoPaused(!currentlyPaused);
    });
    if (prefersReducedMotion.matches) {
      setDemoPaused(true);
    }
  }

  /* ------------------------------------------------------------------------
     6. Interactive Voice Command Router (Sliding Indicator + Blur Crossfade)
     ------------------------------------------------------------------------ */
  const tabs = Array.from(document.querySelectorAll(".seg-tab"));
  const tabIndicator = document.getElementById("tabIndicator");
  const cmdPanel = document.getElementById("cmdPanel");
  const simStatus = document.getElementById("simStatus");
  const simPrompt = document.getElementById("simPrompt");
  const simTool = document.getElementById("simTool");
  const simDetail = document.getElementById("simDetail");
  const simTrace = document.getElementById("simTrace");
  let switchTimer = null;

  function moveTabIndicator(activeTab) {
    if (!tabIndicator || !activeTab) return;
    const x = activeTab.offsetLeft;
    const w = activeTab.offsetWidth;
    tabIndicator.style.width = `${w}px`;
    tabIndicator.style.transform = `translateX(${x}px)`;
  }

  function selectCommandTab(tab, focusTab = false) {
    const key = tab.dataset.cmd;
    const item = COMMANDS[key];
    if (!item) return;

    tabs.forEach((t) => {
      const isActive = t === tab;
      t.classList.toggle("active", isActive);
      t.setAttribute("aria-selected", String(isActive));
      t.tabIndex = isActive ? 0 : -1;
    });
    if (focusTab) tab.focus();
    moveTabIndicator(tab);

    if (cmdPanel) {
      cmdPanel.setAttribute("aria-labelledby", tab.id);
      cmdPanel.classList.add("is-switching");
    }

    clearTimeout(switchTimer);
    const apply = () => {
      if (simStatus) simStatus.textContent = item.status;
      if (simPrompt) simPrompt.textContent = item.prompt;
      if (simTool) simTool.textContent = item.tool;
      if (simDetail) simDetail.textContent = item.detail;
      if (simTrace) {
        simTrace.innerHTML = item.trace
          .map((step) => `<li class="trace-step"><span>${step}</span></li>`)
          .join("");
      }
      if (cmdPanel) cmdPanel.classList.remove("is-switching");
    };

    if (prefersReducedMotion.matches) {
      apply();
    } else {
      switchTimer = setTimeout(apply, 110);
    }
  }

  if (tabs.length) {
    tabs.forEach((tab, index) => {
      tab.tabIndex = index === 0 ? 0 : -1;
      tab.addEventListener("click", () => selectCommandTab(tab));
      tab.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowRight" && e.key !== "ArrowLeft" && e.key !== "Home" && e.key !== "End") {
          return;
        }
        e.preventDefault();
        let next = index;
        if (e.key === "ArrowRight") next = (index + 1) % tabs.length;
        if (e.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
        if (e.key === "Home") next = 0;
        if (e.key === "End") next = tabs.length - 1;
        selectCommandTab(tabs[next], true);
      });
    });

    const initialTab = tabs.find((t) => t.classList.contains("active")) || tabs[0];
    requestAnimationFrame(() => moveTabIndicator(initialTab));
    window.addEventListener("resize", () => {
      const current = tabs.find((t) => t.classList.contains("active")) || tabs[0];
      moveTabIndicator(current);
    });
    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(() => {
        const current = tabs.find((t) => t.classList.contains("active")) || tabs[0];
        moveTabIndicator(current);
      });
    }
  }

  /* ------------------------------------------------------------------------
     7. Architecture Diagram Pause / Resume + Offscreen Auto-Pause
     ------------------------------------------------------------------------ */
  const diagramToggle = document.getElementById("diagramToggle");
  const diagramToggleLabel = document.getElementById("diagramToggleLabel");
  const archBoard = document.getElementById("archBoard");
  let userPausedDiagram = prefersReducedMotion.matches;

  function syncDiagramState(offscreen = false) {
    if (!archBoard) return;
    archBoard.classList.toggle("is-paused", userPausedDiagram || offscreen);
    if (diagramToggle) {
      diagramToggle.setAttribute("aria-pressed", String(userPausedDiagram));
    }
    if (diagramToggleLabel) {
      diagramToggleLabel.textContent = userPausedDiagram ? "Play flow" : "Pause flow";
    }
  }

  if (diagramToggle) {
    diagramToggle.addEventListener("click", () => {
      userPausedDiagram = !userPausedDiagram;
      syncDiagramState(false);
    });
    syncDiagramState(false);
  }

  if (archBoard && "IntersectionObserver" in window) {
    const diagObs = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => syncDiagramState(!entry.isIntersecting));
      },
      { threshold: 0.05 }
    );
    diagObs.observe(archBoard);
  }

  /* ------------------------------------------------------------------------
     8. Interactive 24-Frame Rotating Cursor Skin Preview Dial
     ------------------------------------------------------------------------ */
  const cursorSlider = document.getElementById("cursorSlider");
  const cursorSprite = document.getElementById("cursorSprite");
  const cursorFrameLabel = document.getElementById("cursorFrameLabel");
  const cursorAngleLabel = document.getElementById("cursorAngleLabel");

  function updateCursorFrame(index) {
    const frameIdx = Math.max(0, Math.min(23, Number(index) || 0));
    const deg = frameIdx * 15;
    const paddedFrame = String(frameIdx + 1).padStart(2, "0");
    const paddedDeg = String(deg).padStart(3, "0");
    if (cursorSprite) cursorSprite.style.transform = `rotate(${deg}deg)`;
    if (cursorFrameLabel) cursorFrameLabel.textContent = `Frame ${paddedFrame} / 24`;
    if (cursorAngleLabel) cursorAngleLabel.textContent = `cur_${paddedDeg}.cur · ${deg}°`;
  }

  if (cursorSlider) {
    cursorSlider.addEventListener("input", (e) => updateCursorFrame(e.target.value));
    updateCursorFrame(0);
  }

  /* ------------------------------------------------------------------------
     9. Searchable Settings & CLI Flags Explorer
     ------------------------------------------------------------------------ */
  const filterPills = Array.from(document.querySelectorAll(".filter-pill"));
  const settingsSearch = document.getElementById("settingsSearch");
  const settingsRows = Array.from(document.querySelectorAll("#settingsTable tbody tr"));
  const settingsEmpty = document.getElementById("settingsEmpty");
  const clearSearchBtn = document.getElementById("clearSearchBtn");
  let activeCategory = "all";

  function applySettingsFilter() {
    const query = (settingsSearch ? settingsSearch.value : "").trim().toLowerCase();
    let visibleCount = 0;

    settingsRows.forEach((row) => {
      const catMatch = activeCategory === "all" || row.dataset.cat === activeCategory;
      const textMatch = !query || row.textContent.toLowerCase().includes(query);
      const show = catMatch && textMatch;
      row.classList.toggle("is-hidden", !show);
      if (show) visibleCount += 1;
    });

    if (settingsEmpty) settingsEmpty.hidden = visibleCount > 0;
  }

  filterPills.forEach((pill) => {
    pill.addEventListener("click", () => {
      activeCategory = pill.dataset.filter || "all";
      filterPills.forEach((p) => {
        const isActive = p === pill;
        p.classList.toggle("active", isActive);
        p.setAttribute("aria-pressed", String(isActive));
      });
      applySettingsFilter();
    });
  });

  if (settingsSearch) {
    settingsSearch.addEventListener("input", applySettingsFilter);
  }

  if (clearSearchBtn) {
    clearSearchBtn.addEventListener("click", () => {
      activeCategory = "all";
      if (settingsSearch) settingsSearch.value = "";
      filterPills.forEach((p) => {
        const isAll = p.dataset.filter === "all";
        p.classList.toggle("active", isAll);
        p.setAttribute("aria-pressed", String(isAll));
      });
      applySettingsFilter();
      if (settingsSearch) settingsSearch.focus();
    });
  }

  // Instant "/" keyboard shortcut to focus settings search (zero animation)
  document.addEventListener("keydown", (e) => {
    if (
      e.key === "/" &&
      !e.ctrlKey &&
      !e.metaKey &&
      !e.altKey &&
      document.activeElement &&
      !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)
    ) {
      e.preventDefault();
      if (settingsSearch) {
        settingsSearch.focus();
        settingsSearch.scrollIntoView({ behavior: "auto", block: "center" });
      }
    }
  });

  /* ------------------------------------------------------------------------
     10. Smooth FAQ Accordion (grid-template-rows)
     ------------------------------------------------------------------------ */
  document.querySelectorAll(".faq-trigger").forEach((trigger) => {
    trigger.addEventListener("click", () => {
      const item = trigger.closest(".faq-item");
      if (!item) return;
      const willOpen = !item.classList.contains("is-open");
      item.classList.toggle("is-open", willOpen);
      trigger.setAttribute("aria-expanded", String(willOpen));
    });
  });

  /* ------------------------------------------------------------------------
     11. Spotlight Radial Glow on Bento Tiles (Pointer Devices Only)
     ------------------------------------------------------------------------ */
  if (canHover) {
    document.querySelectorAll(".spotlight").forEach((card) => {
      let rafId = null;
      card.addEventListener("pointermove", (e) => {
        if (rafId) return;
        const clientX = e.clientX;
        const clientY = e.clientY;
        rafId = requestAnimationFrame(() => {
          const rect = card.getBoundingClientRect();
          card.style.setProperty("--mx", `${clientX - rect.left}px`);
          card.style.setProperty("--my", `${clientY - rect.top}px`);
          rafId = null;
        });
      });
    });
  }

  /* ------------------------------------------------------------------------
     12. One-Shot Scroll Reveal & Tabular Metric Count-Up
     ------------------------------------------------------------------------ */
  const revealEls = Array.from(document.querySelectorAll(".reveal"));

  function revealVisibleNow() {
    const thresholdY = window.innerHeight + 80;
    revealEls.forEach((el) => {
      if (el.classList.contains("in")) return;
      const r = el.getBoundingClientRect();
      if (r.top < thresholdY) {
        el.classList.add("in");
      }
    });
  }

  if ("IntersectionObserver" in window && !prefersReducedMotion.matches) {
    const revObs = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("in");
            revObs.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.05, rootMargin: "0px 0px 40px 0px" }
    );
    revealEls.forEach((el) => revObs.observe(el));
    revealVisibleNow();
    window.addEventListener("scroll", revealVisibleNow, { passive: true });
    window.addEventListener("hashchange", () => setTimeout(revealVisibleNow, 80));
    setTimeout(revealVisibleNow, 500);
  } else {
    revealEls.forEach((el) => el.classList.add("in"));
  }

  const counterEls = document.querySelectorAll("[data-count-to]");
  if (counterEls.length && "IntersectionObserver" in window && !prefersReducedMotion.matches) {
    const cntObs = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          const el = entry.target;
          const target = Number(el.dataset.countTo);
          const suffix = el.dataset.countSuffix || "";
          const duration = 680;
          const start = performance.now();

          function tick(now) {
            const p = Math.min(1, (now - start) / duration);
            const eased = 1 - Math.pow(1 - p, 3);
            el.textContent = `${Math.round(target * eased)}${suffix}`;
            if (p < 1) requestAnimationFrame(tick);
          }
          requestAnimationFrame(tick);
          cntObs.unobserve(el);
        });
      },
      { threshold: 0.5 }
    );
    counterEls.forEach((el) => cntObs.observe(el));
  }

  /* ------------------------------------------------------------------------
     13. Pause Ambient Animations When Tab Is Hidden
     ------------------------------------------------------------------------ */
  document.addEventListener("visibilitychange", () => {
    document.body.classList.toggle("tab-hidden", document.hidden);
  });
})();
