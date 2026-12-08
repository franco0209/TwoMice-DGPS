"""INFORME.md → INFORME.pdf (A4) solo con matplotlib. Admite títulos, párrafos, listas, tablas e imágenes."""
import re
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
W, H = 8.27, 11.69
LEFT, RIGHT, TOP, BOTTOM = 0.8, 0.8, 0.8, 0.8
TW = W - LEFT - RIGHT


class Doc:
    def __init__(self, pdf):
        self.pdf, self.fig, self.y, self.page = pdf, None, 0, 0
        self.new_page()

    def new_page(self):
        self.close()
        self.page += 1
        self.fig = plt.figure(figsize=(W, H))
        self.y = H - TOP
        self.fig.text(0.5, 0.4 / H, str(self.page), ha="center", fontsize=8)

    def close(self):
        if self.fig:
            self.pdf.savefig(self.fig)
            plt.close(self.fig)
            self.fig = None

    def need(self, h):
        if self.y - h < BOTTOM:
            self.new_page()

    def text(self, s, size=10, weight="normal", indent=0.0, gap=0.08, bullet=""):
        chars = int((TW - indent) * 72 / (size * 0.52))
        lines = textwrap.wrap(s, chars) or [""]
        lh = size * 1.45 / 72
        for i, line in enumerate(lines):
            self.need(lh)
            if i == 0 and bullet:
                self.fig.text((LEFT + indent - 0.22) / W, self.y / H, bullet, fontsize=size, va="top")
            self.fig.text((LEFT + indent) / W, self.y / H, line, fontsize=size, fontweight=weight, va="top",
                          parse_math=False)
            self.y -= lh
        self.y -= gap

    def image(self, path):
        img = plt.imread(path)
        w = TW
        h = w * img.shape[0] / img.shape[1]
        max_h = 4.6                                   # dos figuras por página
        if h > max_h:
            h, w = max_h, max_h * img.shape[1] / img.shape[0]
        self.need(h + 0.5)                            # figura + pie en la misma página
        ax = self.fig.add_axes([(LEFT + (TW - w) / 2) / W, (self.y - h) / H, w / W, h / H])
        ax.imshow(img, interpolation="none")
        ax.axis("off")
        self.y -= h + 0.15

    def table(self, rows):
        n = len(rows[0])
        first = 0.46 if n > 2 else 0.5
        widths = [first] + [(1 - first) / (n - 1)] * (n - 1)
        wrapped = [[textwrap.wrap(c, max(8, int(widths[j] * TW * 72 / (8.5 * 0.54)))) or [""] for j, c in enumerate(r)]
                   for r in rows]
        heights = [max(len(c) for c in r) * 0.16 + 0.07 for r in wrapped]
        self.need(sum(heights) + 0.1)
        for i, (r, h) in enumerate(zip(wrapped, heights)):
            x = LEFT
            for j, cell in enumerate(r):
                self.fig.text((x + 0.04) / W, (self.y - 0.03) / H, "\n".join(cell), fontsize=8.5, va="top",
                              fontweight="bold" if i == 0 else "normal", parse_math=False)
                x += widths[j] * TW
            self.y -= h
            self.fig.add_artist(plt.Line2D([LEFT / W, (W - RIGHT) / W], [self.y / H] * 2, lw=0.8 if i == 0 else 0.3,
                                           color="#555"))
        self.y -= 0.15


def clean(s):
    return re.sub(r"\*\*|`|(?<!\w)\*|\*(?!\w)", "", s)


def main():
    lines = (ROOT / "INFORME.md").read_text(encoding="utf-8").splitlines()
    with PdfPages(ROOT / "INFORME.pdf") as pdf:
        d = Doc(pdf)
        i = 0
        while i < len(lines):
            ln = lines[i]
            if ln.startswith("|"):
                rows = []
                while i < len(lines) and lines[i].startswith("|"):
                    cells = [clean(c.strip()) for c in lines[i].strip("|").split("|")]
                    if not all(set(c) <= set("-: ") for c in cells):
                        rows.append(cells)
                    i += 1
                d.table(rows)
                continue
            if m := re.match(r"!\[(.*?)\]\((.+?)\)", ln):
                d.image(ROOT / m[2])
                d.text(m[1], size=8.5, gap=0.18)             # pie de figura
            elif ln.startswith("#"):
                level = len(ln) - len(ln.lstrip("#"))
                d.need(1.0)
                d.y -= 0.08
                d.text(clean(ln.lstrip("# ")), size={1: 17, 2: 13}.get(level, 11), weight="bold", gap=0.1)
            elif m := re.match(r"(\d+\.|-) (.*)", ln):
                d.text(clean(m[2]), indent=0.35, bullet="•" if m[1] == "-" else m[1], gap=0.03)
            elif ln.strip():
                d.text(clean(ln))
            i += 1
        d.close()
        print(f"INFORME.pdf: {d.page} páginas")


if __name__ == "__main__":
    main()
