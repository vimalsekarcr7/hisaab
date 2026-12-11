"""Spoken / printed text for the ledger features (balances, overdue wages, settlement, read-backs),
in the 8 worker languages (native script). Numbers are written as digits (fine for TTS)."""
import re

from . import i18n
from . import languages  # lang: registry + fallback chain

# key -> {lang_short: template}
TEXT = {
    "owes": {
        "hi": "{who} पर आपके {days} दिन के {amt} रुपये बाकी हैं।",
        "bn": "{who}-এর কাছে আপনার {days} দিনের {amt} টাকা পাওনা।",
        "od": "{who}ଙ୍କ ପାଖରେ ଆପଣଙ୍କର {days} ଦିନର {amt} ଟଙ୍କା ପାଇବାର ଅଛି।",
        "ta": "{who} உங்களுக்கு {days} நாள் வேலைக்கு {amt} ரூபாய் தர வேண்டும்.",
        "te": "{who} మీకు {days} రోజుల పనికి {amt} రూపాయలు ఇవ్వాలి.",
        "kn": "{who} ನಿಮಗೆ {days} ದಿನದ ಕೆಲಸಕ್ಕೆ {amt} ರೂಪಾಯಿ ಕೊಡಬೇಕು.",
        "ml": "{who} നിങ്ങൾക്ക് {days} ദിവസത്തെ ജോലിക്ക് {amt} രൂപ തരാനുണ്ട്.",
        "en": "{who} owes you {amt} rupees for {days} days.",
    },
    "nothing": {
        "hi": "{who} पर कोई रकम बाकी नहीं है।",
        "bn": "{who}-এর কাছে কোনো টাকা বাকি নেই।",
        "od": "{who}ଙ୍କ ପାଖରେ କୌଣସି ଟଙ୍କା ବାକି ନାହିଁ।",
        "ta": "{who} இடம் எந்தத் தொகையும் பாக்கி இல்லை.",
        "te": "{who} వద్ద ఎలాంటి డబ్బు బాకీ లేదు.",
        "kn": "{who} ಬಳಿ ಯಾವ ಹಣವೂ ಬಾಕಿ ಇಲ್ಲ.",
        "ml": "{who} നിന്ന് ഒരു തുകയും ബാക്കിയില്ല.",
        "en": "Nothing is due from {who}.",
    },
    "took_more": {
        "hi": "{who} से आपने कमाई से {amt} रुपये ज़्यादा ले लिए हैं।",
        "bn": "{who}-এর কাছ থেকে আপনি আয়ের চেয়ে {amt} টাকা বেশি নিয়েছেন।",
        "od": "{who}ଙ୍କଠାରୁ ଆପଣ ରୋଜଗାରଠାରୁ {amt} ଟଙ୍କା ଅଧିକ ନେଇଛନ୍ତି।",
        "ta": "{who} இடமிருந்து சம்பாதித்ததை விட {amt} ரூபாய் அதிகம் வாங்கியுள்ளீர்கள்.",
        "te": "{who} నుండి సంపాదనకంటే {amt} రూపాయలు ఎక్కువ తీసుకున్నారు.",
        "kn": "{who} ಅವರಿಂದ ಗಳಿಕೆಗಿಂತ {amt} ರೂಪಾಯಿ ಹೆಚ್ಚು ತೆಗೆದುಕೊಂಡಿದ್ದೀರಿ.",
        "ml": "{who} നിന്ന് സമ്പാദിച്ചതിനേക്കാൾ {amt} രൂപ കൂടുതൽ വാങ്ങിയിട്ടുണ്ട്.",
        "en": "You have taken {amt} rupees more than you earned from {who}.",
    },
    "kharchi_note": {
        "hi": "आपने {amt} रुपये खर्ची लिए।",
        "bn": "আপনি {amt} টাকা খরচি নিয়েছেন।",
        "od": "ଆପଣ {amt} ଟଙ୍କା ଖର୍ଚ୍ଚି ନେଇଛନ୍ତି।",
        "ta": "நீங்கள் {amt} ரூபாய் செலவுக்குப் பணமாக வாங்கினீர்கள்.",
        "te": "మీరు {amt} రూపాయలు ఖర్చులకు తీసుకున్నారు.",
        "kn": "ನೀವು {amt} ರೂಪಾಯಿ ಖರ್ಚಿಗೆ ತೆಗೆದುಕೊಂಡಿದ್ದೀರಿ.",
        "ml": "നിങ്ങൾ {amt} രൂപ ചെലവിന് വാങ്ങി.",
        "en": "You took {amt} rupees as kharchi.",
    },
    "advance_note": {
        "hi": "आपने {amt} रुपये एडवांस (पेशगी) लिया।",
        "bn": "আপনি {amt} টাকা অগ্রিম নিয়েছেন।",
        "od": "ଆପଣ {amt} ଟଙ୍କା ଅଗ୍ରୀମ ନେଇଛନ୍ତି।",
        "ta": "நீங்கள் {amt} ரூபாய் அட்வான்ஸ் வாங்கினீர்கள்.",
        "te": "మీరు {amt} రూపాయలు అడ్వాన్స్ తీసుకున్నారు.",
        "kn": "ನೀವು {amt} ರೂಪಾಯಿ ಮುಂಗಡ ತೆಗೆದುಕೊಂಡಿದ್ದೀರಿ.",
        "ml": "നിങ്ങൾ {amt} രൂപ അഡ്വാൻസ് വാങ്ങി.",
        "en": "You took {amt} rupees as advance.",
    },
    "deduct_note": {
        "hi": "{amt} रुपये कटौती में कटे हैं।",
        "bn": "{amt} টাকা কেটে নেওয়া হয়েছে।",
        "od": "{amt} ଟଙ୍କା କଟାଯାଇଛି।",
        "ta": "{amt} ரூபாய் பிடித்தம் செய்யப்பட்டுள்ளது.",
        "te": "{amt} రూపాయలు కోత పెట్టారు.",
        "kn": "{amt} ರೂಪಾಯಿ ಕಡಿತ ಮಾಡಲಾಗಿದೆ.",
        "ml": "{amt} രൂപ കിഴിവ് ചെയ്തു.",
        "en": "{amt} rupees were deducted.",
    },
    "withheld_note": {
        "hi": "{amt} रुपये रोके गए हैं, ये भी आपके बाकी में गिने गए हैं।",
        "bn": "{amt} টাকা আটকে রাখা হয়েছে, এটাও আপনার পাওনায় ধরা হয়েছে।",
        "od": "{amt} ଟଙ୍କା ଅଟକାଇ ରଖାଯାଇଛି, ଏହା ମଧ୍ୟ ଆପଣଙ୍କ ପାଇବାରେ ଗଣାଯାଇଛି।",
        "ta": "{amt} ரூபாய் நிறுத்தி வைக்கப்பட்டுள்ளது, அதுவும் உங்கள் பாக்கியில் சேர்க்கப்பட்டுள்ளது.",
        "te": "{amt} రూపాయలు ఆపి ఉంచారు, అవి కూడా మీ బాకీలో లెక్కించబడ్డాయి.",
        "kn": "{amt} ರೂಪಾಯಿ ತಡೆಹಿಡಿಯಲಾಗಿದೆ, ಅದನ್ನೂ ನಿಮ್ಮ ಬಾಕಿಯಲ್ಲಿ ಸೇರಿಸಲಾಗಿದೆ.",
        "ml": "{amt} രൂപ പിടിച്ചുവച്ചിരിക്കുന്നു, അതും നിങ്ങളുടെ ബാക്കിയിൽ ഉൾപ്പെടുത്തി.",
        "en": "{amt} rupees are being held back; this is counted in what you are owed.",
    },
    "overdue": {
        "hi": "{who} पर {amt} रुपये की मजदूरी देने की तारीख निकल चुकी है। यह {date} तक देनी थी। आप 3 साल तक दावा कर सकते हैं।",
        "bn": "{who}-এর কাছে {amt} টাকার মজুরি দেওয়ার সময় পেরিয়ে গেছে। এটা {date} নাগাদ দেওয়ার কথা ছিল। আপনি ৩ বছর পর্যন্ত দাবি করতে পারেন।",
        "od": "{who}ଙ୍କ ପାଖରେ {amt} ଟଙ୍କା ମଜୁରି ଦେବାର ତାରିଖ ପାର ହୋଇଯାଇଛି। ଏହା {date} ସୁଦ୍ଧା ଦେବାର ଥିଲା। ଆପଣ ୩ ବର୍ଷ ପର୍ଯ୍ୟନ୍ତ ଦାବି କରିପାରିବେ।",
        "ta": "{who} இடம் {amt} ரூபாய் கூலி தர வேண்டிய தேதி கடந்துவிட்டது. அது {date} க்குள் தர வேண்டும். 3 ஆண்டுகள் வரை நீங்கள் உரிமை கோரலாம்.",
        "te": "{who} వద్ద {amt} రూపాయల కూలి ఇవ్వాల్సిన తేదీ దాటిపోయింది. అది {date} లోపు ఇవ్వాలి. మీరు 3 సంవత్సరాల వరకు క్లెయిమ్ చేయవచ్చు.",
        "kn": "{who} ಬಳಿ {amt} ರೂಪಾಯಿ ಕೂಲಿ ಕೊಡಬೇಕಾದ ದಿನಾಂಕ ಮೀರಿದೆ. ಅದು {date} ರೊಳಗೆ ಕೊಡಬೇಕಿತ್ತು. ನೀವು 3 ವರ್ಷಗಳವರೆಗೆ ಹಕ್ಕು ಮಂಡಿಸಬಹುದು.",
        "ml": "{who} നിന്ന് {amt} രൂപ കൂലി നൽകേണ്ട തീയതി കഴിഞ്ഞു. അത് {date} നകം നൽകേണ്ടതായിരുന്നു. 3 വർഷം വരെ നിങ്ങൾക്ക് അവകാശവാദം ഉന്നയിക്കാം.",
        "en": "{who} has not paid {amt} rupees on time. It was due by {date}. You can claim it for up to 3 years.",
    },
    "none_overdue": {
        "hi": "कोई मजदूरी देर से नहीं है।", "bn": "কোনো মজুরি দেরি হয়নি।",
        "od": "କୌଣସି ମଜୁରି ବିଳମ୍ବିତ ନାହିଁ।", "ta": "தாமதமான கூலி எதுவும் இல்லை.",
        "te": "ఆలస్యమైన కూలి ఏదీ లేదు.", "kn": "ತಡವಾದ ಕೂಲಿ ಯಾವುದೂ ಇಲ್ಲ.",
        "ml": "വൈകിയ കൂലി ഒന്നുമില്ല.", "en": "No wages are overdue.",
    },
    "c_payment": {
        "hi": "{who} से {amt} रुपये मिले।", "bn": "{who}-এর কাছ থেকে {amt} টাকা পেয়েছেন।",
        "od": "{who}ଙ୍କଠାରୁ {amt} ଟଙ୍କା ପାଇଛନ୍ତି।", "ta": "{who} இடமிருந்து {amt} ரூபாய் கிடைத்தது.",
        "te": "{who} నుండి {amt} రూపాయలు వచ్చాయి.", "kn": "{who} ಅವರಿಂದ {amt} ರೂಪಾಯಿ ಸಿಕ್ಕಿದೆ.",
        "ml": "{who} നിന്ന് {amt} രൂപ കിട്ടി.", "en": "You received {amt} rupees from {who}.",
    },
    "c_advance": {
        "hi": "{who} से {amt} रुपये एडवांस (पेशगी) लिया।", "bn": "{who}-এর কাছ থেকে {amt} টাকা অগ্রিম নিয়েছেন।",
        "od": "{who}ଙ୍କଠାରୁ {amt} ଟଙ୍କା ଅଗ୍ରୀମ ନେଇଛନ୍ତି।", "ta": "{who} இடமிருந்து {amt} ரூபாய் அட்வான்ஸ் வாங்கினீர்கள்.",
        "te": "{who} నుండి {amt} రూపాయలు అడ్వాన్స్ తీసుకున్నారు.", "kn": "{who} ಅವರಿಂದ {amt} ರೂಪಾಯಿ ಮುಂಗಡ ತೆಗೆದುಕೊಂಡಿದ್ದೀರಿ.",
        "ml": "{who} നിന്ന് {amt} രൂപ അഡ്വാൻസ് വാങ്ങി.", "en": "You took an advance of {amt} rupees from {who}.",
    },
    "c_kharchi": {
        "hi": "{who} से {amt} रुपये खर्ची लिए।", "bn": "{who}-এর কাছ থেকে {amt} টাকা খরচি নিয়েছেন।",
        "od": "{who}ଙ୍କଠାରୁ {amt} ଟଙ୍କା ଖର୍ଚ୍ଚି ନେଇଛନ୍ତି।", "ta": "{who} இடமிருந்து {amt} ரூபாய் செலவுக்கு வாங்கினீர்கள்.",
        "te": "{who} నుండి {amt} రూపాయలు ఖర్చులకు తీసుకున్నారు.", "kn": "{who} ಅವರಿಂದ {amt} ರೂಪಾಯಿ ಖರ್ಚಿಗೆ ತೆಗೆದುಕೊಂಡಿದ್ದೀರಿ.",
        "ml": "{who} നിന്ന് {amt} രൂപ ചെലവിന് വാങ്ങി.", "en": "You took {amt} rupees as kharchi from {who}.",
    },
    "c_deduction": {
        "hi": "{who} ने {amt} रुपये काटे{reason}।", "bn": "{who} {amt} টাকা কেটেছেন{reason}।",
        "od": "{who} {amt} ଟଙ୍କା କାଟିଛନ୍ତି{reason}।", "ta": "{who} {amt} ரூபாய் பிடித்தம் செய்தார்{reason}.",
        "te": "{who} {amt} రూపాయలు కోత పెట్టారు{reason}.", "kn": "{who} {amt} ರೂಪಾಯಿ ಕಡಿತ ಮಾಡಿದರು{reason}.",
        "ml": "{who} {amt} രൂപ കിഴിവ് ചെയ്തു{reason}.", "en": "{who} deducted {amt} rupees{reason}.",
    },
    "c_withheld": {
        "hi": "{who} ने {amt} रुपये रोक लिए।", "bn": "{who} {amt} টাকা আটকে রেখেছেন।",
        "od": "{who} {amt} ଟଙ୍କା ଅଟକାଇ ରଖିଛନ୍ତି।", "ta": "{who} {amt} ரூபாய் நிறுத்தி வைத்துள்ளார்.",
        "te": "{who} {amt} రూపాయలు ఆపి ఉంచారు.", "kn": "{who} {amt} ರೂಪಾಯಿ ತಡೆಹಿಡಿದಿದ್ದಾರೆ.",
        "ml": "{who} {amt} രൂപ പിടിച്ചുവച്ചിരിക്കുന്നു.", "en": "{who} is holding back {amt} rupees.",
    },
    "c_no_work": {
        "hi": "{date} को {who} के यहाँ काम नहीं मिला।", "bn": "{date} {who}-এর কাছে কাজ পাননি।",
        "od": "{date} {who}ଙ୍କ ପାଖରେ କାମ ମିଳିନାହିଁ।", "ta": "{date} அன்று {who} இடம் வேலை கிடைக்கவில்லை.",
        "te": "{date} న {who} వద్ద పని దొరకలేదు.", "kn": "{date} ರಂದು {who} ಬಳಿ ಕೆಲಸ ಸಿಗಲಿಲ್ಲ.",
        "ml": "{date} ന് {who} നിന്ന് ജോലി കിട്ടിയില്ല.", "en": "No work was given to you by {who} on {date}.",
    },
    "c_left": {
        "hi": "{date} को {who} ने आपको काम से निकाल दिया।", "bn": "{date} {who} আপনাকে কাজ থেকে বের করে দিয়েছেন।",
        "od": "{date} {who} ଆପଣଙ୍କୁ କାମରୁ ବାହାର କରିଦେଇଛନ୍ତି।", "ta": "{date} அன்று {who} உங்களை வேலையிலிருந்து நீக்கினார்.",
        "te": "{date} న {who} మిమ్మల్ని పని నుండి తీసేశారు.", "kn": "{date} ರಂದು {who} ನಿಮ್ಮನ್ನು ಕೆಲಸದಿಂದ ತೆಗೆದರು.",
        "ml": "{date} ന് {who} നിങ്ങളെ ജോലിയിൽ നിന്ന് പുറത്താക്കി.", "en": "On {date}, {who} told you to leave.",
    },
    "c_piece": {
        "hi": "{units} का काम, कुल {amt} रुपये बनते हैं।", "bn": "{units} কাজ, মোট {amt} টাকা হয়।",
        "od": "{units} କାମ, ମୋଟ {amt} ଟଙ୍କା ହୁଏ।", "ta": "{units} வேலை, மொத்தம் {amt} ரூபாய்.",
        "te": "{units} పని, మొత్తం {amt} రూపాయలు.", "kn": "{units} ಕೆಲಸ, ಒಟ್ಟು {amt} ರೂಪಾಯಿ.",
        "ml": "{units} ജോലി, ആകെ {amt} രൂപ.", "en": "{units} of piece work, {amt} rupees in total.",
    },
    "c_settle": {
        "hi": "{who} के साथ फ़ाइनल हिसाब। {amt} रुपये बाकी, {recv} रुपये अभी मिले।",
        "bn": "{who}-এর সাথে চূড়ান্ত হিসাব। {amt} টাকা বাকি, {recv} টাকা এখন পেয়েছেন।",
        "od": "{who}ଙ୍କ ସହ ଶେଷ ହିସାବ। {amt} ଟଙ୍କା ବାକି, {recv} ଟଙ୍କା ଏବେ ପାଇଛନ୍ତି।",
        "ta": "{who} உடன் இறுதிக் கணக்கு. {amt} ரூபாய் பாக்கி, {recv} ரூபாய் இப்போது கிடைத்தது.",
        "te": "{who} తో తుది లెక్క. {amt} రూపాయలు బాకీ, {recv} రూపాయలు ఇప్పుడు వచ్చాయి.",
        "kn": "{who} ಜೊತೆ ಅಂತಿಮ ಲೆಕ್ಕ. {amt} ರೂಪಾಯಿ ಬಾಕಿ, {recv} ರೂಪಾಯಿ ಈಗ ಸಿಕ್ಕಿದೆ.",
        "ml": "{who} ഉമായി അവസാന കണക്ക്. {amt} രൂപ ബാക്കി, {recv} രൂപ ഇപ്പോൾ കിട്ടി.",
        "en": "Final settlement with {who}: {amt} rupees due, {recv} rupees received now.",
    },
    "saved": {
        "hi": "दर्ज हो गया।", "bn": "সংরক্ষিত হয়েছে।", "od": "ସଞ୍ଚିତ ହୋଇଛି।", "ta": "சேமிக்கப்பட்டது.",
        "te": "సేవ్ అయింది.", "kn": "ಉಳಿಸಲಾಗಿದೆ.", "ml": "സേവ് ചെയ്തു.", "en": "Saved.",
    },
    "s_final": {
        "hi": "{who} के साथ आपका फ़ाइनल हिसाब: {days} दिन काम, कमाई {earned} रुपये, मिले {paid} रुपये, एडवांस और खर्ची {taken} रुपये, कटौती {ded} रुपये। कुल {owed} रुपये बाकी हैं।",
        "bn": "{who}-এর সাথে আপনার চূড়ান্ত হিসাব: {days} দিন কাজ, আয় {earned} টাকা, পেয়েছেন {paid} টাকা, অগ্রিম ও খরচি {taken} টাকা, কর্তন {ded} টাকা। মোট {owed} টাকা বাকি।",
        "od": "{who}ଙ୍କ ସହ ଆପଣଙ୍କ ଶେଷ ହିସାବ: {days} ଦିନ କାମ, ରୋଜଗାର {earned} ଟଙ୍କା, ପାଇଛନ୍ତି {paid} ଟଙ୍କା, ଅଗ୍ରୀମ ଓ ଖର୍ଚ୍ଚି {taken} ଟଙ୍କା, କଟା {ded} ଟଙ୍କା। ମୋଟ {owed} ଟଙ୍କା ବାକି।",
        "ta": "{who} உடன் உங்கள் இறுதிக் கணக்கு: {days} நாள் வேலை, சம்பாதித்தது {earned} ரூபாய், கிடைத்தது {paid} ரூபாய், அட்வான்ஸ் மற்றும் செலவு {taken} ரூபாய், பிடித்தம் {ded} ரூபாய். மொத்தம் {owed} ரூபாய் பாக்கி.",
        "te": "{who} తో మీ తుది లెక్క: {days} రోజుల పని, సంపాదన {earned} రూపాయలు, వచ్చినవి {paid} రూపాయలు, అడ్వాన్స్ మరియు ఖర్చులు {taken} రూపాయలు, కోత {ded} రూపాయలు. మొత్తం {owed} రూపాయలు బాకీ.",
        "kn": "{who} ಜೊತೆ ನಿಮ್ಮ ಅಂತಿಮ ಲೆಕ್ಕ: {days} ದಿನ ಕೆಲಸ, ಗಳಿಕೆ {earned} ರೂಪಾಯಿ, ಸಿಕ್ಕಿದ್ದು {paid} ರೂಪಾಯಿ, ಮುಂಗಡ ಮತ್ತು ಖರ್ಚು {taken} ರೂಪಾಯಿ, ಕಡಿತ {ded} ರೂಪಾಯಿ. ಒಟ್ಟು {owed} ರೂಪಾಯಿ ಬಾಕಿ.",
        "ml": "{who} ഉമായുള്ള നിങ്ങളുടെ അവസാന കണക്ക്: {days} ദിവസത്തെ ജോലി, സമ്പാദ്യം {earned} രൂപ, കിട്ടിയത് {paid} രൂപ, അഡ്വാൻസും ചെലവും {taken} രൂപ, കിഴിവ് {ded} രൂപ. ആകെ {owed} രൂപ ബാക്കി.",
        "en": "Your final settlement with {who}: {days} days of work, earned {earned} rupees, received {paid} rupees, advance and kharchi {taken} rupees, deductions {ded} rupees. {owed} rupees are due in total.",
    },
    "s_pay_by": {
        "hi": "कानून के अनुसार काम छोड़ने के 2 कार्य-दिवस में, यानी {date} तक, पूरा पैसा मिलना चाहिए।",
        "bn": "আইন অনুযায়ী কাজ ছাড়ার ২ কার্যদিবসের মধ্যে, অর্থাৎ {date}-এর মধ্যে, সব টাকা পাওয়া উচিত।",
        "od": "ଆଇନ ଅନୁସାରେ କାମ ଛାଡ଼ିବାର ୨ କାର୍ଯ୍ୟଦିବସ ମଧ୍ୟରେ, ଅର୍ଥାତ୍ {date} ସୁଦ୍ଧା, ସବୁ ଟଙ୍କା ମିଳିବା ଉଚିତ।",
        "ta": "சட்டப்படி வேலையை விட்ட 2 வேலை நாட்களுக்குள், அதாவது {date} க்குள், முழுத் தொகையும் கிடைக்க வேண்டும்.",
        "te": "చట్టం ప్రకారం పని వదిలిన 2 పని దినాలలో, అంటే {date} లోపు, మొత్తం డబ్బు రావాలి.",
        "kn": "ಕಾನೂನಿನ ಪ್ರಕಾರ ಕೆಲಸ ಬಿಟ್ಟ 2 ಕೆಲಸದ ದಿನಗಳಲ್ಲಿ, ಅಂದರೆ {date} ರೊಳಗೆ, ಪೂರ್ತಿ ಹಣ ಸಿಗಬೇಕು.",
        "ml": "നിയമപ്രകാരം ജോലി വിട്ട് 2 പ്രവൃത്തി ദിവസത്തിനകം, അതായത് {date} നകം, മുഴുവൻ തുകയും കിട്ടണം.",
        "en": "By law you should get the full amount within 2 working days of leaving, that is by {date}.",
    },
    "s_cert": {
        "hi": "जाने से पहले अनुभव या रोजगार का प्रमाणपत्र ज़रूर माँगिए।",
        "bn": "যাওয়ার আগে অভিজ্ঞতা বা কর্মসংস্থানের সনদ চেয়ে নিন।",
        "od": "ଯିବା ପୂର୍ବରୁ ଅଭିଜ୍ଞତା ବା ନିଯୁକ୍ତି ପ୍ରମାଣପତ୍ର ମାଗନ୍ତୁ।",
        "ta": "செல்வதற்கு முன் அனுபவ அல்லது வேலைவாய்ப்புச் சான்றிதழ் கேளுங்கள்.",
        "te": "వెళ్ళే ముందు అనుభవ లేదా ఉపాధి సర్టిఫికెట్ అడగండి.",
        "kn": "ಹೋಗುವ ಮೊದಲು ಅನುಭವ ಅಥವಾ ಉದ್ಯೋಗ ಪ್ರಮಾಣಪತ್ರ ಕೇಳಿ.",
        "ml": "പോകുന്നതിന് മുമ്പ് പരിചയ / തൊഴിൽ സർട്ടിഫിക്കറ്റ് ചോദിക്കുക.",
        "en": "Before you go, ask for your experience or employment certificate.",
    },
    "advance_osh": {
        "hi": "काम खत्म होने पर बाकी एडवांस माफ़ माना जाता है (OSH कोड धारा 65, केसवर्कर से जाँच लें)।",
        "bn": "কাজ শেষ হলে বাকি অগ্রিম মওকুফ ধরা হয় (OSH কোড ধারা ৬৫, কেসওয়ার্কারের সাথে যাচাই করুন)।",
        "od": "କାମ ଶେଷ ହେଲେ ବାକି ଅଗ୍ରୀମ ଛାଡ଼ ମାନାଯାଏ (OSH କୋଡ୍ ଧାରା ୬୫, କେସୱାର୍କରଙ୍କ ସହ ଯାଞ୍ଚ କରନ୍ତୁ)।",
        "ta": "வேலை முடிந்ததும் மீதமுள்ள அட்வான்ஸ் தள்ளுபடியாகும் (OSH சட்டம் பிரிவு 65, கேஸ்வொர்க்கரிடம் சரிபார்க்கவும்).",
        "te": "పని ముగిశాక మిగిలిన అడ్వాన్స్ రద్దవుతుంది (OSH కోడ్ సెక్షన్ 65, కేస్‌వర్కర్‌తో తనిఖీ చేయండి).",
        "kn": "ಕೆಲಸ ಮುಗಿದಾಗ ಉಳಿದ ಮುಂಗಡ ರದ್ದಾಗುತ್ತದೆ (OSH ಕೋಡ್ ಸೆಕ್ಷನ್ 65, ಕೇಸ್‌ವರ್ಕರ್ ಜೊತೆ ಪರಿಶೀಲಿಸಿ).",
        "ml": "ജോലി അവസാനിക്കുമ്പോൾ ബാക്കി അഡ്വാൻസ് ഇല്ലാതാകും (OSH കോഡ് സെക്ഷൻ 65, കേസ്‌വർക്കറോട് സ്ഥിരീകരിക്കുക).",
        "en": "When work ends, any remaining advance is extinguished (OSH Code s.65; verify with a caseworker).",
    },
    "need_amount": {
        "hi": "कितने रुपये? रकम बताइए।", "bn": "কত টাকা? পরিমাণ বলুন।", "od": "କେତେ ଟଙ୍କା? ରାଶି କୁହନ୍ତୁ।",
        "ta": "எவ்வளவு ரூபாய்? தொகையைச் சொல்லுங்கள்.", "te": "ఎన్ని రూపాయలు? మొత్తం చెప్పండి.",
        "kn": "ಎಷ್ಟು ರೂಪಾಯಿ? ಮೊತ್ತ ಹೇಳಿ.", "ml": "എത്ര രൂപ? തുക പറയൂ.", "en": "How many rupees? Please tell me the amount.",
    },
    "no_eng": {
        "hi": "वह ठेकेदार या साइट नहीं मिली। ठेकेदार का नाम बताइए।",
        "bn": "সেই ঠিকাদার বা সাইট পাওয়া যায়নি। ঠিকাদারের নাম বলুন।",
        "od": "ସେହି ଠିକାଦାର ବା ସାଇଟ୍ ମିଳିଲା ନାହିଁ। ଠିକାଦାରଙ୍କ ନାମ କୁହନ୍ତୁ।",
        "ta": "அந்த மேஸ்திரி அல்லது இடம் கிடைக்கவில்லை. மேஸ்திரியின் பெயரைச் சொல்லுங்கள்.",
        "te": "ఆ మేస్త్రి లేదా సైట్ దొరకలేదు. మేస్త్రి పేరు చెప్పండి.",
        "kn": "ಆ ಮೇಸ್ತ್ರಿ ಅಥವಾ ಸೈಟ್ ಸಿಗಲಿಲ್ಲ. ಮೇಸ್ತ್ರಿಯ ಹೆಸರು ಹೇಳಿ.",
        "ml": "ആ കരാറുകാരനെയോ സൈറ്റോ കണ്ടില്ല. കരാറുകാരന്റെ പേര് പറയൂ.",
        "en": "I could not find that contractor or site. Please say the contractor's name.",
    },
    "cur_set": {
        "hi": "अब {who} आपका मौजूदा काम है।", "bn": "এখন {who} আপনার বর্তমান কাজ।",
        "od": "ବର୍ତ୍ତମାନ {who} ଆପଣଙ୍କ ଚଳିତ କାମ।", "ta": "இப்போது {who} உங்கள் தற்போதைய வேலை.",
        "te": "ఇప్పుడు {who} మీ ప్రస్తుత పని.", "kn": "ಈಗ {who} ನಿಮ್ಮ ಪ್ರಸ್ತುತ ಕೆಲಸ.",
        "ml": "ഇപ്പോൾ {who} നിങ്ങളുടെ നിലവിലെ ജോലിയാണ്.", "en": "{who} is now your current job.",
    },
    "updated": {
        "hi": "{who} की जानकारी बदल दी गई।", "bn": "{who}-এর তথ্য বদলানো হয়েছে।", "od": "{who}ଙ୍କ ବିବରଣୀ ବଦଳାଗଲା।",
        "ta": "{who} விவரங்கள் மாற்றப்பட்டன.", "te": "{who} వివరాలు మార్చబడ్డాయి.", "kn": "{who} ವಿವರ ಬದಲಾಯಿಸಲಾಗಿದೆ.",
        "ml": "{who} വിവരങ്ങൾ മാറ്റി.", "en": "Details for {who} were updated.",
    },
    "who_default": {
        "hi": "ठेकेदार", "bn": "ঠিকাদার", "od": "ଠିକାଦାର", "ta": "மேஸ்திரி", "te": "మేస్త్రి",
        "kn": "ಮೇಸ್ತ್ರಿ", "ml": "കരാറുകാരൻ", "en": "the contractor",
    },
    "reason_prefix": {
        "hi": " ({r} के लिए)", "bn": " ({r}-এর জন্য)", "od": " ({r} ପାଇଁ)", "ta": " ({r} காரணமாக)",
        "te": " ({r} కోసం)", "kn": " ({r} ಕಾರಣ)", "ml": " ({r} കാരണം)", "en": " (for {r})",
    },
    "left_note": {
        "hi": "काम छोड़ चुके: दावे की समय सीमा {date} तक।", "bn": "কাজ ছেড়েছেন: দাবির সময়সীমা {date} পর্যন্ত।",
        "od": "କାମ ଛାଡ଼ିଛନ୍ତି: ଦାବିର ସମୟସୀମା {date} ପର୍ଯ୍ୟନ୍ତ।", "ta": "வேலையை விட்டுவிட்டீர்கள்: உரிமை கோர {date} வரை அவகாசம்.",
        "te": "పని వదిలారు: క్లెయిమ్ గడువు {date} వరకు.", "kn": "ಕೆಲಸ ಬಿಟ್ಟಿದ್ದೀರಿ: ಹಕ್ಕು ಮಂಡನೆ ಗಡುವು {date} ವರೆಗೆ.",
        "ml": "ജോലി വിട്ടു: അവകാശവാദ സമയപരിധി {date} വരെ.", "en": "You have left: claim deadline {date}.",
    },
}


