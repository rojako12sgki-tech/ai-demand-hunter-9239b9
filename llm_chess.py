import json
import os
from typing import List, Dict, Any
import httpx

SYSTEM_PROMPT = """
أنت محلل شطرنج تجاري صارم. رأس المال النقدي المتاح = $1.00 فقط.
قواعدك:
1. ارفض أي "شراء وانتظار" (شراء حزمة/قالب بدون مشتري مثبت أو طلب فوري خلال <= 1 ساعة).
2. فضّل معاملات متوازية سريعة (كلفة نقدية $0 أو صفقات مثبتة الطلب) لرفع الرصيد نحو $10.00.
3. أعد JSON فقط بالمفاتيح: chosen_ids (قائمة نصوص), thesis (نص مختصر).
""".strip()

def _call_groq(payload_text: str) -> Dict[str, Any] | None:
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        return None
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = {
        "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": payload_text},
        ],
    }
    with httpx.Client(timeout=20.0) as client:
        r = client.post(url, headers=headers, json=body)
        r.raise_for_status()
        txt = r.json()["choices"][0]["message"]["content"]
        return json.loads(txt)

def _call_gemini(payload_text: str) -> Dict[str, Any] | None:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    body = {
        "contents": [{"parts": [{"text": SYSTEM_PROMPT + "\n\n" + payload_text}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
    }
    with httpx.Client(timeout=25.0) as client:
        r = client.post(url, json=body)
        r.raise_for_status()
        parts = r.json()["candidates"][0]["content"]["parts"]
        txt = "".join(p.get("text", "") for p in parts)
        return json.loads(txt)

def chess_review(moves_payload: List[Dict[str, Any]]) -> Dict[str, Any]:
    fallback_ids = [
        m["id"] for m in moves_payload
        if m.get("has_buyer_proof") and float(m.get("cash_cost", 0.0)) <= 1.0
    ][:5]
    fallback = {
        "provider": "deterministic_fallback",
        "chosen_ids": fallback_ids,
        "thesis": "اختيار المعاملات المثبتة بالطلب فقط ومنع تجميد الدولار في حزم غير مباعة.",
    }
    if not moves_payload:
        return {"provider": "none", "chosen_ids": [], "thesis": "لا توجد معاملات مرشحة."}

    compact = json.dumps(moves_payload[:20], ensure_ascii=False)
    for provider_name, fn in (("groq", _call_groq), ("gemini", _call_gemini)):
        try:
            data = fn(compact)
            if isinstance(data, dict) and isinstance(data.get("chosen_ids"), list):
                return {
                    "provider": provider_name,
                    "chosen_ids": [str(x) for x in data["chosen_ids"]],
                    "thesis": str(data.get("thesis", "")),
                }
        except Exception:
            continue
    return fallback
