// Feature module: casework (worker side). "Get help from a helpdesk": choose a helpdesk or type its
// code, hear and see what is shared, consent, request help with wages, revoke at any time, bonded-labour
// safety check, and the referral directory for the worker's city. Backend: routes/casework.py.
export function register(app) {
  const { state, esc, T, inr } = app;
  const S = state.casework = { data: null, loading: false, error: null, consent: null, codeError: null, notice: null };

  const L = (en, hi, bn, od, ta, te, kn, ml) => ({ 'en-IN': en, 'hi-IN': hi, 'bn-IN': bn, 'od-IN': od, 'ta-IN': ta, 'te-IN': te, 'kn-IN': kn, 'ml-IN': ml });
  app.addStrings({
    more_help: L('Get help from a helpdesk', 'हेल्पडेस्क से मदद लें', 'হেল্পডেস্ক থেকে সাহায্য নিন', 'ହେଲ୍ପଡେସ୍କରୁ ସାହାଯ୍ୟ ନିଅନ୍ତୁ', 'உதவி மையத்திடம் உதவி பெறுங்கள்', 'హెల్ప్‌డెస్క్ నుండి సహాయం పొందండి', 'ಹೆಲ್ಪ್‌ಡೆಸ್ಕ್‌ನಿಂದ ಸಹಾಯ ಪಡೆಯಿರಿ', 'ഹെൽപ്പ്ഡെസ്കിൽ നിന്ന് സഹായം നേടുക'),
    help_intro: L('A helpdesk is a trained team that can talk to your contractor and help you recover your wages. It is free.', 'हेल्पडेस्क एक प्रशिक्षित टीम है जो आपके ठेकेदार से बात करके आपकी मजदूरी दिलाने में मदद करती है। यह मुफ़्त है।', 'হেল্পডেস্ক একটি প্রশিক্ষিত দল যারা আপনার ঠিকাদারের সাথে কথা বলে মজুরি আদায়ে সাহায্য করে। এটি বিনামূল্যে।', 'ହେଲ୍ପଡେସ୍କ ଏକ ପ୍ରଶିକ୍ଷିତ ଦଳ ଯେଉଁମାନେ ଆପଣଙ୍କ ଠିକାଦାରଙ୍କ ସହ କଥା ହୋଇ ମଜୁରି ଆଦାୟରେ ସାହାଯ୍ୟ କରନ୍ତି। ଏହା ମାଗଣା।', 'உதவி மையம் என்பது உங்கள் ஒப்பந்ததாரரிடம் பேசி ஊதியத்தைப் பெற உதவும் பயிற்சி பெற்ற குழு. இது இலவசம்.', 'హెల్ప్‌డెస్క్ అంటే మీ కాంట్రాక్టర్‌తో మాట్లాడి వేతనం రాబట్టడంలో సహాయపడే శిక్షణ పొందిన బృందం. ఇది ఉచితం.', 'ಹೆಲ್ಪ್‌ಡೆಸ್ಕ್ ಎಂದರೆ ನಿಮ್ಮ ಗುತ್ತಿಗೆದಾರರೊಂದಿಗೆ ಮಾತನಾಡಿ ವೇತನ ಪಡೆಯಲು ಸಹಾಯ ಮಾಡುವ ತರಬೇತಿ ಪಡೆದ ತಂಡ. ಇದು ಉಚಿತ.', 'ഹെൽപ്പ്ഡെസ്ക് എന്നത് നിങ്ങളുടെ കരാറുകാരനോട് സംസാരിച്ച് വേതനം ലഭിക്കാൻ സഹായിക്കുന്ന പരിശീലനം ലഭിച്ച സംഘമാണ്. ഇത് സൗജന്യമാണ്.'),
    help_choose: L('Choose a helpdesk', 'हेल्पडेस्क चुनें', 'হেল্পডেস্ক বাছুন', 'ହେଲ୍ପଡେସ୍କ ବାଛନ୍ତୁ', 'உதவி மையத்தைத் தேர்ந்தெடுங்கள்', 'హెల్ప్‌డెస్క్ ఎంచుకోండి', 'ಹೆಲ್ಪ್‌ಡೆಸ್ಕ್ ಆರಿಸಿ', 'ഹെൽപ്പ്ഡെസ്ക് തിരഞ്ഞെടുക്കൂ'),
    help_code: L('Or enter a helpdesk code', 'या हेल्पडेस्क कोड डालें', 'অথবা হেল্পডেস্ক কোড লিখুন', 'କିମ୍ବା ହେଲ୍ପଡେସ୍କ କୋଡ୍ ଦିଅନ୍ତୁ', 'அல்லது உதவி மைய குறியீட்டை உள்ளிடுங்கள்', 'లేదా హెల్ప్‌డెస్క్ కోడ్ నమోదు చేయండి', 'ಅಥವಾ ಹೆಲ್ಪ್‌ಡೆಸ್ಕ್ ಕೋಡ್ ನಮೂದಿಸಿ', 'അല്ലെങ്കിൽ ഹെൽപ്പ്ഡെസ്ക് കോഡ് നൽകുക'),
    help_find: L('Find', 'खोजें', 'খুঁজুন', 'ଖୋଜନ୍ତୁ', 'தேடு', 'వెతుకు', 'ಹುಡುಕಿ', 'തിരയുക'),
    help_not_found: L('No helpdesk found for this code.', 'इस कोड का कोई हेल्पडेस्क नहीं मिला।', 'এই কোডের কোনো হেল্পডেস্ক পাওয়া যায়নি।', 'ଏହି କୋଡ୍ ପାଇଁ କୌଣସି ହେଲ୍ପଡେସ୍କ ମିଳିଲା ନାହିଁ।', 'இந்தக் குறியீட்டுக்கு உதவி மையம் கிடைக்கவில்லை.', 'ఈ కోడ్‌కు హెల్ప్‌డెస్క్ దొరకలేదు.', 'ಈ ಕೋಡ್‌ಗೆ ಹೆಲ್ಪ್‌ಡೆಸ್ಕ್ ಸಿಗಲಿಲ್ಲ.', 'ഈ കോഡിന് ഹെൽപ്പ്ഡെസ്ക് കണ്ടെത്തിയില്ല.'),
    share_title: L('What this helpdesk will see', 'यह हेल्पडेस्क क्या देख पाएगा', 'এই হেল্পডেস্ক কী দেখতে পাবে', 'ଏହି ହେଲ୍ପଡେସ୍କ କ’ଣ ଦେଖିପାରିବ', 'இந்த உதவி மையம் எதைப் பார்க்கும்', 'ఈ హెల్ప్‌డెస్క్ ఏమి చూడగలదు', 'ಈ ಹೆಲ್ಪ್‌ಡೆಸ್ಕ್ ಏನನ್ನು ನೋಡಬಹುದು', 'ഈ ഹെൽപ്പ്ഡെസ്ക് എന്താണ് കാണുക'),
    share_1: L('Your name, city and a masked phone number', 'आपका नाम, शहर और छिपा हुआ फ़ोन नंबर', 'আপনার নাম, শহর এবং আংশিক ঢাকা ফোন নম্বর', 'ଆପଣଙ୍କ ନାମ, ସହର ଓ ଲୁଚାଯାଇଥିବା ଫୋନ୍ ନମ୍ବର', 'உங்கள் பெயர், நகரம், மறைக்கப்பட்ட தொலைபேசி எண்', 'మీ పేరు, నగరం, మాస్క్ చేసిన ఫోన్ నంబర్', 'ನಿಮ್ಮ ಹೆಸರು, ನಗರ ಮತ್ತು ಮರೆಮಾಚಿದ ಫೋನ್ ಸಂಖ್ಯೆ', 'നിങ്ങളുടെ പേര്, നഗരം, മറച്ച ഫോൺ നമ്പർ'),
    share_2: L('Your wage diary: days, money paid, pending and advances', 'आपकी मजदूरी की बही: दिन, मिले पैसे, बाकी और एडवांस', 'আপনার মজুরির খাতা: দিন, পাওয়া টাকা, বাকি ও অগ্রিম', 'ଆପଣଙ୍କ ମଜୁରି ଖାତା: ଦିନ, ମିଳିଥିବା ଟଙ୍କା, ବାକି ଓ ଅଗ୍ରୀମ', 'உங்கள் ஊதியக் கணக்கு: நாட்கள், கிடைத்த பணம், நிலுவை, முன்பணம்', 'మీ వేతన డైరీ: రోజులు, వచ్చిన డబ్బు, బాకీ, అడ్వాన్స్‌లు', 'ನಿಮ್ಮ ವೇತನ ಡೈರಿ: ದಿನಗಳು, ಸಿಕ್ಕ ಹಣ, ಬಾಕಿ, ಮುಂಗಡ', 'നിങ്ങളുടെ വേതന ഡയറി: ദിവസങ്ങൾ, കിട്ടിയ പണം, കുടിശ്ശിക, അഡ്വാൻസ്'),
    share_3: L('Photos and recordings you saved as evidence', 'सबूत के तौर पर रखे फोटो और रिकॉर्डिंग', 'প্রমাণ হিসেবে রাখা ছবি ও রেকর্ডিং', 'ପ୍ରମାଣ ଭାବେ ରଖିଥିବା ଫଟୋ ଓ ରେକର୍ଡିଂ', 'சான்றாகச் சேமித்த புகைப்படங்கள், பதிவுகள்', 'సాక్ష్యంగా దాచిన ఫోటోలు, రికార్డింగ్‌లు', 'ಸಾಕ್ಷ್ಯವಾಗಿ ಉಳಿಸಿದ ಫೋಟೋ, ರೆಕಾರ್ಡಿಂಗ್', 'തെളിവായി സൂക്ഷിച്ച ഫോട്ടോകളും റെക്കോർഡിംഗുകളും'),
    share_4: L('Your help requests and their status', 'आपकी मदद की अर्जियाँ और उनकी स्थिति', 'আপনার সহায়তার অনুরোধ ও তার অবস্থা', 'ଆପଣଙ୍କ ସହାୟତା ଅନୁରୋଧ ଓ ସେଗୁଡ଼ିକର ସ୍ଥିତି', 'உங்கள் உதவிக் கோரிக்கைகளும் அவற்றின் நிலையும்', 'మీ సహాయ అభ్యర్థనలు, వాటి స్థితి', 'ನಿಮ್ಮ ಸಹಾಯ ಕೋರಿಕೆಗಳು ಮತ್ತು ಅವುಗಳ ಸ್ಥಿತಿ', 'നിങ്ങളുടെ സഹായ അപേക്ഷകളും അവയുടെ നിലയും'),
    share_note: L('They cannot change your diary. You can stop sharing at any time.', 'वे आपकी बही बदल नहीं सकते। आप कभी भी साझा करना बंद कर सकते हैं।', 'তারা আপনার খাতা বদলাতে পারবে না। আপনি যেকোনো সময় শেয়ার বন্ধ করতে পারেন।', 'ସେମାନେ ଆପଣଙ୍କ ଖାତା ବଦଳାଇପାରିବେ ନାହିଁ। ଆପଣ ଯେକୌଣସି ସମୟରେ ସେୟାର ବନ୍ଦ କରିପାରିବେ।', 'அவர்கள் உங்கள் கணக்கை மாற்ற முடியாது. எப்போது வேண்டுமானாலும் பகிர்வை நிறுத்தலாம்.', 'వారు మీ డైరీని మార్చలేరు. మీరు ఎప్పుడైనా షేర్ చేయడం ఆపవచ్చు.', 'ಅವರು ನಿಮ್ಮ ಡೈರಿಯನ್ನು ಬದಲಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ. ನೀವು ಯಾವಾಗ ಬೇಕಾದರೂ ಹಂಚಿಕೆ ನಿಲ್ಲಿಸಬಹುದು.', 'അവർക്ക് നിങ്ങളുടെ ഡയറി മാറ്റാൻ കഴിയില്ല. എപ്പോൾ വേണമെങ്കിലും പങ്കിടൽ നിർത്താം.'),
    help_agree: L('I agree to share this', 'मैं यह साझा करने के लिए सहमत हूँ', 'আমি এটি শেয়ার করতে রাজি', 'ମୁଁ ଏହା ସେୟାର କରିବାକୁ ରାଜି', 'இதைப் பகிர ஒப்புக்கொள்கிறேன்', 'దీన్ని షేర్ చేయడానికి అంగీకరిస్తున్నాను', 'ಇದನ್ನು ಹಂಚಿಕೊಳ್ಳಲು ಒಪ್ಪುತ್ತೇನೆ', 'ഇത് പങ്കിടാൻ ഞാൻ സമ്മതിക്കുന്നു'),
    help_hear: L('Hear this', 'यह सुनें', 'এটি শুনুন', 'ଏହା ଶୁଣନ୍ତୁ', 'இதைக் கேளுங்கள்', 'ఇది వినండి', 'ಇದನ್ನು ಕೇಳಿ', 'ഇത് കേൾക്കൂ'),
    help_cancel: L('Cancel', 'रद्द करें', 'বাতিল', 'ବାତିଲ୍', 'ரத்து', 'రద్దు', 'ರದ್ದು', 'റദ്ദാക്കുക'),
    help_sharing: L('Sharing with {org}', '{org} के साथ साझा हो रहा है', '{org}-এর সাথে শেয়ার হচ্ছে', '{org} ସହିତ ସେୟାର ହେଉଛି', '{org} உடன் பகிரப்படுகிறது', '{org}తో షేర్ అవుతోంది', '{org} ಜೊತೆ ಹಂಚಿಕೆ ಆಗುತ್ತಿದೆ', '{org}-മായി പങ്കിടുന്നു'),
    help_since: L('since {date}', '{date} से', '{date} থেকে', '{date} ରୁ', '{date} முதல்', '{date} నుండి', '{date} ರಿಂದ', '{date} മുതൽ'),
    help_stop: L('Stop sharing', 'साझा करना बंद करें', 'শেয়ার বন্ধ করুন', 'ସେୟାର ବନ୍ଦ କରନ୍ତୁ', 'பகிர்வை நிறுத்து', 'షేర్ చేయడం ఆపు', 'ಹಂಚಿಕೆ ನಿಲ್ಲಿಸಿ', 'പങ്കിടൽ നിർത്തുക'),
    help_stopped: L('Sharing stopped.', 'साझा करना बंद हो गया।', 'শেয়ার বন্ধ হয়েছে।', 'ସେୟାର ବନ୍ଦ ହୋଇଛି।', 'பகிர்வு நிறுத்தப்பட்டது.', 'షేరింగ్ ఆగింది.', 'ಹಂಚಿಕೆ ನಿಂತಿದೆ.', 'പങ്കിടൽ നിർത്തി.'),
    help_linked_ok: L('Done. {org} can now see your diary.', 'हो गया। {org} अब आपकी बही देख सकता है।', 'হয়ে গেছে। {org} এখন আপনার খাতা দেখতে পারবে।', 'ହୋଇଗଲା। {org} ବର୍ତ୍ତମାନ ଆପଣଙ୍କ ଖାତା ଦେଖିପାରିବ।', 'முடிந்தது. {org} இப்போது உங்கள் கணக்கைப் பார்க்கலாம்.', 'అయింది. {org} ఇప్పుడు మీ డైరీ చూడగలదు.', 'ಆಯಿತು. {org} ಈಗ ನಿಮ್ಮ ಡೈರಿ ನೋಡಬಹುದು.', 'ശരി. {org}-ന് ഇനി നിങ്ങളുടെ ഡയറി കാണാം.'),
    help_need: L('I need help with my wages', 'मुझे अपनी मजदूरी के लिए मदद चाहिए', 'আমার মজুরির জন্য সাহায্য দরকার', 'ମୋର ମଜୁରି ପାଇଁ ସାହାଯ୍ୟ ଦରକାର', 'என் ஊதியத்திற்கு உதவி வேண்டும்', 'నా వేతనం కోసం సహాయం కావాలి', 'ನನ್ನ ವೇತನಕ್ಕಾಗಿ ಸಹಾಯ ಬೇಕು', 'എന്റെ വേതനത്തിന് സഹായം വേണം'),
    help_need_sub: L('Send my claim of {amt} to the helpdesk', 'मेरा {amt} का दावा हेल्पडेस्क को भेजें', 'আমার {amt}-এর দাবি হেল্পডেস্কে পাঠান', 'ମୋର {amt} ର ଦାବି ହେଲ୍ପଡେସ୍କକୁ ପଠାନ୍ତୁ', 'என் {amt} கோரிக்கையை உதவி மையத்திற்கு அனுப்பு', 'నా {amt} క్లెయిమ్‌ను హెల్ప్‌డెస్క్‌కు పంపు', 'ನನ್ನ {amt} ಹಕ್ಕನ್ನು ಹೆಲ್ಪ್‌ಡೆಸ್ಕ್‌ಗೆ ಕಳುಹಿಸಿ', 'എന്റെ {amt} ക്ലെയിം ഹെൽപ്പ്ഡെസ്കിന് അയയ്ക്കുക'),
    help_sent: L('Request sent to {org}.', '{org} को अर्जी भेज दी गई।', '{org}-কে অনুরোধ পাঠানো হয়েছে।', '{org} କୁ ଅନୁରୋଧ ପଠାଯାଇଛି।', '{org}-க்கு கோரிக்கை அனுப்பப்பட்டது.', '{org}కి అభ్యర్థన పంపాం.', '{org} ಗೆ ಕೋರಿಕೆ ಕಳುಹಿಸಲಾಗಿದೆ.', '{org}-ന് അപേക്ഷ അയച്ചു.'),
    help_cases: L('My help requests', 'मेरी मदद की अर्जियाँ', 'আমার সহায়তার অনুরোধ', 'ମୋର ସହାୟତା ଅନୁରୋଧ', 'என் உதவிக் கோரிக்கைகள்', 'నా సహాయ అభ్యర్థనలు', 'ನನ್ನ ಸಹಾಯ ಕೋರಿಕೆಗಳು', 'എന്റെ സഹായ അപേക്ഷകൾ'),
    help_no_cases: L('No requests yet.', 'अभी कोई अर्जी नहीं।', 'এখনো কোনো অনুরোধ নেই।', 'ଏପର୍ଯ୍ୟନ୍ତ କୌଣସି ଅନୁରୋଧ ନାହିଁ।', 'இன்னும் கோரிக்கை இல்லை.', 'ఇంకా అభ్యర్థనలు లేవు.', 'ಇನ್ನೂ ಕೋರಿಕೆಗಳಿಲ್ಲ.', 'ഇതുവരെ അപേക്ഷകളില്ല.'),
    case_claimed: L('Claimed', 'दावा', 'দাবি', 'ଦାବି', 'கோரியது', 'క్లెయిమ్', 'ಹಕ್ಕು', 'ക്ലെയിം'),
    case_recovered: L('Recovered', 'वसूल', 'আদায়', 'ଆଦାୟ', 'வசூலானது', 'వసూలైనది', 'ವಸೂಲಾದದ್ದು', 'ഈടാക്കിയത്'),
    help_safety: L('Is any of this true for you?', 'क्या इनमें से कुछ आपके साथ हो रहा है?', 'এর কোনোটা কি আপনার সঙ্গে ঘটছে?', 'ଏଥିରୁ କିଛି ଆପଣଙ୍କ ସହ ଘଟୁଛି କି?', 'இவற்றில் ஏதாவது உங்களுக்கு நடக்கிறதா?', 'వీటిలో ఏదైనా మీకు జరుగుతోందా?', 'ಇವುಗಳಲ್ಲಿ ಯಾವುದಾದರೂ ನಿಮಗೆ ನಡೆಯುತ್ತಿದೆಯೇ?', 'ഇതിൽ ഏതെങ്കിലും നിങ്ങൾക്ക് സംഭവിക്കുന്നുണ്ടോ?'),
    help_safety_note: L('If yes, a wage claim is not the right first step. You will see the route through the District Magistrate and the police.', 'यदि हाँ, तो पहला कदम मजदूरी का दावा नहीं है। आपको जिला मजिस्ट्रेट और पुलिस वाला रास्ता दिखेगा।', 'হ্যাঁ হলে মজুরির দাবি প্রথম পদক্ষেপ নয়। আপনি জেলা ম্যাজিস্ট্রেট ও পুলিশের পথ দেখবেন।', 'ହଁ ହେଲେ ମଜୁରି ଦାବି ପ୍ରଥମ ପଦକ୍ଷେପ ନୁହେଁ। ଆପଣ ଜିଲ୍ଲା ମାଜିଷ୍ଟ୍ରେଟ୍ ଓ ପୋଲିସ୍ ପଥ ଦେଖିବେ।', 'ஆம் என்றால் ஊதியக் கோரிக்கை முதல் படி அல்ல. மாவட்ட ஆட்சியர், காவல்துறை வழி காட்டப்படும்.', 'అవును అయితే వేతన క్లెయిమ్ మొదటి అడుగు కాదు. జిల్లా మేజిస్ట్రేట్, పోలీసుల మార్గం చూపిస్తాం.', 'ಹೌದು ಎಂದಾದರೆ ವೇತನ ಹಕ್ಕು ಮೊದಲ ಹೆಜ್ಜೆ ಅಲ್ಲ. ಜಿಲ್ಲಾ ಮ್ಯಾಜಿಸ್ಟ್ರೇಟ್ ಮತ್ತು ಪೊಲೀಸರ ಮಾರ್ಗ ತೋರಿಸುತ್ತೇವೆ.', 'അതെ എങ്കിൽ വേതന ക്ലെയിം ആദ്യ ചുവടല്ല. ജില്ലാ മജിസ്ട്രേറ്റ്, പോലീസ് വഴി കാണിക്കും.'),
    ref_title: L('Other places to get help', 'मदद के और ठिकाने', 'সাহায্যের আরও জায়গা', 'ସାହାଯ୍ୟର ଅନ୍ୟ ସ୍ଥାନ', 'உதவி பெறக்கூடிய பிற இடங்கள்', 'సహాయం పొందగల ఇతర చోట్లు', 'ಸಹಾಯ ಪಡೆಯಬಹುದಾದ ಇತರ ಸ್ಥಳಗಳು', 'സഹായം ലഭിക്കുന്ന മറ്റ് സ്ഥലങ്ങൾ'),
    ref_verify: L('verify before use', 'उपयोग से पहले जाँचें', 'ব্যবহারের আগে যাচাই করুন', 'ବ୍ୟବହାର ପୂର୍ବରୁ ଯାଞ୍ଚ କରନ୍ତୁ', 'பயன்படுத்தும் முன் சரிபார்க்கவும்', 'వాడే ముందు ధృవీకరించండి', 'ಬಳಸುವ ಮೊದಲು ಪರಿಶೀಲಿಸಿ', 'ഉപയോഗിക്കുന്നതിന് മുമ്പ് ഉറപ്പാക്കുക'),
    ref_helpline: L('Helpline', 'हेल्पलाइन', 'হেল্পলাইন', 'ହେଲ୍ପଲାଇନ୍', 'உதவி எண்', 'హెల్ప్‌లైన్', 'ಸಹಾಯವಾಣಿ', 'ഹെൽപ്പ്‌ലൈൻ'),
    ref_legal_aid: L('Free legal aid', 'मुफ़्त कानूनी सहायता', 'বিনামূল্যে আইনি সহায়তা', 'ମାଗଣା ଆଇନି ସହାୟତା', 'இலவச சட்ட உதவி', 'ఉచిత న్యాయ సహాయం', 'ಉಚಿತ ಕಾನೂನು ನೆರವು', 'സൗജന്യ നിയമസഹായം'),
    ref_labour_dept: L('Labour department', 'श्रम विभाग', 'শ্রম দপ্তর', 'ଶ୍ରମ ବିଭାଗ', 'தொழிலாளர் துறை', 'కార్మిక శాఖ', 'ಕಾರ್ಮಿಕ ಇಲಾಖೆ', 'തൊഴിൽ വകുപ്പ്'),
    ref_dm_police: L('District Magistrate / police (bonded labour)', 'जिला मजिस्ट्रेट / पुलिस (बंधुआ मजदूरी)', 'জেলা ম্যাজিস্ট্রেট / পুলিশ (বন্ডেড শ্রম)', 'ଜିଲ୍ଲା ମାଜିଷ୍ଟ୍ରେଟ୍ / ପୋଲିସ୍ (ବନ୍ଧୁଆ ଶ୍ରମ)', 'மாவட்ட ஆட்சியர் / காவல்துறை (கொத்தடிமை)', 'జిల్లా మేజిస్ట్రేట్ / పోలీసులు (బంధిత కార్మికులు)', 'ಜಿಲ್ಲಾ ಮ್ಯಾಜಿಸ್ಟ್ರೇಟ್ / ಪೊಲೀಸ್ (ಜೀತ)', 'ജില്ലാ മജിസ്ട്രേറ്റ് / പോലീസ് (ബന്ധിത തൊഴിൽ)'),
    help_open_claim: L('Open my wage claim application', 'मेरा मजदूरी दावा आवेदन खोलें', 'আমার মজুরি দাবির আবেদন খুলুন', 'ମୋର ମଜୁରି ଦାବି ଆବେଦନ ଖୋଲନ୍ତୁ', 'என் ஊதியக் கோரிக்கை விண்ணப்பத்தைத் திற', 'నా వేతన క్లెయిమ్ దరఖాస్తు తెరువు', 'ನನ್ನ ವೇತನ ಹಕ್ಕಿನ ಅರ್ಜಿ ತೆರೆಯಿರಿ', 'എന്റെ വേതന ക്ലെയിം അപേക്ഷ തുറക്കുക'),
    claim_app_note: L('This is your own application under Section 45 of the Code on Wages, 2019. Check the authority for your state before filing.', 'यह मजदूरी संहिता, 2019 की धारा 45 के अंतर्गत आपका अपना आवेदन है। दाखिल करने से पहले अपने राज्य का प्राधिकारी जाँच लें।', 'এটি মজুরি সংহিতা, ২০১৯-এর ধারা ৪৫ অনুযায়ী আপনার নিজের আবেদন। জমা দেওয়ার আগে আপনার রাজ্যের কর্তৃপক্ষ যাচাই করুন।', 'ଏହା ମଜୁରି ସଂହିତା, 2019 ର ଧାରା 45 ଅନୁସାରେ ଆପଣଙ୍କ ନିଜର ଆବେଦନ। ଦାଖଲ ପୂର୍ବରୁ ଆପଣଙ୍କ ରାଜ୍ୟର ପ୍ରାଧିକାରୀ ଯାଞ୍ଚ କରନ୍ତୁ।', 'இது ஊதியச் சட்டத் தொகுப்பு, 2019 பிரிவு 45-இன் கீழ் உங்கள் சொந்த விண்ணப்பம். தாக்கல் செய்யும் முன் உங்கள் மாநில அதிகாரியைச் சரிபார்க்கவும்.', 'ఇది వేతనాల కోడ్, 2019 సెక్షన్ 45 కింద మీ సొంత దరఖాస్తు. దాఖలు చేసే ముందు మీ రాష్ట్ర అథారిటీని ధృవీకరించండి.', 'ಇದು ವೇತನ ಸಂಹಿತೆ, 2019 ರ ಸೆಕ್ಷನ್ 45 ರ ಅಡಿ ನಿಮ್ಮದೇ ಅರ್ಜಿ. ಸಲ್ಲಿಸುವ ಮೊದಲು ನಿಮ್ಮ ರಾಜ್ಯದ ಪ್ರಾಧಿಕಾರವನ್ನು ಪರಿಶೀಲಿಸಿ.', 'ഇത് വേതന കോഡ്, 2019 സെക്ഷൻ 45 പ്രകാരമുള്ള നിങ്ങളുടെ സ്വന്തം അപേക്ഷയാണ്. സമർപ്പിക്കുന്നതിന് മുമ്പ് നിങ്ങളുടെ സംസ്ഥാനത്തെ അതോറിറ്റിയെ ഉറപ്പാക്കുക.'),
  });

  const fill = (s, vars) => Object.keys(vars || {}).reduce((t, k) => t.split('{' + k + '}').join(vars[k]), s);
  const TT = (k, vars) => fill(T(k), vars);
  const wid = () => state.worker && state.worker.id;
  const date = (iso) => app.fmtDate(String(iso).slice(0, 10), state.lang);
  const FLAGS = [['confinement', 'ind_confinement'], ['documents_withheld', 'ind_documents'], ['debt_bondage', 'ind_debt']];

  async function load(force) {
    if (!wid() || S.loading) return;
    if (S.data && !force && S.data.workerId === wid()) return;
    S.loading = true; S.error = null;
    try {
      const d = await app.api.get(`/workers/${wid()}/help`);
      d.workerId = wid();
      if (d.strings) app.addStrings(d.strings);
      S.data = d;
    } catch (e) { S.error = app.errMsg(e); }
    S.loading = false;
    if (['help', 'complaint'].includes(state.screen)) app.render();
  }

  // More item + complaint screen entry point
  app.slots.moreItems.push({ id: 'help', icon: '🤝', labelKey: 'more_help', screen: 'help' });
  app.loaders.help = () => { S.notice = null; S.consent = null; S.codeError = null; return load(true); };
  app.hooks.onScreen.push((name) => { if (name === 'complaint') load(true); });

  const bonded = () => !!(S.data && S.data.flags && S.data.flags.bonded);
  const activeLink = () => (S.data && S.data.links && S.data.links[0]) || null;

  const consentText = () => [T('share_title'), T('share_1'), T('share_2'), T('share_3'), T('share_4'), T('share_note')].join('. ');

  function referralsHtml() {
    const items = (S.data && S.data.referrals) || [];
    return `<h2>🧭 ${esc(T('ref_title'))}</h2>` + items.map((r) => `<div class="card hc-ref"><b>${esc(T('ref_' + r.kind))}</b>
      <div>${esc(r.name)}</div>${r.phone ? `<a class="hc-phone" href="tel:${esc(r.phone.replace(/[^0-9+]/g, ''))}">📞 ${esc(r.phone)}</a>` : ''}
      ${r.url ? `<div class="small muted">${esc(r.url)}</div>` : ''}<span class="hc-verify">⚠ ${esc(T('ref_verify'))}</span></div>`).join('');
  }

  function casesHtml() {
    const cs = (S.data && S.data.cases) || [];
    if (!cs.length) return `<p class="muted small">${esc(T('help_no_cases'))}</p>`;
    return cs.map((c) => `<div class="card hc-case"><div class="hc-case-top"><b>${esc(c.org_name)}</b><span class="hc-status hc-s-${esc(c.status)}">${esc(c.status_text)}</span></div>
      <div class="sum-card"><div><span class="small muted">${esc(T('case_claimed'))}</span><b>${inr(c.claimed_amount)}</b></div>
      <div><span class="small muted">${esc(T('case_recovered'))}</span><b>${inr(c.recovered_amount)}</b></div></div></div>`).join('');
  }

  function safetyHtml() {
    const f = (S.data && S.data.flags) || {};
    return `<div class="card hc-safety"><b>⚠️ ${esc(T('help_safety'))}</b>${FLAGS.map(([k, sk]) => `<label class="hc-check"><input type="checkbox" data-action="help-flag" data-flag="${k}" ${f[k] ? 'checked' : ''}><span>${esc(T(sk))}</span></label>`).join('')}
      <p class="small muted">${esc(T('help_safety_note'))}</p></div>`;
  }

  function consentHtml(hd) {
    const rows = ['share_1', 'share_2', 'share_3', 'share_4'].map((k) => `<li>${esc(T(k))}</li>`).join('');
    return `<div class="card hc-consent"><h2>🔒 ${esc(hd.name)}</h2><b>${esc(T('share_title'))}</b><ul class="hc-list">${rows}</ul>
      <p class="muted">${esc(T('share_note'))}</p>
      <button class="btn btn-ghost" data-action="help-hear">🔊 ${esc(T('help_hear'))}</button><div style="height:10px"></div>
      <button class="btn btn-green" data-action="help-agree">✅ ${esc(T('help_agree'))}</button><div style="height:10px"></div>
      <button class="btn btn-ghost" data-action="help-cancel">${esc(T('help_cancel'))}</button></div>`;
  }

  app.screens.help = () => {
    if (S.loading && !S.data) return `<div class="center-load"><div class="spinner"></div></div>`;
    if (!S.data) return `<h1>🤝 ${esc(T('more_help'))}</h1><p class="banner err">${esc(S.error || T('error'))}</p>`;
    const link = activeLink();
    let body = '';
    if (S.notice) body += `<div class="banner" role="status">${esc(S.notice)}</div>`;
    if (S.consent) {
      body += consentHtml(S.consent);
    } else if (link) {
      body += `<div class="card"><b>🤝 ${esc(TT('help_sharing', { org: link.org_name }))}</b><div class="small muted">${esc(TT('help_since', { date: date(link.consented_at) }))}</div>
        <div style="height:12px"></div><button class="btn btn-green" data-action="help-request">🙋 ${esc(T('help_need'))}<small class="hc-sub">${esc(TT('help_need_sub', { amt: inr(S.data.claim.amount) }))}</small></button>
        <div style="height:10px"></div><button class="btn btn-ghost" data-action="help-revoke">⛔ ${esc(T('help_stop'))}</button></div>`;
    } else {
      const list = (S.data.helpdesks || []).map((h) => `<button class="opt hc-hd" data-action="help-pick" data-code="${esc(h.code)}">${esc(h.name)}<small>${esc(h.city || '')}</small></button>`).join('');
      body += `<p class="muted">${esc(T('help_intro'))}</p><h2>${esc(T('help_choose'))}</h2><div class="opt-grid">${list}</div>
        <h2>${esc(T('help_code'))}</h2><div class="hc-code"><input id="help-code" class="hc-input" autocomplete="off" autocapitalize="characters" maxlength="24" placeholder="DEMO" aria-label="${esc(T('help_code'))}">
        <button class="btn btn-primary" data-action="help-find">${esc(T('help_find'))}</button></div>
        ${S.codeError ? `<p class="hc-err" role="alert">${esc(S.codeError)}</p>` : ''}`;
    }
    const cases = (S.data.cases || []).length ? `<h2>📋 ${esc(T('help_cases'))}</h2>${casesHtml()}` : '';
    return `<h1>🤝 ${esc(T('more_help'))}</h1>${body}${cases}${safetyHtml()}
      <div style="height:6px"></div><button class="btn btn-ghost" data-action="nav" data-to="complaint">📣 ${esc(T('help_open_claim'))}</button>${referralsHtml()}`;
  };

  // complaint screen: s.45 note, bonded-labour route (when flagged) and a way to the helpdesk
  app.slots.complaintExtras.push(() => {
    const warn = bonded() ? `<div class="card hc-bonded"><b>⚠️ ${esc(T('bonded_title'))}</b><p>${esc(T('bonded_route'))}</p></div>` : '';
    return `<div style="height:10px"></div>${warn}<p class="small muted">${esc(T('claim_app_note'))}</p>
      <button class="btn btn-ghost" data-action="nav" data-to="help">🤝 ${esc(T('more_help'))}</button>`;
  });

  const fail = (e) => { app.toast(app.errMsg(e), 'err'); };
  function pickCode(code) {
    S.codeError = null; S.notice = null;
    return app.api.get(`/casework/helpdesks/lookup?code=${encodeURIComponent(code)}`).then((hd) => {
      S.consent = hd; app.render();
    }).catch((e) => {
      if (e && e.status === 404) { S.codeError = T('help_not_found'); app.render(); } else fail(e);
    });
  }

  Object.assign(app.actions, {
    'help-pick'(el) { app.guard(el, () => pickCode(el.dataset.code)); },
    'help-find'(el) {
      const v = ((app.$('#help-code') || {}).value || '').trim();
      if (v) app.guard(el, () => pickCode(v));
    },
    'help-cancel'() { S.consent = null; app.stopSpeech(); app.render(); },
    'help-hear'(el) { app.speak(consentText(), state.lang, el); },
    'help-agree'(el) {
      app.guard(el, async () => {
        const r = await app.api.post(`/workers/${wid()}/help/link`, { code: S.consent.code, consent: true });
        S.notice = TT('help_linked_ok', { org: r.link.org_name }); S.consent = null;
        await load(true);
        app.speak(S.notice, state.lang, null, { quiet: true });
      });
    },
    'help-revoke'(el) {
      app.guard(el, async () => {
        await app.api.post(`/workers/${wid()}/help/revoke`, {});
        S.notice = T('help_stopped'); await load(true);
      });
    },
    'help-request'(el) {
      app.guard(el, async () => {
        const c = await app.api.post(`/workers/${wid()}/help/request`, {});
        S.notice = TT('help_sent', { org: c.org_name }); await load(true);
        app.speak(S.notice, state.lang, null, { quiet: true });
      });
    },
    'help-flag'(el) {
      const f = Object.assign({}, S.data.flags); f[el.dataset.flag] = el.checked;
      app.guard(el, async () => {
        S.data.flags = await app.api.request(`/workers/${wid()}/help/flags`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confinement: !!f.confinement, documents_withheld: !!f.documents_withheld, debt_bondage: !!f.debt_bondage }) }, 15000);
        app.render();
      });
    },
  });

  // reset cached help data when the worker changes
  app.hooks.afterRender.push(() => { if (S.data && S.data.workerId !== wid()) { S.data = null; } });
}
