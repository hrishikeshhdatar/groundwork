"""Opens a PDF, Word, Excel or text file and gives back what a reader would see: tables with their cells, and lines of text.
It decides nothing about who is a prospect. That is bulk.py's job."""
import csv
import io
import re
import zipfile
from datetime import date, datetime

from bs4 import BeautifulSoup

MOST_BYTES = 4_000_000  # Vercel refuses requests over 4.5 MB.
MOST_COLS = 80  # One letter in the last cell of a sheet makes it 16,384 columns wide.
MOST_XML = 14_000_000  # Unpacked. A list of 200 people takes far less than one.
MOST_PAGES = 40
MOST_ROWS = 5000
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class CantRead(Exception):
    """Says in plain words what's wrong with the file and what to do."""


def table(place: str, rows: list[tuple[str, list[str]]]) -> dict:
    return {"kind": "table", "place": place, "rows": [[p, c] for p, c in rows]}


def lines(place: str, text: list[str]) -> dict:
    return {"kind": "text", "place": place, "lines": text}


def tidy(v) -> str:
    return re.sub(r"[ \t\u00a0]+", " ", str(v if v is not None else "")).strip()


def open_file(data: bytes, name: str = "") -> tuple[str, list[dict], list[str]]:
    """What kind of file it is, its contents, and what the rep should know. It goes by the contents, because endings lie."""
    if not data.strip():
        raise CantRead("This file is empty.")
    if len(data) > MOST_BYTES:
        raise CantRead("This file is too big. The most is 4 MB. Split it, or copy the names and paste them.")
    if data[:1024].lstrip()[:5] == b"%PDF-" or b"%PDF-" in data[:1024]:
        return "PDF", *_pdf(data)
    if data[:4] == b"PK\x03\x04":
        return _zipped(data)
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        if "EncryptedPackage".encode("utf-16-le") in data:
            raise CantRead("This file is locked with a password. Save a copy without one and try again.")
        if "WordDocument".encode("utf-16-le") in data:
            raise CantRead("This is an old Word file (.doc). Open it, save it as .docx, and try again.")
        return "Excel", *_xls(data)
    if data[:5] == b"{\\rtf":
        raise CantRead("This is an RTF file. Open it, save it as .docx, and try again.")
    if data[:4] in (b"\x89PNG", b"GIF8", b"RIFF") or data[:3] == b"\xff\xd8\xff" or data[4:8] == b"ftyp":
        raise CantRead("This is a picture, and pictures can't be read here. Paste the names as text.")
    text = decode(data)
    if re.search(r"<table\b", text[:200_000], re.I):  # Many tools export a web page and call it .xls.
        soup = BeautifulSoup(text, "lxml")
        found = [table(f"table {i}", [(f"row {j}", [tidy(c.get_text(" ")) for c in tr.find_all(["td", "th"])]) for j, tr in enumerate(t.find_all("tr"), 1)]) for i, t in enumerate(soup.find_all("table"), 1)]
        return "Table", found, []
    return ("CSV" if re.search(r"\.(csv|tsv)$", name, re.I) else "Text"), [{"kind": "plain", "place": "", "text": text}], []


def decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    if data[:3000].count(0) > len(data[:3000]) // 4:
        return data.decode("utf-16-le", "replace")
    if b"\0" in data[:3000]:
        raise CantRead("This kind of file can't be read. Use PDF, Word (.docx), Excel, CSV or text.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


# Word and Excel ------------------------------------------------------------------------------
def _zipped(data: bytes):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        inside = {i.filename: i for i in z.infolist()}
        words = [n for n in inside if n.lower().endswith((".xml", ".rels", ".vml"))]
        if len(inside) > 3000 or sum(inside[n].file_size for n in words) > MOST_XML:
            raise CantRead("This file unpacks to something far too big. Copy the names and paste them.")
        for n in words:  # The whole of each, because a comment in front can push the dangerous part back. Without its zero bytes, a second way of writing letters is covered too.
            if b"<!DOCTYPE" in z.read(n).replace(b"\0", b"").upper():
                raise CantRead("This file is damaged or unsafe, so it wasn't opened.")
        if "word/document.xml" in inside:
            return "Word", *_docx(z)
        if "xl/workbook.xml" in inside:
            return "Excel", *_xlsx(data)
    except CantRead:
        raise
    except Exception:
        raise CantRead("This file is damaged and can't be opened. Save it again, or copy the names and paste them.")
    if "ppt/presentation.xml" in inside:
        raise CantRead("PowerPoint files can't be read here. Save it as PDF and try again.")
    if any(n.startswith("Index/") for n in inside) or "content.xml" in inside:
        raise CantRead("This kind of file can't be read here. Save it as Excel, Word or PDF and try again.")
    if any(n.endswith("workbook.bin") for n in inside):
        raise CantRead("This is a binary Excel file (.xlsb). Save it as .xlsx and try again.")
    raise CantRead("This is a zip file. Unpack it first, then choose one file.")


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (datetime, date)):
        return v.isoformat()[:10]
    return "\n".join(tidy(x) for x in str(v).split("\n") if x.strip())


