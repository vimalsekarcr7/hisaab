"""voiceonb: voice onboarding. The worker SAYS their name, home state and work city instead of typing.

  parse(text, language, field=None, expect=None) -> {name, home_state, work_city, work_city_known, confidence,
                                                     source, answer, pin_warning}

Two parsers, merged:
  rules  (offline, deterministic) "mera naam X hai", "my name is X", "मैं X से हूँ", "X में काम" ... in the 12
         worker languages plus romanised Hindi. City / state names in every script map to the app's supported
         cities (wages.CITIES) and to canonical state names. A city we do not support is kept as free text.
  LLM    (sarvam-105b, JSON only) when a key is set and voice is not degraded. It may only FILL gaps the rules left:
         a value must be grounded in what was said (never invented), and null means "not said".

Safety:
  * A PIN is never taken from speech: clauses that mention a PIN or contain digits are dropped before parsing, the
    LLM never sees them, and the response only carries `pin_warning: true` so the screen can say "press it".
  * Nothing is stored here. The confirmed fields go through the normal POST /api/identity/register after the
    spoken consent step. home_state is shown for confirmation only: the workers table has no column for it.
"""
import logging
import re
import unicodedata
from typing import Optional

from . import sarvam, usage
from .config import settings
from .extractor import _parse_llm_json, normalize_digits
from .wages import CITIES

log = logging.getLogger("hisaab.voiceonb")

MAX_TEXT = 500
NAME_MAX = 60

# --------------------------------------------------------------------------- entities

