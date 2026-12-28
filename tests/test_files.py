"""Real PDF, Word and Excel files, made on the spot, with a known answer for each."""
import io

import docx
import openpyxl
import pytest
from openpyxl.styles import Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app import config

PEOPLE = [("Jo Park", "Chief Marketing Officer", "Acme", "acme.com"), ("Sam Lee", "Head of Support", "Beta Foods", "betafoods.co.uk"), ("Priya Shah", "VP, Customer Success", "Gamma Ltd", "gamma.io"),
          ("José Núñez-Ortega", "Director of People & Culture", "Delta Health", "deltahealth.org"), ("Anne-Marie O'Neill", "Chief Operating Officer", "Epsilon Logistics", "epsilon.example"),
          ("Ravi Kumar", "Founder", "Zeta Labs", "zeta.in"), ("Li Wei", "Senior Vice President, Global Supply Chain and Procurement", "Eta Industries", "eta.com")]
HEAD = ["Name", "Job Title", "Company", "Website"]


def send(web, data, name="list.bin"):
    from urllib.parse import quote
    return web.post("/api/bulk/file", content=data, headers={"X-File-Name": quote(name), "Content-Type": "application/octet-stream"})


def got(r, n=4):
    assert r.status_code == 200, r.text
    return [tuple(x[k] for k in ("name", "role", "company", "website"))[:n] for x in r.json()["rows"]]


def xlsx(fill):
    b = openpyxl.Workbook()
    fill(b)
    f = io.BytesIO()
    b.save(f)
    return f.getvalue()


def word(fill):
    d = docx.Document()
    fill(d)
    f = io.BytesIO()
    d.save(f)
    return f.getvalue()


def pdf(parts, size=A4):
    f = io.BytesIO()
    SimpleDocTemplate(f, pagesize=size).build(parts)
    return f.getvalue()


def test_excel_as_people_really_make_it(web):
    def fill(b):
        s = b.active
        s.title = "Q1"
        s.append(["Prospects for the first quarter"])
        s.append([])
        s.append(["S.No", "Company Name*", "Contact Person", "Designation", "Phone", "Company Website"])
        s["B3"].font = Font(bold=True)
        for i, (n, r, c, w) in enumerate(PEOPLE, 1):
            s.append([i, c, n, r, 9876543210.0, w])
        s.append(["", "Total", "", "", 7])
        t = b.create_sheet("North")
        t.append(["First Name", "Last Name", "Employer", "Email ID"])
        t.append(["Mei", "Tan", "Theta", "mei@theta.com"])
        t.append(["Al", "Reed", "", "al@gmail.com"])
        t.merge_cells("C2:C3")
        h = b.create_sheet("Old")
        h.append(["Name", "Company"])
        h.append(["Should Not", "Appear"])
        h.sheet_state = "hidden"
        s.row_dimensions[5].hidden = True
    r = send(web, xlsx(fill))
    assert got(r) == [p for i, p in enumerate(PEOPLE) if i != 1] + [("", "", "Total", "")] * 0 + [("Mei Tan", "", "Theta", "theta.com"), ("Al Reed", "", "Theta", "")]
    say = " ".join(r.json()["notes"])
    assert "“Old”" in say and "1 hidden row" in say
    assert r.json()["rows"][0]["place"] == "Q1, row 4" and r.json()["how"] == "rules"


def test_excel_without_column_names_and_with_links(web):
    def fill(b):
        for n, r, c, w in PEOPLE:
            b.active.append([c, w, n, r])
    assert got(send(web, xlsx(fill))) == PEOPLE

    def linked(b):
        b.active.append(["Name", "Company", "Website"])
        b.active.append(["Jo Park", "Acme", "Website"])
        b.active["C2"].hyperlink = "https://acme.com/"
        b.active.append(["=A2", "Beta", ""])
    r = send(web, xlsx(linked))
    assert r.json()["rows"][0]["website"] == "acme.com" and "formula" in " ".join(r.json()["notes"])


def test_word_tables_lists_and_forms(web):
    def fill(d):
        d.add_heading("People to contact", 1)
        t = d.add_table(rows=1, cols=4)
        for c, h in zip(t.rows[0].cells, HEAD):
            c.text = h
        for p in PEOPLE:
            for c, v in zip(t.add_row().cells, p):
                c.text = v
    assert got(send(web, word(fill))) == PEOPLE

    def bullets(d):
        d.add_paragraph("Hello team,")
        for n, r, c, _ in PEOPLE[:3] + PEOPLE[4:6]:
            d.add_paragraph(f"{n} – {r}, {c}", style="List Bullet")
    assert got(send(web, word(bullets)), 1) == [(p[0],) for p in PEOPLE[:3] + PEOPLE[4:6]]

    def form(d):
        t = d.add_table(rows=0, cols=2)
        for n, r, c, w in PEOPLE[:2]:
            for k, v in zip(HEAD, (n, r, c, w)):
                cells = t.add_row().cells
                cells[0].text, cells[1].text = k, v
    assert got(send(web, word(form))) == PEOPLE[:2]


