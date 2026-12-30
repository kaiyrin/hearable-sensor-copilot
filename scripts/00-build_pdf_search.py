"""Turn one PDF into searchable text, one row per page.

Reads:   data/processed/catalog_v1_ring.sqlite   
Output/Writes:  data/processed/search_ring.sqlite      
"""

import sqlite3
import sys
from pathlib import Path

import pypdfium2 as pdfium

# ---------- Part 1: settings ----------
DOC_ID = "BST-BMI270-DS000"
WORD = sys.argv[1] if len(sys.argv) > 1 else "capacitor"

PROJECT = Path(__file__).resolve().parents[1]
CATALOG = PROJECT / "data/processed/catalog_v1_ring.sqlite"
SEARCH = PROJECT / "data/processed/search_ring.sqlite"


# ---------- Part 2: ask the catalog where the PDF is ----------
def find_pdf(doc_id):
    if not CATALOG.exists():
        sys.exit(f"Catalog not found: {CATALOG}")
    # mode=ro means "read only": SQLite refuses every change to the catalog.
    catalog = sqlite3.connect(CATALOG.as_uri() + "?mode=ro", uri=True)
    row = catalog.execute(
        "SELECT file_path FROM document WHERE doc_id = ?", (doc_id,)
    ).fetchone()
    catalog.close()
    if row is None:
        sys.exit(f"{doc_id} is not in the document table.")
    pdf_path = PROJECT / row[0]
    if not pdf_path.exists():
        sys.exit(f"PDF not found: {pdf_path}")
    return pdf_path


# ---------- Part 3: read the text of every page ----------
def read_pages(pdf_path):
    pages = []
    pdf = pdfium.PdfDocument(pdf_path)
    for number, page in enumerate(pdf, start=1):  # the first page is page 1
        text = page.get_textpage().get_text_range()
        # The PDF reader marks a hyphen at the end of a line with a special sign.
        text = text.replace("\ufffe", "-").replace("\r\n", "\n")
        pages.append((number, text))
    pdf.close()
    return pages


# ---------- Part 4: save the pages in the search file ----------
def save_pages(db, doc_id, pages):
    # fts5   = SQLite's built-in word search
    # porter = "capacitor" also finds "capacitors"
    db.execute(
        """CREATE VIRTUAL TABLE IF NOT EXISTS pdf_page USING fts5(
               doc_id UNINDEXED, page UNINDEXED, text,
               tokenize = 'porter unicode61')"""
    )
    # Remove the old rows of this PDF first, so a second run adds no doubles.
    db.execute("DELETE FROM pdf_page WHERE doc_id = ?", (doc_id,))
    db.executemany(
        "INSERT INTO pdf_page (doc_id, page, text) VALUES (?, ?, ?)",
        [(doc_id, number, text) for number, text in pages],
    )
    db.commit()


# ---------- Part 5: search for a word ----------
def search(db, word):
    # The quotes keep a name like fifo_self_wakeup together.
    # ORDER BY rank puts the best match first.
    return db.execute(
        """SELECT doc_id, page, snippet(pdf_page, 2, '[', ']', '...', 14)
           FROM pdf_page WHERE pdf_page MATCH ? ORDER BY rank""",
        ('"' + word.replace('"', "") + '"',),
    ).fetchall()


# ---------- Run ----------
pages = read_pages(find_pdf(DOC_ID))
db = sqlite3.connect(SEARCH)
save_pages(db, DOC_ID, pages)

saved = db.execute(
    "SELECT count(*) FROM pdf_page WHERE doc_id = ?", (DOC_ID,)
).fetchone()[0]
empty = [number for number, text in pages if not text.strip()]
print(f"Pages saved: {saved}")
print(f"Pages without text: {len(empty)}")

hits = search(db, WORD)
print(f'Pages with "{WORD}": {len(hits)}')
for doc_id, page, snippet in hits[:10]:
    print(f"  {doc_id}, page {page}: {' '.join(snippet.split())}")
db.close()