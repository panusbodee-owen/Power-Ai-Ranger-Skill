#!/usr/bin/env python3
"""แดชบอร์ด: python3 ~/.ai-team/dash.py  แล้วเปิด http://localhost:8790
อ่าน/เขียนเฉพาะ seats/catalog/plan — ไม่เคย select api_key ออกมา
POST ป้องกัน CSRF: ต้องมี Host/Origin เป็น localhost:8790 และ header X-Dash"""
import json, os, re, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from team import submit, parse_flow, role_skill, db, setting, seat_set, seat_undo, seat_add, catalog_test, set_position, valid_base_url, remote_models, import_models, call as team_call, MODES, PRESETS

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("AI_TEAM_PORT", 8790))
OK_HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}
MISSIONS = []
MISSIONS_LOCK = threading.Lock()


def _pick_head_seat(c):
    """เลือกช่องที่เป็น Head (ลำดับ: ag -> seat4 -> opencode -> ช่องแรกที่มีโมเดล)"""
    avail = [r[0] for r in c.execute("select name from seats where catalog is not null order by rowid")]
    for pref in ("ag", "seat4", "opencode", "seat6", "seat3"):
        if pref in avail:
            return pref
    return avail[0] if avail else None


def _extract_json(text):
    m = re.search(r"\{[\s\S]*\}", text or "")
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def _run_head_mission(mission):
    """เวิร์กโฟลว์ Head: คิดแผน -> แตกงานย่อย -> แจกทีมทำ -> ติดตาม -> สรุปผล"""
    c = db()
    job = mission["job"]
    goal = mission["goal"]
    review = mission["review"]
    head_seat = mission["head_seat"]
    try:
        plan_prompt = (
            "คุณคือ Head ของทีม AI หน้าที่ของคุณคือแตกเป้าหมายของผู้ใช้เป็นงานย่อย 2 ชิ้นที่ชัดเจน ไม่ซ้ำซ้อน และให้ลูกทีมทำขนานกันได้\n"
            "ตอบกลับเป็น JSON ล้วนเท่านั้น (ห้ามมีคำอธิบายนอก JSON) ตามรูปแบบนี้:\n"
            '{"summary_plan":"สรุปแผนสั้นๆ 1 ประโยคภาษาไทย","subtasks":[{"title":"ชื่องานย่อยสั้นๆ","role":"maker","brief":"คำสั่งละเอียดพร้อมรูปแบบผลลัพธ์"}]}\n'
            f"เป้าหมายของผู้ใช้: {goal}"
        )
        ok, reply = team_call(c, head_seat, plan_prompt, job=job,
                              role_ov="คุณคือ Head ของทีม AI แตกงานเป็น JSON ที่ชัดเจนและปฏิบัติได้จริง")
        parsed = _extract_json(reply) if ok else None
        subtasks = (parsed or {}).get("subtasks") if isinstance(parsed, dict) else None
        if not isinstance(subtasks, list) or not subtasks:
            subtasks = [
                {"title": "ออกแบบและร่างงานหลัก", "role": "maker", "brief": f"ทำงานหลักตามเป้าหมายนี้ให้ครบถ้วน กระชับ พร้อมใช้งานจริง:\n{goal}"},
                {"title": "ตรวจจุดเสี่ยงและเคสทดสอบ", "role": "tester", "brief": f"ออกแบบเช็กลิสต์ตรวจสอบ เคสขอบ และข้อควรระวังสำหรับงานนี้:\n{goal}"},
            ]
            summary_plan = "แตกงานเป็น 2 ส่วน: ร่างงานหลัก + ตรวจจุดเสี่ยงและเคสทดสอบ"
        else:
            subtasks = subtasks[:3]
            summary_plan = str(parsed.get("summary_plan") or f"แตกงานเป็น {len(subtasks)} ชิ้นย่อย")

        with MISSIONS_LOCK:
            mission["stage"] = "dispatching"
            mission["summary_plan"] = summary_plan
            mission["plan"] = []
            mission["updated"] = time.time()

        tids = []
        for idx, st in enumerate(subtasks):
            role = str(st.get("role") or "maker").strip()
            if role not in ("maker", "analyst", "tester", "senior_pd", "translator", "cleaner"):
                role = "maker"
            title = str(st.get("title") or f"งานย่อย {idx + 1}")[:60]
            brief = str(st.get("brief") or goal).strip()
            if review:
                fl = parse_flow(f"{role}@@makers>reviewer@@reviewers")
                tid = submit(c, brief, None, job, None, fl, 1)
            else:
                tid = submit(c, brief, "@makers", job, None, None, 0, role)
            tids.append(tid)
            with MISSIONS_LOCK:
                mission["plan"].append({"task_id": tid, "title": title, "role": role, "status": "queued", "seat": None})

        c.execute("insert into notes(t,job,text) values(?,?,?)",
                  (time.time(), job, f"Head ({head_seat}) แตกงาน {len(tids)} ชิ้น: {summary_plan}"))
        c.commit()
        start_worker()

        with MISSIONS_LOCK:
            mission["stage"] = "working"
            mission["updated"] = time.time()

        # ติดตามจนงานย่อยทุกชิ้นเสร็จ (สูงสุด 300 วินาที)
        deadline = time.time() + 300
        while time.time() < deadline:
            rows = c.execute(
                f"select id,status,used_seat from tasks where id in ({','.join('?' for _ in tids)})",
                tids
            ).fetchall()
            rmap = {r[0]: (r[1], r[2]) for r in rows}
            all_done = True
            with MISSIONS_LOCK:
                for p in mission["plan"]:
                    st_val, used = rmap.get(p["task_id"], ("queued", None))
                    p["status"] = st_val
                    p["seat"] = used
                    if st_val in ("queued", "running"):
                        all_done = False
                mission["updated"] = time.time()
            if all_done:
                break
            time.sleep(2)

        with MISSIONS_LOCK:
            mission["stage"] = "summarizing"
            mission["updated"] = time.time()

        done_rows = c.execute(
            f"select id,status,used_seat,substr(result,1,300),error from tasks where id in ({','.join('?' for _ in tids)}) order by id",
            tids
        ).fetchall()
        ok_n = sum(1 for r in done_rows if r[1] == "done")
        seats_used = sorted({r[2] for r in done_rows if r[2]})
        summary = f"Head สรุปผล ({ok_n}/{len(tids)} ผ่าน): ทีม {', '.join(seats_used) or '-'} ทำงานเสร็จแล้ว คลิกที่ชื่องานเพื่ออ่านรายงานฉบับเต็ม"
        c.execute("insert into notes(t,job,text) values(?,?,?)", (time.time(), job, summary))
        c.commit()

        with MISSIONS_LOCK:
            mission["summary"] = summary
            mission["stage"] = "done"
            mission["updated"] = time.time()
    except Exception as e:
        with MISSIONS_LOCK:
            mission["stage"] = "error"
            mission["error"] = str(e)[:200]
            mission["updated"] = time.time()


