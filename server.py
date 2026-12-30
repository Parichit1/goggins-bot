"""Goggins Bot: a tiny local web chat backed by Ollama. No extra packages needed.

persona.md  -> how the coach thinks and talks (read before every reply)
memory.md   -> short running summary of you (read before every reply, updated on "New chat")
history/    -> full copy of every finished chat (for you; the bot doesn't read these)
"""
import json
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MODEL = "qwen3:8b"          # change to any model you've pulled with `ollama pull`
PORT = 8787
OLLAMA = "http://127.0.0.1:11434/api/chat"
LAST_CHAT_CHARS = 6000      # how much of the previous chat to re-read
CONTEXT = 12288             # how much text the model can see at once (persona + memory + chat)
REPLY_ROOM = 1500           # part of CONTEXT kept free for the model's answer
HERE = Path(__file__).parent
MEMORY = HERE / "memory.md"
HISTORY = HERE / "history"

SUMMARIZE = """You maintain a memory file for an accountability coach about the person it coaches.
Below is the CURRENT MEMORY and a NEW CONVERSATION from {date}.
Rewrite the memory so it includes anything important from the new conversation.

Rules:
- Only record facts the person actually said. Never invent or assume.
- Keep these sections exactly: ## About me, ## Goals, ## Struggles and patterns, ## Commitments, ## Wins
- Under Commitments, write each promise with the date it was made, its deadline if given, and a status, in this format: "- (date) [OPEN] what they promised (deadline)".
  A new promise is always [OPEN]. Change it to [DONE] only if the person clearly says they did it, or [BROKEN] only if they clearly say they didn't. Never assume. Keep old commitments instead of deleting them.
- Put each fact in the right section and keep the person's own numbers and timeframes exactly (don't move a detail from one habit to another).
- Short bullet points. Merge duplicates. Drop trivial details. Stay under 350 words total.
- Output ONLY the updated memory, starting with "# What I know about you". No other text.

CURRENT MEMORY:
{memory}

NEW CONVERSATION:
{chat}"""


def ollama(messages, stream, temperature):
    payload = {"model": MODEL, "messages": messages, "stream": stream, "think": False,
               "options": {"temperature": temperature, "num_ctx": CONTEXT}}
    req = urllib.request.Request(OLLAMA, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req)


def explain(e):
    """Turn an Ollama failure into something a person can act on."""
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 404:
            return f'The model "{MODEL}" isn\'t downloaded. In Terminal, run: ollama pull {MODEL}'
        return f"Ollama had a problem (error {e.code}). Try again, or restart the Ollama app."
    if isinstance(e, urllib.error.URLError):
        return "Ollama isn't running. Open the Ollama app, then retry."
    return f"Something went wrong: {e}"


def reply_events(messages):
    """Yield the reply as {"text"} events, then one {"done"} or {"error"} so the page can tell them apart."""
    try:
        system = system_prompt()
        chat = fit_chat(messages, max(CONTEXT - REPLY_ROOM - tokens(system), 1000))
        with ollama([{"role": "system", "content": system}] + chat, True, 0.8) as resp:
            for line in resp:
                if not line.strip():
                    continue
                event = json.loads(line)
                if event.get("error"):
                    raise RuntimeError(event["error"])
                text = event.get("message", {}).get("content", "")
                if text:
                    yield {"text": text}
                if event.get("done"):
                    yield {"done": True}
                    return
        yield {"error": "The reply was cut off."}
    except Exception as e:
        yield {"error": explain(e)}


def read_memory():
    return MEMORY.read_text().strip() if MEMORY.exists() else "(nothing yet: this is your first conversation)"


def last_chat():
    """The most recent saved chat, trimmed to its last part so it fits the model."""
    files = sorted(HISTORY.glob("*.md")) if HISTORY.exists() else []
    if not files:
        return "(none yet)"
    text = files[-1].read_text()
    return text if len(text) <= LAST_CHAT_CHARS else "...(earlier part cut)...\n" + text[-LAST_CHAT_CHARS:]


def system_prompt():
    persona = (HERE / "persona.md").read_text()  # re-read so edits apply instantly
    today = datetime.now().strftime("%A, %B %d, %Y")
    return (f"{persona}\n\nTODAY IS {today}.\n\n"
            "WHAT YOU REMEMBER ABOUT THIS PERSON (summary of all past conversations):\n"
            f"{read_memory()}\n\n"
            "YOUR LAST CONVERSATION WITH THIS PERSON (word for word):\n"
            f"{last_chat()}\n\n"
            "Use this memory naturally. For [OPEN] commitments whose deadline has passed, ASK whether they did it "
            "and demand a straight answer; never assume they failed or succeeded. Call out repeated patterns, "
            "remind them of wins when they doubt themselves. Only mention what is written above; "
            "never invent past conversations or promises.")