# canonical English name -> aliases (any script; Latin ones match on word boundaries)
STATES = {
    "Bihar": "bihar,बिहार,বিহার,ବିହାର,பீகார்,பிகார்,బీహార్,ಬಿಹಾರ,ബീഹാർ,ബിഹാർ,બિહાર,ਬਿਹਾਰ,বিহাৰ",
    "Uttar Pradesh": "uttar pradesh,u.p.,उत्तर प्रदेश,उत्तरप्रदेश,यूपी,উত্তর প্রদেশ,ଉତ୍ତର ପ୍ରଦେଶ,உத்தர பிரதேசம்,ఉత్తర ప్రదేశ్,ಉತ್ತರ ಪ್ರದೇಶ,ഉത്തർപ്രദേശ്,ઉત્તર પ્રદેશ,ਉੱਤਰ ਪ੍ਰਦੇਸ਼,উত্তৰ প্ৰদেশ",
    "Jharkhand": "jharkhand,झारखंड,झारखण्ड,ঝাড়খণ্ড,ଝାଡ଼ଖଣ୍ଡ,ஜார்கண்ட்,జార్ఖండ్,ಜಾರ್ಖಂಡ್,ജാർഖണ്ഡ്,ઝારખંડ,ਝਾਰਖੰਡ,ঝাৰখণ্ড",
    "Odisha": "odisha,orissa,ओडिशा,ओड़िशा,उड़ीसा,ওড়িশা,ଓଡ଼ିଶା,ଓଡିଶା,ஒடிசா,ఒడిశా,ఒడిషా,ಒಡಿಶಾ,ഒഡീഷ,ઓડિશા,ਓਡੀਸ਼ਾ,ওড়িষ্যা",
    "West Bengal": "west bengal,paschim bangal,bengal,पश्चिम बंगाल,बंगाल,পশ্চিমবঙ্গ,পশ্চিম বঙ্গ,ପଶ୍ଚିମବଙ୍ଗ,மேற்கு வங்கம்,పశ్చిమ బెంగాల్,ಪಶ್ಚಿಮ ಬಂಗಾಳ,പശ്ചിമ ബംഗാൾ,પશ્ચિમ બંગાળ,ਪੱਛਮੀ ਬੰਗਾਲ,পশ্চিমবংগ",
    "Assam": "assam,असम,আসাম,ଅସମ,அசாம்,అస్సాం,ಅಸ್ಸಾಂ,ആസാം,આસામ,ਅਸਾਮ,অসম",
    "Madhya Pradesh": "madhya pradesh,मध्य प्रदेश,मध्यप्रदेश,মধ্যপ্রদেশ,ମଧ୍ୟପ୍ରଦେଶ,மத்திய பிரதேசம்,మధ్యప్రదేశ్,ಮಧ್ಯಪ್ರದೇಶ,മധ്യപ്രദേശ്,મધ્ય પ્રદેશ,ਮੱਧ ਪ੍ਰਦੇਸ਼",
    "Rajasthan": "rajasthan,राजस्थान,রাজস্থান,ରାଜସ୍ଥାନ,ராஜஸ்தான்,రాజస్థాన్,ರಾಜಸ್ಥಾನ,രാജസ്ഥാൻ,રાજસ્થાન,ਰਾਜਸਥਾਨ,ৰাজস্থান",
    "Chhattisgarh": "chhattisgarh,chattisgarh,छत्तीसगढ़,छत्तीसगढ,ছত্তিশগড়,ଛତିଶଗଡ଼,சத்தீஸ்கர்,ఛత్తీస్‌గఢ్,ಛತ್ತೀಸ್‌ಗಢ,ഛത്തീസ്ഗഡ്,છત્તીસગઢ,ਛੱਤੀਸਗੜ੍ਹ",
    "Maharashtra": "maharashtra,महाराष्ट्र,মহারাষ্ট্র,ମହାରାଷ୍ଟ୍ର,மகாராஷ்டிரா,మహారాష్ట్ర,ಮಹಾರಾಷ್ಟ್ರ,മഹാരാഷ്ട്ര,મહારાષ્ટ્ર,ਮਹਾਰਾਸ਼ਟਰ,মহাৰাষ্ট্ৰ",
    "Karnataka": "karnataka,कर्नाटक,কর্ণাটক,କର୍ଣ୍ଣାଟକ,கர்நாடகா,கர்நாடகம்,కర్ణాటక,ಕರ್ನಾಟಕ,കർണാടക,કર્ણાટક,ਕਰਨਾਟਕ",
    "Tamil Nadu": "tamil nadu,tamilnadu,तमिलनाडु,তামিলনাড়ু,ତାମିଲନାଡୁ,தமிழ்நாடு,తమిళనాడు,ತಮಿಳುನಾಡು,തമിഴ്നാട്,તમિલનાડુ,ਤਾਮਿਲਨਾਡੂ",
    "Kerala": "kerala,केरल,কেরালা,କେରଳ,கேரளா,కేరళ,ಕೇರಳ,കേരളം,કેરળ,ਕੇਰਲ,কেৰালা",
    "Telangana": "telangana,तेलंगाना,তেলেঙ্গানা,ତେଲେଙ୍ଗାନା,தெலுங்கானா,తెలంగాణ,ತೆಲಂಗಾಣ,തെലങ്കാന,તેલંગાણા,ਤੇਲੰਗਾਨਾ",
    "Andhra Pradesh": "andhra pradesh,आंध्र प्रदेश,आन्ध्र प्रदेश,অন্ধ্রপ্রদেশ,ଆନ୍ଧ୍ରପ୍ରଦେଶ,ஆந்திரப் பிரதேசம்,ஆந்திரா,ఆంధ్రప్రదేశ్,ಆಂಧ್ರ ಪ್ರದೇಶ,ആന്ധ്രപ്രദേശ്,આંધ્ર પ્રદેશ,ਆਂਧਰਾ ਪ੍ਰਦੇਸ਼",
    "Gujarat": "gujarat,गुजरात,গুজরাট,ଗୁଜରାଟ,குஜராத்,గుజరాత్,ಗುಜರಾತ್,ഗുജറാത്ത്,ગુજરાત,ਗੁਜਰਾਤ,গুজৰাট",
    "Punjab": "punjab,पंजाब,পাঞ্জাব,ପଞ୍ଜାବ,பஞ்சாப்,పంజాబ్,ಪಂಜಾಬ್,പഞ്ചാബ്,પંજાબ,ਪੰਜਾਬ,পাঞ্জাব",
    "Haryana": "haryana,हरियाणा,হরিয়ানা,ହରିୟାଣା,ஹரியானா,హర్యానా,ಹರಿಯಾಣ,ഹരിയാന,હરિયાણા,ਹਰਿਆਣਾ",
    "Uttarakhand": "uttarakhand,उत्तराखंड,उत्तराखण्ड,উত্তরাখণ্ড,ଉତ୍ତରାଖଣ୍ଡ,உத்தராகண்ட்,ఉత్తరాఖండ్,ಉತ್ತರಾಖಂಡ,ഉത്തരാഖണ്ഡ്,ઉત્તરાખંડ,ਉੱਤਰਾਖੰਡ",
    "Himachal Pradesh": "himachal pradesh,himachal,हिमाचल प्रदेश,हिमाचल,হিমাচল প্রদেশ,ହିମାଚଳ ପ୍ରଦେଶ,இமாச்சலப் பிரதேசம்,హిమాచల్ ప్రదేశ్,ಹಿಮಾಚಲ ಪ್ರದೇಶ,ഹിമാചൽ പ്രദേശ്,હિમાચલ પ્રદેશ,ਹਿਮਾਚਲ ਪ੍ਰਦੇਸ਼",
    "Jammu and Kashmir": "jammu and kashmir,jammu kashmir,kashmir,जम्मू कश्मीर,कश्मीर,জম্মু ও কাশ্মীর,କାଶ୍ମୀର,ஜம்மு காஷ்மீர்,జమ్మూ కాశ్మీర్,ಜಮ್ಮು ಕಾಶ್ಮೀರ,ജമ്മു കശ്മീർ,જમ્મુ કાશ્મીર,ਜੰਮੂ ਕਸ਼ਮੀਰ",
    "Tripura": "tripura,त्रिपुरा,ত্রিপুরা,ତ୍ରିପୁରା,திரிபுரா,త్రిపుర,ತ್ರಿಪುರ,ത്രിപുര,ત્રિપુરા,ਤ੍ਰਿਪੁਰਾ",
    "Manipur": "manipur,मणिपुर,মণিপুর,ମଣିପୁର,மணிப்பூர்,మణిపూర్,ಮಣಿಪುರ,മണിപ്പൂർ,મણિપુર,ਮਣੀਪੁਰ",
    "Meghalaya": "meghalaya,मेघालय,মেঘালয়,ମେଘାଳୟ,மேகாலயா,మేఘాలయ,ಮೇಘಾಲಯ,മേഘാലയ,મેઘાલય,ਮੇਘਾਲਿਆ",
    "Goa": "goa,गोवा,গোয়া,ଗୋଆ,கோவா,గోవా,ಗೋವಾ,ഗോവ,ગોવા,ਗੋਆ",
}