def test_word_ignores_deleted_words(web):
    from docx.oxml import parse_xml
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

    def fill(d):
        p = d.add_paragraph("Jo Park, CMO, ")
        p._p.append(parse_xml(f'<w:del {ns} w:id="1" w:author="x"><w:r><w:delText>Oldco</w:delText></w:r></w:del>'))
        p._p.append(parse_xml(f'<w:ins {ns} w:id="2" w:author="x"><w:r><w:t>Acme</w:t></w:r></w:ins>'))
    assert got(send(web, word(fill)), 3) == [("Jo Park", "CMO", "Acme")]


GRID = TableStyle([("GRID", (0, 0), (-1, -1), .5, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP")])


def test_pdf_with_lines_wrapped_cells_and_two_pages(web):
    st = getSampleStyleSheet()["BodyText"]
    many = [(f"{a} {b}", "Head of Support", f"{b} Foods", f"{b.lower()}.com") for a in ("Jo", "Sam", "Priya", "Ravi", "Mei") for b in ("Park", "Lee", "Shah", "Tan", "Reed", "Kumar", "Stone", "Wells", "Hart", "Voss", "Lund", "Moss")]
    data = PEOPLE + many
    t = Table([HEAD] + [[Paragraph(v.replace("&", "&amp;"), st) for v in p] for p in data], colWidths=[90, 130, 110, 110], repeatRows=1, style=GRID)
    assert got(send(web, pdf([Paragraph("Target accounts", getSampleStyleSheet()["Title"]), t]))) == data


def test_pdf_columns_without_lines(web):
    f = io.BytesIO()
    c = canvas.Canvas(f, pagesize=landscape(A4))
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, 540, "Prospects")
    c.setFont("Helvetica", 10)
    for i, row in enumerate([HEAD] + PEOPLE):
        for x, v in zip((50, 190, 500, 640), row):
            c.drawString(x, 500 - i * 18, v)
    c.drawString(380, 30, "Page 1")
    c.save()
    assert got(send(web, f.getvalue())) == PEOPLE


def test_files_that_cannot_be_read_say_why(web):
    import zipfile
    from pypdf import PdfReader, PdfWriter
    plain = pdf([Paragraph("Jo Park, CMO, Acme", getSampleStyleSheet()["BodyText"])])
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(plain)))
    w.encrypt("secret")
    f = io.BytesIO()
    w.write(f)
    e = io.BytesIO()
    c = canvas.Canvas(e)
    c.rect(10, 10, 100, 100, fill=1)
    c.showPage()
    c.save()
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as x:
        x.writestr("a.txt", "Jo Park")
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as x:
        x.writestr("word/document.xml", '<!DOCTYPE a [<!ENTITY b SYSTEM "file:///etc/passwd">]><a>&b;</a>')
    for data, word_ in [(f.getvalue(), "password"), (e.getvalue(), "pictures of pages"), (b"", "empty"), (z.getvalue(), "zip"), (evil.getvalue(), "unsafe"), (b"%PDF-1.4 broken", "damaged"),
                        (b"PK\x03\x04junk", "damaged"), (b"\x89PNG\r\n" + b"0" * 50, "picture"), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "EncryptedPackage".encode("utf-16-le"), "password"),
                        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 600, "damaged"), (b"MZ\x00\x01\x02binary\x00", "can't be read"), (b"x" * 4_000_001, "too big")]:
        r = send(web, data)
        assert r.status_code in (413, 422) and word_ in r.json()["detail"], (word_, r.text)


def test_a_long_file_is_cut_and_says_so(web):
    def fill(b):
        b.active.append(["Name", "Company"])
        for i in range(230):
            b.active.append([f"Jo Park{'abcdefghijklmnopqrstuvwxyz'[i % 26]}{'abcdefghij'[i // 26]}", "Acme"])
    r = send(web, xlsx(fill)).json()
    assert len(r["rows"]) == config.BULK_LINES and "230 prospects" in r["notes"][0]


def test_csv_in_other_encodings_and_a_web_page_called_xls(web):
    raw = "Name;Company\nJosé Núñez;Acme\n"
    for enc in ("utf-8", "utf-8-sig", "utf-16", "cp1252"):
        assert got(send(web, raw.encode(enc), "a.csv"))[0][0] == "José Núñez", enc
    assert got(send(web, b"<html><table><tr><th>Name</th><th>Company</th></tr><tr><td>Jo Park</td><td>Acme</td></tr></table>", "a.xls"))[0][:3] == ("Jo Park", "", "Acme")


# Running text --------------------------------------------------------------------------------
@pytest.mark.parametrize("line,names", [
    ("Jo Park, CMO, Acme; Sam Lee, Head of Support, Beta Foods", ["Jo Park", "Sam Lee"]), ("Jo Park <jo@acme.com>, Sam Lee <sam@beta.com>", ["Jo Park", "Sam Lee"]),
    ("1. Jo Park, Acme 2. Sam Lee, Beta 3) Mei Tan, Theta", ["Jo Park", "Sam Lee", "Mei Tan"]), ("Jo Park (Acme), Sam Lee (Beta)", ["Jo Park", "Sam Lee"]), ("Park, Jo;CMO;Acme", None)])