def tt(lang: str, key: str, **kw) -> str:
    entry = TEXT[key]
    s = languages.pick(entry, lang, entry["en"])  # lang:
    return s.format(**kw) if kw else s


def money(n) -> str:
    return i18n.num(round(float(n or 0), 2))


def who(lang: str, eng: dict = None, name: str = None) -> str:
    n = name or (eng or {}).get("contractor_name") or (eng or {}).get("site_name")
    return n or tt(lang, "who_default")


def balance_text(lang: str, eng: dict, bal: dict, overdue: dict = None) -> str:
    """e.g. 'Suresh owes you 4350 rupees for 9 days. You took 2000 rupees as kharchi.'"""
    w = who(lang, eng)
    out = []
    owed = bal["owed"]
    if owed > 0:
        out.append(tt(lang, "owes", who=w, amt=money(owed), days=i18n.num(bal["days"])))
    elif owed < 0:
        out.append(tt(lang, "took_more", who=w, amt=money(-owed)))
    else:
        out.append(tt(lang, "nothing", who=w))
    if bal["kharchi"]:
        out.append(tt(lang, "kharchi_note", amt=money(bal["kharchi"])))
    if bal["advance"]:
        out.append(tt(lang, "advance_note", amt=money(bal["advance"])))
    if bal["deduction"]:
        out.append(tt(lang, "deduct_note", amt=money(bal["deduction"])))
    if bal["withheld"]:
        out.append(tt(lang, "withheld_note", amt=money(bal["withheld"])))
    if overdue and overdue.get("amount"):
        out.append(overdue_text(lang, eng, overdue))
    return " ".join(out)