# cities we know by name but do not support (kept as free text, in English)
OTHER_CITIES = {
    "Delhi": "delhi,new delhi,दिल्ली,नई दिल्ली,দিল্লি,ଦିଲ୍ଲୀ,டெல்லி,ఢిల్లీ,ದೆಹಲಿ,ഡൽഹി,દિલ્હી,ਦਿੱਲੀ,দিল্লী",
    "Mumbai": "mumbai,bombay,मुंबई,मुम्बई,মুম্বাই,ମୁମ୍ବାଇ,மும்பை,ముంబై,ಮುಂಬೈ,മുംബൈ,મુંબઈ,ਮੁੰਬਈ,মুম্বাই",
    "Pune": "pune,पुणे,পুনে,ପୁଣେ,புனே,పూణే,ಪುಣೆ,പൂനെ,પુણે,ਪੁਣੇ",
    "Kolkata": "kolkata,calcutta,कोलकाता,কলকাতা,କୋଲକାତା,கொல்கத்தா,కోల్‌కతా,ಕೋಲ್ಕತ್ತಾ,കൊൽക്കത്ത,કોલકાતા,ਕੋਲਕਾਤਾ",
    "Ahmedabad": "ahmedabad,अहमदाबाद,আহমেদাবাদ,ଅହମ୍ମଦାବାଦ,அகமதாபாத்,అహ్మదాబాద్,ಅಹಮದಾಬಾದ್,അഹമ്മദാബാദ്,અમદાવાદ,ਅਹਿਮਦਾਬਾਦ",
    "Jaipur": "jaipur,जयपुर,জয়পুর,ଜୟପୁର,ஜெய்ப்பூர்,జైపూర్,ಜೈಪುರ,ജയ്പൂർ,જયપુર,ਜੈਪੁਰ",
    "Lucknow": "lucknow,लखनऊ,লখনউ,ଲକ୍ଷ୍ନୌ,லக்னோ,లక్నో,ಲಖನೌ,ലഖ്നൗ,લખનૌ,ਲਖਨਊ",
    "Patna": "patna,पटना,পাটনা,ପାଟନା,பாட்னா,పాట్నా,ಪಾಟ್ನಾ,പാറ്റ്ന,પટના,ਪਟਨਾ",
    "Gurugram": "gurugram,gurgaon,गुरुग्राम,गुड़गांव,গুরুগ্রাম,ଗୁରୁଗ୍ରାମ,குருகிராம்,గురుగ్రామ్,ಗುರುಗ್ರಾಮ,ഗുരുഗ്രാം,ગુરુગ્રામ,ਗੁਰੂਗ੍ਰਾਮ",
    "Noida": "noida,नोएडा,নয়ডা,ନୋଏଡା,நொய்டா,నోయిడా,ನೊಯ್ಡಾ,നോയിഡ,નોઇડા,ਨੋਇਡਾ",
    "Visakhapatnam": "visakhapatnam,vizag,विशाखापत्तनम,विशाखापट्टनम,విశాఖపట్నం,ವಿಶಾಖಪಟ್ಟಣಂ,விசாகப்பட்டினம்",
    "Mysuru": "mysuru,mysore,मैसूर,मैसूरु,ಮೈಸೂರು,மைசூர்,మైసూరు,മൈസൂരു",
    "Coimbatore": "coimbatore,कोयंबटूर,कोयम्बटूर,கோயம்புத்தூர்,కోయంబత్తూరు,ಕೊಯಮತ್ತೂರು,കോയമ്പത്തൂർ",
}

