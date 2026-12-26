"""Who to tell. Every entry says where the contact was published.

Phone numbers change and lists on the web go stale, so the panel asks the
person sending to ring the office first. Phones come before email on purpose:
after the 2024 Wayanad disaster the district office said that a warning posted
in a chat group had never reached it officially.
"""

GSI = {"name": "Geological Survey of India, landslide reports", "phone": "", "email": "",
       "how": "Report the slide in the Bhooskhalan app or on bhusanket.gsi.gov.in.",
       "source": "https://bhusanket.gsi.gov.in"}

OFFICES = {
    "wayanad": [
        {"name": "District Emergency Operations Centre, Wayanad", "phone": "1077 or 04936 204151",
         "email": "deocwyd@gmail.com", "how": "",
         "source": "https://www.onmanorama.com/news/kerala/2024/11/28/hume-centre-warnings-illegitimate-meant-discouraged-wayanad-collectorate.html"},
        GSI],
    "dharali": [
        {"name": "State Emergency Operation Centre, Uttarakhand", "phone": "1070 or 0135 2710334", "email": "", "how": "",
         "source": "https://usdma.uk.gov.in/"},
        {"name": "District Emergency Operation Centre, Uttarkashi", "phone": "1077 or 01374 222722",
         "email": "ddmauttarkashi@gmail.com", "how": "",
         "source": "https://www.indiacustomercare.com/uttarakhand-dmmc-0135-2710-334"},
        GSI],
}


def offices(site: str) -> list[dict]:
    return OFFICES.get(site, [])
