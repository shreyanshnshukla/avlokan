"""Hill areas that are watched, and the disasters used to test the method.

Each area contains a landslide whose position others have published, so a run
starts by proving it can find that one before anything new is believed.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..config import AOI


@dataclass(frozen=True)
class Event:
    date: str               # local date of the disaster
    name: str
    lat: float              # a point others published inside the slide
    lon: float
    source: str


HILLS: dict[str, AOI] = {
    "wayanad": AOI("wayanad", "Wayanad hills", 11.487, 76.148, 0.04, verified=True, tags=("hills",),
                   notes="Mundakkai, Chooralmala and Vellarimala, Kerala."),
    "dharali": AOI("dharali", "Dharali and Harsil", 31.03, 78.785, 0.045, verified=True, tags=("hills",),
                   notes="Kheer Gad and the Bhagirathi valley, Uttarkashi, Uttarakhand."),
}
EVENTS: dict[str, Event] = {
    "wayanad": Event("2024-07-30", "Wayanad landslide, 30 July 2024", 11.46544, 76.13576,
                     "https://eos.org/thelandslideblog/wayanad-landslides"),
    "dharali": Event("2025-08-05", "Dharali debris flow, 5 August 2025", 31.0406, 78.7817,
                     "https://ndem.nrsc.gov.in/documents/Disaster_Document/2025/UK/uklandslide50dsc06082025/"
                     "uklandslide50dsc06082025_vap1.pdf"),
}


@dataclass(frozen=True)
class RainPoint:
    key: str
    name: str               # the place the forecast is read for
    district: str
    state: str
    lat: float
    lon: float


# One forecast point in the hills of each district. A warning is about slopes
# near that point; rain in the mountains changes within a few kilometres.
RAIN_POINTS = [RainPoint(*p) for p in [
    ("wayanad", "Meppadi and Mundakkai", "Wayanad", "Kerala", 11.49, 76.14),
    ("idukki", "Munnar", "Idukki", "Kerala", 10.09, 77.06),
    ("nilgiris", "Coonoor", "The Nilgiris", "Tamil Nadu", 11.35, 76.80),
    ("kodagu", "Madikeri", "Kodagu", "Karnataka", 12.42, 75.74),
    ("raigad", "Mahad and Poladpur", "Raigad", "Maharashtra", 18.02, 73.50),
    ("uttarkashi", "Dharali and Harsil", "Uttarkashi", "Uttarakhand", 31.04, 78.78),
    ("chamoli", "Joshimath", "Chamoli", "Uttarakhand", 30.55, 79.56),
    ("rudraprayag", "Kedarnath valley", "Rudraprayag", "Uttarakhand", 30.60, 79.05),
    ("pithoragarh", "Munsiyari", "Pithoragarh", "Uttarakhand", 30.07, 80.24),
    ("shimla", "Shimla", "Shimla", "Himachal Pradesh", 31.10, 77.17),
    ("mandi", "Mandi", "Mandi", "Himachal Pradesh", 31.71, 76.93),
    ("kullu", "Manali", "Kullu", "Himachal Pradesh", 32.24, 77.19),
    ("darjeeling", "Darjeeling", "Darjeeling", "West Bengal", 27.04, 88.26),
    ("kalimpong", "Kalimpong", "Kalimpong", "West Bengal", 27.06, 88.47),
    ("mangan", "Mangan", "Mangan", "Sikkim", 27.51, 88.53),
    ("tamenglong", "Noney", "Noney", "Manipur", 24.85, 93.62),
    ("kozhikode", "Vilangad", "Kozhikode", "Kerala", 11.73, 75.79),
    ("uttarakannada", "Shirur and Ankola", "Uttara Kannada", "Karnataka", 14.69, 74.43),
    ("pune", "Malin and Bhimashankar", "Pune", "Maharashtra", 19.16, 73.69),
    ("tehri", "Ghansali", "Tehri Garhwal", "Uttarakhand", 30.43, 78.65),
    ("chamba", "Bharmour", "Chamba", "Himachal Pradesh", 32.44, 76.54),
    ("kinnaur", "Nigulsari", "Kinnaur", "Himachal Pradesh", 31.55, 77.95),
    ("ramban", "Ramban", "Ramban", "Jammu and Kashmir", 33.24, 75.24),
    ("aizawl", "Aizawl", "Aizawl", "Mizoram", 23.73, 92.72),
    ("papumpare", "Itanagar", "Papum Pare", "Arunachal Pradesh", 27.09, 93.61),
    ("eastkhasi", "Cherrapunji", "East Khasi Hills", "Meghalaya", 25.28, 91.72),
]]
