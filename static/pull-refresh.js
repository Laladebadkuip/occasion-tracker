(() => {
  "use strict";

  // The iOS Home Screen app has no pull to refresh of its own. Android and browser tabs do.
  if (navigator.standalone !== true) return;

  const badge = document.getElementById("pull-refresh");
  let start = null; // where the finger went down, while a pull is still possible
  let pulling = false;
  let loading = false;
  document.documentElement.classList.add("can-pull");

  function show(state, travel) {
    badge.dataset.state = state;
    badge.style.setProperty("--pull", travel);
  }

  function reset() {
    start = null;
    pulling = false;
    if (!loading) show("", 0);
  }

  // A zoomed page and inner lists scroll back up first.
  // iOS can leave a stale viewport offset after the keyboard closes, so only trust it while zoomed.
  function atTop(target) {
    const view = window.visualViewport;
    if (window.scrollY >= 1 || (view.scale > 1 && view.offsetTop >= 1) || document.querySelector("dialog[open]")) return false;
    for (let el = target; el && el !== document.body; el = el.parentElement) if (el.scrollTop > 0) return false;
    return true;
  }

  // A newer published dashboard needs a reload, but never at the cost of an open form.
  async function checkVersion() {
    try {
      const res = await fetch("./", { method: "HEAD", cache: "no-cache" });
      const newer = Date.parse(res.headers.get("Last-Modified")) > Date.parse(document.lastModified);
      if (res.ok && newer && !document.querySelector("dialog[open], .listing-editor")) location.reload();
    } catch { /* offline: keep the page we have */ }
  }

  async function load() {
    loading = true;
    show("loading", 60);
    S.lastErr = ""; // a pull asks for an answer, so repeat an earlier error
    const shown = new Promise((done) => setTimeout(done, 500));
    const data = refreshState();
    data.then(checkVersion);
    try {
      await Promise.all([data, shown]);
    } finally {
      loading = false;
      show("", 0);
    }
  }

  document.addEventListener("touchstart", (e) => {
    reset(); // a second finger ends the pull
    const t = e.touches[0];
    if (!loading && e.touches.length === 1 && atTop(e.target)) start = { x: t.clientX, y: t.clientY };
  }, { passive: true });

  document.addEventListener("touchmove", (e) => {
    if (!start) return;
    const dx = e.touches[0].clientX - start.x;
    const dy = e.touches[0].clientY - start.y;
    if (!pulling) {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < 5) return; // leave taps alone
      if (dy <= Math.abs(dx)) return reset(); // scrolling, or swiping the chips
      pulling = true;
    }
    if (e.cancelable) e.preventDefault(); // iOS may already be panning: follow the finger anyway
    const travel = Math.min(Math.max(dy * 0.5, 0), 88);
    show(travel >= 60 ? "ready" : "pulling", travel);
  }, { passive: false });

  document.addEventListener("touchend", () => {
    const go = pulling && badge.dataset.state === "ready";
    reset();
    if (go) load();
  });
  document.addEventListener("touchcancel", reset);
})();
