import { sendNotification } from "web-push";
import { buildNotifications } from "./listings.cjs";

// The only inputs from the public data branch are listings, muted search ids and
// a non-secret delivery checkpoint. In particular, never accept a push endpoint from there.
export function readPairing(value) {
  const pair = JSON.parse(Buffer.from(value.trim(), "base64url").toString("utf8"));
  const url = new URL(pair.subscription.endpoint);
  const supported = /^(?:([a-z0-9-]+\.)*push\.apple\.com|fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|([a-z0-9-]+\.)*notify\.windows\.com)$/;
  const key = (v, size) => typeof v === "string" && /^[A-Za-z0-9_-]+$/.test(v) && Buffer.from(v, "base64url").length === size;
  if (url.protocol !== "https:" || url.port || url.username || url.password || !supported.test(url.hostname) ||
      !key(pair.id, 16) || !key(pair.publicKey, 65) || !key(pair.privateKey, 32) ||
      !key(pair.subscription.keys?.p256dh, 65) || !key(pair.subscription.keys?.auth, 16) ||
      !Number.isFinite(pair.since) || pair.since <= 0) throw new Error("Invalid WEB_PUSH pairing");
  return pair;
}

const welcome = {
  title: "Listing alerts are on",
  body: "Occasion Tracker will notify you when a scan finds new listings.",
  tag: "occasion-welcome", url: "./",
};

export async function notify({ pair, state, previous, save, send = sendNotification, subject, alertsOff }) {
  const { id, since, publicKey, privateKey, subscription } = pair;
  const linked = previous?.id === id;
  if (linked && previous.expired) return;
  if (!Number.isFinite(state.generated) || state.generated <= 0) throw new Error("Invalid scan time");
  const through = linked ? Math.max(since, previous.through) : since;
  if (linked && state.generated <= through) return;
  const delivered = new Set(linked ? previous.sent : []);
  const messages = buildNotifications(state, through, alertsOff).filter((message) => !delivered.has(message.tag));
  if (!linked) messages.unshift(welcome);

  for (const message of messages) {
    try {
      await send(subscription, JSON.stringify(message), {
        vapidDetails: { subject, publicKey, privateKey },
        TTL: 86400, timeout: 15000, topic: message.tag.slice(-32),
      });
      delivered.add(message.tag);
    } catch (error) {
      if ([404, 410].includes(error.statusCode)) {
        await save({ id, expired: true });
        console.warn("Push subscription expired. Pair the phone again.");
        return;
      }
      // Remember accepted messages on a partial failure. The next job can
      // retry the rest without waiting for another scan or replaying the test.
      if (delivered.size) await save({ id, through, sent: [...delivered] });
      throw error;
    }
  }
  await save({ id, through: Math.max(through, state.generated) });
  console.log(`Push service accepted ${messages.length} notification(s).`);
}

export async function run(env, request = fetch, send = sendNotification) {
  if (!env.WEB_PUSH) return;
  const pair = readPairing(env.WEB_PUSH);
  const repo = env.GITHUB_REPOSITORY;
  const contents = `https://api.github.com/repos/${repo}/contents/`;
  const headers = { Authorization: "Bearer " + env.GH_TOKEN, Accept: "application/vnd.github+json" };
  const statusPath = contents + "push-status.json";
  const status = await request(statusPath + "?ref=data", { headers });
  if (!status.ok && status.status !== 404) throw new Error("Could not read delivery checkpoint");
  const file = status.ok ? await status.json() : null;
  const previous = file && JSON.parse(Buffer.from(file.content, "base64").toString("utf8"));
  if (previous?.id === pair.id && previous.expired) return;
  const snapshot = await request(contents + "state.json?ref=data", {
    headers: { ...headers, Accept: "application/vnd.github.raw+json" },
  });
  if (!snapshot.ok) throw new Error("Could not read scan");
  const config = await request(contents + "config.json?ref=data", {
    headers: { ...headers, Accept: "application/vnd.github.raw+json" },
  });
  if (!config.ok && config.status !== 404) throw new Error("Could not read alert settings");
  const alertsOff = config.ok ? (await config.json())?.alerts_off : [];
  await notify({
    pair, previous, alertsOff, state: await snapshot.json(), send, subject: "https://github.com/" + repo,
    async save(checkpoint) {
      const result = await request(statusPath, {
        method: "PUT", headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({
          branch: "data", message: "Record listing alert progress", sha: file?.sha,
          content: Buffer.from(JSON.stringify(checkpoint)).toString("base64"),
        }),
      });
      if (!result.ok) throw new Error("Could not record alert progress");
    },
  });
}

// Never log exception bodies, URLs or subscription data in public Actions logs.
if (import.meta.main) {
  run(process.env).catch((error) => {
    const code = Number.isInteger(error?.statusCode) ? ` (HTTP ${error.statusCode})` : "";
    console.error(`Listing alerts failed${code}. Check the WEB_PUSH secret and data branch. The next check will retry.`);
    process.exitCode = 1;
  });
}
