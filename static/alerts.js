(() => {
  "use strict";

  const push = window.occasionPush;
  if (!push) return;

  const bell = document.getElementById("alerts");
  const dialog = document.getElementById("alerts-dialog");
  const close = dialog.querySelector("[data-close]");
  const panels = [...dialog.querySelectorAll("[data-alerts-state]")];
  const controls = dialog.querySelectorAll("[data-alerts-action]");
  const links = dialog.querySelectorAll("[data-alerts-url]");
  const cleanup = document.getElementById("alerts-cleanup");
  const feedback = document.getElementById("alerts-message");
  let state;
  let busy = false;

  function message(text, isError = false) {
    feedback.textContent = text;
    feedback.classList.toggle("error", isError);
  }

  function render(next) {
    state = next;
    bell.hidden = next === "hidden";
    bell.dataset.state = next;
    const label = next === "on" ? "Listing alerts, on" : next === "pending" ? "Listing alerts, setup pending" : "Listing alerts";
    bell.setAttribute("aria-label", label);
    bell.title = label;

    const focused = document.activeElement;
    for (const panel of panels) {
      panel.hidden = panel.dataset.alertsState !== next;
      if (dialog.open && panel.hidden && panel.contains(focused)) close.focus();
    }

    if (bell.hidden) {
      if (dialog.open) dialog.close();
      return;
    }
    for (const link of links) {
      const url = push[link.dataset.alertsUrl];
      link.hidden = !url;
      if (url) link.href = url;
      else link.removeAttribute("href");
    }
  }

  async function check(announce = false) {
    if (dialog.open) message("Checking alert status…");
    try {
      render(await push.status());
      const waiting = state === "pending" || state === "unlinked";
      message(announce && waiting ? "The tracker hasn’t confirmed alerts for this device yet." : "");
    } catch {
      if (!state) render("error");
      message("Couldn’t check alert status. Try again.", true);
    }
  }

  const actions = {
    check: () => check(true),
    async enable() {
      try {
        render(await push.enable());
        cleanup.hidden = true;
      } catch {
        await check();
        if (state === "off" || state === "error") message("Couldn’t turn on alerts. Try again and tap Allow when prompted.", true);
      }
    },
    async copy() {
      try {
        await push.copy();
        message("Setup value copied. Paste it into the GitHub Actions secret.");
      } catch {
        message("Couldn’t copy the setup value. Try again from this device.", true);
      }
    },
    async disable() {
      try {
        render(await push.disable());
        cleanup.hidden = !push.manageUrl;
        message("Alerts are off on this device.");
      } catch {
        message("Couldn’t turn off alerts. Try again.", true);
      }
    },
  };

  async function run(action) {
    if (busy) return;
    busy = true;
    for (const control of controls) control.setAttribute("aria-disabled", "true");
    message("");
    try {
      // Start immediately so permission and clipboard requests retain the user's tap.
      await action();
    } finally {
      busy = false;
      for (const control of controls) control.removeAttribute("aria-disabled");
    }
  }

  bell.addEventListener("click", () => {
    dialog.showModal();
    void run(check);
  });
  for (const control of controls) {
    control.addEventListener("click", () => void run(actions[control.dataset.alertsAction]));
  }

  void run(check);
})();