def as_text(messages):
    return "\n\n".join(("ME" if m["role"] == "user" else "COACH") + ": " + m["content"] for m in messages)


def tokens(text):
    """Rough, deliberately high estimate of how many tokens a text uses."""
    return len(text.encode()) // 3 + 8


def cut(text, limit):
    """Shorten one text to about `limit` tokens."""
    if tokens(text) <= limit:
        return text
    return text.encode()[:max(limit - 20, 0) * 3].decode(errors="ignore") + " ...(cut)"


def fit_chat(messages, room):
    """The newest messages that fit in `room` tokens, so the persona and memory never get pushed out."""
    kept = []
    for m in reversed(messages):
        if not kept:
            m = {**m, "content": cut(m["content"], room)}
        room -= tokens(m["content"])
        if kept and room < 0:
            break
        kept.insert(0, m)
    while len(kept) > 1 and kept[0]["role"] != "user":  # don't open on a reply to something that was dropped
        kept.pop(0)
    return kept


def split_chat(messages, room):
    """Split a chat into parts of at most `room` tokens each, so a long one is summarized in full."""
    parts, part, used = [], [], 0
    for m in messages:
        m = {**m, "content": cut(m["content"], room)}
        size = tokens(m["content"])
        if part and used + size > room:
            parts.append(part)
            part, used = [], 0
        part.append(m)
        used += size
    return parts + [part] if part else parts


def summarize(messages, now):
    """Fold a chat into the current memory and return the new memory text."""
    memory, date = read_memory(), now.strftime("%B %d, %Y")
    room = max(CONTEXT - REPLY_ROOM - tokens(SUMMARIZE) - 2 * tokens(memory), 2000)
    for part in split_chat(messages, room):
        prompt = SUMMARIZE.format(date=date, memory=memory, chat=as_text(part))
        with ollama([{"role": "user", "content": prompt}], False, 0.2) as resp:
            memory = json.loads(resp.read())["message"]["content"].strip()
        if not memory.startswith("# What I know about you"):
            raise ValueError("summary came back in the wrong format")
    return memory


def save_history(messages, now):
    """Write the chat to a new file. Never overwrites one saved in the same minute."""
    HISTORY.mkdir(exist_ok=True)
    text = f"# Chat — {now:%B %d, %Y %I:%M %p}\n\n{as_text(messages)}\n"
    stem, n = f"{now:%Y-%m-%d_%H-%M}", 1
    while True:
        name = f"{stem}.md" if n == 1 else f"{stem}_{n:02d}.md"  # "_02" sorts after ".md", so newest stays last
        try:
            with open(HISTORY / name, "x") as f:
                f.write(text)
            return
        except FileExistsError:
            n += 1


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def from_this_page(self):
        """True only for requests made by the bot's own page, so other websites can't reach your memory."""
        hosts = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}
        origin = self.headers.get("Origin")
        return (self.headers.get("Host") in hosts
                and (origin is None or origin in {f"http://{h}" for h in hosts})
                and self.headers.get_content_type() == "application/json")

    def do_GET(self):
        if self.path not in ("/", "/index.html"):
            self.send_error(404)
            return
        body = (HERE / "index.html").read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if not self.from_this_page():
            self.send_json(403, {"error": "Request blocked: it didn't come from the bot's own page."})
            return
        try:
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            messages = [{"role": m["role"], "content": m["content"]} for m in data["messages"]
                        if m["role"] in ("user", "assistant") and isinstance(m["content"], str)]
        except (KeyError, TypeError, ValueError):
            self.send_json(400, {"error": "Bad request."})
            return
        if self.path == "/chat":
            self.chat(messages)
        elif self.path == "/end":
            self.end_chat(messages, data.get("skip_memory") is True)
        else:
            self.send_error(404)

    def chat(self, messages):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.end_headers()
        try:
            for event in reply_events(messages):
                self.wfile.write(json.dumps(event).encode() + b"\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass  # the page was closed or refreshed

    def end_chat(self, messages, skip_memory):
        """Fold the chat into memory.md and save a full copy to history/.

        If the memory update fails, nothing is saved, so the page can keep the chat open and retry.
        """
        if any(m["role"] == "user" for m in messages):
            now = datetime.now()
            try:
                new = None if skip_memory else summarize(messages, now)
                save_history(messages, now)
                if new:
                    if MEMORY.exists():  # keep one previous version in case a summary goes wrong
                        (HERE / "memory-previous.md").write_text(MEMORY.read_text())
                    MEMORY.write_text(new + "\n")
            except Exception as e:
                self.send_json(200, {"ok": False, "error": explain(e)})
                return
        self.send_json(200, {"ok": True})


if __name__ == "__main__":
    url = f"http://localhost:{PORT}"
    print(f"Goggins Bot running at {url}  (model: {MODEL})  — Ctrl+C to stop")
    webbrowser.open(url)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
