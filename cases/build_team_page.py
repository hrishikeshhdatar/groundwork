"""Makes the small team page used by the saved Freshworks examples: names and job titles as shown on
https://www.freshworks.com/company/leadership/ on 27 December 2026, with the same structure (pop-ups
that are hidden from visitors but still in the code). Photos, biographies and styling are left out."""
from pathlib import Path

SHOWN = [("Dennis Woodside", "CEO and President"), ("Kady Srinivasan", "Chief Marketing Officer"), ("Tyler Sloat", "Chief Financial Officer and Chief Operating Officer"),
         ("Enrique Ortegon", "Interim Global Revenue Officer"), ("Johanna Jackman", "Chief People Officer"), ("Murali Swaminathan", "Chief Technology Officer"),
         ("Pam Sergeeff", "Chief Legal Officer and General Counsel"), ("Alex Glanz", "Chief Strategy Officer"), ("Ryan Manning", "Chief Product and Technology Officer"),
         ("Roxanne S. Austin", "Chairperson of the Board"), ("Johanna Flower", "Independent Director"), ("Sameer Gandhi", "Independent Director"),
         ("Randy Gottfried", "Independent Director"), ("Barry Padgett", "Independent Director"), ("Frank Pelzer", "Independent Director"), ("Jennifer Taylor", "Independent Director")]
HIDDEN = ["Dennis Woodside", "Kady Srinivasan", "Johanna Jackman", "Girish Mathrubootham", "Mika Yamamoto"]
html = "<html><head><title>Freshworks Leadership Team and Board of Directors</title></head><body><div id='__next' aria-hidden='true'><h1>Leadership</h1>\n"
html += "\n".join(f"<div><h3>{n}</h3><p>{r}</p></div>" for n, r in SHOWN)
html += "\n</div>\n" + "\n".join(f"<div role='presentation' aria-hidden='true' class='modal'><h5>{n}</h5></div>" for n in HIDDEN) + "\n</body></html>"
(Path(__file__).parent / "freshworks_team.html").write_text(html)