# supported cities (wages.CITIES names, the same list as frontend i18n.CITIES)
SUPPORTED_CITY_ALIASES = {
    "Bengaluru": "bengaluru,bangalore,bengalooru,बेंगलुरु,बेंगलूरु,बैंगलोर,बैंगलुरु,बंगलौर,बेंगळुरू,বেঙ্গালুরু,বেঙ্গালোর,বেংগালুৰু,ବେଙ୍ଗାଲୁରୁ,ବାଙ୍ଗାଲୋର,பெங்களூரு,பெங்களூர்,బెంగళూరు,బెంగుళూరు,ಬೆಂಗಳೂರು,ബെംഗളൂരു,ബാംഗ്ലൂർ,ബെംഗളൂർ,બેંગલુરુ,બેંગ્લોર,ਬੈਂਗਲੁਰੂ,ਬੰਗਲੌਰ",
    "Hyderabad": "hyderabad,hyd,हैदराबाद,হায়দরাবাদ,ହାଇଦ୍ରାବାଦ,ஹைதராபாத்,హైదరాబాద్,ಹೈದರಾಬಾದ್,ഹൈദരാബാദ്,હૈદરાબાદ,ਹੈਦਰਾਬਾਦ,হায়দৰাবাদ",
    "Chennai": "chennai,madras,चेन्नई,चेन्नै,चेन्नाई,চেন্নাই,ଚେନ୍ନାଇ,சென்னை,చెన్నై,ಚೆನ್ನೈ,ചെന്നൈ,ચેન્નાઈ,ਚੇਨਈ,চেন্নাই",
    "Kochi": "kochi,cochin,ernakulam,कोच्चि,कोच्ची,कोचि,কোচি, କୋଚି,கொச்சி,కొచ్చి,ಕೊಚ್ಚಿ,കൊച്ചി,કોચી,ਕੋਚੀ,কোচি",
}
assert set(SUPPORTED_CITY_ALIASES) == {c["name"] for c in CITIES}, "voiceonb city table out of sync with wages.CITIES"

_MARK_CATS = ("Mc", "Mn")


def _alias_forms(alias: str) -> list:
    """The alias plus, for Indic scripts, the stem without its final vowel sign (agglutinative languages attach
    case endings: Kannada ಬೆಂಗಳೂರಿನಲ್ಲಿ contains the stem ಬೆಂಗಳೂರ)."""
    out = [alias]
    if len(alias) >= 4 and ord(alias[0]) >= 0x0900 and unicodedata.category(alias[-1]) in _MARK_CATS:
        out.append(alias[:-1])
    return out


def _build_entities() -> list:
    """[(alias_normalised, kind, canonical, supported)] sorted longest first."""
    rows = []
    for kind, table, sup in (("state", STATES, False), ("city", SUPPORTED_CITY_ALIASES, True),
                             ("city", OTHER_CITIES, False)):
        for canon, aliases in table.items():
            for a in aliases.split(","):
                a = unicodedata.normalize("NFC", a.strip()).lower()
                for f in _alias_forms(a):
                    rows.append((f, kind, canon, sup))
    rows.sort(key=lambda r: -len(r[0]))
    return rows


ENTITIES = _build_entities()
_LATIN = re.compile(r"^[a-z0-9. ]+$")
SUPPORTED_NAMES = [c["name"] for c in CITIES]


