"""Generate the synthetic sample PDFs and their golden question sets.

    docker compose exec api python -m scripts.generate_samples

Writes samples/documents/*.pdf and samples/goldsets/*.json. The output is deterministic, so the
committed files only change when this script changes.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from app.settings import get_settings
from scripts.samples import finance, hr, manual
from scripts.samples.common import GoldSet, write_goldset

SAMPLES = [finance, hr, manual]


def generate(samples_dir: Path) -> list[tuple[Path, Path, GoldSet]]:
    documents = samples_dir / "documents"
    goldsets = samples_dir / "goldsets"
    documents.mkdir(parents=True, exist_ok=True)
    written = []
    for module in SAMPLES:
        pdf_path = documents / module.FILENAME
        module.build(pdf_path)
        written.append((pdf_path, write_goldset(module.GOLDSET, goldsets), module.GOLDSET))
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=None, help="Samples folder (default: settings)")
    args = parser.parse_args()
    out = args.out or get_settings().samples_dir
    for pdf_path, gold_path, goldset in generate(out):
        size_kb = pdf_path.stat().st_size / 1024
        print(
            f"{pdf_path.name:38} {size_kb:6.1f} KB   {len(goldset.items):2} questions -> {gold_path.name}"
        )


if __name__ == "__main__":
    main()
