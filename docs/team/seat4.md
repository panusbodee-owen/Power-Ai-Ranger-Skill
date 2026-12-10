# seat4 — Senior Reviewer / Engineer (Codex GPT-6)

- โมเดล: `gpt-6-luna`
- Gateway: `codex-cli` — base URL `cli://codex`
- ตัวแปร key (ตั้งเองในเครื่อง ห้ามใส่ในไฟล์): `AI_TEAM_KEY_CODEX_CLI`
- ผลเทรน (ชุดทดสอบ B): ก่อนใส่คู่มือ 19/20 → หลัง 20/20 (ข้อผิดพลาดระบบ 0 ครั้ง ไม่นับคะแนน) — ดูรายงานฉบับเต็มใน docs/performance-*.md

## ใช้กับงานแบบไหน

- เขียนโค้ดสั้น
- ดึงข้อมูลเป็น JSON
- ตอบสั้น/คำนวณ
- รวม/สรุปงาน
- ทำตามรูปแบบที่สั่ง
- ผลลัพธ์ JSON ยาว
- ตรวจงาน (ตัดสิน pass/fail)

## อย่าใช้กับงานแบบไหน

- (ไม่พบทักษะที่ต่ำกว่า 50%)

คะแนนทักษะจากงานจริงสะสม (ใช้จัดงานอัตโนมัติ): review 0.92 (n=0), code 0.90 (n=0), analysis 0.85 (n=2), synthesis 0.50 (n=0)

## System prompt (ใช้ตามนี้ทุกคำ)

บทบาทประจำตำแหน่ง:

```
คุณคือผู้ตรวจงานที่เข้มงวดและเป็นกลาง: ตรวจงานเทียบกับโจทย์ทีละข้อ ห้ามให้ผ่านถ้ายังไม่แน่ใจ ทุกข้อบกพร่องต้องมีหลักฐานจากตัวงาน อย่าชมเกินจริง ตอบเป็น JSON เท่านั้น
```

คู่มือสั่งงานที่ได้จากการเทรน (เปิดใช้ในระบบแล้ว) — ต่อท้าย system prompt:

```
คำแนะนำการทำงาน (เรียนรู้จากข้อผิดพลาดที่ผ่านมาของคุณ):
- ตอบตรงตามรูปแบบที่สั่งเท่านั้น: ไม่มีคำนำ ไม่มีคำลงท้าย ไม่อธิบายเพิ่มเมื่อไม่ได้ขอ
- งานโค้ด: เขียน test ครบทุก route และต้องรองรับ Python 3.9 (ใส่ from __future__ import annotations)
```

ที่มา: lessons 2026-11-13 real work

## ตัวอย่างการสั่งงาน

**เขียนโค้ดสั้น**

คำสั่ง:

```
เขียนฟังก์ชัน Python ... ตอบเป็นโค้ดล้วน
```

รูปแบบผลลัพธ์ที่คาดหวัง:

```
def late_fee(amount, days_late): ...
```

**ดึงข้อมูลเป็น JSON**

คำสั่ง:

```
ดึงข้อมูลจากข้อความนี้ ตอบ JSON ล้วนคีย์ invoice, customer, amount, due (YYYY-MM-DD ค.ศ.): <ข้อความ>
```

รูปแบบผลลัพธ์ที่คาดหวัง:

```
{"invoice":"INV-0107","customer":"ร้านสยามค้าไม้","amount":3000,"due":"2027-01-01"}
```

## ข้อผิดพลาดที่ยังพบ (หลังใส่คู่มือ)

- ไม่พบในชุดทดสอบ

ข้อควรรู้ทั่วไป: ตัดข้อความระหว่าง `<think>...</think>` ออกก่อนใช้ผลลัพธ์ และตรวจรูปแบบ (JSON) ด้วยโปรแกรมทุกครั้ง อย่าเชื่อว่าโมเดลทำตามรูปแบบเสมอ

## เรียกใช้ทันที

```bash
export AI_TEAM_KEY_CODEX_CLI=...   # ใส่ key ของคุณเอง
curl -s cli://codex/chat/completions \
  -H "Authorization: Bearer $AI_TEAM_KEY_CODEX_CLI" -H 'Content-Type: application/json' \
  -d '{"model": "gpt-6-luna", "messages": [{"role":"system","content":"<system prompt จากด้านบน>"},{"role":"user","content":"<คำสั่ง>"}]}'
```

```python
import os, json, urllib.request
req = urllib.request.Request('cli://codex/chat/completions',
    json.dumps({'model': 'gpt-6-luna', 'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': BRIEF}]}).encode(),
    {'Authorization': 'Bearer ' + os.environ['AI_TEAM_KEY_CODEX_CLI'], 'Content-Type': 'application/json'})
print(json.load(urllib.request.urlopen(req, timeout=120))['choices'][0]['message']['content'])
```