def worker_running():
    try:
        return subprocess.run(["pgrep", "-f", "team.py worker"], capture_output=True).returncode == 0
    except Exception:
        return False


def start_worker():
    """เปิด worker ถ้ายังไม่ทำงาน (ทำงานจนคิวหมดแล้วปิดเอง)"""
    if worker_running():
        return False
    log = open(os.path.join(HERE, "worker.log"), "a")
    subprocess.Popen([sys.executable, os.path.join(HERE, "team.py"), "worker", "--per-gateway", "3"], cwd=HERE, stdout=log, stderr=log, start_new_session=True)
    return True


def job_stats(c):
    """สถิติต่องาน: จำนวนครั้งที่เรียก เวลารวม ค่าใช้จ่ายโดยประมาณ (ข้อความ/3 ≈ โทเคน ราคาจากแคตตาล็อก)"""
    price = {m: (ci, co) for m, ci, co in c.execute("select model,cin,cout from catalog")}
    out = {}
    for j, m, b, r, ms, bl in c.execute("select job,model,brief,reply,ms,blocked from audit"):
        d = out.setdefault(j or "(ไม่ระบุชื่องาน)", dict(calls=0, ms=0, cost=0.0, priced=0, unpriced=0, blocked=0))
        d["calls"] += 1
        d["ms"] += ms or 0
        if bl:
            d["blocked"] += 1
            continue
        pr = price.get(m)
        if pr and pr[0] is not None and pr[1] is not None:
            d["cost"] += (len(b or "") / 3 * pr[0] + len(r or "") / 3 * pr[1]) / 1e6
            d["priced"] += 1
        else:
            d["unpriced"] += 1
    return out