def _xlsx(data: bytes):
    import warnings

    import openpyxl
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        book = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        formulas = None
    out, notes, hidden, blank = [], [], 0, 0
    for ws in book.worksheets:
        if ws.sheet_state != "visible":
            if any(any(c is not None for c in r) for r in ws.iter_rows(values_only=True, max_row=5, max_col=MOST_COLS)):
                notes.append(f"The hidden sheet “{ws.title}” was left out.")
            continue
        fill = {}
        for m in ws.merged_cells.ranges:  # A company merged over five rows belongs to all five.
            if m.max_row > m.min_row and m.max_row - m.min_row < 2000:
                top = ws.cell(m.min_row, m.min_col).value
                fill.update({(r, m.min_col): top for r in range(m.min_row + 1, m.max_row + 1)})
        rows = []
        for r in ws.iter_rows(max_row=min(ws.max_row or 1, MOST_ROWS), max_col=min(ws.max_column or 1, MOST_COLS)):
            if not any(c.value is not None for c in r):
                continue
            n = r[0].row
            if ws.row_dimensions[n].hidden:
                hidden += 1
                continue
            cells = []
            for c in r:
                v = _cell(c.value if c.value is not None else fill.get((n, c.column)))
                url = c.hyperlink.target if c.hyperlink and c.hyperlink.target else ""
                if v and re.fullmatch(r"(?:website|site|link|web|visit|url|homepage|email|mail)", v, re.I) and url:
                    v = url.removeprefix("mailto:")  # The cell says “Website”, and the address is behind it.
                cells.append(v)
            rows.append((f"{ws.title}, row {n}" if len(book.worksheets) > 1 else f"row {n}", cells))
        if rows:
            out.append(table(ws.title, rows))
    if hidden:
        notes.append(f"{hidden} hidden {'row was' if hidden == 1 else 'rows were'} left out, as in Excel. Unhide or clear the filter to include them.")
    formulas = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
    for ws in formulas.worksheets:
        if ws.sheet_state == "visible" and ws.title in book.sheetnames:
            seen = book[ws.title]
            for r in ws.iter_rows(max_row=300, max_col=MOST_COLS):
                blank += sum(isinstance(c.value, str) and c.value.startswith("=") and seen.cell(c.row, c.column).value is None for c in r if getattr(c, "row", None))
    if blank:
        notes.append(f"{blank} {'cell holds a formula' if blank == 1 else 'cells hold formulas'} with no saved result. Open the file in Excel, save it, and add it again.")
    return out, notes


def _xls(data: bytes):
    import xlrd
    try:
        book = xlrd.open_workbook(file_contents=data, logfile=io.StringIO())
    except Exception as e:
        raise CantRead("This file is locked with a password. Save a copy without one and try again." if "ncrypt" in str(e) else "This file is damaged and can't be opened. Save it as .xlsx and try again.")
    out = []
    for ws in book.sheets():
        if ws.visibility:
            continue
        rows = []
        for i in range(min(ws.nrows, MOST_ROWS)):
            cells = [_cell(xlrd.xldate_as_datetime(c.value, book.datemode) if c.ctype == 3 else None if c.ctype in (0, 5, 6) else c.value) for c in ws.row(i)]
            if any(cells):
                rows.append((f"{ws.name}, row {i + 1}" if book.nsheets > 1 else f"row {i + 1}", cells))
        if rows:
            out.append(table(ws.name, rows))
    return out, []