def overdue_text(lang: str, eng: dict, od: dict) -> str:
    date_s = i18n.spoken_date(lang, od.get("claim_arises"))
    return tt(lang, "overdue", who=who(lang, eng), amt=money(od["amount"]), date=date_s)


def confirm_text(lang: str, etype: str, data: dict, who_name: str = None) -> str:
    """Read-back for a money-flow entry (no trailing question; callers append i18n ask)."""
    w = who_name or data.get("contractor") or tt(lang, "who_default")
    amt = money(data.get("amount") or data.get("amount_paid") or data.get("advance"))
    ds = i18n.spoken_date(lang, data.get("work_date"))
    reason = ""
    meta = data.get("meta") or {}
    if data.get("reason") or meta.get("reason"):
        reason = tt(lang, "reason_prefix", r=data.get("reason") or meta.get("reason"))
    if etype == "payment":
        return tt(lang, "c_payment", who=w, amt=amt)
    if etype == "advance":
        return tt(lang, "c_advance", who=w, amt=amt)
    if etype == "kharchi":
        return tt(lang, "c_kharchi", who=w, amt=amt)
    if etype == "deduction":
        return tt(lang, "c_deduction", who=w, amt=amt, reason=reason)
    if etype == "withheld":
        return tt(lang, "c_withheld", who=w, amt=amt)
    if etype == "no_work":
        return tt(lang, "c_no_work", who=w, date=ds)
    if etype == "told_to_leave":
        return tt(lang, "c_left", who=w, date=ds)
    if etype == "piece_work":
        units = data.get("units") or meta.get("units")
        unit = re.sub(r"^per\s+[\d.]+\s*", "", str(data.get("piece_unit") or meta.get("piece_unit") or ""))
        label = f"{money(units)} {unit}".strip() if units else ""
        return tt(lang, "c_piece", units=label or "—", amt=amt)
    if etype == "settlement":
        return tt(lang, "c_settle", who=w, amt=money(data.get("amount")), recv=money(data.get("amount_paid")))
    return ""


def read_back(lang: str, etype: str, data: dict, who_name: str = None) -> str:
    base = confirm_text(lang, etype, data, who_name)
    if data.get("utr") and base:  # utr: mention the last four digits
        from . import utr_text
        base = base + " " + utr_text.ending(lang, data["utr"])
    return (base + " " + languages.pick(i18n.CONFIRM, lang, i18n.CONFIRM["en"])["ask"]).strip()  # lang:


def settlement_text(lang: str, eng: dict, prev: dict) -> str:
    b = prev["balance"]
    parts = [tt(lang, "s_final", who=who(lang, eng), days=i18n.num(b["days"]), earned=money(b["earned"]),
                paid=money(b["paid"]), taken=money(b["advance"] + b["kharchi"]), ded=money(b["deduction"]),
                owed=money(max(0, b["owed"])))]
    if b["owed"] > 0:
        parts.append(tt(lang, "s_pay_by", date=i18n.spoken_date(lang, prev["pay_by"])))
    parts.append(tt(lang, "s_cert"))
    return " ".join(parts)