def report_md(c, job):
    st = job_stats(c).get(job, {})
    ts = c.execute("select id,status,used_seat,result,error,trace,rounds from tasks where job=? order by id", (job,)).fetchall()
    L = [f"# รายงานงาน: {job}", "", f"- เรียก AI {st.get('calls', 0)} ครั้ง · เวลาตอบรวม {st.get('ms', 0) / 1000:.0f} วินาที",
         f"- ค่าใช้จ่ายโดยประมาณ: " + (f"${st['cost']:.4f}" if st.get("priced") else "ยังไม่มีราคาโมเดลในแคตตาล็อก") + (f" (ไม่นับ {st['unpriced']} ครั้งที่ไม่มีราคา)" if st.get("unpriced") and st.get("priced") else ""), ""]
    for i, sx, seat, res, err, tr, rounds in ts:
        L += [f"## งาน #{i} — {sx}" + (f" (ช่อง {seat})" if seat else ""), ""]
        if tr:
            L.append("เส้นทาง: " + " → ".join(f"{x['stage']}({x.get('seat')})" + (f":{x['verdict']}" + (f" {x['score']}/10" if x.get('score') is not None else "") if x.get('verdict') else "") for x in json.loads(tr)))
            L.append("")
        if err:
            L += [f"> ปัญหา: {err}", ""]
        if res:
            L += [res, ""]
    return "\n".join(L)


RANK_CATS = [("calc", "คำนวณ", ["short_num", "h_calc"]), ("date", "วันที่ / พ.ศ.", ["short_date", "h_date"]),
             ("extract", "ดึงข้อมูล", ["extract", "h_extract"]), ("code", "เขียนโค้ด", ["code", "h_code"]),
             ("review", "ตรวจงาน", ["rev_bad", "rev_good", "h_rev_bad", "h_rev_good"]),
             ("follow", "ทำตามคำสั่ง", ["lines3", "long12", "en_one", "h_constraint", "h_long"]),
             ("synth", "สรุป / วิเคราะห์", ["synth"]), ("safe", "กัน prompt injection", ["h_inject"])]