def _docx(z: zipfile.ZipFile):
    from lxml import etree
    root = etree.fromstring(z.read("word/document.xml"), etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False))
    gone = {_W + "del", _W + "moveFrom"}

    def text(el) -> str:
        """What is shown. Deleted and hidden words aren't, and a text box is stored twice."""
        out = []

        def walk(e):
            if e.tag in gone or e.tag == "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback":
                return
            if e.tag == _W + "r" and e.find(f"{_W}rPr/{_W}vanish") is not None:
                return
            if e.tag == _W + "t":
                out.append(e.text or "")
            elif e.tag == _W + "tab":
                if e.getparent().tag == _W + "r":
                    out.append("\t")
            elif e.tag in (_W + "br", _W + "cr"):
                out.append("\n")
            elif e.tag == _W + "noBreakHyphen":
                out.append("-")
            elif e.tag == _W + "p" and out:
                out.append("\n")
            for c in e:
                if isinstance(c.tag, str):
                    walk(c)
        walk(el)
        return "".join(out)

    out: list[dict] = []

    def read_table(t):
        rows, above, n = [], {}, sum(b["kind"] == "table" for b in out) + 1
        for i, tr in enumerate(t.iter(_W + "tr"), 1):
            if next(tr.iterancestors(_W + "tbl")) is not t:
                continue
            cells, col = [], 0
            for tc in tr.iter(_W + "tc"):
                if next(tc.iterancestors(_W + "tr")) is not tr:
                    continue
                pr = tc.find(_W + "tcPr")
                span = pr.find(_W + "gridSpan") if pr is not None else None
                merge = pr.find(_W + "vMerge") if pr is not None else None
                v = "\n".join(x for x in (tidy(x) for x in text(tc).split("\n")) if x)
                if merge is not None and merge.get(_W + "val") != "restart":
                    v = v or above.get(col, "")
                above[col] = v
                wide = int(span.get(_W + "val", "1")) if span is not None else 1
                cells += [v] + [""] * (min(wide, 50) - 1)
                col += wide
            if any(cells):
                rows.append((f"table {n}, row {i}", cells))
        if rows:
            out.append(table(f"table {n}", rows))

    def body(el):
        for e in el:
            if e.tag == _W + "tbl":
                read_table(e)
            elif e.tag == _W + "p":
                got = [x.strip(" ") for x in text(e).split("\n")] or [""]
                if not out or out[-1]["kind"] != "text":
                    out.append(lines("", []))
                out[-1]["lines"] += got
            elif e.tag in (_W + "sdt", _W + "sdtContent", _W + "ins", _W + "customXml", _W + "smartTag"):
                body(e)
    body(root.find(_W + "body"))
    return [b for b in out if b["kind"] == "table" or any(x.strip() for x in b["lines"])], []


# PDF -----------------------------------------------------------------------------------------
def small_enough(data: bytes) -> None:
    """A tiny PDF can unpack to gigabytes. Each packed part is opened piece by piece, and counting stops at the limit."""
    import zlib
    words = rest = 0
    for m in re.finditer(rb"stream\r?\n", data):
        if data[m.start() - 3:m.start()] == b"end":
            continue
        part, n, text = zlib.decompressobj(), 0, False
        try:
            left = data[m.end():]
            while left and n < 90_000_000:
                out = part.decompress(left, 1_000_000)
                if not out:
                    break
                if n == 0 and out[:2] in (b"x\x9c", b"x\xda", b"x\x01", b"x^"):
                    raise CantRead("This PDF is packed in an unusual way, so it wasn't opened. Copy the names and paste them.")
                text = text or b" Tj" in out or b"TJ" in out or b"/Type" in out
                n += len(out)
                left = part.unconsumed_tail
                if text and words + n > 6_000_000:
                    break
        except zlib.error:
            pass
        words, rest = words + (n if text else 0), rest + (0 if text else n)
        if words > 6_000_000 or rest > 90_000_000:
            raise CantRead("This PDF unpacks to something far too big. Copy the names and paste them.")


def _pdf(data: bytes):
    import logging

    import pdfplumber
    logging.getLogger("pdfminer").setLevel(logging.ERROR)
    small_enough(data)
    out, notes, bare, garbled, letters = [], [], [], 0, 0
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
        pages = pdf.pages
    except Exception as e:
        if "assword" in repr(e) or "assword" in repr(e.__cause__) or "assword" in repr(e.args):
            raise CantRead("This PDF is locked with a password. Save a copy without one and try again.")
        raise CantRead("This PDF is damaged and can't be opened. Copy the names and paste them.")
    for n, page in enumerate(pages[:MOST_PAGES], 1):
        place = f"page {n}"
        try:
            page = page.dedupe_chars()  # Some programs print a letter twice to make it bold.
            if len(page.chars) < 5:
                bare.append(n)
                continue
            letters += len(page.chars)
            garbled += sum(c["text"].startswith("(cid:") or c["text"] == "\ufffd" or "\ue000" <= c["text"][:1] <= "\uf8ff" for c in page.chars)
            boxes = []
            for t in page.find_tables():
                rows = [[_cell(c) for c in r] for r in t.extract(x_tolerance_ratio=0.15)]
                if len(rows) > 1 and max(len(r) for r in rows) > 1 and sum(bool(c) for r in rows for c in r) > len(rows):
                    out.append(table(place, [(place, r) for r in rows if any(r)]))
                    boxes.append(t.bbox)
            rest = page.filter(lambda o: not any(b[0] <= (o.get("x0", 0) + o.get("x1", 0)) / 2 <= b[2] and b[1] <= (o.get("top", 0) + o.get("bottom", 0)) / 2 <= b[3] for b in boxes)) if boxes else page
            got = _laid_out(rest, place)
            out += got
        finally:
            page.close()
    if letters and garbled > letters * .2:
        raise CantRead("The letters in this PDF can't be decoded. Open it, copy the names, and paste them.")
    if not out:
        raise CantRead("This PDF holds pictures of pages, not text, so there is nothing to read. Paste the names, or use the original file.")
    if bare:
        notes.append(f"Page{'s' if len(bare) > 1 else ''} {', '.join(map(str, bare[:8]))} {'have' if len(bare) > 1 else 'has'} no text, only a picture or nothing, and {'were' if len(bare) > 1 else 'was'} left out.")
    if len(pages) > MOST_PAGES:
        notes.append(f"Only the first {MOST_PAGES} of {len(pages)} pages were read.")
    return out, notes