def _find_entities(text: str) -> list:
    """Non-overlapping [(start, end, kind, canonical, supported)] in order of appearance (text already lowercased)."""
    taken = []
    found = []
    for alias, kind, canon, sup in ENTITIES:
        if _LATIN.match(alias):
            pat = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
        else:
            pat = re.escape(alias)
        for m in re.finditer(pat, text):
            s, e = m.span()
            if any(s < t1 and e > t0 for t0, t1 in taken):
                continue
            taken.append((s, e))
            found.append((s, e, kind, canon, sup))
    found.sort()
    return found


def canon_state(value: Optional[str]) -> Optional[str]:
    v = unicodedata.normalize("NFC", (value or "").strip()).lower()
    if not v:
        return None
    for s, e, kind, canon, sup in _find_entities(v):
        if kind == "state" and s == 0 and e == len(v):
            return canon
    return None


def canon_city(value: Optional[str]) -> Optional[tuple]:
    """(canonical name, supported) for a city said in any script, else None."""
    v = unicodedata.normalize("NFC", (value or "").strip()).lower()
    if not v:
        return None
    for s, e, kind, canon, sup in _find_entities(v):
        if kind == "city" and s == 0 and e == len(v):
            return canon, sup
    return None


# --------------------------------------------------------------------------- name rules

STRONG = [  # token sequences that introduce the speaker's own name
    "my name is", "my name's", "name is", "this is", "call me", "myself",
    "mera naam", "mera nam", "meraa naam", "mujhe", "mera shubh naam",
    "मेरा नाम", "मेरा शुभ नाम", "मेरा नाम है", "मुझे", "माझे नाव", "माझं नाव", "माझ नाव",
    "আমার নাম", "আমার নামটা", "মোৰ নাম", "মোর নাম",
    "ମୋ ନାମ", "ମୋର ନାମ", "ମୋ ନାମ ହେଉଛି",
    "என் பெயர்", "எனது பெயர்", "என் பேர்", "என்னோட பெயர்",
    "నా పేరు", "ನನ್ನ ಹೆಸರು", "എന്റെ പേര്", "എന്റെ പേരു", "എൻ്റെ പേര്", "എന്‍റെ പേര്",
    "મારું નામ", "મારુ નામ", "મારૂં નામ", "ਮੇਰਾ ਨਾਮ", "ਮੇਰਾ ਨਾਂ", "ਮੇਰਾ ਨਾਂਅ",
]
BARE = ["naam", "nam", "नाम", "नाव", "নাম", "નામ", "ਨਾਮ", "பெயர்", "పేరు", "ಹೆಸರು", "പേര്", "ନାମ"]
# weak marker -> copulas that must follow the name ({} = none required)
WEAK = {
    "i am": set(), "i'm": set(), "im": set(), "i m": set(),
    "मैं": {"हूँ", "हूं", "हु", "हुँ"}, "मै": {"हूँ", "हूं", "हु", "हुँ"}, "main": {"hoon", "hun", "hu", "hoo"},
    "mai": {"hoon", "hun", "hu", "hoo"}, "mein": {"hoon", "hun", "hu"},
    "मी": {"आहे"}, "હું": {"છું"}, "ਮੈਂ": {"ਹਾਂ"},
}
# a name stops at any of these (copulas, pronouns, postpositions, work words, occupations) in the 12 languages
STOP = set("""
है हैं हूँ हूं हु हुँ था थी और से में मैं मै का की के काम रहता रहती करता करती मेरा मेरी मजदूर मज़दूर मिस्त्री राजमिस्त्री कारीगर ठेकेदार
hai hain hoon hun hu hoo aur se mein main mai me ka ki ke kaam kam rehta rahta rehti rahti karta karti mera meri mazdoor majdoor mistri mistry
mason labour labourer worker construction from i im i'm and in at the a an working work living live staying stay here is am my name city state
come came coming belong belongs native hum ham hamara
আমি এবং থেকে হই হল হয় কাজ করি আসছি এসেছি
ମୁଁ ଏବଂ ଅଟେ ଅଟୁ ହେଉଛି ଥିବା କାମ
நான் மற்றும் ஆகும் என்பது இருந்து என்று வேலை செய்கிறேன்
నేను మరియు అండి అని నుండి పని చేస్తున్నాను
ನಾನು ಮತ್ತು ಆಗಿದೆ ಅಂತ ಇಂದ ಕೆಲಸ
ഞാൻ ആണ് ആണു എന്നാണ് നിന്ന് ജോലി
आहे मी आणि पासून
છે હું અને થી કામ
ਹੈ ਮੈਂ ਅਤੇ ਤੋਂ ਹਾਂ ਕੰਮ
মই আৰু পৰা
""".split())
FROM_TOKENS = {"से", "se", "from", "থেকে", "ଠାରୁ", "ରୁ", "இருந்து", "నుండి", "ಇಂದ", "നിന്ന്", "പാസൂൻ", "पासून", "થી", "ਤੋਂ", "পৰা", "থেকে"}
HONORIFICS = {"ji", "जी", "bhai", "bhaiya", "भाई", "भैया", "shri", "श्री", "sri", "mr", "mr.", "sir", "सर"}