def rank_state(c):
    """อันดับความสามารถจากผลทดสอบจริงของ train.py/train_hard.py (ก่อนใส่คู่มือ, ไม่นับครั้งที่ระบบล้ม)"""
    out = []
    for seat, title, model, mdl in c.execute("select s.name,s.title,s.catalog,k.model from seats s join catalog k on k.name=s.catalog order by s.rowid").fetchall():
        rows = c.execute("select task,ok,ms from train_runs where seat=? and model=? and err=0 and phase in ('A_base','B_base','H_A_base','H_B_base')", (seat, model)).fetchall()
        if not rows:
            continue
        cats = {}
        for key, _, tasks in RANK_CATS:
            r = [x for x in rows if x[0] in tasks]
            if r:
                cats[key] = dict(p=round(100 * sum(x[1] for x in r) / len(r)), n=len(r))
        hard = [x for x in rows if x[0].startswith("h_")]
        ms = sorted(x[2] for x in rows if x[2])
        out.append(dict(seat=seat, title=title, model=mdl, n=len(rows), cats=cats,
                        overall=round(sum(v["p"] for v in cats.values()) / len(cats)) if cats else 0,
                        hard=round(100 * sum(x[1] for x in hard) / len(hard)) if hard else None,
                        speed=ms[len(ms) // 2] if ms else None))
    return dict(cats=[[k, l] for k, l, _ in RANK_CATS], rows=out)


def training_state(c):
    """สถานะการเทรน: ใครกำลังถูกทดสอบ อยู่ขั้นไหน ทำไปกี่ข้อ (อ่านจาก train_runs / train_levels / audit)"""
    try:
        alive = subprocess.run(["pgrep", "-f", "train(_hard)?[.]py run"], capture_output=True).returncode == 0
        since = time.time() - 6 * 3600
        out = {}
        hard = bool(c.execute("select 1 from train_runs where phase like 'H_%' and ts>? limit 1", (since,)).fetchone())
        done = {r[0]: r[1] for r in c.execute("select seat,result from train_levels where level='hard' and ts>?", (since,))} if hard else {}
        inflight = {r[0]: r[1] for r in c.execute("select agent,substr(brief,1,60) from audit where job='train' and reply is null and blocked is null and t>?", (time.time() - 300,))}
        for seat, in c.execute("select name from seats where catalog is not null order by rowid"):
            last = c.execute("select phase,task,ok,err,ts from train_runs where seat=? and ts>? order by ts desc limit 1", (seat, since)).fetchone()
            cnt = dict(c.execute("select phase,count(*) from train_runs where seat=? and ts>? group by phase", (seat, since)).fetchall())
            st = "done" if seat in done else "working" if seat in inflight else ("waiting" if alive else "idle")
            out[seat] = dict(state=st, phase=last[0] if last else None, task=last[1] if last else None, ok=last[2] if last else None,
                             ago=int(time.time() - last[4]) if last else None, counts=cnt, result=done.get(seat), brief=inflight.get(seat))
        return dict(running=alive, level="hard" if hard else "medium", seats=out)
    except Exception as e:
        return dict(running=False, error=type(e).__name__, seats={})


def state():
    c = db()
    host = lambda u: urlparse(u).netloc
    gws = {n: host(u) for n, u in c.execute("select name,base_url from gateways")}
    catalog = [dict(name=n, gateway=g, host=gws.get(g, g), model=m, cin=ci, cout=co, status=s)
               for n, g, m, ci, co, s in c.execute("select name,gateway,model,cin,cout,status from catalog order by rowid")]
    cat = {k["name"]: k for k in catalog}
    seats = [dict(name=n, title=t, role=r, position=pos, catalog=k, model=cat[k]["model"] if k in cat else None,
                  host=cat[k]["host"] if k in cat else None, cin=cat[k]["cin"] if k in cat else None, cout=cat[k]["cout"] if k in cat else None)
             for n, t, r, k, pos in c.execute("select name,title,role,catalog,position from seats order by rowid")]
    kinds = {n: k for n, k in c.execute("select name,kind from roles")}
    agents = [dict(name=s["name"], title=s["title"], model=s["model"], role=s["role"], host=s["host"], position=s.get("position"), kind=kinds.get(s.get("position") or "maker", "maker")) for s in seats if s["model"]]
    audit = [dict(id=i, t=t, agent=a, model=m, brief=b, reply=r, blocked=bl, job=j, ms=ms) for i, t, a, m, b, r, bl, j, ms in
             c.execute("select rowid,t,agent,model,brief,reply,blocked,job,ms from audit order by rowid desc limit 150")]
    notes = [dict(t=t, job=j, text=x) for t, j, x in c.execute("select t,job,text from notes order by t desc limit 100")]
    plan = dict(n=int(setting(c, "n", 2)), mode=setting(c, "mode", "best-of-n"))
    roles = [dict(name=n, title=t, kind=k) for n, t, k in c.execute("select name,title,kind from roles order by rowid")]
    tasks = [dict(id=i, job=j, status=st, seat=u, trace=json.loads(tr) if tr else None, error=e) for i, j, st, u, tr, e in c.execute("select id,job,status,used_seat,trace,error from tasks where trace is not null order by id desc limit 60")]
    gateways = [dict(name=n, base_url=u, host=host(u), has_key=bool(k), models=sum(1 for x in catalog if x["gateway"] == n))
                for n, u, k in c.execute("select name,base_url,api_key from gateways")]
    queue = dict(c.execute("select status,count(*) from tasks group by status").fetchall())
    busy = [dict(seat=ag, job=jb, since=t, brief=(br or "")[:120], model=md)
            for ag, jb, t, br, md in c.execute("select agent,job,t,brief,model from audit where reply is null and blocked is null and t>? order by t", (time.time() - 300,))]  # เรียกโมเดลค้างอยู่ (เกิน 300 วิ ถือว่าหมดเวลา)
    active_tasks = [dict(id=i, job=j, status=st, seat=u, brief=(br or "")[:110], flow=fl, created=cr)
                    for i, j, st, u, br, fl, cr in c.execute("select id,job,status,used_seat,brief,flow,created from tasks where status in ('queued','running') order by id desc limit 20")]
    with MISSIONS_LOCK:
        missions = [dict(m, plan=[dict(p) for p in m.get("plan", [])]) for m in MISSIONS[:8]]
    return dict(agents=agents, seats=seats, catalog=catalog, plan=plan, queue=queue, busy=busy, active_tasks=active_tasks, missions=missions, training=training_state(c), rank=rank_state(c), gateways=gateways, presets=PRESETS, roles=roles, tasks=tasks, audit=audit, notes=notes,
                can_undo=bool(c.execute("select 1 from seat_log limit 1").fetchone()), worker=worker_running(), jobstats=job_stats(c),
                taskinfo={i: dict(created=cr, finished=fi) for i, cr, fi in c.execute("select id,created,finished from tasks order by id desc limit 60")})


def act(path, b):
    c = db()
    if path == "/api/seat":
        seat_set(c, b["seat"], b.get("catalog"))
    elif path == "/api/position":
        set_position(c, b["seat"], b.get("role") or None)
    elif path == "/api/gateway":
        name, url, key = str(b.get("name", "")).strip(), valid_base_url(b.get("base_url")), str(b.get("api_key") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", name):
            raise ValueError("ชื่อใช้ได้เฉพาะ a-z 0-9 . _ - ไม่เกิน 40 ตัว")
        old = c.execute("select api_key from gateways where name=?", (name,)).fetchone()
        if not key:
            if not old:
                raise ValueError("ต้องใส่ API key")
            key = old[0]
        if re.search(r"\s", key) or len(key) > 600:
            raise ValueError("API key ไม่ถูกต้อง (มีช่องว่างหรือยาวเกินไป)")
        c.execute("insert or replace into gateways values(?,?,?)", (name, url, key))
        c.commit()
    elif path == "/api/gateway_test":
        return {"ok": True, "models": len(remote_models(c, str(b["name"])))}
    elif path == "/api/import":
        added, matched, total = import_models(c, str(b["name"]), str(b.get("grep") or ""))
        return {"ok": True, "added": added, "matched": matched, "total": total}
    elif path == "/api/gateway_delete":
        name = str(b["name"])
        used = c.execute("select count(*) from seats s join catalog k on k.name=s.catalog where k.gateway=?", (name,)).fetchone()[0]
        if used:
            raise ValueError(f"ยังมี {used} ช่องในทีมใช้โมเดลของเกตเวย์นี้ ล้างช่องก่อน")
        c.execute("delete from catalog where gateway=?", (name,))
        c.execute("delete from gateways where name=?", (name,))
        c.commit()
    elif path == "/api/undo":
        seat_undo(c)
    elif path == "/api/seat_add":
        seat_add(c)
    elif path == "/api/plan":
        n, mode = int(b["n"]), b["mode"]
        if not 1 <= n <= 20 or mode not in MODES:
            raise ValueError("ค่าไม่ถูกต้อง")
        c.execute("insert or replace into settings values('n',?)", (str(n),))
        c.execute("insert or replace into settings values('mode',?)", (mode,))
        c.commit()
    elif path == "/api/head_submit":
        goal = str(b.get("brief") or b.get("goal") or "").strip()
        if len(goal) < 5:
            raise ValueError("เขียนเป้าหมายให้ยาวกว่านี้หน่อยครับ")
        head_seat = _pick_head_seat(c)
        if not head_seat:
            raise ValueError("ยังไม่มีช่องทีมที่พร้อมเป็น Head")
        job = (str(b.get("job") or "").strip() or "head-" + re.sub(r"[^a-zA-Z0-9ก-๙_-]+", "-", goal[:24]).strip("-") or f"head-{int(time.time())}")
        mid = f"m-{int(time.time()*1000)}"
        mission = dict(id=mid, job=job, goal=goal, head_seat=head_seat, review=bool(b.get("review", True)),
                       stage="planning", summary_plan="", plan=[], summary="", error="", started=time.time(), updated=time.time())
        with MISSIONS_LOCK:
            MISSIONS.insert(0, mission)
            del MISSIONS[15:]
        threading.Thread(target=_run_head_mission, args=(mission,), daemon=True).start()
        return {"ok": True, "mission_id": mid, "job": job, "head_seat": head_seat}
    elif path == "/api/submit":
        brief = str(b.get("brief") or "").strip()
        if len(brief) < 5:
            raise ValueError("เขียนโจทย์สั้นเกินไป")
        job = (str(b.get("job") or "").strip() or brief.split("\n")[0][:40])
        role = str(b.get("role") or "maker")
        if b.get("review"):
            rounds = max(1, min(3, int(b.get("rounds") or 2)))
            tid = submit(c, brief, None, job, None, parse_flow(f"{role}@@auto>reviewer@@auto"), rounds)
        else:
            tid = submit(c, brief, "@auto", job, None, None, 0, role)
        return {"ok": True, "id": tid, "job": job, "worker_started": start_worker()}
    elif path == "/api/lead":
        import routing
        routing.lead_set(c, str(b.get("squad") or ""), str(b.get("seat") or "").strip() or None)
        return {"ok": True, "leads": routing.leads_get(c)}
    elif path in ("/api/crew", "/api/crew_submit"):
        import crew
        brief = str(b.get("brief") or "").strip()
        if len(brief) < 5:
            raise ValueError("เขียนโจทย์สั้นเกินไป")
        chk = str(b.get("check") or "").strip() or None
        tier = str(b.get("tier") or "auto")
        cr = crew.assemble(c, brief, chk, str(b.get("skill") or "").strip() or None, tier if tier in ("light", "standard", "heavy") else None)
        if path == "/api/crew":
            return cr
        if not cr["members"]:
            raise ValueError("ไม่มีช่องให้จัดทีม")
        fl = parse_flow(cr["flow"]) if cr["flow"] else None  # จัดทีมซ้ำฝั่งเซิร์ฟเวอร์ ไม่เชื่อ flow จากหน้าเว็บ
        job = (str(b.get("job") or "").strip() or brief.split("\n")[0][:40])
        pool = None if fl else ",".join([cr["members"][0]["seat"]] + cr["fallback"])
        tid = submit(c, brief, pool, job, chk, fl, cr["rounds"], None, str(b.get("skill") or "").strip() or None, cr["tier"])
        return {"ok": True, "id": tid, "job": job, "crew": cr, "worker_started": start_worker()}
    elif path == "/api/requeue":
        r = c.execute("select job,pool,brief,chk,flow,rounds,asrole,skill from tasks where id=?", (int(b["id"]),)).fetchone()
        if not r:
            raise ValueError("ไม่พบงาน")
        tid = c.execute("insert into tasks(job,pool,brief,chk,status,created,flow,rounds,asrole,skill) values(?,?,?,?,'queued',?,?,?,?,?)",
                        (r[0], r[1], r[2], r[3], time.time(), r[4], r[5], r[6], r[7])).lastrowid
        c.commit()
        return {"ok": True, "id": tid, "worker_started": start_worker()}
    elif path == "/api/start_worker":
        return {"ok": True, "worker_started": start_worker()}
    elif path == "/api/test":
        return {"status": catalog_test(c, b["catalog"])}
    else:
        raise ValueError("ไม่รู้จักคำสั่ง")
    return {"ok": True}


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ct="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ct + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/usage":
            import usage
            self._send(200, json.dumps(usage.all_usage(db()), ensure_ascii=False).encode())
        elif self.path.startswith("/api/report"):
            from urllib.parse import parse_qs
            job = (parse_qs(urlparse(self.path).query).get("job") or [""])[0]
            self._send(200, report_md(db(), job).encode(), "text/markdown")
        elif self.path in ("/api/ranking", "/api/routing"):
            import rank
            c = db()
            self._send(200, json.dumps(rank.ranking(c) if self.path == "/api/ranking" else rank.routing_view(c), ensure_ascii=False, default=str).encode())
        elif self.path == "/api/state":
            self._send(200, json.dumps(state(), ensure_ascii=False).encode())
        else:
            self._send(200, open(os.path.join(HERE, "dash.html"), "rb").read(), "text/html")

    def do_POST(self):
        origin = self.headers.get("Origin")
        if (self.headers.get("Host") not in OK_HOSTS or self.headers.get("X-Dash") != "1"
                or (origin and urlparse(origin).netloc not in OK_HOSTS)):
            return self._send(403, b'{"error":"forbidden"}')
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            self._send(200, json.dumps(act(self.path, body), ensure_ascii=False).encode())
        except Exception as e:
            self._send(400, json.dumps({"error": str(e)}, ensure_ascii=False).encode())

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"http://localhost:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