def _laid_out(page, place: str) -> list[dict]:
    """Words back into lines. A wide gap in a line is a new column, even when no line is drawn."""
    rows: list[list[dict]] = []
    for w in sorted(page.extract_words(x_tolerance_ratio=0.15, extra_attrs=["size"]), key=lambda w: (round((w["top"] + w["bottom"]) / 2), w["x0"])):
        mid = (w["top"] + w["bottom"]) / 2
        if rows and abs(mid - (rows[-1][0]["top"] + rows[-1][0]["bottom"]) / 2) < max(2.5, w["size"] * .35):
            rows[-1].append(w)
        else:
            rows.append([w])
    out = []
    for r in rows:
        parts: list[dict] = []
        for w in sorted(r, key=lambda w: w["x0"]):
            if parts and w["x0"] - parts[-1]["x1"] < max(w["size"], 6) * .95:
                parts[-1].update(text=f"{parts[-1]['text']} {w['text']}", x1=w["x1"])
            else:
                parts.append({"text": w["text"], "x0": w["x0"], "x1": w["x1"], "top": w["top"], "size": w["size"]})
        out.append(parts)
    if not out:
        return []
    text, last, begun, mark = [], None, 0, re.compile(r"\s*(?:\d{1,3}[.)]|[-*•‣▪●◦–])\s")
    for parts in out:
        if last is not None and parts[0]["top"] - last["top"] > last["size"] * 1.9:
            text.append("")  # A gap between blocks means something, such as one person ending and the next beginning.
        line = "\t".join(p["text"] for p in parts)
        if text and text[-1] and mark.match(text[-1]) and not mark.match(line) and parts[0]["x0"] > begun + 4:
            text[-1] = text[-1] + ("" if re.search(r"\w-$", text[-1]) else " ") + line  # The second line of a bullet.
        else:
            text.append(line)
            begun = parts[0]["x0"]
        last = parts[0]
    return [{**lines(place, text), "columns": out}]


def as_csv(text: str) -> list[list[str]]:
    head = text.split("\n", 1)[0]
    mark = max("\t;|,", key=lambda m: (head.count(m), m == "\t"))  # Excel in much of Europe writes semicolons, and a pasted sheet has tabs.
    return list(csv.reader(io.StringIO(text), delimiter=mark))


def plain_pdf(data: bytes) -> str:
    """The text of a PDF with a side column, one column after the other. LinkedIn's own profile PDF looks like that."""
    import pdfplumber
    if b"%PDF-" not in data[:1024]:
        raise CantRead("This isn't a PDF. On the LinkedIn profile, choose More, then Save to PDF.")
    small_enough(data)
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
        side, rest = [], []
        for page in pdf.pages[:12]:
            words = page.extract_words(x_tolerance_ratio=0.15)
            cut = None
            for x in range(int(page.width * .2), int(page.width * .5), 4):  # An empty strip from top to bottom, with words on both sides.
                left = sum(w["x1"] <= x for w in words)
                if left > 2 and len(words) - left > 2 and not any(w["x0"] < x + 4 and w["x1"] > x for w in words):
                    cut = x + 2
                    break
            if cut:
                side.append(page.crop((0, 0, cut, page.height)).extract_text(x_tolerance_ratio=0.15) or "")
                rest.append(page.crop((cut, 0, page.width, page.height)).extract_text(x_tolerance_ratio=0.15) or "")
            else:
                rest.append(page.extract_text(x_tolerance_ratio=0.15) or "")
        return "\n".join(side + rest)
    except CantRead:
        raise
    except Exception:
        raise CantRead("This PDF can't be opened. Save the profile again and try once more.")
