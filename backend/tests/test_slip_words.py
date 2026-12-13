import pytest
from app import voice_agent as va
@pytest.mark.parametrize("q", ["இந்த மாத சம்பள சீட்டு காட்டு", "சம்பள சீட்டு திற", "கூலி சீட்டு காட்டு", "இந்த வார சம்பள சீட்டு காட்டு",
    "ଏହି ମାସର ମଜୁରି ସ୍ଲିପ୍ ଦେଖାଅ", "ମଜୁରି ସ୍ଲିପ୍ ଖୋଲ", "এই মাসের স্লিপ দেখাও", "ఈ నెల స్లిప్ చూపించు", "ಈ ತಿಂಗಳ ಸ್ಲಿಪ್ ತೋರಿಸು",
    "ഈ മാസത്തെ സ്ലിപ്പ് കാണിക്കൂ", "इस महीने की पर्ची दिखाओ", "show this month's wage slip"])
def test_slip(q):
    r = va.rule_intent(q) or {}
    assert r.get("intent") == "open" and r.get("screen") == "slip", (q, r)
@pytest.mark.parametrize("q", ["फोटो लो", "புகைப்படம் எடு", "கணக்கு திற", "புகார் திற", "ଖାତା ଖୋଲ", "ଅଭିଯୋଗ ଖୋଲ", "ହୋମ୍ କୁ ଯାଅ"])
def test_others(q):
    r = va.rule_intent(q) or {}
    assert r.get("screen") != "slip", (q, r)

