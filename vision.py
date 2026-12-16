"""Photo check for Lotus Elise series, used only when the text can't settle it.

S1 and S2 look very different from the front (S1: round headlights under clear covers,
small oval grille; S2/S3: large swept-back teardrop headlights). Claude Haiku looks at the
listing photo once; the answer is cached in the database so each listing is checked once.
Runs only when ANTHROPIC_API_KEY is set (a GitHub repository secret).
"""
import os
import time

MODEL = "claude-haiku-5-5"
MAX_PER_RUN = 80
PROMPT = (
    "This is the main photo of a used car listing that claims to be a Lotus Elise. "
    "Which Elise generation is it? Series 1 (1996-2000): round headlights under clear covers and a small "
    "oval mouth. Series 2 (2001-2011): large teardrop headlights swept back along the wings, wider mouth. "
    "Series 3 (2011-2021): like S2 but a single wide lower grille with LED running lights and black "
    "headlight surrounds. Reply with exactly one token: S1, S2, S3, or UNSURE (also UNSURE if the photo "
    "doesn't show a Lotus Elise from outside)."
)


def enabled():
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def init(con):
    con.execute("""CREATE TABLE IF NOT EXISTS vision (
        listing_id TEXT PRIMARY KEY, image TEXT, verdict TEXT, ts REAL)""")
    con.commit()


def cached(con):
    return {r["listing_id"]: r["verdict"] for r in con.execute("SELECT listing_id, verdict FROM vision")}


def ask(client, image_url):
    resp = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "url", "url": image_url}},
            {"type": "text", "text": PROMPT},
        ]}],
    )
    if resp.stop_reason == "refusal":
        return "UNSURE"
    text = " ".join(b.text for b in resp.content if b.type == "text").upper()
    for v in ("S1", "S2", "S3"):
        if v in text:
            return v
    return "UNSURE"


def check(con, rows):
    """rows: listing dicts needing a photo check. Stores verdicts; returns how many were checked."""
    if not enabled() or not rows:
        return 0
    import anthropic
    client = anthropic.Anthropic()
    init(con)
    done = 0
    for r in rows[:MAX_PER_RUN]:
        try:
            verdict = ask(client, r["image"])
        except anthropic.BadRequestError:
            verdict = "UNSURE"          # image could not be fetched or read
        except (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.APIStatusError) as e:
            print(f"Photo check stopped: {e.__class__.__name__}")
            break
        con.execute("INSERT OR REPLACE INTO vision VALUES(?,?,?,?)", (r["id"], r["image"], verdict, time.time()))
        con.commit()
        done += 1
    return done
