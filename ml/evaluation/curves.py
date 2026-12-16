"""Draw training loss and held-out confidence reliability from aggregate reports."""

import json
import math

from ml.evaluation.final import FINAL, FREEZE, MODELS


def main() -> None:
    val = json.loads(FREEZE.read_text())["models"]
    test = json.loads(FINAL.read_text())["models"]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 550" font-family="sans-serif" fill="#18324a"><rect width="960" height="550" fill="white"/>'
    ]
    for i, name in enumerate(("lstm", "distilbert", *MODELS)):
        x = 60 + 230 * (i % 4) if i >= 2 else 60 + 460 * i
        y = 485 if i >= 2 else 214
        w = 170 if i >= 2 else 370
        svg.append(
            f'<text x="{x}" y="{y - 177}" font-weight="bold">{name.upper()}</text><path d="M{x} {y - 160}v160h{w}" stroke="#8495ab" fill="none"/>'
        )
        if i < 2:
            history = val[name]["artifact"]["history"]
            for key, color in [
                ("train_loss", "#007e77"),
                ("validation_loss", "#bc4a10"),
            ]:
                points = []
                for j, row in enumerate(history):
                    a = x + w * j / (len(history) - 1)
                    b = y - 40 * (math.log10(row[key]) + 3)
                    points.append(f"{a},{b}")
                    if key == "train_loss":
                        svg.append(
                            f'<text x="{a}" y="{y + 18}" text-anchor="middle">{j + 1}</text>'
                        )
                svg.append(
                    f'<polyline points="{" ".join(points)}" fill="none" stroke="{color}" stroke-width="3"/>'
                )
            for k in range(5):
                svg.append(
                    f'<text x="{x - 6}" y="{y - 40 * k + 4}" text-anchor="end" font-size="12">{10 ** (k - 3)}</text>'
                )
        else:
            svg.append(
                f'<path d="M{x} {y}l170 -160" stroke="#8495ab" stroke-dasharray="4 3"/><text x="{x}" y="{y + 17}">0</text><text x="{x + 165}" y="{y + 17}">1</text><text x="{x - 16}" y="{y - 150}">1</text>'
            )
            for _, n, confidence, accuracy in test[name]["calibrated"]["bins"]:
                svg.append(
                    f'<circle cx="{x + w * confidence}" cy="{y - 160 * accuracy}" r="4" fill="#007e77"><title>{n} examples</title></circle>'
                )
    svg.append(
        '<text x="60" y="264">Log loss by epoch · <tspan fill="#007e77">Training</tspan> / <tspan fill="#bc4a10">Validation</tspan></text><text x="60" y="535">Holdout reliability · Mean confidence (x) vs. accuracy (y) per nonempty bin. Dashed line = perfect calibration.</text></svg>'
    )
    FINAL.with_name("curves.v1.svg").write_text("\n".join(svg) + "\n")


if __name__ == "__main__":
    main()
