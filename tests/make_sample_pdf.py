"""Regenerates tests/sample.pdf (needs: pip install reportlab). The PDF is already included."""
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

PAGES = [
    ["Chapter 1: Photosynthesis",
     "Photosynthesis is the process by which green plants make glucose from carbon dioxide and water.",
     "It takes place in the chloroplasts, which contain the green pigment chlorophyll.",
     "Light energy is absorbed by chlorophyll and oxygen is released as a by-product."],
    ["Chapter 2: Cellular respiration",
     "Cellular respiration releases energy from glucose in the mitochondria.",
     "The energy is stored in molecules of ATP, which is the energy currency of the cell.",
     "Aerobic respiration requires oxygen and produces carbon dioxide and water."],
    ["Chapter 3: The zebrafish experiment",
     "In the classroom experiment the zebrafish tank was kept at exactly 28 degrees Celsius.",
     "Students measured the heartbeat of zebrafish embryos under a microscope.",
     "The average heartbeat recorded was 147 beats per minute."],
]
out = Path(__file__).with_name("sample.pdf")
c = canvas.Canvas(str(out), pagesize=A4)
for lines in PAGES:
    y = 780
    for i, line in enumerate(lines):
        c.setFont("Helvetica-Bold" if i == 0 else "Helvetica", 16 if i == 0 else 11)
        c.drawString(60, y, line)
        y -= 28
    c.showPage()
c.save()
print("wrote", out)
