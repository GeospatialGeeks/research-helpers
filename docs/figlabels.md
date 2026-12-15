# figlabels

`repel(ax, texts, anchors=None, axis="xy", pad=2.0)` moves overlapping matplotlib text labels apart until their boxes no longer touch, and draws a thin leader line back to the point when a label had to move. `axis="y"` keeps labels at their x (timelines). Plain matplotlib; no extra package.

```python
from research_helpers.figlabels import repel
labels = [ax.text(x, y, name, ha="center", va="center") for name, (x, y) in pos.items()]
repel(ax, labels, list(pos.values()))
```

Used by the PhD review: keyword co-occurrence network (fig06), country collaboration network (figS8), timeline (fig09).
