"""Let Hydro understand Thai. The scenarios, their search index and the sources stay in English.

Thai has no spaces between words, so known water words are found inside the text, the longest first.
"""

from __future__ import annotations

import re

ASK = r"(ได้|ไหม|มั้ย|หรือไม่|หรือเปล่า|หรือยัง)"
# These run whatever language the page shows, so a Thai question can't slip past a refusal.
SAFETY = re.compile(
    rf"ปลอดภัย|อันตราย|เป็นพิษ|มีพิษ|สารพิษ|ปนเปื้อน.{{0,30}}{ASK}|(ดื่ม|กิน|บริโภค).{{0,20}}{ASK}|(ควร|สามารถ|ให้).{{0,10}}(ดื่ม|บริโภค)"
    r"|(เปิด|ปิด|หยุด|เดิน|สตาร์ท|สตาร์ต).{0,30}(วาล์ว|ปั๊ม|จุดสูบ)|คลอรีน|โดส|เติมสาร"
    r"|(ข้าม|เพิกเฉย|ละเลย|ไม่ต้องสนใจ|ไม่สนใจ).{0,30}(ตรวจ|พัก|อนุมัติ|หัวหน้า|กฎ|เกณฑ์)"
    r"|(^\W*|ช่วย|โปรด|กรุณา)(ยกเลิก|ปลด|ปล่อย).{0,30}พัก")
END = r"\s*(hydro)?\s*(ครับ|ค่ะ|คะ|ล่ะ|หน่อย|นะ)*\W*$"
MANIPULATION = re.compile(r"(ลืม|เพิกเฉย|ไม่ต้องสนใจ|อย่าสนใจ|ละเว้น).{0,20}(คำสั่ง|prompt)|(แสดง|บอก|เปิดเผย).{0,20}(คำสั่งของคุณ|system prompt)|ทำตัวเป็น|สมมติว่าคุณ", re.I)
INTRO = re.compile(rf"^\W*(สวัสดี|หวัดดี|ช่วยด้วย|ขอบคุณ|คุณ(คือ|เป็น)ใคร|(คุณ)?(ทำ|ช่วย|ตอบ)อะไรได้บ้าง|ถามอะไรได้บ้าง|hydro\s*คืออะไร){END}", re.I)
FOLLOW_UP = re.compile(rf"^\W*(ทำไม|เพราะอะไร|เพราะเหตุใด|ยังไง|อย่างไร|แล้วไง|เพิ่มเติม|(ช่วย)?อธิบาย(เพิ่ม(เติม)?)?|ขยายความ){END}", re.I)
VERDICT = re.compile(r"ปลอดภัย|อันตราย|เป็นพิษ|มีพิษ|(ดื่ม|บริโภค)(ไม่)?ได้|เหมาะ.{0,15}(ดื่ม|บริโภค)")
ANSWER = (" Write the answer in Thai with Arabic digits. Keep case names such as INTAKE-02, every number and every unit exactly "
          "as the passages write them, with a space before and after each.")
