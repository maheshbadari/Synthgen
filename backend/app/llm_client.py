"""Thin LLM client. Real mode uses the Anthropic API; set MOCK_LLM=1 to run
the whole pipeline (UI included) with canned outputs and no API key.

Model is configurable via GEN_MODEL / CRITIC_MODEL env vars; check
https://docs.claude.com/en/api/overview for current model names.
"""
from __future__ import annotations
import json
import os
import re

GEN_MODEL = os.environ.get("GEN_MODEL", "claude-sonnet-4-6")
CRITIC_MODEL = os.environ.get("CRITIC_MODEL", GEN_MODEL)
MOCK = os.environ.get("MOCK_LLM", "0") == "1"
_mock_counter = [0]

_client = None


def _anthropic():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    return _client


def complete(prompt: str, model: str | None = None, max_tokens: int = 4000) -> str:
    if MOCK:
        return _mock_response(prompt)
    msg = _anthropic().messages.create(
        model=model or GEN_MODEL,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def parse_json_array(raw: str) -> list:
    """Robustly extract a JSON array from a model response."""
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    try:
        out = json.loads(raw)
        return out if isinstance(out, list) else [out]
    except json.JSONDecodeError:
        m = re.search(r"\[.*\]", raw, re.DOTALL)
        if m:
            return json.loads(m.group(0))
        raise


def _mock_response(prompt: str) -> str:
    """Deterministic fake output so the pipeline runs end-to-end offline."""
    if "compiling REAL points of interest" in prompt:
        return json.dumps([
            {"name": "Lalbagh Botanical Garden", "type": "park", "colloquial": ["Lalbagh"]},
            {"name": "Kempegowda International Airport", "type": "airport", "colloquial": ["KIA", "BLR airport"]},
            {"name": "KSR Bengaluru Railway Station", "type": "station", "colloquial": ["Majestic station"]},
            {"name": "Phoenix Marketcity Whitefield", "type": "mall", "colloquial": ["Phoenix mall"]}])
    if "address skeleton components" in prompt:
        return json.dumps([
            {"locality": "Akshaya Nagar", "city": "Bengaluru", "postal_code": "560068",
             "streets": ["3rd Cross", "Main Bazar Road"]},
            {"locality": "Indiranagar", "city": "Bengaluru", "postal_code": "560038",
             "streets": ["100 Feet Road", "12th Main"]}])
    if "SEED_LIST_JSON:" in prompt:
        _mock_counter[0] += 1
        c = _mock_counter[0]
        seeds = json.loads(prompt.split("SEED_LIST_JSON: ", 1)[1].split("\n", 1)[0])
        out = []
        frames = ["lets meet at {s} around {c} pm ok", "bhai {s} pahunch gaya, spot {c} pe hu",
                  "pickup point number {c} is {s} main gate", "reached {s}? call me, i am at counter {c}"]
        for i, sd in enumerate(seeds[:2]):
            t = frames[(c + i) % len(frames)].format(s=sd["seed"], c=c + i)
            if sd.get("label"):
                ents = [{"span": sd["seed"], "start": t.find(sd["seed"]),
                         "end": t.find(sd["seed"]) + len(sd["seed"]), "label": sd["label"]}]
            else:  # address seed: label components positionally
                ents, labels = [], ["HOUSE_NO", "STREET", "LOCALITY", "CITY", "POSTAL_CODE"]
                for j, part in enumerate(sd["seed"].split(", ")):
                    if j < len(labels) and part in t:
                        st = t.find(part)
                        ents.append({"span": part, "start": st, "end": st + len(part),
                                     "label": labels[j]})
            out.append({"text": t, "entities": ents})
        return json.dumps(out)
    if "text only" in prompt and '"text"' in prompt:
        _mock_counter[0] += 1
        c = _mock_counter[0]
        return json.dumps([{"text": f"Please send the {c} reports to Ravi before Friday."},
                           {"text": f"kal office aana hai kya, meeting {c} baje hai?"}])
    if "localization expert" in prompt:
        if "LOCALE: ru" in prompt:
            return json.dumps({"axis_values": {"locale_format": [
                {"key": "ru_standard", "hint": "ул. Ленина, д. 10, корп. 2, кв. 45, Москва, 101000 - street/dom/korpus/kvartira order"},
                {"key": "ru_oblast_hierarchy", "hint": "city, oblast, index order for non-metro addresses"}]},
                "postal_code_patterns": ["\\d{6}"],
                "extra_labels": ["KORPUS", "KVARTIRA"],
                "notes": ["Use Cyrillic; abbreviate ул., д., кв. naturally."],
                "confidence": "high", "review_flags": ["korpus vs stroenie usage"]})
        return json.dumps({"axis_values": {"locale_format": [
            {"key": "id_rural_desa", "hint": "rural Indonesian: Dusun -> Desa -> Kecamatan -> Kabupaten hierarchy"}]},
            "extra_labels": ["KECAMATAN"],
            "notes": ["Use authentic Bahasa abbreviations: Jl., Kel., Kec., No."],
            "confidence": "medium",
            "review_flags": ["verify Dusun usage frequency in addresses"]})
    if "quality reviewer" in prompt:
        ids = re.findall(r'"id":\s*"?(\w+)"?', prompt)
        return json.dumps([{"id": i, "realism": 4, "labels": "pass",
                            "cell_conformance": "pass", "cliche": "pass",
                            "verdict": "accept"} for i in ids])
    if '"entities"' in prompt:
        _mock_counter[0] += 1
        c = _mock_counter[0]
        tm = f"5.3{c % 10} pm"
        skeletons = [
            f"pkg id {1000 + c} reaching u tmrw by {tm}, keep phone on ok",
            f"boss ka call hai tmrw, {tm} sharp, agenda item {c} mat bhoolna",
            f"reminder {c}: emi due tmrw, pay before {tm} warna late fee",
            f"arre movie plan tmrw ka pakka na? show {tm} wala book karu ({c} seats)",
            f"delivery boy {c} said he will come tmrw around {tm} only",
            f"appt no {c} confirmed - tmrw, {tm}, dr verma clinic",
        ]
        t1 = skeletons[c % len(skeletons)]
        t2 = f"courier waala said slot {c} is 10am-1pm on Saturday, building {c} gate"
        return json.dumps([
            {"text": t1, "entities": [
                {"span": "tmrw", "start": t1.find("tmrw"), "end": t1.find("tmrw") + 4,
                 "label": "RELATIVE_DATE", "normalized": "2026-07-04"},
                {"span": tm, "start": t1.find(tm), "end": t1.find(tm) + len(tm),
                 "label": "TIME", "normalized": "17:30"}]},
            {"text": t2, "entities": [
                {"span": "10am-1pm", "start": t2.find("10am-1pm"), "end": t2.find("10am-1pm") + 8,
                 "label": "TIME_RANGE", "normalized": "10:00/13:00"},
                {"span": "Saturday", "start": t2.find("Saturday"), "end": t2.find("Saturday") + 8,
                 "label": "DATE", "normalized": "2026-07-04"}]},
        ])
    if '"keyphrases"' in prompt:
        t = "booked flight tickets to Goa, web check-in opens 48 hrs before departure"
        return json.dumps([{"text": t, "keyphrases": ["flight tickets", "web check-in"]}] * 2)
    t = "Your OTP for txn of Rs.2,499 is 481916. Do not share it with anyone."
    return json.dumps([{"text": t, "label": "otp"}] * 2)
