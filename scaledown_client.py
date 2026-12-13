"""Client for ScaleDown Extract (native API, OpenAI-compatible chat completions).

Docs: https://docs.scaledown.ai/api-reference/extract
Set SCALEDOWN_API_KEY. Optional: SCALEDOWN_BASE_URL (docs disagree: api.scaledown.ai vs api.scaledown.xyz,
so both are tried automatically if the first can't be reached).

Behaviour per the docs (to verify empirically):
  - text/images/PDFs go in; built-in OCR returns `ocr_text`
  - each scalar property returns EVERY distinct matching span (max 30), each with confidence/start/end/context
  - properties with an `enum` are routed to their Classify model (pairing Extract + Classify in one call)
"""
import base64
import json
import os
import pathlib
import time

import requests

BASES = [os.environ.get("SCALEDOWN_BASE_URL", "https://api.scaledown.xyz"), "https://api.scaledown.ai"]
MODEL = "extract"
MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".pdf": "application/pdf",
        ".tif": "image/tiff", ".tiff": "image/tiff"}
PRICE_PER_M = 0.05  # $/1M input tokens (listed price; free through December, so this is a cost ESTIMATE)

# Field descriptions written as instructions (ScaleDown's own tip).
RECEIPT_FIELDS = {
    "merchant": {"type": "text", "instructions": "The name of the store or business that issued this receipt"},
    "date": {"type": "text", "instructions": "The date of the purchase, exactly as printed"},
    "total": {"type": "text", "instructions": "Find the total amount paid by the customer, including tax, as printed"},
    "tax": {"type": "text", "instructions": "The total tax amount, as printed"},
    "line_items": {"type": "list", "instructions": "The name of each purchased item, one entry per product line"},
}
# Classification key: routed to ScaleDown's Classify model inside the same request.
CATEGORY_FIELD = {"type": "enum", "labels": ["groceries", "dining", "transport", "shopping", "health", "other"],
                  "instructions": "The expense category of this purchase"}


def _schema(fields):
    props = {}
    for name, spec in fields.items():
        if spec["type"] == "enum":
            props[name] = {"enum": spec["labels"], "description": spec.get("instructions", "")}
        else:
            props[name] = {"type": "string", "description": spec.get("instructions", name)}
    return {"type": "json_schema", "json_schema": {"name": "receipt", "schema": {"type": "object", "properties": props}}}


def _answers(entities, fields):
    out = {}
    for name, spec in fields.items():
        ents = [e for e in entities if str(e.get("type", "")).lower() == name.lower()]
        cands = [(e.get("text"), e.get("confidence")) for e in ents]
        if spec["type"] == "list":
            confs = [c for _, c in cands if c is not None]
            out[name] = {"type": "list", "value": [t for t, _ in cands] or None, "confidences": [c for _, c in cands],
                         "confidence": sum(confs) / len(confs) if confs else None, "candidates": cands}
        else:
            best = max(ents, key=lambda e: e.get("confidence") or 0, default=None)
            out[name] = {"type": "text", "value": best.get("text") if best else None,
                         "confidence": best.get("confidence") if best else None, "candidates": cands}
    return out


def _post(body, threshold=0.0, retries=3):
    if threshold:
        body["threshold"] = threshold
    headers = {"x-api-key": os.environ["SCALEDOWN_API_KEY"], "Content-Type": "application/json"}
    last = None
    for base in dict.fromkeys(BASES):
        for attempt in range(retries):
            t0 = time.time()
            try:
                resp = requests.post(f"{base}/v1/chat/completions", headers=headers, json=body, timeout=120)
            except requests.ConnectionError as e:
                last = e
                break  # try the other base URL
            latency = time.time() - t0
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(2 ** attempt)
                continue
            if resp.status_code != 200:
                raise RuntimeError(f"{resp.status_code} from {base}: {resp.text[:500]}")
            return json.loads(resp.json()["choices"][0]["message"]["content"]), latency
    raise RuntimeError(f"Could not reach ScaleDown: {last}")


def _run(body, fields, threshold):
    parsed, latency = _post(body, threshold)
    toks = parsed.get("input_tokens") or 0
    return {"answers": _answers(parsed.get("entities", []), fields),
            "usage": {"input_tokens": toks, "cost": toks * PRICE_PER_M / 1e6},
            "truncated": False, "latency": latency,
            "ocr_text": parsed.get("ocr_text"), "raw_entities": parsed.get("entities", [])}


def extract_text(text, fields=RECEIPT_FIELDS, threshold=0.0):
    body = {"model": MODEL, "messages": [{"role": "user", "content": text}], "response_format": _schema(fields)}
    return _run(body, fields, threshold)


def extract_bytes(data: bytes, ext: str, fields=RECEIPT_FIELDS, threshold=0.0):
    ext = ext.lower()
    if ext not in MIME:
        raise ValueError(f"Unsupported format {ext}; use one of {sorted(MIME)}")
    body = {"model": MODEL, "messages": [{"role": "user", "content": "Extract the receipt fields."}],
            "response_format": _schema(fields), "document": base64.b64encode(data).decode(),
            "document_mime_type": MIME[ext]}
    return _run(body, fields, threshold)


def extract_file(path, fields=RECEIPT_FIELDS, threshold=0.0):
    p = pathlib.Path(path)
    return extract_bytes(p.read_bytes(), p.suffix, fields, threshold)