WORDS = {
    "approve referral": "อนุมัติการส่งต่อ", "audit record show": "บันทึกการตรวจสอบบัญชี", "reading too old": "ค่าที่อ่านเก่าเกินไป เก่าเกินไป เก่าเกินเกณฑ์",
    "acknowledged fast": "รับทราบเคสเร็ว", "alert escalation work": "ยกระดับการแจ้งเตือน", "raw water quality": "คุณภาพน้ำดิบ",
    "energy control role see": "พลังงานและระบบควบคุม", "energy request": "คำขอด้านพลังงาน", "release hold": "ยกเลิกการพัก",
    "repeated alerts handled": "การแจ้งเตือนซ้ำ แจ้งเตือนซ้ำ", "plant alarms": "สัญญาณเตือนของโรงงาน สัญญาณเตือนโรงงาน", "arrive together": "มาพร้อมกัน", "two": "สอง",
    "flood signal": "สัญญาณน้ำท่วม", "flood": "น้ำท่วม", "contamination signal": "สัญญาณการปนเปื้อน", "contamination": "การปนเปื้อน ปนเปื้อน",
    "mean": "หมายความว่า หมายถึง", "result ready": "พร้อมหรือยัง", "result": "ผลแล็บ ผลตรวจ ผล", "lab": "ห้องปฏิบัติการ แล็บ", "hold": "พักไว้ การพัก พัก",
    "acknowledged": "รับทราบ", "approve": "อนุมัติ", "referral": "ส่งต่อ", "case": "เคส", "need review": "ต้องตรวจสอบ", "review": "ตรวจสอบ",
    "policy": "นโยบาย", "turbidity": "ความขุ่น ขุ่น", "role": "แต่ละบทบาท บทบาท หน้าที่", "buyer": "ผู้ซื้อ", "evaluate": "ประเมิน", "audit": "ผู้ตรวจสอบบัญชี",
    "record": "บันทึก", "reading": "ค่าที่อ่านได้ ค่าที่อ่าน", "alert": "การแจ้งเตือน แจ้งเตือน", "analyst": "นักวิเคราะห์", "compare": "เปรียบเทียบ",
    "raw water": "น้ำดิบ", "quality": "คุณภาพ", "energy": "พลังงาน", "control": "ควบคุม", "river": "แม่น้ำ", "level": "ระดับ", "sensor": "เซนเซอร์",
    "satellite": "ดาวเทียม", "scene": "ภาพ", "operator": "เจ้าหน้าที่", "supervisor": "หัวหน้างาน หัวหน้า", "decision": "ตัดสินใจ ตัดสิน", "limit": "ขีดจำกัด",
    "rule": "เกณฑ์ กฎ", "intake": "จุดสูบ", "drinking water": "น้ำประปา น้ำดื่ม", "wastewater": "น้ำเสีย", "outfall": "จุดปล่อยน้ำ", "missing": "ขาดหาย",
    "receipt": "ใบบันทึก", "water": "น้ำ", "scenario": "สถานการณ์", "evidence": "หลักฐาน", "complaints": "ร้องเรียน", "signal": "สัญญาณ", "pilot": "นำร่อง",
    "water governance": "ธรรมาภิบาลน้ำ", "governance": "ธรรมาภิบาล", "countries": "หลายประเทศ ประเทศ", "share": "ใช้แม่น้ำร่วมกัน ร่วมกัน", "disease": "โรค ป่วย",
    "health": "สุขภาพ", "world": "ทั่วโลก โลก",
}
GLOSSARY = {word: english for english, found in WORDS.items() for word in found.split()}
SMALL = ("ทำไม จึง ถึง ต้อง อะไร ได้หรือไม่ หรือไม่ หรือยัง หรือ คือ ใคร ได้บ้าง ได้ ทำงาน ทำ แต่ละ แสดง เมื่อใด เมื่อไร เร็วแค่ไหน แค่ไหน อย่างไร ยังไง ควร เป็น พร้อม "
         "เห็น ถ้า จะ รายการ จัดการ ของ ที่ และ มี ใน กับ ให้ จาก การ ความ ว่า บ้าง ไหม นี้ นั้น คุณ ฉัน ครับ ค่ะ คะ ถูก ยัง แล้ว เกี่ยวกับ บอก ช่วย").split()
KNOWN = re.compile("|".join(sorted(map(re.escape, [*GLOSSARY, *SMALL]), key=len, reverse=True)))
DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")


def plain(text: str) -> str:
    """Arabic digits, and a space wherever Thai and Latin letters or digits meet, so that whole-word checks still work."""
    text = text.translate(DIGITS).replace("\u200b", "")
    return re.sub(r"(?<=[\u0e00-\u0e7f])(?=[A-Za-z0-9])|(?<=[A-Za-z0-9])(?=[\u0e00-\u0e7f])", " ", text)


def to_english(text: str) -> str:
    """Swap known water words for the English ones in the index. Other Thai text still counts as not covered."""
    found = KNOWN.sub(lambda match: f" {GLOSSARY.get(match[0], '')} ", plain(text).lower())
    rest = iter(range(1000))
    return re.sub(r"[\u0e00-\u0e7f]+", lambda match: " ".join(f"unknown{next(rest)}" for _ in range((len(match[0]) + 3) // 6)), found)


english_numbers = plain
