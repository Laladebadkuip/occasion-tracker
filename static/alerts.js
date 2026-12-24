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
  const cars = document.getElementById("alerts-cars");
  const hint = document.getElementById("alerts-cars-hint");
  const rows = cars.querySelector(".alerts-car-list");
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

  function carRow({ id }) {
    const row = document.createElement("label");
    const name = document.createElement("span");
    const box = document.createElement("input");
    const track = document.createElement("span");
    row.className = "switch";
    box.type = "checkbox";
    box.setAttribute("role", "switch");
    box.dataset.car = id;
    track.className = "track";
    row.append(name, box, track);
    return row;
  }

  function renderCars(list) {
    // Keep existing rows when the cars are the same, so a focused switch stays focused.
    const ids = [...rows.querySelectorAll("input")].map((box) => box.dataset.car);
    if (ids.join() !== list.map((car) => car.id).join()) {
      if (rows.contains(document.activeElement)) close.focus();
      rows.replaceChildren(...list.map(carRow));
    }
    list.forEach((car, i) => {
      const box = rows.children[i].querySelector("input");
      rows.children[i].firstChild.textContent = car.name;
      box.checked = car.on;
      box.disabled = push.readOnly;
    });
    hint.hidden = !push.readOnly;
    cars.hidden = !list.length;
  }

  async function check(announce = false) {
    if (dialog.open) message("Checking alert status…");
    try {
      const next = await push.status();
      let failed = false;
      if (next === "on") {
        try {
          renderCars(await push.searches());
        } catch {
          renderCars([]);
          failed = true;
        }
      }
      render(next);
      const waiting = state === "pending" || state === "unlinked";
      if (failed) message("Couldn’t load your saved cars. Try again.", true);
      else message(announce && waiting ? "The tracker hasn’t confirmed alerts for this device yet." : "");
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

  async function toggle(box) {
    const name = box.parentElement.firstChild.textContent;
    try {
      await push.setSearch(Number(box.dataset.car), box.checked);
      message(`${name} alerts are ${box.checked ? "on" : "off"}.`);
    } catch {
      box.checked = !box.checked;
      message("Couldn’t save the change. Try again.", true);
    }
  }

  const switches = () => [...controls, ...rows.querySelectorAll("input")];

  async function run(action) {
    if (busy) return;
    busy = true;
    for (const control of switches()) control.setAttribute("aria-disabled", "true");
    message("");
    try {
      // Start immediately so permission and clipboard requests retain the user's tap.
      await action();
    } finally {
      busy = false;
      for (const control of switches()) control.removeAttribute("aria-disabled");
    }
  }

  bell.addEventListener("click", () => {
    dialog.showModal();
    void run(check);
  });
  for (const control of controls) {
    control.addEventListener("click", () => void run(actions[control.dataset.alertsAction]));
  }

  // Cancelling the click keeps a switch from flipping while another action runs.
  rows.addEventListener("click", (event) => {
    if (busy && event.target.matches("input")) event.preventDefault();
  });
  rows.addEventListener("change", (event) => void run(() => toggle(event.target)));

  void run(check);
})();
