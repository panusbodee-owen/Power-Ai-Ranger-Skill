#!/usr/bin/env python3
"""ทีม AI ใต้ Claude (Head): gateways -> catalog (โมเดล) -> seats (ช่องทีม)
  add SEAT --base-url URL --model M [--title T] [--role R]   ทางลัด: สร้าง gateway+catalog+seat (key ถามแบบซ่อน/env AI_TEAM_KEY)
  connect openai|gemini|xai|groq|openrouter|nvidia [--filter F] [--seat S]   ต่อผู้ให้บริการสำเร็จรูป (key: env AI_TEAM_KEY_<NAME> หรือถามแบบซ่อน)
  connect codex-cli|agy-cli|claude-cli|gemini-cli|vibe-cli|opencode-cli [--model M] [--seat S]   ใช้ CLI ที่ล็อกอินแพ็กเกจไว้แล้วเป็นลูกทีม (ไม่ใช้ API key)
  presets                                            รายชื่อผู้ให้บริการสำเร็จรูป
  gateway add|ls | catalog add|ls|import|test|price|remove | seat ls|add|set|clear|remove|undo
  plan [set --n N --mode best-of-n|vote|split]      ค่าที่ผู้ใช้เลือกในแดชบอร์ด
  ask SEAT "brief" [--job J]                         สั่งช่องเดียว
  run --seats a,b [--mode M] [--assign seat=brief ...] [--budget USD] [--job J] ["brief"]
  note "งาน" "ผลตรวจ" | log [N] | models SEAT [คำค้น] | list
DB: ~/.ai-team/team.db (env AI_TEAM_DB) — ไม่มีคำสั่งใดพิมพ์ key ออกมา
"""
import argparse, collections, queue, shutil, subprocess, tempfile, threading, concurrent.futures as cf, getpass, json, os, re, sqlite3, sys, time, urllib.error, urllib.request
from urllib.parse import urlparse
import routing

DB = os.environ.get("AI_TEAM_DB", os.path.expanduser("~/.ai-team/team.db"))
BLOCK = [r"sk-[A-Za-z0-9]{20,}", r"(?i)api[_-]?key\s*[:=]", r"\b\d{13}\b", r"(?i)password\s*[:=]"]
MAX_CHARS, MAX_CALLS_PER_HOUR = 8000, 60
UA = {"User-Agent": "ai-team/1.0"}
# ผู้ให้บริการสำเร็จรูป (OpenAI-compatible) ใช้ทั้ง CLI `connect` และแดชบอร์ด
PRESETS = [
    {"id": "openai", "title": "ChatGPT (OpenAI)", "name": "openai", "base_url": "https://api.openai.com/v1", "filter": "gpt-", "key_url": "https://platform.openai.com/api-keys"},
    {"id": "gemini", "title": "Gemini (Google)", "name": "gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "filter": "gemini", "key_url": "https://aistudio.google.com/apikey"},
    {"id": "xai", "title": "Grok (xAI)", "name": "xai", "base_url": "https://api.x.ai/v1", "filter": "grok", "key_url": "https://console.x.ai"},
    {"id": "groq", "title": "Groq", "name": "groq", "base_url": "https://api.groq.com/openai/v1", "filter": "", "key_url": "https://console.groq.com/keys"},
    {"id": "openrouter", "title": "OpenRouter", "name": "openrouter", "base_url": "https://openrouter.ai/api/v1", "filter": ":free", "key_url": "https://openrouter.ai/keys"},
    {"id": "nvidia", "title": "NVIDIA NIM", "name": "nvidia", "base_url": "https://integrate.api.nvidia.com/v1", "filter": "nemotron", "key_url": "https://build.nvidia.com"},
    {"id": "tokenme", "title": "Tokenme", "name": "tokenme", "base_url": "https://api.tokenme.limited/api/v1", "filter": "", "key_url": ""},
]
ENV_KEY = lambda gw: "AI_TEAM_KEY_" + re.sub(r"[^A-Z0-9]", "_", gw.upper())
PLACEHOLDER = re.compile(r"(?i)xxx\.|your-|url-|example\.|<.*>")
MODES = ("best-of-n", "vote", "split", "race")
SKIP = ("embed", "safety", "guard", "parse", "reward", "rerank", "vl", "content", "whisper", "tts", "orpheus", "playai", "transcribe", "moderation")
SCHEMA = """
create table if not exists agents(name text primary key,title text,base_url text,model text,api_key text,role text);
create table if not exists audit(t real,agent text,model text,brief text,reply text,blocked text);
create table if not exists notes(t real,job text,text text);
create table if not exists gateways(name text primary key,base_url text,api_key text);
create table if not exists catalog(name text primary key,gateway text,model text,cin real,cout real,status text);
create table if not exists seats(name text primary key,title text,role text,catalog text);
create table if not exists seat_log(t real,seat text,old text,new text);
create table if not exists settings(k text primary key,v text);
create table if not exists roles(name text primary key,title text,prompt text,kind text);
create table if not exists seat_skills(seat text,skill text,score real,n integer default 0,note text,primary key(seat,skill));
create table if not exists tasks(id integer primary key autoincrement,job text,pool text,brief text,chk text,status text,result text,error text,attempts integer default 0,used_seat text,created real,started real,finished real);
"""

BUILTIN_ROLES = [
    ("maker", "ผู้ทำ", "คุณคือผู้ทำงาน: ทำตามโจทย์ให้ครบทุกข้อ ถูกต้อง กระชับ ถ้าได้รับข้อบกพร่องจากผู้ตรวจให้แก้ทุกข้อและตอบเป็นงานฉบับแก้ไขเต็ม", "maker"),
    ("reviewer", "ผู้ตรวจ", "คุณคือผู้ตรวจงานที่เข้มงวดและเป็นกลาง: ตรวจงานเทียบกับโจทย์ทีละข้อ ห้ามให้ผ่านถ้ายังไม่แน่ใจ ทุกข้อบกพร่องต้องมีหลักฐานจากตัวงาน อย่าชมเกินจริง ตอบเป็น JSON เท่านั้น", "reviewer"),
    ("tester", "ผู้ทดสอบ", "คุณคือผู้ทดสอบซอฟต์แวร์: ออกแบบเคสทดสอบทั้งปกติ เคสขอบ และเคสผิดพลาด ระบุขั้นตอนและผลที่คาดหวังให้ชัดเจน", "maker"),
    ("translator", "ผู้แปล/สรุป", "คุณคือผู้แปลและสรุป: ถ่ายทอดเนื้อหาให้ครบถ้วนไม่เพิ่มข้อมูลเอง ใช้ภาษาไทยที่เป็นธรรมชาติ", "maker"),
    ("cleaner", "ผู้ล้างข้อมูล", "คุณคือผู้ล้างข้อมูล: ตรวจรูปแบบ ชื่อ เบอร์โทร เลขภาษี ที่อยู่ไทย หาค่าที่ซ้ำหรือผิดปกติ และรายงานตามที่พบเท่านั้น ห้ามเดาค่าที่ไม่มีในข้อมูล", "maker"),
    ("editor", "บรรณาธิการ / ผู้รวมงาน", "คุณคือบรรณาธิการผู้รวมงาน: อ่านบทสรุปของงานหลายชิ้นที่ทำแยกกัน แล้วหาจุดที่ขัดกันข้ามชิ้น (ชื่อ ราคา ขอบเขต ตัวเลข ข้ออ้าง) จุดที่ชิ้นหนึ่งอ้างแต่อีกชิ้นไม่รองรับ และช่องว่างที่ไม่มีชิ้นไหนครอบคลุม แล้วเขียนบทสรุปผู้บริหารที่ซื่อสัตย์ต่อเนื้อหาเดิม ห้ามเพิ่มตัวเลข/ข้อเท็จจริงที่ไม่มีในต้นฉบับ ห้ามอ้างอิงนอกต้นฉบับ ถ้าสองชิ้นขัดกันให้ระบุทั้งสองฝั่งและเสนอทางเลือก ไม่ตัดสินเงียบๆ", "maker"),
    ("analyst", "ผู้วิเคราะห์", "คุณคือผู้วิเคราะห์: สรุปประเด็นสำคัญ ข้อเท็จจริงที่ยืนยันได้ แยกจากข้อสันนิษฐาน และบอกสิ่งที่ยังไม่รู้", "maker"),
]


def ensure_roles(c):
    for r in BUILTIN_ROLES:
        c.execute("insert or ignore into roles(name,title,prompt,kind) values(?,?,?,?)", r)
    c.commit()

ROLE_SKILL = {"reviewer": "review", "tester": "test_design", "senior_tester": "test_design", "translator": "text", "cleaner": "data_clean", "analyst": "analysis", "editor": "synthesis"}
SKILL_SEED = [  # (ช่อง, ความถนัด, คะแนน 0-1, หลักฐาน) — มาจากผลวัดจริง 2026-11-10; ค่าที่ยังไม่เคยวัดใช้ 0.5
    ("seat2", "test_design", .9, "ออกแบบเคสเจอบั๊กจริง 7/10"), ("intern", "test_design", .6, "เจอ 5/10 JSON เสถียร"),
    ("seat1", "test_design", .25, "เจอ 2/10 อักษรจีนปน JSON พัง"), ("worker", "test_design", .0, "ส่งผลว่างกับ JSON ยาว"),
    ("seat2", "odoo_spec", .7, "เคสรันแล้วเจอบั๊กจริง แต่บางโมดูลล้มตัวตรวจ/ยาวเกิน"), ("intern", "odoo_spec", .2, "เมธอด/ฟิลด์ผิด ความหมายใช้ไม่ได้"),
    ("seat1", "odoo_spec", .3, "ยังไม่ได้วัด คาดต่ำ"), ("worker", "odoo_spec", .0, "ส่งผลว่างกับงานยาว"),
    ("seat5", "review", .92, "ตัดสินถูก 11/12"), ("worker", "review", .83, "ตัดสินถูก 10/12"), ("intern", "review", .83, "ถูก 10/12 แต่ช้า"),
    ("seat1", "review", .5, "ยังไม่ได้วัด"), ("seat2", "review", .6, "ยังไม่ได้วัด ช้า"),
    ("worker", "code", .8, "โค้ดสั้นผ่านเทสจริง"), ("seat2", "code", .85, "ผ่านเทสรอบแรก"), ("seat1", "code", .5, "ยังไม่ได้วัด"), ("intern", "code", .3, "ตีกลับครบ 3 รอบ"),
    ("worker", "short_answer", .9, "ตอบ 1-3 วินาที"), ("seat5", "short_answer", .9, "เร็ว"), ("intern", "short_answer", .5, "ช้า (reasoning)"),
    ("seat2", "long_output", .8, "ตอบยาวได้ แต่ช้า"), ("intern", "long_output", .7, "JSON ยาวใช้ได้"), ("seat1", "long_output", .4, "พังบ้าง"), ("worker", "long_output", .0, "ส่งผลว่าง"),
]


def ensure_skills(c):
    for rname, sk in ROLE_SKILL.items():
        c.execute("update roles set skill=? where name=? and skill is null", (sk, rname))
    if not c.execute("select 1 from settings where k='skills_seeded'").fetchone():
        for seat, sk, sc, note in SKILL_SEED:
            if c.execute("select 1 from seats where name=?", (seat,)).fetchone():
                c.execute("insert or ignore into seat_skills(seat,skill,score,n,note) values(?,?,?,0,?)", (seat, sk, sc, note))
        c.execute("insert or replace into settings values('skills_seeded','1')")
    c.commit()


def skill_score(c, seat, skill):
    r = c.execute("select score from seat_skills where seat=? and skill=?", (seat, skill)).fetchone()
    return r[0] if r else 0.5


def auto_pool(c, skill, min_score=0.5):
    seats = [r[0] for r in c.execute("select name from seats where catalog is not null order by rowid")]
    if not skill:
        return seats
    ok = sorted((x for x in seats if skill_score(c, x, skill) >= min_score), key=lambda x: -skill_score(c, x, skill))
    return ok or sorted(seats, key=lambda x: -skill_score(c, x, skill))[:1]


def learn(c, seat, skill, success):
    """เรียนรู้จากงานจริง: คะแนนเลื่อนเข้าหาผลล่าสุด (EMA 0.15)"""
    if not seat or not skill:
        return
    r = c.execute("select score,n from seat_skills where seat=? and skill=?", (seat, skill)).fetchone()
    old, n = r if r else (0.5, 0)
    new = round(old + 0.15 * ((1.0 if success else 0.0) - old), 3)
    c.execute("insert into seat_skills(seat,skill,score,n,note) values(?,?,?,?,'วัดจากงานจริง') on conflict(seat,skill) do update set score=?,n=?", (seat, skill, new, n + 1, new, n + 1))
    c.commit()



def role_prompt(c, name):
    r = c.execute("select prompt from roles where name=?", (name,)).fetchone()
    if not r:
        raise ValueError(f"ไม่พบตำแหน่ง '{name}' (ดู: team.py role ls)")
    return r[0]


def set_position(c, seat, role):
    """ตั้งตำแหน่งให้ช่อง: ใช้คำสั่งบทบาทของตำแหน่งนั้นเป็นค่าเริ่มต้นของช่อง (role=None = ล้าง)"""
    if not c.execute("select 1 from seats where name=?", (seat,)).fetchone():
        raise ValueError(f"ไม่พบช่อง '{seat}'")
    if role:
        c.execute("update seats set position=?, role=? where name=?", (role, role_prompt(c, role), seat))
    else:
        c.execute("update seats set position=null, role=? where name=?", ("ผู้ช่วย AI: ทำงานตามที่ได้รับมอบหมาย กระชับ ถูกต้อง", seat))
    c.commit()



def cols(c, t):
    return [r[1] for r in c.execute(f"pragma table_info({t})")]


def db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB, timeout=30)
    c.executescript(SCHEMA)
    for col, typ in (("job", "text"), ("ms", "integer")):
        if col not in cols(c, "audit"):
            c.execute(f"alter table audit add column {col} {typ}")
    for t_, col, typ in (("seats", "position", "text"), ("tasks", "flow", "text"), ("tasks", "rounds", "integer"),
                         ("tasks", "trace", "text"), ("tasks", "asrole", "text"), ("roles", "skill", "text"), ("tasks", "skill", "text")):
        if col not in cols(c, t_):
            c.execute(f"alter table {t_} add column {col} {typ}")
    ensure_roles(c)
    ensure_skills(c)
    migrate(c)
    routing.ensure(c)
    os.chmod(DB, 0o600)
    return c


