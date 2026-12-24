"use strict";

// One private subscription per repository. Only the random pairing ID persists
// in dashboard storage. The actual bundle goes from this tab to an Actions secret.
window.occasionPush = (() => {
  const base = () => GH.owner && GH.repo
    ? `https://github.com/${encodeURIComponent(GH.owner)}/${encodeURIComponent(GH.repo)}/settings/secrets/actions`
    : "";
  const storageKey = () => "occasion-push:" + base();
  const encode = (bytes) => btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  let pending = null;

  function availability() {
    if (!GH.on || !base()) return "hidden";
    const ios = /iPad|iPhone|iPod/.test(navigator.userAgent) ||
      (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    if (ios && !navigator.standalone && !matchMedia("(display-mode: standalone)").matches) return "install";
    if (!window.isSecureContext || !navigator.serviceWorker || !window.Notification ||
        !window.PushManager || !crypto.subtle || !navigator.clipboard?.writeText) return "unsupported";
    return Notification.permission === "denied" ? "denied" : null;
  }

  async function subscription() {
    const reg = await navigator.serviceWorker.getRegistration("./");
    return reg?.scope === new URL("./", location.href).href
      ? reg.pushManager.getSubscription() : null;
  }

  async function status() {
    await modeReady;
    const unavailable = availability();
    if (unavailable) return unavailable;
    const sub = await subscription();
    if (!sub) {
      pending = null;
      localStorage.removeItem(storageKey());
      return "off";
    }
    const id = localStorage.getItem(storageKey());
    if (!id) return "unlinked";
    const progress = await ghRead("push-status.json");
    if (progress?.id === id) {
      pending = null;
      return progress.expired ? "unlinked" : "on";
    }
    return pending?.id === id && pending.subscription.endpoint === sub.endpoint ? "pending" : "unlinked";
  }

  async function enable() {
    if (availability()) throw new Error("Web Push is unavailable on this device.");
    // Safari requires the permission prompt to follow the tap directly.
    if (Notification.permission !== "granted" && await Notification.requestPermission() !== "granted") {
      throw new Error("Notification permission was not granted.");
    }
    await navigator.serviceWorker.register("./push-sw.js", { scope: "./" });
    const registration = await navigator.serviceWorker.ready;
    if (registration.scope !== new URL("./", location.href).href || await registration.pushManager.getSubscription()) {
      throw new Error("Check the existing subscription before setting up alerts.");
    }
    const pair = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
    const publicBytes = new Uint8Array(await crypto.subtle.exportKey("raw", pair.publicKey));
    const { d: privateKey } = await crypto.subtle.exportKey("jwk", pair.privateKey);
    const id = encode(crypto.getRandomValues(new Uint8Array(16)));
    const sub = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: publicBytes });
    try {
      pending = {
        id, since: Math.max(Date.now() / 1000, GH.stateJson?.generated || 0),
        publicKey: encode(publicBytes), privateKey, subscription: sub.toJSON(),
      };
      localStorage.setItem(storageKey(), id);
    } catch (error) {
      pending = null;
      await sub.unsubscribe();
      throw error;
    }
    return "pending";
  }

  async function copy() {
    if (!pending || pending.id !== localStorage.getItem(storageKey())) throw new Error("Set up alerts again.");
    // A single opaque value keeps structured credentials out of GitHub logs.
    await navigator.clipboard.writeText(encode(new TextEncoder().encode(JSON.stringify(pending))));
  }

  async function disable() {
    const sub = await subscription();
    if (sub && !await sub.unsubscribe() && await subscription()) throw new Error("Could not unsubscribe.");
    pending = null;
    localStorage.removeItem(storageKey());
    return "off";
  }

  async function searches() {
    const cfg = GH.config || await ghRead("config.json");
    const off = new Set(cfg?.alerts_off);
    return (cfg?.cars || []).map((c) => ({ id: c.id, name: c.label || [c.make, c.model].filter(Boolean).join(" ") || "Car", on: !off.has(c.id) }));
  }

  async function setSearch(id, on) {
    await ghUpdateConfig((cfg) => {
      const off = new Set(cfg.alerts_off);
      if (on) off.delete(id);
      else off.add(id);
      // Rebuilt from the saved cars, so deleted ones drop out.
      cfg.alerts_off = cfg.cars.map((c) => c.id).filter((car) => off.has(car));
    });
  }

  return {
    status, enable, copy, disable, searches, setSearch,
    get readOnly() { return readOnly(); },
    get manageUrl() { return base(); },
    get secretUrl() { return base() ? base() + "/new" : ""; },
  };
})();
