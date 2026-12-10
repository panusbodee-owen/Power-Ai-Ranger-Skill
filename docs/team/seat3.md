# seat3 — ผู้ช่วย Senior PD (Groq 120B)

- โมเดล: `openai/gpt-oss-120b`
- Gateway: `groq` — base URL `https://api.groq.com/openai/v1`
- ตัวแปร key (ตั้งเองในเครื่อง ห้ามใส่ในไฟล์): `AI_TEAM_KEY_GROQ`
- ผลเทรน (ชุดทดสอบ B): ก่อนใส่คู่มือ 17/20 → หลัง 20/20 (ข้อผิดพลาดระบบ 0 ครั้ง ไม่นับคะแนน) — ดูรายงานฉบับเต็มใน docs/performance-*.md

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

คะแนนทักษะจากงานจริงสะสม (ใช้จัดงานอัตโนมัติ): analysis 0.96 (n=16), code 0.85 (n=0), review 0.85 (n=0), product_strategy 0.75 (n=0), synthesis 0.51 (n=2)

## System prompt (ใช้ตามนี้ทุกคำ)

บทบาทประจำตำแหน่ง:

```
คุณคือผู้วิเคราะห์: สรุปประเด็นสำคัญ ข้อเท็จจริงที่ยืนยันได้ แยกจากข้อสันนิษฐาน และบอกสิ่งที่ยังไม่รู้
```

คู่มือสั่งงานที่ได้จากการเทรน (เปิดใช้ในระบบแล้ว) — ต่อท้าย system prompt:

```
คำแนะนำการทำงาน (เรียนรู้จากข้อผิดพลาดที่ผ่านมาของคุณ):
- ตอบตรงตามรูปแบบที่สั่งเท่านั้น: ไม่มีคำนำ ไม่มีคำลงท้าย ไม่อธิบายเพิ่มเมื่อไม่ได้ขอ
- เมื่อสั่งให้ตอบ JSON ให้ตอบ JSON ล้วน ตัวอักษรแรกต้องเป็น { หรือ [ ห้ามมี ``` ห้ามมีข้อความก่อนหรือหลัง
- งานวิจัยตลาด: ห้ามแต่งชื่อบริษัท/ตัวเลข/ราคา ถ้าไม่แน่ใจให้เขียน 'ไม่แน่ใจ' แทน (13 พ.ย. แต่งบริษัทที่ไม่มีจริงและค่าข้อความ LINE ผิด)
- ห้ามแนะนำวิธีที่ผิดข้อตกลงแพลตฟอร์ม เช่น scrape หรือ Selenium กับ Shopee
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
export AI_TEAM_KEY_GROQ=...   # ใส่ key ของคุณเอง
curl -s https://api.groq.com/openai/v1/chat/completions \
  -H "Authorization: Bearer $AI_TEAM_KEY_GROQ" -H 'Content-Type: application/json' \
  -d '{"model": "openai/gpt-oss-120b", "messages": [{"role":"system","content":"<system prompt จากด้านบน>"},{"role":"user","content":"<คำสั่ง>"}]}'
```

```python
import os, json, urllib.request
req = urllib.request.Request('https://api.groq.com/openai/v1/chat/completions',
    json.dumps({'model': 'openai/gpt-oss-120b', 'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': BRIEF}]}).encode(),
    {'Authorization': 'Bearer ' + os.environ['AI_TEAM_KEY_GROQ'], 'Content-Type': 'application/json'})
print(json.load(urllib.request.urlopen(req, timeout=120))['choices'][0]['message']['content'])
```