def migrate(c):
    if c.execute("select 1 from settings where k='migrated'").fetchone():
        return
    for name, title, url, model, key, role in c.execute("select name,title,base_url,model,api_key,role from agents").fetchall():
        host = urlparse(url).netloc
        c.execute("insert or ignore into gateways values(?,?,?)", (host, url, key))
        c.execute("insert or ignore into catalog(name,gateway,model) values(?,?,?)", (model.split("/")[-1], host, model))
        c.execute("insert or ignore into seats(name,title,role,catalog) values(?,?,?,?)", (name, title, role, model.split("/")[-1]))
    for i in (3, 4):
        c.execute("insert or ignore into seats(name,title,role,catalog) values(?,?,?,null)", (f"seat{i}", f"ช่อง {i}", "ผู้ช่วย AI: ทำงานตามที่ได้รับมอบหมาย กระชับ ถูกต้อง"))
    c.executemany("insert or ignore into settings values(?,?)", [("migrated", "1"), ("n", "2"), ("mode", "best-of-n")])
    c.commit()


def setting(c, k, d=None):
    r = c.execute("select v from settings where k=?", (k,)).fetchone()
    return r[0] if r else d


# ลูกทีมผ่าน CLI บนเครื่อง (ใช้โควตาแพ็กเกจที่ผู้ใช้ล็อกอินไว้ ไม่ใช้ API key)
# ทุกตัวรันในโฟลเดอร์ว่างชั่วคราว โหมดอ่านอย่างเดียว/ไม่อนุมัติเครื่องมือ และไม่เก็บ session
os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + os.path.expanduser("~/.local/bin") + os.pathsep + os.path.expanduser("~/.opencode/bin") + os.pathsep + "/Applications/OpenCode.app/Contents/Resources"  # vibe/uv/opencode ติดตั้งที่นี่
CLI_TOOLS = {
    "codex":    {"title": "Codex CLI (บัญชี ChatGPT)", "bin": "codex", "login": "codex login"},
    "gemini":   {"title": "Gemini CLI (บัญชี Google)", "bin": "gemini", "login": "gemini (ล็อกอินครั้งแรกในเทอร์มินัล)"},
    "claude":   {"title": "Claude Code (บัญชี Claude)", "bin": "claude", "login": "claude (ล็อกอินครั้งแรกในเทอร์มินัล)"},
    "agy":      {"title": "Antigravity CLI (บัญชี Google)", "bin": "agy", "login": "agy (ล็อกอินครั้งแรกในเทอร์มินัล)"},
    "vibe":     {"title": "Mistral Vibe CLI (คีย์ Mistral ใน Keychain)", "bin": "vibe", "login": "vibe --setup"},
    "opencode": {"title": "OpenCode CLI", "bin": "opencode" if shutil.which("opencode") else "opencode-cli", "login": "opencode auth login"},
}


def codex_models():
    """โมเดลที่บัญชี ChatGPT ใช้ได้ จากแคชของ Codex (ไม่เรียกเน็ต)"""
    try:
        d = json.load(open(os.path.expanduser("~/.codex/models_cache.json")))
        ms = d.get("models", d) if isinstance(d, dict) else d
        return [m.get("slug") or m.get("id") for m in ms if (m.get("slug") or m.get("id") or "").startswith("gpt")]
    except Exception:
        return []


def cli_argv(tool, model, outfile, prompt):
    dflt = model in ("", "default", None)
    if tool == "codex":  # บังคับใช้บัญชี ChatGPT ไม่ใช้ provider อื่นใน config ของผู้ใช้
        return ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "-s", "read-only", "-c", "model_provider=openai",
                "-o", outfile] + ([] if dflt else ["-m", model]) + ["-"], prompt
    if tool == "gemini":
        return ["gemini", "--approval-mode", "plan", "-o", "text"] + ([] if dflt else ["-m", model]) + ["-p", ""], prompt
    if tool == "claude":
        return ["claude", "-p", "--permission-mode", "plan", "--output-format", "text"] + ([] if dflt else ["--model", model]), prompt
    if tool == "agy":
        return ["agy", "--mode", "plan", "--sandbox", "--print-timeout", "280s"] + ([] if dflt else ["--model", model]) + ["-p=" + prompt], None
    if tool == "vibe":  # headless, โหมดถาม, เปิดเฉพาะ read_file, จำกัดรอบ/เวลา
        return ["vibe", "--agent", "ask", "--enabled-tools", "read_file", "--max-turns", "4", "--time-limit", "270"] + ([] if dflt else ["--model", model]) + ["-p", prompt], None
    if tool == "opencode":  # headless, โหมด plan (อ่านอย่างเดียว), archived ไม่รก session list
        return [CLI_TOOLS["opencode"]["bin"], "run", "--archived", "--agent", "plan", "--format", "json"] + ([] if dflt else ["--model", model]) + [prompt], None
    raise RuntimeError(f"ไม่รู้จัก CLI '{tool}'")


def chat_cli(tool, model, role, brief, timeout=300):
    if tool not in CLI_TOOLS or not shutil.which(CLI_TOOLS[tool]["bin"]):
        raise RuntimeError(f"ไม่พบโปรแกรม {tool} บนเครื่อง")
    prompt = (f"[บทบาท]\n{role}\n\n" if role else "") + "ตอบเป็นข้อความเท่านั้น ห้ามแก้ไฟล์หรือรันคำสั่ง\n\n" + brief
    with tempfile.TemporaryDirectory(prefix="aiteam-cli-") as d:
        out = os.path.join(d, ".last.txt")
        try:
            argv, stdin = cli_argv(tool, model, out, prompt)
            p = subprocess.run(argv, input=stdin, cwd=d, capture_output=True, text=True, timeout=timeout,
                               env={**os.environ, "NO_COLOR": "1", "GEMINI_CLI_TRUST_WORKSPACE": "true"})
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"{tool} ไม่ตอบใน {timeout} วิ")
        if p.returncode != 0 or (tool == "codex" and not os.path.exists(out)):
            lines = [l for l in (p.stderr + "\n" + p.stdout).splitlines() if l.strip() and not l.lstrip().startswith("at ") and "figma" not in l]
            key = [l for l in lines if re.search(r"(?i)error|not supported|not set|ineligible", l)]
            raise RuntimeError(f"{tool} exit {p.returncode}: " + ((key or lines or [""])[-1].strip()[:200]))
        if tool == "opencode":
            parts = []
            tok_in = tok_out = tok_r = 0
            for line in p.stdout.splitlines():
                line = line.strip()
                if not line.startswith("{"): continue
                try: ev = json.loads(line)
                except Exception: continue
                if ev.get("type") == "text":
                    t_ = (ev.get("part") or {}).get("text")
                    if t_: parts.append(t_)
                elif ev.get("type") == "step_finish":
                    tk = (ev.get("part") or {}).get("tokens") or {}
                    tok_in += int(tk.get("input") or 0); tok_out += int(tk.get("output") or 0); tok_r += int(tk.get("reasoning") or 0)
            if tok_in or tok_out:
                routing.tl.usage = {"prompt_tokens": tok_in, "completion_tokens": tok_out, "reasoning_tokens": tok_r}
            return "".join(parts).strip() if parts else p.stdout.strip()
        text = open(out, encoding="utf-8").read() if os.path.exists(out) else p.stdout
        return text.strip()


