# opencode — Full-Stack Maker (OpenCode)

- โมเดล: `default`
- Gateway: `opencode-cli` — base URL `cli://opencode`
- ตัวแปร key (ตั้งเองในเครื่อง ห้ามใส่ในไฟล์): `AI_TEAM_KEY_OPENCODE_CLI`
- ผลเทรน (ชุดทดสอบ B): ก่อนใส่คู่มือ 4/4 → หลัง 3/3 (ข้อผิดพลาดระบบ 12 ครั้ง ไม่นับคะแนน) — ดูรายงานฉบับเต็มใน docs/performance-*.md

## ใช้กับงานแบบไหน

- ดึงข้อมูลเป็น JSON
- ตอบสั้น/คำนวณ

## อย่าใช้กับงานแบบไหน

- (ไม่พบทักษะที่ต่ำกว่า 50%)

## System prompt (ใช้ตามนี้ทุกคำ)

บทบาทประจำตำแหน่ง:

```
คุณคือผู้ทำงาน: ทำตามโจทย์ให้ครบทุกข้อ ถูกต้อง กระชับ ถ้าได้รับข้อบกพร่องจากผู้ตรวจให้แก้ทุกข้อและตอบเป็นงานฉบับแก้ไขเต็ม
```

คู่มือสั่งงานที่ได้จากการเทรน (ยังไม่เปิดใช้ในระบบ) — ต่อท้าย system prompt:

```
คำแนะนำการทำงาน (เรียนรู้จากข้อผิดพลาดที่ผ่านมาของคุณ):
- ตอบตรงตามรูปแบบที่สั่งเท่านั้น: ไม่มีคำนำ ไม่มีคำลงท้าย ไม่อธิบายเพิ่มเมื่อไม่ได้ขอ
```

ที่มา: จากข้อผิดพลาด: ไม่มี

## ตัวอย่างการสั่งงาน

**ดึงข้อมูลเป็น JSON**

คำสั่ง:

```
ดึงข้อมูลจากข้อความนี้ ตอบ JSON ล้วนคีย์ invoice, customer, amount, due (YYYY-MM-DD ค.ศ.): <ข้อความ>
```

รูปแบบผลลัพธ์ที่คาดหวัง:

```
{"invoice":"INV-0107","customer":"ร้านสยามค้าไม้","amount":3000,"due":"2027-01-01"}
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

- ไม่พบในชุดทดสอบ

ข้อควรรู้ทั่วไป: ตัดข้อความระหว่าง `<think>...</think>` ออกก่อนใช้ผลลัพธ์ และตรวจรูปแบบ (JSON) ด้วยโปรแกรมทุกครั้ง อย่าเชื่อว่าโมเดลทำตามรูปแบบเสมอ

## เรียกใช้ทันที

```bash
export AI_TEAM_KEY_OPENCODE_CLI=...   # ใส่ key ของคุณเอง
curl -s cli://opencode/chat/completions \
  -H "Authorization: Bearer $AI_TEAM_KEY_OPENCODE_CLI" -H 'Content-Type: application/json' \
  -d '{"model": "default", "messages": [{"role":"system","content":"<system prompt จากด้านบน>"},{"role":"user","content":"<คำสั่ง>"}]}'
```

```python
import os, json, urllib.request
req = urllib.request.Request('cli://opencode/chat/completions',
    json.dumps({'model': 'default', 'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': BRIEF}]}).encode(),
    {'Authorization': 'Bearer ' + os.environ['AI_TEAM_KEY_OPENCODE_CLI'], 'Content-Type': 'application/json'})
print(json.load(urllib.request.urlopen(req, timeout=120))['choices'][0]['message']['content'])
```