def test_several_people_on_one_line(web, line, names):
    rows = web.post("/api/bulk/check", json={"text": line}).json()["rows"]
    assert names is None and len(rows) == 1 or [r["name"] for r in rows] == names


def test_cards_without_an_ai(web):
    rows = web.post("/api/bulk/check", json={"text": "Jo Park\nCMO\nAcme\n\nSam Lee\nHead of Support\nBeta Foods"}).json()["rows"]
    assert [(r["name"], r["role"], r["company"]) for r in rows] == [("Jo Park", "CMO", "Acme"), ("Sam Lee", "Head of Support", "Beta Foods")]


def test_a_sentence_is_read_by_the_ai_and_nothing_is_made_up(web, world):
    say = "Could you write to Jo Park, who runs marketing at Acme, and to Sam Lee? He leads support for Beta Foods. Mei Tan is the CFO of Theta."
    world["ai"]["ListRead"] = [{"entries": [{"name": "Jo Park", "role": "Chief Marketing Officer", "company": "Acme"}, {"name": "Sam Lee", "role": "leads support", "company": "Beta Foods", "website": "betafoods.com"},
                                            {"name": "Elon Musk", "company": "Acme"}, {"name": "", "company": "Tesla"}]}]
    r = web.post("/api/bulk/check", json={"text": say}).json()
    assert [(x["name"], x["role"], x["company"], x["website"]) for x in r["rows"]] == [("Jo Park", "", "Acme", ""), ("Sam Lee", "leads support", "Beta Foods", "")]
    assert r["how"] == "ai" and [m["name"] for m in r["maybe"]] == ["Mei Tan"]


def test_plain_lists_never_ask_the_ai(web, world):
    for t in ("Jo Park, CMO, Acme\nSam Lee - Head of Support at Beta Foods\ngamma.com", "Name,Company\nJo Park,Acme", "Jo Park"):
        assert web.post("/api/bulk/check", json={"text": t}).status_code == 200
    assert not world["prompts"]


def test_a_failing_ai_falls_back_and_says_so(web, world):
    from app.llm import AIProblem
    world["ai"]["ListRead"] = [AIProblem("The AI service is having trouble.")]
    r = web.post("/api/bulk/check", json={"text": "Jo Park, CMO, Acme\nPlease also write to our old friend Sam Lee who is now at Beta Foods"}).json()
    assert r["rows"][0]["name"] == "Jo Park" and "simple rules" in r["notes"][0]


def test_a_company_far_from_the_name_is_flagged(web, world):
    world["ai"]["ListRead"] = [{"entries": [{"name": "Jo Park", "role": "CMO", "company": "Acme"}]}]
    r = web.post("/api/bulk/check", json={"text": "Acme had a good year. " + "The weather was fine and nothing happened at all today. " * 20 + "Someone to write to is Jo Park, a CMO."}).json()
    assert "isn't near" in r["rows"][0]["why"]


def test_the_sample_files_cost_nothing(web):
    for k in ("pdf", "docx", "xlsx"):
        data = (config.ROOT / "static" / "samples" / f"prospects.{k}").read_bytes()
        rows = web.post("/api/bulk/file", content=data, headers={"X-Sample": "1"}).json()["rows"]
        assert len(rows) == 7 and all(r["case"] for r in rows) and [r["state"] for r in rows].count("ok") == 6


def test_a_letter_gives_only_the_prospects(web, world):
    say = ("Hi Rohan, could you write to Leena Kapoor? She heads people operations at Northwind Clinics. Also Tom van Dijk (VP Finance, Corvid Freight).\n"
           "Don't bother Paul Grey, Director at Corvid, he asked us to stop.\nThanks, Aditi Rao, Partnerships Manager, Loopback")
    world["ai"]["ListRead"] = [{"entries": [{"name": "Leena Kapoor", "role": "heads people operations", "company": "Northwind Clinics"}, {"name": "Tom van Dijk", "role": "VP Finance", "company": "Corvid Freight"}]}]
    r = web.post("/api/bulk/check", json={"text": say}).json()
    assert [x["name"] for x in r["rows"]] == ["Leena Kapoor", "Tom van Dijk"] and r["maybe"] == []


def test_a_list_with_one_hard_line_keeps_the_easy_ones(web, world):
    world["ai"]["ListRead"] = [{"entries": [{"name": "Sam Lee", "role": "", "company": "Beta Foods"}]}]
    r = web.post("/api/bulk/check", json={"text": "Jo Park, CMO, Acme\nMei Tan, CFO, Theta\nPlease also write to our old friend Sam Lee who is now at Beta Foods"}).json()
    assert {x["name"] for x in r["rows"]} == {"Jo Park", "Mei Tan", "Sam Lee"}