_PH = "\u0001"
_PUNCT = re.compile(r"[,;:!?।॥|\n]+|\.(?=\s|$)")
_PIN_WORDS = re.compile(r"pin|पिन|পিন|ପିନ|பின்|పిన్|ಪಿನ್|പിൻ|પિન|ਪਿੰਨ|password|पासवर्ड|otp|ओटीपी", re.IGNORECASE)
_DIGITS = re.compile(r"\d{3,}")


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "")
    t = normalize_digits(t) if t else t
    return re.sub(r"\s+", " ", t).strip()


def scrub_pin(text: str) -> tuple:
    """(text without any clause that mentions a PIN or holds digits, pin_warning). PINs are keypad-only."""
    clauses = re.split(r"([,;:!?।॥|\n]+|\.(?=\s|$))", text)
    keep, warn = [], False
    for c in clauses:
        if _PIN_WORDS.search(c) or _DIGITS.search(c) or re.search(r"\d\s\d\s\d", c):
            warn = True
            continue
        keep.append(c)
    return "".join(keep), warn


def valid_name(raw: Optional[str]) -> Optional[str]:
    """Letters, marks and spaces only (plus . ' -), 2..60 chars, at most 5 words. None when invalid."""
    if raw is None:
        return None
    n = re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(raw))).strip(" .,'-")
    if len(n) < 2 or len(n) > NAME_MAX or len(n.split()) > 5:
        return None
    if not all(unicodedata.category(c)[0] in "LM" or c in " .'-" for c in n):
        return None
    if sum(1 for c in n if unicodedata.category(c)[0] == "L") < 2:
        return None
    if re.fullmatch(r"[A-Za-z .'-]+", n) and (n.islower() or n.isupper()):
        n = n.title()
    return n


def _tokens(text: str, ents: list) -> list:
    """Lowercased tokens; entities become a placeholder; clause punctuation becomes ','."""
    t = text.lower()
    for s, e, *_ in sorted(ents, reverse=True):
        t = t[:s] + f" {_PH} " + t[e:]
    t = _PUNCT.sub(" , ", t)
    return t.split()


def _collect(toks: list, i: int, need: Optional[set]) -> Optional[str]:
    """Name words from toks[i:] up to a stop word / entity / clause break. `need` = copulas that must follow."""
    if i < len(toks) and toks[i] in ("है", "hai", "ہے") and need is None:
        i += 1
    words = []
    j = i
    while j < len(toks) and len(words) < 5:
        w = toks[j]
        if w == "," or w == _PH or w in STOP or w in FROM_TOKENS:
            break
        words.append(w)
        j += 1
    while words and words[-1] in HONORIFICS:
        words.pop()
    while words and words[0] in HONORIFICS:
        words.pop(0)
    if not words:
        return None
    if need:
        nxt = toks[j] if j < len(toks) else ""
        if nxt not in need:
            return None
    return " ".join(words)


def rule_name(toks: list, field_hint: bool = False) -> Optional[str]:
    n = len(toks)
    for phrase in sorted(STRONG, key=lambda p: -len(p.split())):
        pt = unicodedata.normalize("NFC", phrase).lower().split()
        for i in range(n - len(pt) + 1):
            if toks[i:i + len(pt)] == pt:
                if pt == ["मुझे"] or pt == ["mujhe"]:   # "mujhe X kehte hain"
                    cand = _collect(toks, i + 1, {"kehte", "kahte", "कहते", "बुलाते", "bulate"})
                else:
                    cand = _collect(toks, i + len(pt), None)
                v = valid_name(cand) if cand else None
                if v:
                    return v
    for i, w in enumerate(toks):   # bare "naam X (hai)": only at the start of a clause, or when the screen asked for the name
        if w in BARE and (i == 0 or toks[i - 1] == "," or field_hint):
            v = valid_name(_collect(toks, i + 1, None))
            if v:
                return v
    for i in range(n):
        for k in (2, 1):
            key = " ".join(toks[i:i + k])
            if key in WEAK:
                need = WEAK[key] or None
                v = valid_name(_collect(toks, i + k, need))
                if v:
                    return v
    return None


