# scaledown-extract-eval
# ScaleDown Extract: receipt evaluation

I built a receipt scanner on ScaleDown Extract and tested it on 40
synthetic receipts (20 English, 20 Japanese; clean, low-res and rotated).

Full write-up: [link to your Google-style doc]
Results of the second run: report.md

## Reproduce
pip install -r requirements.txt
export SCALEDOWN_API_KEY=your_key
python gen_data.py   # regenerate the test receipts
python eval.py       # runs the evaluation, writes report.md

## Files
- scaledown_client.py: API client
- gen_data.py: synthetic receipts and ground-truth labels
- eval.py: scoring, threshold sweep, calibration, decoy test
- app.py: Streamlit demo (not fully tested)

The receipts are synthetic, so treat the numbers as indications, not a benchmark.
