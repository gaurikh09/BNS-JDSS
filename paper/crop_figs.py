"""Crop the report diagrams for the paper: drop the in-image titles and legends,
which the LaTeX captions replace."""
from pathlib import Path
from PIL import Image

src = Path(__file__).resolve().parents[1] / "docs" / "report_assets"
dst = Path(__file__).resolve().parent / "figs"
dst.mkdir(exist_ok=True)
crops = {
    "arch.png": (40, 95, 1560, 1085),     # below the title, above the legend
    "workflow.png": (20, 80, 1740, 345),  # just the eight steps
    "er.png": (40, 85, 1560, 895),
}
for name, box in crops.items():
    Image.open(src / name).crop(box).save(dst / name)
    print(name, Image.open(dst / name).size)