def rule_city_freetext(text: str) -> Optional[str]:
    """Work city we do not support, said as 'work in X' (en), 'X mein kaam' (romanised), 'X में काम' (hi)."""
    t = text
    pats = [
        r"\b(?:work(?:ing)?|stay(?:ing)?|live|living)\s+(?:in|at)\s+([A-Za-z][A-Za-z]*(?: [A-Za-z]+)?)",
        r"([A-Za-z][A-Za-z]*(?: [A-Za-z]+)?)\s+(?:mein|me|main)\s+(?:kaam|kam|rehta|rahta|rehti|rahti)\b",
        r"([ऀ-ॿ]+(?: [ऀ-ॿ]+)?)\s+(?:में|मे)\s+(?:काम|रहता|रहती)",
    ]
    for p in pats:
        m = re.search(p, t, flags=re.IGNORECASE)
        if m:
            words = [w for w in m.group(1).split() if w.lower() not in STOP and w.lower() not in HONORIFICS]
            cand = " ".join(words[-2:]) if len(words) > 1 and words[-1].lower() in ("city",) else " ".join(words)
            v = valid_name(cand)
            if v and len(v) <= 40:
                return v
    return None


def rule_parse(text: str, field: Optional[str] = None) -> dict:
    t = _norm(text)
    low = t.lower()
    ents = _find_entities(low)
    toks = _tokens(t, [(s, e) for s, e, *_ in ents])
    name = rule_name(toks, field_hint=(field == "name"))
    if name is None and field == "name":     # the screen asked "your name?": a bare answer is the name
        name = valid_name(_collect(toks, 0, None))
    st_hit = next(((c, low[s:e]) for s, e, k, c, _ in ents if k == "state"), None)
    state = st_hit[0] if st_hit else None
    said = st_hit[1] if st_hit and not _LATIN.match(st_hit[1]) else None   # the state in the worker's own script
    city, known = None, False
    cities = []
    for s, e, k, c, sup in ents:
        if k != "city":
            continue
        prev = low[:s].split()[-1:] or [""]
        nxt = low[e:].split()[:1] or [""]
        if nxt[0].strip(",.।") in FROM_TOKENS or prev[0] == "from":
            continue                       # "Patna se hoon": where they come from, not where they work
        cities.append((c, sup))
    if cities:
        pref = [c for c in cities if c[1]]
        city, known = (pref[-1] if pref else cities[-1])
    elif field != "name":
        ft = rule_city_freetext(t)
        if ft:
            hit = canon_city(ft)
            city, known = (hit if hit else (ft, False))
    if field == "home_state" and state is None:
        state = canon_state(t) or None
    return {"name": name, "home_state": state, "home_state_said": said, "work_city": city,
            "work_city_known": bool(city and known)}


# --------------------------------------------------------------------------- yes / no

YES = set("""
हाँ हां हा जी जीहां सही ठीक हो बरोबर haan han ha haa ji sahi theek thik ok okay yes yeah yep yup correct right sure
হ্যাঁ হাঁ ঠিক ହଁ ହଁ ଠିକ୍ ଠିକ ஆம் ஆமாம் சரி అవును ఔను సరే ಹೌದು ಸರಿ അതെ ശരി ഉവ്വ് હા સાચું બરાબર ਹਾਂ ਸਹੀ ਠੀਕ হয় শুদ্ধ
""".split())
NO = set("""
नहीं नही ना गलत ग़लत नाही चूक nahi nahin nahee na galat no nope wrong incorrect
না ভুল ନା ନାହିଁ ଭୁଲ இல்லை தவறு కాదు లేదు తప్పు ಇಲ್ಲ ತಪ್ಪು ಅಲ್ಲ അല്ല ഇല്ല തെറ്റ് ના નહીં ખોટું ਨਹੀਂ ਗਲਤ নহয় ভুল
""".split())


def answer_of(text: str) -> Optional[str]:
    toks = [w.strip(",.!?।॥") for w in _norm(text).lower().split()]
    if any(w in NO for w in toks):
        return "no"
    if any(w in YES for w in toks):
        return "yes"
    return None


