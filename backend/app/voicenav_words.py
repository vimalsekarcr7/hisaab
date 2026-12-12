"""voicenav: open / go verbs and filler words (see voicenav.py, docs/dev/VOICENAV.md)."""

# Whole tokens that mean "open / show / go to" (latin, matched exactly) and stems of the same verbs in the Indic
# scripts (matched as token prefixes, so "खोलिए", "खोलो", "खोलना" all count).
OPEN_TOKENS = {"open", "show", "go", "goto", "navigate", "visit", "kholo", "kholiye", "khol", "kholna", "dikhao",
               "dikha", "dikhaiye", "dekho", "dekhna", "jao", "jaao", "chalo", "jana", "jaana", "switch", "launch",
               "take", "bring"}
OPEN_STEMS = ("खोल", "दिखा", "देखो", "देखना", "जाओ", "जाइए", "जाना", "चलो", "चलिए",
              "খোল", "খুল", "দেখাও", "দেখান", "যাও", "ଖୋଲ", "ଦେଖା", "ଯାଅ", "திற", "காட்ட", "காண்பி",
              "తెర", "చూపి", "వెళ్", "ತೆರೆ", "ತೋರಿಸ", "ಹೋಗ", "തുറ", "കാണിക്ക", "പോകൂ", "പോവുക",
              "उघड", "दाखव", "ખોલ", "બતાવ", "જાઓ", "ਖੋਲ", "ਦਿਖਾ", "ਜਾਓ", "দেখু", "যোৱা")
# words that carry no screen meaning ("मेरा", "my", "the", "page", "पर" ...)
FILLER_TOKENS = {
    "mera", "meri", "mere", "ka", "ki", "ke", "ko", "par", "pe", "me", "mein", "se", "wala", "wali", "wale", "vala",
    "vali", "page", "screen", "pls", "please", "plz", "zara", "jara", "ek", "to", "the", "a", "an", "my", "of",
    "tab", "section", "abhi", "kripya", "ji", "bhai", "app", "mujhe", "hamein", "can", "you", "will", "i",
    "want", "wanna", "need", "let", "lets", "us", "now", "s",   # "s": the possessive in "this month's slip"
    "मेरा", "मेरी", "मेरे", "का", "की", "के", "को", "पर", "में", "से", "वाला", "वाली", "वाले", "पेज", "स्क्रीन",
    "पन्ना", "कृपया", "ज़रा", "जरा", "एक", "जी", "भाई", "ऐप", "मुझे", "हमें", "अब", "अभी",
    "আমার", "ମୋ", "என்", "నా", "ನನ್ನ", "എന്റെ", "माझे", "माझा", "माझी", "મારું", "મારો", "મારી", "ਮੇਰਾ", "ਮੇਰੀ",
    "মোৰ", "পেজ", "পৃষ্ঠা", "ପୃଷ୍ଠା", "பக்கம்", "పేజీ", "ಪುಟ", "പേജ്",
}