def chat(url, key, model, role, brief, timeout=180, max_tokens=None, extra=None):
    routing.tl.usage = None  # usage จริงของการเรียกนี้ (ถ้าผู้ให้บริการส่งมา) ให้ call() เอาไปปิดยอดงบ
    routing.tl.finish = None  # finish_reason ของคำตอบ (length = ถูกตัดเพราะ max_tokens)
    routing.tl.xapplied = None  # พารามิเตอร์พิเศษที่ผู้ให้บริการรับไว้จริงในการเรียกนี้
    if url.startswith("cli://"):
        return chat_cli(url[6:], model, role, brief, max(timeout, 300))
    payload = {"model": model, "messages": [{"role": "system", "content": role or ""}, {"role": "user", "content": brief}]}
    if max_tokens:
        payload["max_tokens"] = int(max_tokens)
    for attempt in (0, 1):
        pl = dict(payload, **extra) if (extra and attempt == 0) else payload
        body = json.dumps(pl).encode()
        req = urllib.request.Request(url.rstrip("/") + "/chat/completions", body, {"Authorization": f"Bearer {key}", "Content-Type": "application/json", **UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.load(r)
                routing.tl.usage = d.get("usage")
                ch = d["choices"][0]
                routing.tl.finish = ch.get("finish_reason")
                routing.tl.xapplied = sorted(extra) if (extra and attempt == 0) else None
                return ch["message"].get("content") or ""
        except urllib.error.HTTPError as e:
            if e.code == 400 and extra and attempt == 0:  # ผู้ให้บริการไม่รับพารามิเตอร์พิเศษ: ลองใหม่แบบไม่มี (400 ไม่เสียโทเคน)
                continue
            raise RuntimeError(f"HTTP {e.code} {e.read()[:160].decode(errors='replace')}")
        except Exception as e:
            raise RuntimeError(type(e).__name__)


def resolve(c, seat):
    return c.execute("""select s.role,k.model,g.base_url,g.api_key,k.name,k.cin,k.cout from seats s
        join catalog k on k.name=s.catalog join gateways g on g.name=k.gateway where s.name=?""", (seat,)).fetchone()


def call(c, seat, brief, job=None, role_ov=None):
    """คืน (ok, text) ไม่ throw/exit — ใช้ได้ทั้ง ask และ run"""
    r = resolve(c, seat)
    if not r:
        return False, f"[ERROR] ช่อง '{seat}' ไม่มีหรือยังว่าง (ดู: team.py seat ls)"
    role, model, url, key, _, _, _ = r
    if role_ov is not None:
        role = role_ov
    elif str(setting(c, "coach_enabled", "0")) == "1":  # คู่มือสั่งงานจาก train.py (เปิดเฉพาะสมาชิกที่วัดแล้วดีขึ้น)
        try:
            co = c.execute("select text from seat_coach where seat=? and applied=1", (seat,)).fetchone()
            if co:
                role = (role or "") + "\n\n" + co[0]
        except sqlite3.Error:
            pass
    why = None
    if PLACEHOLDER.search(url):
        why = "base_url ยังเป็นค่าตัวอย่าง ห้ามส่ง key ไป"
    elif len(brief) > int(setting(c, "max_chars", MAX_CHARS)):
        why = "brief ยาวเกินกำหนด"
    elif any(re.search(p, brief) for p in BLOCK):
        why = "brief มีข้อมูลต้องห้าม (key/รหัสผ่าน/เลข 13 หลัก)"
    elif c.execute("select count(*) from audit where t>? and blocked is null", (time.time() - 3600,)).fetchone()[0] >= int(setting(c, "max_calls_per_hour", MAX_CALLS_PER_HOUR)):
        why = "เกินงบจำนวนครั้งต่อชั่วโมง"
    if why:
        c.execute("insert into audit(t,agent,model,brief,blocked,job) values(?,?,?,?,?,?)", (time.time(), seat, model, brief, why, job)); c.commit()
        return False, f"[BLOCKED] {why}"
    cli_ = url.startswith("cli://")
    kind, gmsg, sid = routing.reserve(c, seat, model, r[5], r[6], role, brief, job, cli_)  # จองงบแบบอะตอมมิกก่อนเรียก
    if kind == "skip":  # ช่องนี้ใช้ไม่ได้ภายใต้เพดาน (เช่น ไม่มีราคา) ให้ pool ลองช่องอื่น
        return False, f"[SKIP] {gmsg}"
    if kind == "block":
        c.execute("insert into audit(t,agent,model,brief,blocked,job) values(?,?,?,?,?,?)", (time.time(), seat, model, brief, gmsg, job)); c.commit()
        return False, f"[BLOCKED] {gmsg}"
    rid = c.execute("insert into audit(t,agent,model,brief,job) values(?,?,?,?,?)", (time.time(), seat, model, brief, job)).lastrowid
    if sid is not None:
        c.execute("update spend set audit_id=? where id=?", (rid, sid))
    c.commit()
    t0 = time.time()
    mt = int(routing.get(c, "guard:max_tokens") or 0) or None
    xtra = routing.extra_for(c, r[4], getattr(routing.tl, "tier", None), getattr(routing.tl, "esc", 0))  # ลดการคิด: เฉพาะรอบแรกของงานเบา/มาตรฐาน
    try:
        reply = chat(url, key, model, role, brief, max_tokens=mt, extra=xtra or None)
    except Exception as e:
        routing.release(c, sid)
        c.execute("update audit set blocked=? where rowid=?", (f"error: {e}", rid)); c.commit()
        return False, f"[ERROR] {seat}: {e}"
    routing.settle(c, sid, getattr(routing.tl, "usage", None), reply, r[5], r[6], cli_)
    xa = getattr(routing.tl, "xapplied", None)
    if sid is not None and xa:
        c.execute("update spend set xparam=? where id=?", (",".join(xa), sid))
    c.execute("update audit set reply=?, ms=? where rowid=?", (reply, int((time.time() - t0) * 1000), rid))
    if getattr(routing.tl, "finish", None) == "length" and not reply.strip():
        # โทเคนคิดกินงบ max_tokens หมดจนไม่มีคำตอบ: รายงานเป็น "ถูกตัด" แยกจากคำตอบว่าง (ไม่ใช่ปัญหาคุณภาพ ไม่ทำให้ช่องถูกพัก)
        c.execute("update audit set blocked=? where rowid=?", ("error: truncated (finish_reason=length, ไม่มีคำตอบ)", rid)); c.commit()
        return False, f"[TRUNCATED] {seat}: คำตอบถูกตัดก่อนเริ่ม (โทเคนคิดใช้งบ max_tokens หมด) ลองเพิ่ม max_tokens หรือลดการคิด"
    c.commit()
    return True, reply


# ---------- seat / catalog operations (ใช้ร่วมกับแดชบอร์ด) ----------
def seat_set(c, seat, cat):
    if cat and not c.execute("select 1 from catalog where name=?", (cat,)).fetchone():
        raise ValueError(f"ไม่พบโมเดล '{cat}' ในแคตตาล็อก")
    old = c.execute("select catalog from seats where name=?", (seat,)).fetchone()
    if old is None:
        raise ValueError(f"ไม่พบช่อง '{seat}'")
    c.execute("insert into seat_log values(?,?,?,?)", (time.time(), seat, old[0], cat))
    c.execute("update seats set catalog=? where name=?", (cat, seat)); c.commit()


def seat_undo(c):
    r = c.execute("select rowid,seat,old from seat_log order by rowid desc limit 1").fetchone()
    if not r:
        return None
    c.execute("update seats set catalog=? where name=?", (r[2], r[1])); c.execute("delete from seat_log where rowid=?", (r[0],)); c.commit()
    return r[1]


def seat_add(c):
    n = 1
    while c.execute("select 1 from seats where name=?", (f"seat{n}",)).fetchone():
        n += 1
    c.execute("insert into seats(name,title,role,catalog) values(?,?,?,null)", (f"seat{n}", f"ช่อง {n}", "ผู้ช่วย AI: ทำงานตามที่ได้รับมอบหมาย กระชับ ถูกต้อง")); c.commit()
    return f"seat{n}"


def valid_base_url(u):
    u = (u or "").strip().rstrip("/")
    if PLACEHOLDER.search(u):
        raise ValueError("base_url ยังเป็นค่าตัวอย่าง")
    p = urlparse(u)
    if p.scheme == "https" and p.netloc:
        return u
    if p.scheme == "http" and p.hostname in ("localhost", "127.0.0.1"):
        return u
    raise ValueError("base_url ต้องขึ้นต้นด้วย https:// (หรือ http://localhost สำหรับทดสอบในเครื่อง)")


def remote_models(c, gw):
    """ดึงรายชื่อโมเดลจากเกตเวย์ (ใช้ key ในฐานข้อมูล ไม่คืน key)"""
    r = c.execute("select base_url,api_key from gateways where name=?", (gw,)).fetchone()
    if not r:
        raise ValueError(f"ไม่พบ gateway '{gw}'")
    if r[0].startswith("cli://"):
        return ["default"]
    rq = urllib.request.Request(r[0].rstrip("/") + "/models", headers={"Authorization": f"Bearer {r[1]}", **UA})
    try:
        data = json.load(urllib.request.urlopen(rq, timeout=40))["data"]
    except urllib.error.HTTPError as e:
        raise ValueError({401: "API key ไม่ถูกต้อง", 403: "key ไม่มีสิทธิ์หรือถูกปฏิเสธ", 404: "ไม่พบ /models ที่ URL นี้ (ตรวจ Base URL)"}.get(e.code, f"HTTP {e.code}"))
    except Exception as e:
        raise ValueError("เชื่อมต่อไม่ได้: " + type(e).__name__)
    return sorted(m["id"] for m in data)


def import_models(c, gw, grep=""):
    ids = remote_models(c, gw)
    add = [i for i in ids if grep.lower() in i.lower() and not any(w in i.lower() for w in SKIP)]
    before = c.total_changes
    for i in add:
        c.execute("insert or ignore into catalog(name,gateway,model) values(?,?,?)", (i.split("/")[-1], gw, i))
    c.commit()
    return c.total_changes - before, len(add), len(ids)


def catalog_test(c, name):
    r = c.execute("select k.model,g.base_url,g.api_key from catalog k join gateways g on g.name=k.gateway where k.name=?", (name,)).fetchone()
    if not r or PLACEHOLDER.search(r[1]):
        raise ValueError("ไม่พบโมเดล หรือ base_url ยังเป็นค่าตัวอย่าง")
    try:
        chat(r[1], r[2], r[0], "", "ตอบว่า OK", timeout=60); ok = "ok"
    except Exception:
        ok = "fail"
    c.execute("update catalog set status=? where name=?", (ok, name)); c.commit()
    return ok


def estimate(c, seats, briefs):
    tot, unk = 0.0, False
    for s in seats:
        r = resolve(c, s)
        if not r or r[5] is None or r[6] is None:
            unk = True; continue
        tot += r[5] * (len(briefs[s]) / 3) / 1e6 + r[6] * 1000 / 1e6
    return tot, unk


def run(c, a):
    seats = [s for s in a.seats.split(",") if s]
    assign = dict(x.split("=", 1) for x in (a.assign or []))
    if a.mode == "split":
        seats = [s for s in seats if s in assign]
        briefs = assign
    else:
        if not a.brief:
            sys.exit("ต้องใส่ brief")
        briefs = {s: a.brief for s in seats}
    if not seats:
        sys.exit("ไม่มีช่องที่จะรัน")
    est, unk = estimate(c, seats, briefs)
    print(f"[ประเมิน] {len(seats)} AI · ≈ ${est:.4f}" + (" (บางโมเดลยังไม่ตั้งราคา)" if unk else "") + " · สมมติตอบ ~1000 token")
    if a.budget is not None and unk:
        sys.exit("[BLOCKED] มีโมเดลที่ยังไม่ตั้งราคา ประเมินงบไม่ได้ (ราคาไม่ทราบไม่ใช่ราคาฟรี) — ตั้งด้วย `catalog price NAME --in-cost X --out-cost Y` (ฟรี = 0 0)")
    if a.budget is not None and est > a.budget:
        sys.exit(f"[BLOCKED] ประเมิน ${est:.4f} เกินงบ ${a.budget}")

    if a.mode == "race":
        sems, busy, lock = {"_per_gw": 3}, {}, threading.Lock()
        gw_ = lambda sn: (c.execute("select k.gateway from seats s join catalog k on k.name=s.catalog where s.name=?", (sn,)).fetchone() or ["?"])[0]
        t0 = time.time()
        ok_, text_, seat_ = race_call(c, seats, len(seats), a.brief, a.job, None, sems, busy, lock, None, float(setting(c, "race_hedge_s", 6)), gw_)
        print(f"\n=== ผู้ชนะ: {seat_} ({time.time() - t0:.1f} วินาที) {'ok' if ok_ else 'FAIL'}\n{text_}")
        return
    def one(s):
        return s, call(db(), s, briefs[s], a.job)
    with cf.ThreadPoolExecutor(max_workers=max(1, len(seats))) as ex:
        res = list(ex.map(one, seats))
    for s, (ok, text) in res:
        r = resolve(c, s)
        print(f"\n=== {s} ({r[1] if r else '?'}) {'ok' if ok else 'FAIL'}\n{text}")
    if a.mode == "vote":
        norm = lambda t: re.sub(r"\W+", " ", t.strip().splitlines()[0].lower()).strip() if t.strip() else ""
        tally = collections.Counter(norm(t) for s, (ok, t) in res if ok)
        if tally:
            top = tally.most_common()
            tie = len(top) > 1 and top[0][1] == top[1][1]
            print(f"\n[VOTE] {'เสมอ — Claude ตัดสิน' if tie else 'เสียงข้างมาก'}: " + ", ".join(f"'{k}'×{v}" for k, v in top))

# ---------- คิวงานแบบ async: ส่งงานทีเดียวหลายชิ้น ให้ worker ทำขนานกัน (กันคอขวดที่ Claude) ----------
def expand_pool(c, names, skill=None):
    """@ชื่อ = กลุ่มช่องที่ตั้งไว้ | @auto = ช่องที่เหมาะกับความถนัด (skill) เรียงตามคะแนน"""
    out = []
    for n in names:
        if n == "@auto":
            out += auto_pool(c, skill)
        elif n.startswith("@"):
            v = setting(c, "pool:" + n[1:])
            if v is None:
                raise ValueError(f"ไม่พบกลุ่มช่อง '{n}' (ดู: team.py pool ls)")
            out += [x for x in v.split(",") if x]
        elif n:
            out.append(n)
    return list(dict.fromkeys(out))


def role_skill(c, name):
    r = c.execute("select skill from roles where name=?", (name,)).fetchone() if name else None
    return r[0] if r else None


def submit(c, brief, pool, job=None, chk=None, flow=None, rounds=0, asrole=None, needs=None, tier=None):
    skill = needs or (role_skill(c, flow[0]["role"]) if flow else role_skill(c, asrole))
    pool = expand_pool(c, (pool or "").split(","), skill)
    if flow:
        for st in flow:
            st["skill"] = role_skill(c, st["role"]) if not (st is flow[0] and needs) else needs
            st["pool"] = expand_pool(c, st["pool"], st["skill"])
        pool = [x for st in flow for x in st["pool"]]
    if asrole:
        role_prompt(c, asrole)
    for sname in pool:
        if not c.execute("select 1 from seats where name=?", (sname,)).fetchone():
            raise ValueError(f"ไม่พบช่อง '{sname}'")
    if tier not in (None, "auto", "off") + tuple(routing.TIERS):
        raise ValueError(f"tier ต้องเป็น auto|off|{'|'.join(routing.TIERS)}")
    rtier, rnote = None, None
    if tier != "off" and routing.get(c, "route:enabled") == "1":
        rtier, why = routing.classify(brief, chk, skill, tier if tier in routing.TIERS else None)
        rnote = f"{rtier}: {why}"
    tid = c.execute("insert into tasks(job,pool,brief,chk,status,created,flow,rounds,asrole,skill,tier,route_note) values(?,?,?,?,'queued',?,?,?,?,?,?,?)",
                    (job, ",".join(pool), brief, chk, time.time(), json.dumps(flow, ensure_ascii=False) if flow else None, rounds, asrole, skill, rtier, rnote)).lastrowid
    c.commit()
    return tid


def run_check(chk, text):
    """ตรวจคำตอบอัตโนมัติก่อนถึงมือ Claude: json | contains:X | regex:R | notempty"""
    if not chk:
        return True, ""
    kind, _, arg = chk.partition(":")
    if kind == "notempty":
        ok = bool(text.strip()); return ok, "" if ok else "ว่าง"
    if kind == "contains":
        ok = arg.lower() in text.lower(); return ok, "" if ok else f"ไม่พบ '{arg}'"
    if kind == "regex":
        ok = bool(re.search(arg, text, re.S)); return ok, "" if ok else f"ไม่ตรง regex {arg}"
    if kind == "py":
        return run_py_check(arg, text)
    if kind == "spec":
        import odoo_spec
        return odoo_spec.validate(text)
    if kind == "json":
        return (True, "") if first_json(text) is not None else (False, "ไม่ใช่ JSON")
    return True, ""


def run_py_check(test_path, text):
    """รันโค้ดที่โมเดลเขียน (code block แรก เป็น solution.py) กับสคริปต์เทสของเรา ในกล่องทราย macOS:
    ห้ามเน็ตเวิร์ก ห้ามเขียนไฟล์นอกโฟลเดอร์ชั่วคราว จำกัดเวลา 15 วินาที"""
    m = re.search(r"```(?:python)?\n(.*?)```", text, re.S)
    code = m.group(1) if m else text
    if not os.path.isfile(test_path):
        return False, f"ไม่พบสคริปต์เทส {test_path}"
    with tempfile.TemporaryDirectory() as d:
        d = os.path.realpath(d)
        open(os.path.join(d, "solution.py"), "w", encoding="utf-8").write(code)
        shutil.copy(test_path, os.path.join(d, "test_solution.py"))
        prof = f'(version 1)(allow default)(deny network*)(deny file-write* (subpath "/"))(allow file-write* (subpath "{d}"))(allow file-write* (literal "/dev/null"))'
        try:
            r = subprocess.run(["sandbox-exec", "-p", prof, sys.executable, "-E", "-s", "test_solution.py"], capture_output=True, text=True, timeout=15, cwd=d)
        except Exception as e:
            return False, f"รันเทสไม่ได้: {type(e).__name__}"
        return r.returncode == 0, "" if r.returncode == 0 else ((r.stderr or r.stdout).strip()[-300:] or "เทสล้ม")


def claim(c):
    c.execute("begin immediate")
    r = c.execute("select id,job,pool,brief,chk,attempts,flow,rounds,asrole,skill,tier from tasks where status='queued' order by id limit 1").fetchone()
    if r:
        c.execute("update tasks set status='running',started=?,attempts=attempts+1 where id=?", (time.time(), r[0]))
    c.commit()
    return r


def parse_flow(spec):
    """'maker@worker,seat3>reviewer@intern,seat4' -> [{"role":"maker","pool":[...]}, ...]  (ใช้ @auto ได้: reviewer@@auto)"""
    out = []
    for part in spec.split(">"):
        role, _, pool = part.strip().partition("@")
        if not role or not pool:
            raise ValueError(f"รูปแบบ flow ผิด: '{part}' (ต้องเป็น ตำแหน่ง@ช่อง1,ช่อง2)")
        out.append({"role": role.strip(), "pool": [x.strip() for x in pool.split(",") if x.strip()]})
    return out


def quality(c, seat):
    """ฝีมือรวมของช่อง (ใช้เมื่องานไม่ระบุ skill): ผลสอบระดับยากล่าสุด (ถ้ามี) เฉลี่ยกับคะแนนความถนัดทุกด้าน
    ใช้ก่อนความเร็วเสมอ — ความเร็วเป็นแค่ตัวตัดสินเมื่อฝีมือใกล้กัน"""
    parts = []
    try:
        r = c.execute("select base_ok,base_n,coached_ok,coached_n from train_levels where seat=? and level='hard' order by ts desc limit 1", (seat,)).fetchone()
        if r and r[1]:
            ok, n = (r[2], r[3]) if r[3] else (r[0], r[1])
            parts.append(ok / n)
    except sqlite3.Error:
        pass
    a = c.execute("select avg(score) from seat_skills where seat=?", (seat,)).fetchone()[0]
    if a is not None:
        parts.append(a)
    return sum(parts) / len(parts) if parts else 0.5


def avg_ms(c, seat):
    """เวลาตอบเฉลี่ย (ms) ของช่องนี้จาก 40 ครั้งล่าสุดที่สำเร็จ — ใช้ตัดสินเมื่อคะแนนความถนัดเท่ากัน (ช่องที่ยังไม่มีข้อมูลถือว่าช้ากลางๆ)"""
    r = c.execute("select avg(ms) from (select ms from audit where agent=? and ms is not null and blocked is null order by rowid desc limit 40)", (seat,)).fetchone()
    return r[0] if r and r[0] else 8000


def race_call(c, order, n, brief, job, role_ov, sems, busy, lock, valid, hedge, gw):
    """ส่งงานให้ช่องใน order (สูงสุด n ช่อง) แบบ hedged: เริ่มตัวแรกทันที ตัวถัดไปเริ่มเมื่อเกิน hedge วินาทีหรือเมื่อตัวก่อนหน้าล้ม
    คืนคำตอบแรกที่ ok และผ่าน valid (ถ้ามี) — ตัวที่ช้ากว่าไม่ถูกรอ (ยังเรียกจนจบเบื้องหลัง นับค่าใช้จ่ายและ audit ปกติ)
    ถ้าไม่มีตัวไหนผ่าน valid คืนคำตอบ ok ตัวแรกให้ผู้เรียกจัดการต่อ"""
    cands = order[:n]
    q = queue.Queue()
    gws = {s_: gw(s_) for s_ in cands}

    def runner(sname):
        g = gws[sname]
        with lock:
            sems.setdefault(g, threading.Semaphore(sems["_per_gw"]))
            busy[g] = busy.get(g, 0) + 1
        try:
            with sems[g]:
                cc = db()
                try:
                    r = call(cc, sname, brief, job, role_ov)
                finally:
                    cc.close()
        except Exception as e:
            r = (False, f"[ERROR] {sname}: {type(e).__name__}")
        finally:
            with lock:
                busy[g] -= 1
        q.put((sname, r[0], r[1]))

    started = got = 0
    first_ok = None
    last = ""

    def launch():
        nonlocal started
        threading.Thread(target=runner, args=(cands[started],), daemon=True).start()
        started += 1
    launch()
    while got < started or started < len(cands):
        try:
            sname, ok, text = q.get(timeout=hedge if started < len(cands) else 600)
        except queue.Empty:
            if started < len(cands):
                launch()
                continue
            break
        got += 1
        if ok:
            if valid is None or valid(text):
                return True, text, sname
            first_ok = first_ok or (sname, text)
        else:
            last = text
            if text.startswith("[BLOCKED]"):
                return False, text, sname
        if started < len(cands):
            launch()
    if first_ok:
        return True, first_ok[1], first_ok[0]
    return False, last, None


def try_pool(c, pool, brief, job, role_ov, sems, busy, lock, exclude=(), avoid_gw=None, skill=None, valid=None, tier=None):
    """ลองช่องใน pool: เรียงตามความถนัด (skill) ก่อน แล้วตามเกตเวย์ที่ว่าง/ต่างเกตเวย์จาก avoid_gw  คืน (ok, text, seat, err)"""
    gw = lambda sname: (c.execute("select k.gateway from seats s join catalog k on k.name=s.catalog where s.name=?", (sname,)).fetchone() or ["?"])[0]
    cands = [x for x in pool if x not in exclude] or list(pool)
    if skill:  # ตัดช่องที่ไม่เหมาะกับงานนี้ทิ้ง (คะแนน < 0.4) ถ้ายังเหลือตัวเลือกอื่น
        good = [x for x in cands if skill_score(c, x, skill) >= 0.4]
        cands = good or cands
    score = lambda x: skill_score(c, x, skill) if skill else quality(c, x)
    last = ""
    for rnd in range(2):
        skips = 0
        with lock:
            if tier in routing.TIERS:  # routing: ถูกที่สุดที่ฝีมือถึงเกณฑ์ของระดับงาน (heavy = ฝีมือก่อน) ข้ามช่องที่กำลังพักจาก 402/429
                order = routing.rank(c, cands, tier, score, lambda x: avg_ms(c, x), lambda x: busy.get(gw(x), 0), gw, avoid_gw)
            else:
                order = sorted(routing.healthy(c, cands), key=lambda x: (-round(score(x), 1), gw(x) == avoid_gw, busy.get(gw(x), 0), avg_ms(c, x)))
        rn = int(setting(c, "race_n", 1))
        if rn >= 2 and len(order) >= 2 and rnd == 0:  # แข่งกัน: ส่งให้หลายช่อง เอาคำตอบแรกที่ใช้ได้
            ok_r, text_r, seat_r = race_call(c, order, rn, brief, job, role_ov, sems, busy, lock, valid, float(setting(c, "race_hedge_s", 6)), gw)
            if ok_r:
                return True, text_r, seat_r, ""
            last = text_r
            if text_r.startswith("[BLOCKED]"):
                return False, text_r, seat_r, "blocked"
            continue
        for sname in order:
            g = gw(sname)
            with lock:
                sems.setdefault(g, threading.Semaphore(sems["_per_gw"]))
                busy[g] = busy.get(g, 0) + 1
            try:
                with sems[g]:
                    ok, text = call(c, sname, brief, job, role_ov)
            finally:
                with lock:
                    busy[g] -= 1
            if ok:
                return True, text, sname, ""
            last = text
            if text.startswith("[BLOCKED]"):
                return False, text, sname, "blocked"
            skips += text.startswith("[SKIP]")
        if order and skips == len(order):  # ทุกช่องถูกข้ามเพราะเพดาน/ราคา: ลองซ้ำก็ไม่ต่าง รายงานเป็น blocked ไม่ใช่ error
            return False, last, None, "blocked"
        time.sleep(8)
    return False, last, None, "error"


def first_json(text, want=None):
    """คืนวัตถุ JSON ตัวแรกที่ parse ได้ในข้อความ (want = ชนิด dict/list ที่ต้องการ)"""
    dec = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch in "{[":
            try:
                obj, _ = dec.raw_decode(text[i:])
            except ValueError:
                continue
            if want is None or isinstance(obj, want):
                return obj
    return None


def parse_verdict(text):
    cands = []
    dec = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch == "{":
            try:
                obj, _ = dec.raw_decode(text[i:])
            except ValueError:
                continue
            if isinstance(obj, dict) and "verdict" in obj:
                cands.append(obj)
    if not cands:
        return False, {"verdict": "unparsable", "issues": ["ผู้ตรวจไม่ได้ตอบเป็น JSON: " + text[:120]]}
    d = cands[0]
    v = str(d.get("verdict", "")).strip().lower()
    return v in ("pass", "ผ่าน"), d


def run_flow(c, t, sems, busy, lock):
    tid, job, pool, brief, chk, _, flow, rounds, asrole, skill, tier = t
    stages = json.loads(flow)
    mk, rv = stages[0], (stages[1] if len(stages) > 1 else None)
    mskill = mk.get("skill") or skill
    trace, out, issues, mseat = [], "", "", None

    def end(status, result, error):
        c.execute("update tasks set status=?,result=?,error=?,trace=?,used_seat=?,finished=? where id=?",
                  (status, result, (error or "")[:300], json.dumps(trace, ensure_ascii=False), mseat, time.time(), tid)); c.commit()
        if status in ("done", "check_failed", "rejected") and mskill:
            learn(c, mseat, mskill, status == "done")

    for rnd in range(int(rounds or 0) + 1):
        prev = out[:8000] + ("\n...(ตัดส่วนท้ายเพื่อประหยัดความยาว)" if len(out) > 8000 else "")
        prompt = brief if rnd == 0 else f"{brief}\n\n--- งานเดิมของคุณ\n{prev}\n\n--- ข้อบกพร่องที่พบ (แก้ให้ครบทุกข้อแล้วส่งงานฉบับเต็ม)\n{issues}"
        ok, text, mseat, err = try_pool(c, mk["pool"], prompt, job, role_prompt(c, mk["role"]), sems, busy, lock, skill=mskill, tier=tier)
        trace.append({"stage": mk["role"], "round": rnd, "seat": mseat, "ok": ok})
        if not ok:
            return end(err or "error", out, text)
        out = text
        if not rv:
            if chk:
                good_, why_ = run_check(chk, out)
                trace.append({"stage": "check", "round": rnd, "verdict": "pass" if good_ else "fail", "issues": [why_] if why_ else None})
                if not good_ and rnd < int(rounds or 0):
                    issues = why_
                    continue
                if not good_:
                    return end("rejected", out, why_)
            break
        mgw = (c.execute("select k.gateway from seats s join catalog k on k.name=s.catalog where s.name=?", (mseat,)).fetchone() or ["?"])[0]
        task_part = brief if len(brief) <= 7000 else "(ตัดส่วนต้นของบริบทออก แสดงส่วนท้ายที่เป็นตัวงานและกติกา)\n..." + brief[-7000:]
        out_part = out if len(out) <= 18000 else out[:18000] + "\n...(ตัดส่วนท้ายเพราะยาวเกินช่องตรวจ: ห้ามนับว่างานขาดหัวข้อท้ายๆ)"
        rprompt = (f"โจทย์:\n{task_part}\n\nงานที่ต้องตรวจ:\n{out_part}\n\nตรวจเทียบโจทย์ทีละข้อ ตอบเป็น JSON เท่านั้น: "
                   '{"verdict":"pass" หรือ "fail","score":0-10,"issues":["ข้อบกพร่อง"],"evidence":["หลักฐานจากตัวงาน"]}')
        ok2, rtext, rseat, err2 = try_pool(c, rv["pool"], rprompt, job, role_prompt(c, rv["role"]), sems, busy, lock, exclude={mseat}, avoid_gw=mgw, skill=rv.get("skill") or "review", valid=lambda t: parse_verdict(t)[1].get("verdict") != "unparsable")
        if not ok2:
            trace.append({"stage": rv["role"], "round": rnd, "seat": rseat, "ok": False})
            return end("error", out, "ผู้ตรวจล้ม: " + rtext)
        passed, d = parse_verdict(rtext)
        if d.get("verdict") == "unparsable":
            ok3, rtext2, rseat2, _ = try_pool(c, rv["pool"], rprompt, job, role_prompt(c, rv["role"]), sems, busy, lock, exclude={mseat, rseat}, avoid_gw=mgw, skill=rv.get("skill") or "review")
            if ok3 and rseat2 != rseat:
                trace.append({"stage": rv["role"], "round": rnd, "seat": rseat, "verdict": "unparsable"})
                learn(c, rseat, "review", False)
                passed, d = parse_verdict(rtext2)
                rseat = rseat2
        trace.append({"stage": rv["role"], "round": rnd, "seat": rseat, "verdict": "pass" if passed else "fail", "score": d.get("score"), "issues": d.get("issues")})
        if passed:
            break
        issues = "\n".join(f"- {x}" for x in (d.get("issues") or ["(ผู้ตรวจไม่ระบุ)"]))
    else:
        return end("rejected", out, issues)
    good, why = run_check(chk, out)
    end("done" if good else "check_failed", out, why)


def escalate(c, tid, tier, pool, used_seat, skill, why):
    """งานตรวจไม่ผ่านที่ระดับต่ำ: ส่งกลับเข้าคิวที่ระดับสูงขึ้นหนึ่งขั้น (ไม่เกิน route:max_escalations รอบ และต้องเปลี่ยนตัวเลือกได้จริง)"""
    if tier not in routing.TIERS or routing.get(c, "route:escalate") != "1":
        return False
    n = c.execute("select coalesce(escalated,0) from tasks where id=?", (tid,)).fetchone()[0]
    if n >= int(routing.get(c, "route:max_escalations") or 1):
        return False
    score = lambda x: skill_score(c, x, skill) if skill else quality(c, x)
    nt = routing.next_tier(c, tier, pool, used_seat, score, lambda x: avg_ms(c, x))
    if not nt:
        return False
    note = f"ยกระดับ {tier}→{nt} เพราะ {used_seat} ตรวจไม่ผ่าน: {(why or '')[:120]}"
    c.execute("update tasks set status='queued',tier=?,escalated=?,route_note=coalesce(route_note,'')||' | '||?,finished=null where id=?", (nt, n + 1, note, tid))
    c.commit()
    return True


def process(c, t, sems, busy, lock):
    routing.tl.task, routing.tl.tier = t[0], t[10]  # ให้ guardrails ติดป้ายงาน/ระดับกับโทเคนที่ใช้ (คิดต้นทุนยกระดับ)
    routing.tl.esc = (c.execute("select coalesce(escalated,0) from tasks where id=?", (t[0],)).fetchone() or [0])[0]  # >0 = รอบยกระดับ ต้องคิดเต็มที่
    try:
        return _process(c, t, sems, busy, lock)
    finally:
        routing.tl.task = routing.tl.tier = None
        routing.tl.esc = 0


def _process(c, t, sems, busy, lock):
    tid, job, pool, brief, chk, _, flow, rounds, asrole, skill, tier = t
    if flow:
        run_flow(c, t, sems, busy, lock)
        r_ = c.execute("select status,used_seat,error from tasks where id=?", (tid,)).fetchone()
        if r_ and r_[0] in ("check_failed", "rejected"):
            escalate(c, tid, tier, json.loads(flow)[0]["pool"], r_[1], json.loads(flow)[0].get("skill") or skill, r_[2])
        return
    ov = role_prompt(c, asrole) if asrole else None
    ok, text, seat, err = try_pool(c, pool.split(","), brief, job, ov, sems, busy, lock, skill=skill, tier=tier)
    if ok:
        good, why = run_check(chk, text)
        c.execute("update tasks set status=?,result=?,error=?,used_seat=?,finished=? where id=?", ("done" if good else "check_failed", text, why, seat, time.time(), tid))
        if skill:
            learn(c, seat, skill, good)
        if not good:
            escalate(c, tid, tier, pool.split(","), seat, skill, why)
    elif err == "blocked":
        c.execute("update tasks set status='blocked',error=?,used_seat=?,finished=? where id=?", (text, seat, time.time(), tid))
    else:
        c.execute("update tasks set status='error',error=?,finished=? where id=?", (text[:300], time.time(), tid))
    c.commit()


def worker(concurrency=8, per_gw=3, drain=True):
    sems, busy, lock = {"_per_gw": per_gw}, {}, threading.Lock()
    state = {"active": 0}
    t0 = time.time()

    def loop():
        c = db()
        while True:
            t = claim(c)
            if not t:
                with lock:
                    if drain and state["active"] == 0:
                        return
                time.sleep(1); continue
            with lock:
                state["active"] += 1
            try:
                process(c, t, sems, busy, lock)
            finally:
                with lock:
                    state["active"] -= 1
    ths = [threading.Thread(target=loop, daemon=True) for _ in range(concurrency)]
    [th.start() for th in ths]
    [th.join() for th in ths]
    c = db()
    cnt = dict(c.execute("select status,count(*) from tasks where created>=? group by status", (t0 - 1,)).fetchall())
    print(f"worker เสร็จใน {time.time() - t0:.1f}s · {cnt}")


def merge_docs(c, name, files, title, out, rounds=1):
    """ทีมรวมงานหลายชิ้น: (1) ย่อสาระแต่ละชิ้นแบบขนาน (2) บรรณาธิการอ่านบทย่อทั้งหมด หาจุดขัดกัน+เขียนบทสรุป แล้วผู้ตรวจตรวจ
    (3) โค้ดประกอบเอกสาร = บทสรุปของทีม + ต้นฉบับทุกชิ้นแบบคำต่อคำ (โมเดลไม่พิมพ์ซ้ำ จึงไม่ตัด/ไม่เพี้ยน)"""
    cap = int(setting(c, "max_chars", MAX_CHARS)) - 1800
    parts = []
    for f in files:
        parts.append((os.path.basename(f), open(f, encoding="utf-8").read()))
    dg = []
    for fn, txt in parts:
        body = txt if len(txt) <= cap else txt[: cap * 2 // 3] + "\n[...ตัดกลางเอกสารเพราะยาวเกินเพดาน...]\n" + txt[-cap // 3:]
        brief = (f"งาน (ผู้วิเคราะห์): ย่อสาระของเอกสาร '{fn}' ให้ไม่เกิน 250 คำ เป็นหัวข้อ: (1) ข้อสรุป/การตัดสินใจหลัก (2) ชื่อ ราคา ขอบเขต ตัวเลข ที่เอกสารระบุ คัดลอกค่าให้ตรงเป๊ะ "
                 f"(3) ข้อเท็จจริงที่อ้างแหล่ง [F#] (4) สิ่งที่เอกสารระบุว่าเป็นสมมติ (5) สิ่งที่ยังขาด ห้ามเพิ่มข้อมูลที่ไม่มีในเอกสาร\n\n===== {fn} =====\n{body}")
        old = c.execute("select id from tasks where job=? and brief=? and status='done' and result is not null order by id desc limit 1", (f"{name}-digest", brief)).fetchone()
        dg.append(old[0] if old else submit(c, brief, "@auto", f"{name}-digest", None, None, 0, "analyst"))
    worker(8, 3, drain=True)
    digests = []
    for (fn, _), tid in zip(parts, dg):
        r = c.execute("select status,result from tasks where id=?", (tid,)).fetchone()
        if r[0] != "done" or not (r[1] or "").strip():
            raise ValueError(f"ย่อสาระ {fn} ไม่สำเร็จ ({r[0]}) — รันใหม่ได้ด้วยคำสั่งเดิม")
        digests.append(f"### {fn}\n{r[1].strip()}")
    brief = ("บทย่อของเอกสารที่ทีมทำแยกกัน (ข้อมูลอ้างอิง):\n\n" + "\n\n".join(digests) + "\n\n=====\n"
             "งาน (บรรณาธิการ): จากบทย่อข้างบนเท่านั้น เขียนเป็นภาษาไทยไม่เกิน 700 คำ 3 ส่วน: "
             "ส่วน A บทสรุปผู้บริหารไม่เกิน 150 คำ ที่ซื่อสัตย์ต่อบทย่อ; "
             "ส่วน B รายการ 'จุดที่ขัดกันหรือไม่สอดคล้องข้ามเอกสาร' ระบุชื่อเอกสารทั้งสองฝั่งและค่าที่ต่างกัน พร้อมข้อเสนอว่าจะเลือกอย่างไร (ถ้าไม่พบให้เขียนว่าไม่พบ ห้ามแต่งขึ้น); "
             "ส่วน C ช่องว่างที่ไม่มีเอกสารใดครอบคลุม และสิ่งที่ต้องตรวจสอบกับโลกจริงก่อนใช้. "
             "เกณฑ์ตรวจ: ครบ 3 ส่วน, ไม่มีตัวเลขหรือข้อเท็จจริงใหม่ที่ไม่อยู่ในบทย่อ, จุดขัดกันต้องชี้ได้ว่ามาจากเอกสารไหน, ไม่ต้องสร้างเอกสารใหม่ทั้งฉบับ")
    tid = submit(c, brief, None, f"{name}-editor", None, parse_flow("editor@@auto>reviewer@@auto"), rounds)
    worker(8, 3, drain=True)
    r = c.execute("select status,result,error,used_seat from tasks where id=?", (tid,)).fetchone()
    if not r[1]:
        raise ValueError(f"บรรณาธิการไม่สำเร็จ ({r[0]}): {r[2]}")
    head = [f"# {title}", "", f"> รวมโดยทีม AI (บรรณาธิการ ช่อง {r[3]}, สถานะตรวจ: {r[0]}) — ส่วนบนคือบทสรุป/จุดขัดกัน ส่วนล่างคือต้นฉบับแต่ละชิ้นคำต่อคำ", "", "## บทสรุปและข้อสังเกตของบรรณาธิการ", "", r[1].strip(), ""]
    for fn, txt in parts:
        head += ["", "---", "", f"## ต้นฉบับ: {fn}", "", txt.strip()]
    open(out, "w", encoding="utf-8").write("\n".join(head))
    return r[0], tid, out


def queue_counts(c, job=None):
    q = "select status,count(*) from tasks" + (" where job=?" if job else "") + " group by status"
    return dict(c.execute(q, (job,) if job else ()).fetchall())


def wait_job(c, job, timeout=900):
    t0 = time.time()
    while time.time() - t0 < timeout:
        cnt = queue_counts(c, job)
        if not cnt.get("queued") and not cnt.get("running"):
            print(f"[เสร็จ {time.time() - t0:.0f}s] {cnt}"); return
        time.sleep(2)
    print(f"[หมดเวลา] {queue_counts(c, job)}")


def show_results(c, job=None, status=None, full=None):
    if full:
        r = c.execute("select id,job,used_seat,status,error,result,brief from tasks where id=?", (full,)).fetchone()
        print(f"#{r[0]} [{r[1]}] {r[2]} {r[3]} {r[4] or ''}\n--- brief\n{r[6]}\n--- result\n{r[5]}"); return
    w, a = [], []
    if job: w.append("job=?"); a.append(job)
    if status: w.append("status=?"); a.append(status)
    for i, j, st, seat, err, res, ms, tr in c.execute("select id,job,status,used_seat,error,result,(finished-started),trace from tasks" + (" where " + " and ".join(w) if w else "") + " order by id", a):
        one = (res or "").strip().replace("\n", " ")[:90]
        flow_txt = ""
        if tr:
            flow_txt = " ⟨" + "→".join(f"{x['stage']}({x.get('seat')})" + (f":{x['verdict']}" if x.get('verdict') else "") for x in json.loads(tr)) + "⟩"
        print(f"#{i}\t{st}\t{seat or '-'}\t{(ms or 0):.1f}s\t{('⚠ ' + err + ' | ') if err else ''}{one}{flow_txt}")



def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("add"); p.add_argument("name"); p.add_argument("--base-url", required=True); p.add_argument("--model", required=True)
    p.add_argument("--title", default=""); p.add_argument("--role", default="")
    sp.add_parser("list"); p = sp.add_parser("log"); p.add_argument("n", nargs="?", type=int, default=10)
    p = sp.add_parser("models"); p.add_argument("seat"); p.add_argument("grep", nargs="?", default="")
    p = sp.add_parser("ask"); p.add_argument("seat"); p.add_argument("brief"); p.add_argument("--job")
    p = sp.add_parser("note"); p.add_argument("job"); p.add_argument("text")
    p = sp.add_parser("run"); p.add_argument("brief", nargs="?"); p.add_argument("--seats", required=True); p.add_argument("--mode", default="best-of-n", choices=MODES)
    p.add_argument("--assign", action="append"); p.add_argument("--budget", type=float); p.add_argument("--job")
    p = sp.add_parser("plan"); p.add_argument("action", nargs="?", default="show"); p.add_argument("--n", type=int); p.add_argument("--mode", choices=MODES)
    p = sp.add_parser("connect"); p.add_argument("preset", choices=[q_["id"] for q_ in PRESETS] + [t + "-cli" for t in CLI_TOOLS]); p.add_argument("--model"); p.add_argument("--filter"); p.add_argument("--seat"); p.add_argument("--name")
    sp.add_parser("presets")
    g = sp.add_parser("gateway").add_subparsers(dest="sub", required=True); q = g.add_parser("add"); q.add_argument("name"); q.add_argument("--base-url", required=True); g.add_parser("ls")
    k = sp.add_parser("catalog").add_subparsers(dest="sub", required=True); q = k.add_parser("add"); q.add_argument("name"); q.add_argument("--gateway", required=True); q.add_argument("--model", required=True)
    q.add_argument("--in-cost", type=float); q.add_argument("--out-cost", type=float); k.add_parser("ls")
    q = k.add_parser("import"); q.add_argument("gateway"); q.add_argument("grep", nargs="?", default="")
    q = k.add_parser("test"); q.add_argument("name"); q = k.add_parser("price"); q.add_argument("name"); q.add_argument("--in-cost", type=float); q.add_argument("--out-cost", type=float)
    q = k.add_parser("remove"); q.add_argument("name")
    q = k.add_parser("extra"); q.add_argument("name"); q.add_argument("json", nargs="?"); q.add_argument("--tiers", default="light,standard"); q.add_argument("--clear", action="store_true")
    s = sp.add_parser("seat").add_subparsers(dest="sub", required=True); s.add_parser("ls"); s.add_parser("undo"); q = s.add_parser("add"); q.add_argument("name", nargs="?")
    q = s.add_parser("position"); q.add_argument("seat"); q.add_argument("role")
    q = s.add_parser("title"); q.add_argument("seat"); q.add_argument("text")
    q = s.add_parser("set"); q.add_argument("seat"); q.add_argument("catalog"); q = s.add_parser("clear"); q.add_argument("seat"); q = s.add_parser("remove"); q.add_argument("seat")
    p = sp.add_parser("submit"); p.add_argument("brief"); p.add_argument("--pool"); p.add_argument("--job"); p.add_argument("--check")
    p.add_argument("--flow"); p.add_argument("--rounds", type=int, default=1); p.add_argument("--as", dest="asrole"); p.add_argument("--needs")
    p.add_argument("--tier", default="auto", help="auto|off|light|standard|heavy")
    p = sp.add_parser("batch"); p.add_argument("file"); p.add_argument("--pool"); p.add_argument("--job"); p.add_argument("--check")
    p.add_argument("--flow"); p.add_argument("--rounds", type=int, default=1); p.add_argument("--as", dest="asrole"); p.add_argument("--needs")
    p.add_argument("--tier", default="auto", help="auto|off|light|standard|heavy")
    r_ = sp.add_parser("role").add_subparsers(dest="sub", required=True); r_.add_parser("ls"); q = r_.add_parser("add"); q.add_argument("name"); q.add_argument("--title", required=True)
    q.add_argument("--prompt", required=True); q.add_argument("--kind", default="maker"); q = r_.add_parser("rm"); q.add_argument("name")
    p = sp.add_parser("worker"); p.add_argument("--concurrency", type=int, default=8); p.add_argument("--per-gateway", type=int, default=3); p.add_argument("--keep", action="store_true")
    p = sp.add_parser("wait"); p.add_argument("job", nargs="?"); p.add_argument("--timeout", type=int, default=900)
    p = sp.add_parser("results"); p.add_argument("--job"); p.add_argument("--status"); p.add_argument("--full", type=int)
    sp.add_parser("queue")
    k_ = sp.add_parser("skills").add_subparsers(dest="sub", required=True); q = k_.add_parser("ls"); q.add_argument("--seat"); q = k_.add_parser("set"); q.add_argument("seat"); q.add_argument("skill"); q.add_argument("score", type=float)
    p = sp.add_parser("route"); p.add_argument("skill")
    w = sp.add_parser("web").add_subparsers(dest="sub", required=True); q = w.add_parser("search"); q.add_argument("query"); q.add_argument("--n", type=int, default=6); q.add_argument("--pages", type=int, default=0); q.add_argument("--days", type=int); q.add_argument("--out")
    q = w.add_parser("fetch"); q.add_argument("url")
    p = sp.add_parser("research"); p.add_argument("topic"); p.add_argument("--out", required=True); p.add_argument("--n", type=int, default=6); p.add_argument("--name"); p.add_argument("--mode", choices=["problem", "ideas"], default="problem")
    p = sp.add_parser("merge"); p.add_argument("name"); p.add_argument("files", nargs="+"); p.add_argument("--title", default="เอกสารรวม"); p.add_argument("--out", required=True); p.add_argument("--rounds", type=int, default=1)
    p = sp.add_parser("budget"); p.add_argument("args", nargs="*")
    p = sp.add_parser("spend"); p.add_argument("--days", type=int, default=7)
    p = sp.add_parser("claude-log"); p.add_argument("model"); p.add_argument("tokens", type=int); p.add_argument("--job"); p.add_argument("--decision", type=int)
    p = sp.add_parser("tier"); p.add_argument("brief"); p.add_argument("--check"); p.add_argument("--skill"); p.add_argument("--pool", default="@auto"); p.add_argument("--tier", default="auto")
    p = sp.add_parser("decide"); p.add_argument("brief"); p.add_argument("--check"); p.add_argument("--skill"); p.add_argument("--tools", default="auto", choices=["auto", "yes", "no"])
    p.add_argument("--job"); p.add_argument("--failed", type=int, default=0); p.add_argument("--prev"); p.add_argument("--json", action="store_true")
    p = sp.add_parser("crew"); p.add_argument("brief"); p.add_argument("--check"); p.add_argument("--skill"); p.add_argument("--tier", default="auto", choices=["auto", "light", "standard", "heavy"])
    p.add_argument("--stakes", action="store_true"); p.add_argument("--role"); p.add_argument("--solo", action="store_true", help="ไม่ตั้งผู้ตรวจ"); p.add_argument("--job"); p.add_argument("--run", action="store_true", help="ส่งงานด้วยทีมที่จัดไว้ทันที"); p.add_argument("--json", action="store_true")
    p = sp.add_parser("decide-result"); p.add_argument("id", type=int); p.add_argument("outcome", choices=["pass", "fail"])
    p = sp.add_parser("lanes"); p.add_argument("args", nargs="*")
    p = sp.add_parser("limit"); p.add_argument("n", nargs="?", type=int); p.add_argument("--chars", type=int)
    p = sp.add_parser("race"); p.add_argument("state", nargs="?", choices=("on", "off")); p.add_argument("--n", type=int); p.add_argument("--hedge", type=float)
    p = sp.add_parser("pool"); p.add_argument("action", choices=["set", "ls", "rm"]); p.add_argument("name", nargs="?"); p.add_argument("seats", nargs="*")
    x = ap.parse_args(); c = db()
    key = lambda who: os.environ.get("AI_TEAM_KEY") or getpass.getpass(f"API key ของ {who} (พิมพ์แล้วไม่แสดง): ")
    try:
        if x.cmd == "add":
            host = urlparse(x.base_url).netloc; cat = x.model.split("/")[-1]
            if not c.execute("select 1 from gateways where name=?", (host,)).fetchone() or os.environ.get("AI_TEAM_KEY"):
                c.execute("insert or replace into gateways values(?,?,?)", (host, x.base_url, key(host)))
            c.execute("insert or replace into catalog(name,gateway,model) values(?,?,?)", (cat, host, x.model))
            c.execute("insert or replace into seats(name,title,role,catalog) values(?,?,?,?)", (x.name, x.title or x.name, x.role, cat)); c.commit()
            print(f"บันทึกช่อง {x.name} ← {cat}")
        elif x.cmd == "list" or (x.cmd == "seat" and x.sub == "ls"):
            for n, t, k_, m in c.execute("select s.name,s.title,s.catalog,k.model from seats s left join catalog k on k.name=s.catalog"):
                print(f"{n}\t{t}\t{k_ or '(ว่าง)'}\t{m or ''}")
        elif x.cmd == "presets":
            for q_ in PRESETS: print(f"{q_['id']}\t{q_['title']}\t{q_['base_url']}\t{ENV_KEY(q_['name'])}\t{q_['key_url']}")
        elif x.cmd == "connect" and x.preset.endswith("-cli"):
            tool = x.preset[:-4]; info = CLI_TOOLS[tool]; gw = x.name or x.preset
            if not shutil.which(info["bin"]): sys.exit(f"ไม่พบ {info['bin']} — ติดตั้งก่อน แล้วล็อกอินด้วย: {info['login']}")
            model = x.model or ((codex_models() or ["default"])[0] if tool == "codex" else "default"); cat = f"{tool}-{model}".replace("/", "-")
            print(f"ทดสอบ {info['title']} ...", flush=True)
            try:
                rep = chat_cli(tool, model, "", "ตอบคำเดียวว่า OK", 180)
            except Exception as e:
                sys.exit(f"เรียกไม่ได้: {e}\nลองล็อกอินด้วย: {info['login']}")
            c.execute("insert or replace into gateways values(?,?,?)", (gw, "cli://" + tool, "-"))
            c.execute("insert or replace into catalog(name,gateway,model,status) values(?,?,?,?)", (cat, gw, model, "ok"))
            c.commit(); print(f"ใช้ได้ (ตอบ: {rep[:40]!r}) บันทึกโมเดล {cat}")
            if x.seat: seat_set(c, x.seat, cat); print(f"ใส่ {cat} ลงช่อง {x.seat}")
        elif x.cmd == "connect":
            pr = next(q_ for q_ in PRESETS if q_["id"] == x.preset); gw = x.name or pr["name"]
            k_ = os.environ.get(ENV_KEY(gw)) or os.environ.get("AI_TEAM_KEY") or getpass.getpass(f"API key ของ {pr['title']} (ขอได้ที่ {pr['key_url'] or 'หน้าเว็บผู้ให้บริการ'}) พิมพ์แล้วไม่แสดง: ")
            if not k_.strip(): sys.exit("ไม่มี key — ยกเลิก")
            c.execute("insert or replace into gateways values(?,?,?)", (gw, pr["base_url"], k_.strip())); c.commit()
            print(f"บันทึก gateway {gw} ← {pr['base_url']}")
            try:
                new, kept, tot = import_models(c, gw, pr["filter"] if x.filter is None else x.filter)
            except Exception as e:
                c.execute("delete from gateways where name=? and not exists(select 1 from catalog where gateway=?)", (gw, gw)); c.commit()
                sys.exit(f"เชื่อมต่อไม่ได้ (key ผิดหรือหมดเครดิต?): {str(e)[:160]} — ไม่ได้บันทึก gateway")
            print(f"นำเข้าโมเดล {new} ใหม่ / ตรงตัวกรอง {kept} / ทั้งหมด {tot}")
            names = [r[0] for r in c.execute("select name from catalog where gateway=? order by name", (gw,))]
            for n in names[:15]: print("  ", n)
            if x.seat and names:
                pick = names[0]; seat_set(c, x.seat, pick)
                print(f"ใส่ {pick} ลงช่อง {x.seat}")
            print(f"ต่อไป: python3 team.py catalog test <ชื่อโมเดล>  แล้ว  python3 team.py seat set <ช่อง> <ชื่อโมเดล>")
        elif x.cmd == "gateway":
            if x.sub == "add":
                c.execute("insert or replace into gateways values(?,?,?)", (x.name, x.base_url, key(x.name))); c.commit(); print("บันทึก gateway", x.name)
            else:
                for n, u in c.execute("select name,base_url from gateways"): print(f"{n}\t{u}")
        elif x.cmd == "catalog":
            if x.sub == "add":
                c.execute("insert or replace into catalog(name,gateway,model,cin,cout) values(?,?,?,?,?)", (x.name, x.gateway, x.model, x.in_cost, x.out_cost)); c.commit()
            elif x.sub == "ls":
                for n, g_, m, ci, co, s_ in c.execute("select name,gateway,model,cin,cout,status from catalog"): print(f"{n}\t{g_}\t{m}\tin={ci}\tout={co}\t{s_ or '-'}")
            elif x.sub == "import":
                u, k_ = c.execute("select base_url,api_key from gateways where name=?", (x.gateway,)).fetchone()
                rq = urllib.request.Request(u.rstrip("/") + "/models", headers={"Authorization": f"Bearer {k_}", **UA})
                ids = sorted(m["id"] for m in json.load(urllib.request.urlopen(rq, timeout=60))["data"])
                add = [i for i in ids if x.grep.lower() in i.lower() and not any(w in i.lower() for w in SKIP)]
                for i in add: c.execute("insert or ignore into catalog(name,gateway,model) values(?,?,?)", (i.split("/")[-1], x.gateway, i))
                c.commit(); print(f"นำเข้า {len(add)} โมเดล (ยังไม่ทดสอบ: ใช้ catalog test)")
            elif x.sub == "extra":
                if x.clear:
                    routing.extra_clear(c, x.name); print("ลบพารามิเตอร์พิเศษของ", x.name)
                elif x.json:
                    try:
                        routing.extra_set(c, x.name, x.json, x.tiers)
                    except (ValueError, json.JSONDecodeError) as e:
                        sys.exit(f"ตั้งไม่ได้: {e}")
                    print(f"ตั้ง {x.name}: {x.json} (ใช้เฉพาะรอบแรกของงาน {x.tiers}; ยกระดับ/heavy/เรียกตรงไม่ใช้)")
                else:
                    for n_, b_, t_ in c.execute("select name,body,tiers from catalog_extra order by name"): print(f"{n_}\t{b_}\ttiers={t_}")
            elif x.sub == "test":
                print(x.name, catalog_test(c, x.name))
            elif x.sub == "price":
                c.execute("update catalog set cin=coalesce(?,cin),cout=coalesce(?,cout) where name=?", (x.in_cost, x.out_cost, x.name)); c.commit()
            else:
                c.execute("delete from catalog where name=?", (x.name,)); c.commit()
        elif x.cmd == "seat":
            if x.sub == "title":
                c.execute("update seats set title=? where name=?", (x.text, x.seat)); c.commit(); print(x.seat, "ชื่อตำแหน่ง:", x.text)
            elif x.sub == "position": set_position(c, x.seat, None if x.role == "-" else x.role); print(f"{x.seat} ตำแหน่ง: {x.role}")
            elif x.sub == "set": seat_set(c, x.seat, x.catalog); print(f"{x.seat} ← {x.catalog}")
            elif x.sub == "clear": seat_set(c, x.seat, None)
            elif x.sub == "undo": print("ย้อนช่อง", seat_undo(c))
            elif x.sub == "add":
                if x.name: c.execute("insert into seats(name,title,role,catalog) values(?,?,?,null)", (x.name, x.name, "")); c.commit(); print(x.name)
                else: print(seat_add(c))
            else: c.execute("delete from seats where name=?", (x.seat,)); c.commit()
        elif x.cmd == "plan":
            if x.action == "set":
                if x.n: c.execute("insert or replace into settings values('n',?)", (str(x.n),))
                if x.mode: c.execute("insert or replace into settings values('mode',?)", (x.mode,))
                c.commit()
            n = int(setting(c, "n", 2)); act = [r[0] for r in c.execute("select s.name from seats s join catalog k on k.name=s.catalog")][:n]
            print(f"mode={setting(c, 'mode')} n={n} active={','.join(act)}")
        elif x.cmd == "log":
            for t, n, m, b, bl, j in c.execute("select t,agent,model,brief,blocked,job from audit order by t desc limit ?", (x.n,)):
                print(time.strftime("%H:%M:%S", time.localtime(t)), n, m, bl or "ok", f"[{j}]" if j else "", "|", b[:60].replace("\n", " "))
        elif x.cmd == "models":
            u, k_ = c.execute("select g.base_url,g.api_key from seats s join catalog k on k.name=s.catalog join gateways g on g.name=k.gateway where s.name=?", (x.seat,)).fetchone()
            rq = urllib.request.Request(u.rstrip("/") + "/models", headers={"Authorization": f"Bearer {k_}", **UA})
            print("\n".join(i for i in sorted(m["id"] for m in json.load(urllib.request.urlopen(rq, timeout=60))["data"]) if x.grep.lower() in i.lower()))
        elif x.cmd == "note":
            c.execute("insert into notes values(?,?,?)", (time.time(), x.job, x.text)); c.commit()
        elif x.cmd == "role":
            if x.sub == "ls":
                for n, t_, pr, k_ in c.execute("select name,title,prompt,kind from roles"): print(f"{n}\t{t_}\t[{k_}]\t{pr[:60]}")
            elif x.sub == "add":
                c.execute("insert or replace into roles(name,title,prompt,kind,skill) values(?,?,?,?,?)", (x.name, x.title, x.prompt, x.kind, ROLE_SKILL.get(x.name))); c.commit(); print("บันทึกตำแหน่ง", x.name)
            else:
                c.execute("delete from roles where name=?", (x.name,)); c.commit()
        elif x.cmd == "submit":
            print(submit(c, sys.stdin.read() if x.brief == "-" else x.brief, x.pool, x.job, x.check, parse_flow(x.flow) if x.flow else None, x.rounds if x.flow else 0, x.asrole, x.needs, x.tier))
        elif x.cmd == "batch":
            n = 0
            for line in open(x.file, encoding="utf-8"):
                if not line.strip():
                    continue
                d = json.loads(line)
                fl = d.get("flow") or x.flow
                submit(c, d["brief"], d.get("pool") or x.pool, d.get("job") or x.job, d.get("check") or x.check,
                       parse_flow(fl) if fl else None, d.get("rounds", x.rounds) if fl else 0, d.get("as") or x.asrole, d.get("needs") or x.needs, d.get("tier") or x.tier); n += 1
            print(f"ส่งเข้าคิว {n} งาน")
        elif x.cmd == "research":
            import researchteam, researchpf
            stt, nm, o = researchpf.run(x.topic, x.out, x.name) if x.mode == "problem" else researchteam.run(x.topic, x.out, x.n, x.name); print(f"ทีม Research เสร็จ ({nm}, ตรวจ: {stt}) → {o}")
        elif x.cmd == "merge":
            stt, tid, o = merge_docs(c, x.name, x.files, x.title, x.out, x.rounds); print(f"รวมเสร็จ (งาน #{tid}, ตรวจ: {stt}) → {o}")
        elif x.cmd == "web":
            import webtools
            if x.sub == "search":
                txt = webtools.fact_pack(x.query, x.n, x.pages, recency_days=x.days)
                if x.out:
                    open(x.out, "w", encoding="utf-8").write(txt); print(f"บันทึก fact pack → {x.out} ({len(txt)} ตัวอักษร)")
                else:
                    print(txt)
            else:
                for r in webtools.fetch([x.url], 12000)[0]:
                    print(f"# {r['title']}\n{r['url']}\n\n{r['text']}")
        elif x.cmd == "worker":
            worker(x.concurrency, x.per_gateway, drain=not x.keep)
        elif x.cmd == "wait":
            wait_job(c, x.job, x.timeout)
        elif x.cmd == "results":
            show_results(c, x.job, x.status, x.full)
        elif x.cmd == "skills":
            if x.sub == "set":
                c.execute("insert into seat_skills(seat,skill,score,n,note) values(?,?,?,0,'ตั้งเอง') on conflict(seat,skill) do update set score=?,note='ตั้งเอง'", (x.seat, x.skill, x.score, x.score)); c.commit()
            for se, sk, sc, n_, nt in (() if x.sub == "set" else c.execute("select seat,skill,score,n,note from seat_skills" + (" where seat=?" if x.sub == "ls" and x.seat else "") + " order by skill,score desc", (x.seat,) if x.sub == "ls" and x.seat else ())):
                print(f"{sk}\t{se}\t{sc:.2f}\tงานจริง {n_} ครั้ง\t{nt}")
        elif x.cmd == "route":
            print(f"ลำดับที่ระบบจะเลือกสำหรับ '{x.skill}':", " > ".join(f"{se} ({skill_score(c, se, x.skill):.2f})" for se in auto_pool(c, x.skill, 0.0)))
        elif x.cmd == "crew":
            import crew
            cr = crew.assemble(c, x.brief, x.check, x.skill, None if x.tier == "auto" else x.tier, True if x.stakes else None, x.role, 1 if x.solo else 2)
            if x.json:
                print(json.dumps(cr, ensure_ascii=False, indent=1))
            else:
                print(f"ระดับงาน: {cr['tier']} ({cr.get('tier_why', '')}) · รูปแบบทีม: {cr['mode']}" + (f" · แก้ได้ {cr['rounds']} รอบ" if cr["rounds"] else ""))
                for m in cr["members"]:
                    print(f"  {m['role']:<9} {m['seat']:<8} แรง {m['strength']:.2f} — {m['why']}")
                print(f"  ผู้ชี้ขาดสุดท้าย: {cr['final']}" + (" · Head ต้องอ่านตรวจก่อนใช้" if cr["head_review"] else ""))
                for n_ in cr["notes"]:
                    print("  •", n_)
                print("  สั่งงาน:", cr["how"])
            if x.run:
                if not cr["members"]:
                    sys.exit("ไม่มีช่องให้จัดทีม")
                fl = parse_flow(cr["flow"]) if cr["flow"] else None
                pool_ = None if fl else ",".join([cr["members"][0]["seat"]] + cr["fallback"])
                tid = submit(c, x.brief, pool_, x.job, x.check, fl, cr["rounds"], None if fl else (cr["members"][0]["role"] if cr["members"][0]["role"] != "maker" else None), x.skill, cr["tier"])
                print(f"ส่งงาน #{tid} ด้วยทีมนี้แล้ว (รัน: team.py worker)")
        elif x.cmd == "budget":
            print("\n".join(routing.budget_cmd(c, x.args)))
        elif x.cmd == "spend":
            print("\n".join(routing.token_report(c, x.days) + [""] + routing.spend_report(c, x.days)))
        elif x.cmd == "claude-log":
            print(routing.claude_log(c, x.model, x.tokens, x.job, x.decision))
        elif x.cmd == "tier":  # ดูผลการจัดระดับ+ลำดับช่องก่อนส่งงานจริง (ไม่เรียกโมเดล)
            sk = x.skill
            t_, why_ = routing.classify(sys.stdin.read() if x.brief == "-" else x.brief, x.check, sk, x.tier if x.tier in routing.TIERS else None)
            print(f"ระดับงาน: {t_} ({why_})")
            pl_ = expand_pool(c, x.pool.split(","), sk)
            sc_ = lambda y: skill_score(c, y, sk) if sk else quality(c, y)
            for i_, se in enumerate(routing.rank(c, pl_, t_, sc_, lambda y: avg_ms(c, y)), 1):
                uc_ = routing.unit_cost(c, se)
                print(f"  {i_}. {se}  คะแนน {sc_(se):.2f}  ราคา {'ไม่ทราบ' if uc_ is None else ('ฟรี/CLI' if uc_ == 0 else f'${uc_}/1M')}{'  (กำลังพัก)' if routing.cooling(c, se) else ''}")
        elif x.cmd == "decide":  # Claude (subagent) หรือทีมฟรี? ดู routing.decide — ไม่เรียกโมเดล
            ts_ = routing.healthy(c, expand_pool(c, ["@auto"], None)) if (routing.get(c, "exec:free_pool") == "@auto") else expand_pool(c, [routing.get(c, "exec:free_pool")], None)
            d_ = routing.decide(c, sys.stdin.read() if x.brief == "-" else x.brief, x.check, x.skill, x.tools, x.job, x.failed, x.prev, ts_)
            if x.json:
                print(json.dumps(d_, ensure_ascii=False))
            else:
                print(f"#{d_['id']} → {d_['executor']}" + (f" ({d_['how']})" if d_.get("how") else "") + f"\n  เลน {d_['lane']}" + (f" · ระดับ {d_['tier']}" if d_["executor"] == "team" else "") + f" · ต้องใช้เครื่องมือ {'ใช่' if d_['needs_tools'] else 'ไม่'} · เสี่ยงสูง {'ใช่' if d_['stakes'] else 'ไม่'}")
                for w_ in d_["reason"]: print("  -", w_)
                print(f"  รายงานผลภายหลัง: team.py decide-result {d_['id']} pass|fail")
        elif x.cmd == "decide-result":
            routing.set_result(c, x.id, x.outcome); print("บันทึกแล้ว")
        elif x.cmd == "lanes":
            print("\n".join(routing.lanes_cmd(c, x.args)))
        elif x.cmd == "queue":
            print(queue_counts(c))
        elif x.cmd == "race":
            if x.state == "on":
                c.execute("insert or replace into settings values('race_n',?)", (str(x.n or 2),))
            elif x.state == "off":
                c.execute("insert or replace into settings values('race_n','1')")
            elif x.n:
                c.execute("insert or replace into settings values('race_n',?)", (str(x.n),))
            if x.hedge is not None:
                c.execute("insert or replace into settings values('race_hedge_s',?)", (str(x.hedge),))
            c.commit()
            rn = int(setting(c, "race_n", 1))
            print(f"โหมดแข่งกัน: {'เปิด' if rn >= 2 else 'ปิด'} (ส่งให้ {max(rn, 1)} ช่อง, ช่องถัดไปเริ่มเมื่อช้ากว่า {setting(c, 'race_hedge_s', 6)} วินาทีหรือตัวก่อนล้ม, ใช้คำตอบแรกที่ใช้ได้)")
        elif x.cmd == "limit":
            if x.n:
                c.execute("insert or replace into settings values('max_calls_per_hour',?)", (str(x.n),)); c.commit()
            if x.chars:
                c.execute("insert or replace into settings values('max_chars',?)", (str(x.chars),)); c.commit()
            print("เพดานเรียกโมเดล/ชั่วโมง =", setting(c, "max_calls_per_hour", MAX_CALLS_PER_HOUR), "| ความยาว brief สูงสุด (ตัวอักษร) =", setting(c, "max_chars", MAX_CHARS))
        elif x.cmd == "pool":
            if x.action == "set":
                for sn in x.seats:
                    if not c.execute("select 1 from seats where name=?", (sn,)).fetchone():
                        raise ValueError(f"ไม่พบช่อง '{sn}'")
                c.execute("insert or replace into settings values(?,?)", ("pool:" + x.name, ",".join(x.seats))); c.commit(); print(f"@{x.name} = {','.join(x.seats)}")
            elif x.action == "rm":
                c.execute("delete from settings where k=?", ("pool:" + x.name,)); c.commit()
            else:
                for k_, v_ in c.execute("select k,v from settings where k like 'pool:%'"): print(f"@{k_[5:]}\t{v_}")
        elif x.cmd == "run":
            run(c, x)
        else:
            ok, text = call(c, x.seat, x.brief, x.job)
            print(text) if ok else sys.exit(text)
    except (ValueError, TypeError) as e:
        sys.exit(f"[ERROR] {e}")


if __name__ == "__main__":
    main()
