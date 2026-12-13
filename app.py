"""Receipt scanner demo on ScaleDown Extract.   Run: streamlit run app.py"""
import json
import pathlib

import pandas as pd
import streamlit as st

from scaledown_client import CATEGORY_FIELD, RECEIPT_FIELDS, extract_bytes, extract_text

st.set_page_config(page_title="Receipt scanner · ScaleDown Extract", page_icon="🧾")
st.title("🧾 Receipt scanner")
st.caption("Built on ScaleDown Extract. Field descriptions are written as instructions; weak matches are flagged for review.")

threshold = st.sidebar.slider("Drop answers below confidence", 0.0, 1.0, 0.0, 0.05)
review_below = st.sidebar.slider("Flag for review below", 0.0, 1.0, 0.9, 0.05)
st.sidebar.markdown("**Field instructions**")
fields = {}
for name, spec in RECEIPT_FIELDS.items():
    instr = st.sidebar.text_input(name, spec["instructions"])
    fields[name] = {**spec, "instructions": instr}

fields["category"] = CATEGORY_FIELD  # routed to ScaleDown Classify

tab_file, tab_text = st.tabs(["Photo / PDF", "Paste text"])
result = None
with tab_file:
    up = st.file_uploader("Receipt (JPG, PNG, TIFF or PDF)", type=["jpg", "jpeg", "png", "pdf"])
    if up and st.button("Extract", key="f"):
        with st.spinner("Reading..."):
            result = extract_bytes(up.getvalue(), pathlib.Path(up.name).suffix, fields, threshold=threshold)
with tab_text:
    txt = st.text_area("Receipt text", height=180)
    if txt and st.button("Extract", key="t"):
        with st.spinner("Reading..."):
            result = extract_text(txt, fields, threshold=threshold)

if result:
    rows = []
    for name, a in result["answers"].items():
        val, conf = a.get("value"), a.get("confidence")
        items = val if isinstance(val, list) else [val]
        confs = a.get("confidences") or [conf] * len(items)
        for v, c in zip(items, confs):
            if v in (None, ""):
                rows.append({"field": name, "value": "(not found)", "confidence": None, "status": "—"})
                continue
            flag = "✅" if (c is None or c >= review_below) else "⚠️ review"
            rows.append({"field": name, "value": v, "confidence": c, "status": flag})
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    u = result["usage"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Latency", f"{result['latency']:.2f}s")
    c2.metric("Cost", f"${u.get('cost', 0):.6f}")
    c3.metric("Input tokens", u.get("input_tokens", "?"))
    if result["truncated"]:
        st.warning("Provider read only a prefix of the input.")
    st.download_button("Download JSON", json.dumps(result["answers"], ensure_ascii=False, indent=2), "receipt.json")
    if result.get("ocr_text"):
        with st.expander("OCR text ScaleDown read"):
            st.text(result["ocr_text"])
    with st.expander("Raw response"):
        st.json(result)