# --------------------------------------------------------------------------- LLM

SYSTEM_PROMPT = """You read what a construction worker in India said when introducing themselves, in any Indian language
(Hindi, Bhojpuri, Bengali, Odia, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi, Assamese, English,
or romanised Hindi). Return ONLY one JSON object, no other text:
{"name": string|null, "home_state": string|null, "work_city": string|null}
- name: the person's own name exactly as said, in the same script. Not a contractor's, not an occupation.
- home_state: the Indian state they come from, in English (e.g. "Bihar", "Uttar Pradesh"). Null if not said.
- work_city: the city where they work or live now, in English (e.g. "Bengaluru"). Null if not said.
- If a value is not stated, use null. NEVER guess or invent. Never output a PIN, phone number or any digits.
"""


def llm_available() -> bool:
    return settings.sarvam_key_set and usage.voice_flag() == "ok"


def llm_parse(text: str, language: str) -> dict:
    """Raw model fields (may raise sarvam.SarvamError / ValueError). Caller grounds and validates them."""
    content = sarvam.chat([{"role": "system", "content": SYSTEM_PROMPT},
                           {"role": "user", "content": f"Language: {language}\nSaid: {text}"}], max_tokens=4000)
    raw = _parse_llm_json(content)
    return {k: raw.get(k) for k in ("name", "home_state", "work_city")}


def _ground(raw: dict, text: str) -> dict:
    """Keep only model values that are validated AND present in what was said."""
    low = _norm(text).lower()
    out = {"name": None, "home_state": None, "work_city": None, "work_city_known": False}
    nm = raw.get("name")
    if isinstance(nm, str):
        v = valid_name(nm)
        if v and all(tok in low for tok in v.lower().split()):
            out["name"] = v
    st = raw.get("home_state")
    if isinstance(st, str):
        out["home_state"] = canon_state(st)
        if out["home_state"] is None:      # model answered in English: it must still be a state we know AND said
            pass
    ct = raw.get("work_city")
    if isinstance(ct, str):
        hit = canon_city(ct)
        if hit:
            out["work_city"], out["work_city_known"] = hit
        else:
            v = valid_name(ct)
            if v and v.lower() in low:
                out["work_city"] = v
    # a state or city is only believed when the transcript really mentions it
    ents = {(k, c) for _, _, k, c, _ in _find_entities(low)}
    if out["home_state"] and ("state", out["home_state"]) not in ents:
        out["home_state"] = None
    if out["work_city"] and out["work_city_known"] and ("city", out["work_city"]) not in ents:
        out["work_city"], out["work_city_known"] = None, False
    return out


# --------------------------------------------------------------------------- public

FIELDS = ("name", "home_state", "work_city")


def parse(text: str, language: str = "hi-IN", field: Optional[str] = None, expect: Optional[str] = None,
          use_llm: bool = True) -> dict:
    """Parse one spoken (or typed) sentence. Never raises; unknown parts are None."""
    text = _norm((text or "")[:MAX_TEXT])
    answer = answer_of(text) if expect == "confirm" else None
    safe, pin_warning = scrub_pin(text)
    rules = rule_parse(safe, field)
    res = dict(rules)
    src = "rules" if any(rules[k] for k in FIELDS) else "none"
    scores = {k: 0.9 for k in FIELDS if rules[k]}
    if use_llm and safe.strip() and not (expect == "confirm" and answer == "yes") and \
            any(not rules[k] for k in FIELDS) and llm_available():
        try:
            got = _ground(llm_parse(safe, language), safe)
            for k in FIELDS:
                if not res[k] and got[k]:
                    res[k] = got[k]
                    scores[k] = 0.7
                    if k == "work_city":
                        res["work_city_known"] = got["work_city_known"]
            if any(v == 0.7 for v in scores.values()):
                src = "rules+llm" if src == "rules" else "llm"
        except (sarvam.SarvamError, ValueError, KeyError, TypeError) as exc:
            log.warning("voiceonb LLM failed (%s); rules only", exc)
    conf = round(sum(scores.values()) / len(FIELDS), 2) if scores else 0.0
    return {"name": res["name"], "home_state": res["home_state"],
            "home_state_said": res.get("home_state_said") if res["home_state"] == rules["home_state"] else None,
            "work_city": res["work_city"],
            "work_city_known": bool(res["work_city"] and res["work_city_known"]),
            "confidence": conf, "source": src, "answer": answer, "pin_warning": pin_warning}
