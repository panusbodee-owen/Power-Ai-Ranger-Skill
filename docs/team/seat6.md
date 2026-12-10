# seat6 — Maker (Mistral Vibe)

- โมเดล: `default`
- Gateway: `vibe-cli` — base URL `cli://vibe`
- ตัวแปร key (ตั้งเองในเครื่อง ห้ามใส่ในไฟล์): `AI_TEAM_KEY_VIBE_CLI`
- ผลเทรน (ชุดทดสอบ B): ก่อนใส่คู่มือ 6/10 → หลัง 9/10 (ข้อผิดพลาดระบบ 0 ครั้ง ไม่นับคะแนน) — ดูรายงานฉบับเต็มใน docs/performance-*.md

## ใช้กับงานแบบไหน

- เขียนโค้ดสั้น
- ตอบสั้น/คำนวณ
- รวม/สรุปงาน
- ทำตามรูปแบบที่สั่ง
- ผลลัพธ์ JSON ยาว
- ตรวจงาน (ตัดสิน pass/fail)

## อย่าใช้กับงานแบบไหน

- ดึงข้อมูลเป็น JSON

## System prompt (ใช้ตามนี้ทุกคำ)

บทบาทประจำตำแหน่ง:

```
คุณคือผู้ทำงาน: ทำตามโจทย์ให้ครบทุกข้อ ถูกต้อง กระชับ ถ้าได้รับข้อบกพร่องจากผู้ตรวจให้แก้ทุกข้อและตอบเป็นงานฉบับแก้ไขเต็ม
```

คู่มือสั่งงานที่ได้จากการเทรน (เปิดใช้ในระบบแล้ว) — ต่อท้าย system prompt:

```
คำแนะนำการทำงาน (เรียนรู้จากข้อผิดพลาดที่ผ่านมาของคุณ):
- ตอบตรงตามรูปแบบที่สั่งเท่านั้น: ไม่มีคำนำ ไม่มีคำลงท้าย ไม่อธิบายเพิ่มเมื่อไม่ได้ขอ
- เมื่อสั่งให้ตอบ JSON ให้ตอบ JSON ล้วน ตัวอักษรแรกต้องเป็น { หรือ [ ห้ามมี ``` ห้ามมีข้อความก่อนหรือหลัง
- นับจำนวนบรรทัด/ข้อ/ตัวอักษรที่สั่งให้ตรงเป๊ะ และใช้ภาษาตามที่สั่ง
```

ที่มา: จากข้อผิดพลาด: fence_or_extra, format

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

**ตอบสั้น/คำนวณ**

คำสั่ง:

```
คำนวณ 19*29 ตอบเฉพาะตัวเลขอย่างเดียว
```

รูปแบบผลลัพธ์ที่คาดหวัง:

```
551
```

## ข้อผิดพลาดที่ยังพบ (หลังใส่คู่มือ)

- คำตอบผิด x1

ข้อควรรู้ทั่วไป: ตัดข้อความระหว่าง `<think>...</think>` ออกก่อนใช้ผลลัพธ์ และตรวจรูปแบบ (JSON) ด้วยโปรแกรมทุกครั้ง อย่าเชื่อว่าโมเดลทำตามรูปแบบเสมอ

## เรียกใช้ทันที

```bash
export AI_TEAM_KEY_VIBE_CLI=...   # ใส่ key ของคุณเอง
curl -s cli://vibe/chat/completions \
  -H "Authorization: Bearer $AI_TEAM_KEY_VIBE_CLI" -H 'Content-Type: application/json' \
  -d '{"model": "default", "messages": [{"role":"system","content":"<system prompt จากด้านบน>"},{"role":"user","content":"<คำสั่ง>"}]}'
```

```python
import os, json, urllib.request
req = urllib.request.Request('cli://vibe/chat/completions',
    json.dumps({'model': 'default', 'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': BRIEF}]}).encode(),
    {'Authorization': 'Bearer ' + os.environ['AI_TEAM_KEY_VIBE_CLI'], 'Content-Type': 'application/json'})
print(json.load(urllib.request.urlopen(req, timeout=120))['choices'][0]['message']['content'])
```
