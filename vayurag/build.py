"""Build the passage corpus and its embeddings from the source documents.

    python -m vayurag.build           # passages only (vayurag/corpus.jsonl)
    python -m vayurag.build --embed   # also embed them (needs GOOGLE_API_KEY)

The documents are downloaded by hand into data/external/docs (see SOURCES) and
read with `pdftotext`. The app needs neither: the built files are committed."""
from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import time
from pathlib import Path

import numpy as np

from . import tables, text

HERE = Path(__file__).parent
DOCS = HERE.parent / "data" / "external" / "docs"
CORPUS = HERE / "corpus.jsonl"
VECTORS = HERE / "embeddings.npz"

# file, title shown in citations, address, pages worth indexing (None: all)
SOURCES = [
    ("who_aqg_summary.pdf", "WHO global air quality guidelines 2021, executive summary",
     "https://iris.who.int/handle/10665/345334", None),
    ("who_aqg_full.pdf", "WHO global air quality guidelines 2021",
     "https://iris.who.int/handle/10665/345329", [(7, 48), (97, 222)]),
    ("cpcb_naaqs.pdf", "CPCB National Ambient Air Quality Status, 2019",
     "https://static.pib.gov.in/WriteReadData/userfiles/NAAQS.pdf", [(4, 17)]),
    ("mohfw_advisory_2025.pdf", "Health Ministry advisory on air pollution and health, 2025",
     "https://ncdc.mohfw.gov.in/uploads/pdf/air2.pdf", None),
    ("ncap_2019.pdf", "National Clean Air Programme, 2019",
     "https://moef.gov.in/uploads/2019/05/NCAP_Report.pdf", [(8, 70)]),
    ("airnow_particles.pdf", "US EPA air quality guide for particle pollution",
     "https://document.airnow.gov/air-quality-guide-for-particle-pollution.pdf", None),
    ("airnow_ozone.pdf", "US EPA air quality guide for ozone",
     "https://document.airnow.gov/air-quality-guide-for-ozone.pdf", None),
    ("airnow_aqi_technical.pdf", "US EPA technical assistance document for reporting the AQI",
     "https://document.airnow.gov/technical-assistance-document-for-the-reporting-of-daily-air-quailty.pdf", None),
    ("pib_grap_2026.html", "CAQM revised Graded Response Action Plan, press release of 29 September 2026",
     "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2316597", None),
]


def pages(path: Path) -> list[str]:
    if path.suffix == ".html":
        raw = re.sub(r"<(script|style).*?</\1>", " ", path.read_text(), flags=re.S)
        body = html.unescape(re.sub(r"<[^>]+>", " ", raw))
        start = body.find("CAQM Approves Revised GRAP")
        end = body.find("(Release ID", start)
        return [body[start:end if end > start else start + 6000]]
    out = subprocess.run(["pdftotext", "-enc", "UTF-8", str(path), "-"], check=True, capture_output=True, text=True)
    return out.stdout.split("\f")


def passages() -> list[dict]:
    out = [{"id": e["id"], "title": e["source"], "page": None, "url": None, "text": e["text"]} for e in tables.CORPUS]
    for name, title, url, keep in SOURCES:
        for number, page in enumerate(pages(DOCS / name), 1):
            if keep and not any(a <= number <= b for a, b in keep):
                continue
            for i, chunk in enumerate(text.windows(page, size=220, overlap=40)):
                if text.is_passage(chunk) or (name.endswith(".html") and len(chunk.split()) >= 40):
                    out.append({"id": f"{Path(name).stem}-{number}-{i}", "title": title,
                                "page": number, "url": url, "text": chunk})
    return out


def embed_corpus(docs: list[dict]) -> None:
    from .embed import embed
    have = {}
    if VECTORS.exists():
        saved = np.load(VECTORS)
        have = dict(zip(saved["ids"].tolist(), saved["vectors"].tolist()))
    new = [d for d in docs if d["id"] not in have]  # only these cost quota
    done: list[list[float]] = []
    for start in range(0, len(new), 50):
        batch = [f"{d['title']}. {d['text']}" for d in new[start:start + 50]]
        for wait in (0, 65, 65, 65):
            time.sleep(wait)
            try:
                done.extend(embed(batch, "RETRIEVAL_DOCUMENT"))
                break
            except Exception as error:
                print(f"batch at {start}: {str(error)[:160]}", flush=True)
        else:
            raise SystemExit(f"stopped after {len(done)} passages; no embeddings written")
        print(f"embedded {len(done)}/{len(new)}", flush=True)
    have.update({d["id"]: v for d, v in zip(new, done)})
    np.savez_compressed(VECTORS, vectors=np.asarray([have[d["id"]] for d in docs], dtype=np.float16),
                        ids=np.array([d["id"] for d in docs]))


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--embed", action="store_true")
    options = args.parse_args()
    docs = passages()
    CORPUS.write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in docs))
    for title in dict.fromkeys(d["title"] for d in docs):
        print(f"{sum(d['title'] == title for d in docs):5}  {title}")
    print(len(docs), "passages")
    if options.embed:
        embed_corpus(docs)


if __name__ == "__main__":
    main()
