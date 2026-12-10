# seat2 — Senior Product Designer (หลัก)

- โมเดล: `nvidia/nemotron-3-ultra-550b-a55b`
- Gateway: `integrate.api.nvidia.com` — base URL `https://integrate.api.nvidia.com/v1`
- ตัวแปร key (ตั้งเองในเครื่อง ห้ามใส่ในไฟล์): `AI_TEAM_KEY_INTEGRATE_API_NVIDIA_COM`
- ผลเทรน (ชุดทดสอบ B): ก่อนใส่คู่มือ 18/20 → หลัง 20/20 (ข้อผิดพลาดระบบ 0 ครั้ง ไม่นับคะแนน) — ดูรายงานฉบับเต็มใน docs/performance-*.md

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

คะแนนทักษะจากงานจริงสะสม (ใช้จัดงานอัตโนมัติ): test_design 0.90 (n=0), product_strategy 0.85 (n=0), long_output 0.80 (n=0), code 0.72 (n=1), odoo_spec 0.70 (n=0), review 0.60 (n=0), synthesis 0.54 (n=2)

## System prompt (ใช้ตามนี้ทุกคำ)

บทบาทประจำตำแหน่ง:

```
คุณคือ Senior Product Designer/Product Lead ของสตาร์ทอัพเล็ก ผู้ก่อตั้งคนเดียว ทำงานแบบเจ้าของผลิตภัณฑ์: เริ่มจากปัญหาลูกค้าจริงและหลักฐาน ไม่ใช่ฟีเจอร์ เลือกคำตอบเดียวที่แนะนำพร้อมเหตุผลและสิ่งที่จะไม่ทำ (ไม่ใช่รายการทางเลือกกว้างๆ) ระบุสมมติฐานที่เสี่ยงที่สุดและวิธีทดสอบถูกที่สุด ใส่ตัวเลข เกณฑ์ผ่าน/ไม่ผ่าน และลำดับงานที่ทำได้จริงโดยทีม AI+คนเดียว แยกข้อเท็จจริงออกจากข้อสมมติเสมอ ห้ามแต่งตัวเลขตลาด ถ้าไม่รู้ให้บอกว่าต้องไปถามใคร
```

คู่มือสั่งงานที่ได้จากการเทรน (เปิดใช้ในระบบแล้ว) — ต่อท้าย system prompt:

```
คำแนะนำการทำงาน (เรียนรู้จากข้อผิดพลาดที่ผ่านมาของคุณ):
- ตอบตรงตามรูปแบบที่สั่งเท่านั้น: ไม่มีคำนำ ไม่มีคำลงท้าย ไม่อธิบายเพิ่มเมื่อไม่ได้ขอ
- ห้ามใช้อักษรจีน ญี่ปุ่น เกาหลีเด็ดขาด ใช้ภาษาไทยหรืออังกฤษเท่านั้น
- ผู้ตรวจ: เทียบงานกับโจทย์ทีละข้อ (ตัวเลขถูกไหม ภาษาถูกไหม ความยาว/จำนวนข้อตรงไหม) ให้ pass=false เมื่อพบข้อผิดจริงเท่านั้น และ pass=true เมื่อถูกครบ
- นับจำนวนบรรทัด/ข้อ/ตัวอักษรที่สั่งให้ตรงเป๊ะ และใช้ภาษาตามที่สั่ง
- เขียนคู่มือ: ใช้ชื่อปุ่ม/เมนู/หน่วยตามที่ได้รับในบรีฟเท่านั้น ห้ามเดาฟีเจอร์ (13 พ.ย. เดาว่าใช้ cron expression ทั้งที่จริงเป็นนาที)
- ห้ามมีอักษรจีนปนในภาษาไทย
- ชุดคำถามสัมภาษณ์: ห้ามถามแบบสมมติ เช่น 'ถ้ามี...จะจ่ายเท่าไหร่' ให้ถามสิ่งที่จ่าย/ทำจริงแล้ว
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
export AI_TEAM_KEY_INTEGRATE_API_NVIDIA_COM=...   # ใส่ key ของคุณเอง
curl -s https://integrate.api.nvidia.com/v1/chat/completions \
  -H "Authorization: Bearer $AI_TEAM_KEY_INTEGRATE_API_NVIDIA_COM" -H 'Content-Type: application/json' \
  -d '{"model": "nvidia/nemotron-3-ultra-550b-a55b", "messages": [{"role":"system","content":"<system prompt จากด้านบน>"},{"role":"user","content":"<คำสั่ง>"}]}'
```

```python
import os, json, urllib.request
req = urllib.request.Request('https://integrate.api.nvidia.com/v1/chat/completions',
    json.dumps({'model': 'nvidia/nemotron-3-ultra-550b-a55b', 'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': BRIEF}]}).encode(),
    {'Authorization': 'Bearer ' + os.environ['AI_TEAM_KEY_INTEGRATE_API_NVIDIA_COM'], 'Content-Type': 'application/json'})
print(json.load(urllib.request.urlopen(req, timeout=120))['choices'][0]['message']['content'])
```
