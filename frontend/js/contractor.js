// contractor.html: the contractor opens the signed link a worker sent, sees a short neutral summary and
// answers "this is correct" or "not correct". Public page: no login, nothing stored in the browser except
// the chosen language. Backend: GET /api/contractor/{token}, POST /api/contractor/{token}/respond.
// 12 languages (order hi bn od ta te kn ml en mr gu pa as). hi and en reviewed; the rest need a native speaker.
const LANGS = [['hi-IN', 'हिन्दी'], ['bn-IN', 'বাংলা'], ['od-IN', 'ଓଡ଼ିଆ'], ['ta-IN', 'தமிழ்'], ['te-IN', 'తెలుగు'], ['kn-IN', 'ಕನ್ನಡ'], ['ml-IN', 'മലയാളം'], ['en-IN', 'English'],
  ['mr-IN', 'मराठी'], ['gu-IN', 'ગુજરાતી'], ['pa-IN', 'ਪੰਜਾਬੀ'], ['as-IN', 'অসমীয়া']];
const L = LANGS.map((x) => x[0]);
const m = (...v) => Object.fromEntries(L.map((c, i) => [c, v[i]]));
const S = {
  title: m('काम का हिसाब देखें', 'কাজের হিসাব দেখুন', 'କାମର ହିସାବ ଦେଖନ୍ତୁ', 'வேலைக் கணக்கைப் பாருங்கள்', 'పని లెక్కను చూడండి', 'ಕೆಲಸದ ಲೆಕ್ಕ ನೋಡಿ', 'ജോലിയുടെ കണക്ക് നോക്കൂ', 'Check this work record', 'कामाचा हिशोब पाहा', 'કામનો હિસાબ જુઓ', 'ਕੰਮ ਦਾ ਹਿਸਾਬ ਦੇਖੋ', 'কামৰ হিচাপ চাওক'),
  intro: m('{name} ने आपके यहाँ किए काम का यह सार भेजा है। कृपया देखें।', '{name} আপনার কাছে করা কাজের এই সারাংশ পাঠিয়েছেন। অনুগ্রহ করে দেখুন।', '{name} ଆପଣଙ୍କ ପାଖରେ କରିଥିବା କାମର ଏହି ସାରାଂଶ ପଠାଇଛନ୍ତି। ଦୟାକରି ଦେଖନ୍ତୁ।', '{name} உங்களிடம் செய்த வேலையின் இந்தச் சுருக்கத்தை அனுப்பியுள்ளார். தயவுசெய்து பாருங்கள்.', '{name} మీ దగ్గర చేసిన పని సారాంశాన్ని పంపారు. దయచేసి చూడండి.', '{name} ಅವರು ನಿಮ್ಮ ಬಳಿ ಮಾಡಿದ ಕೆಲಸದ ಈ ಸಾರಾಂಶ ಕಳುಹಿಸಿದ್ದಾರೆ. ದಯವಿಟ್ಟು ನೋಡಿ.', '{name} നിങ്ങളുടെ കീഴിൽ ചെയ്ത ജോലിയുടെ ഈ സംഗ്രഹം അയച്ചിട്ടുണ്ട്. ദയവായി നോക്കൂ.', '{name} has shared this summary of the work done for you. Please check it.', '{name} यांनी तुमच्याकडे केलेल्या कामाचा हा सारांश पाठवला आहे. कृपया पाहा.', '{name} એ તમારે ત્યાં કરેલા કામનો આ સારાંશ મોકલ્યો છે. કૃપા કરીને જુઓ.', '{name} ਨੇ ਤੁਹਾਡੇ ਕੋਲ ਕੀਤੇ ਕੰਮ ਦਾ ਇਹ ਸਾਰ ਭੇਜਿਆ ਹੈ। ਕਿਰਪਾ ਕਰਕੇ ਦੇਖੋ।', '{name}ই আপোনাৰ ওচৰত কৰা কামৰ এই সাৰাংশ পঠিয়াইছে। অনুগ্ৰহ কৰি চাওক।'),
  site: m('जगह', 'জায়গা', 'ସ୍ଥାନ', 'இடம்', 'చోటు', 'ಸ್ಥಳ', 'സ്ഥലം', 'Site', 'ठिकाण', 'જગ્યા', 'ਥਾਂ', 'ঠাই'),
  period: m('तारीखें', 'তারিখ', 'ତାରିଖ', 'தேதிகள்', 'తేదీలు', 'ದಿನಾಂಕಗಳು', 'തീയതികൾ', 'Dates', 'तारखा', 'તારીખો', 'ਤਾਰੀਖਾਂ', 'তাৰিখ'),
  days: m('काम के दिन', 'কাজের দিন', 'କାମ ଦିନ', 'வேலை நாட்கள்', 'పని రోజులు', 'ಕೆಲಸದ ದಿನಗಳು', 'ജോലി ദിവസങ്ങൾ', 'Days worked', 'कामाचे दिवस', 'કામના દિવસો', 'ਕੰਮ ਦੇ ਦਿਨ', 'কামৰ দিন'),
  paid: m('अब तक दिया गया', 'এ পর্যন্ত দেওয়া হয়েছে', 'ଏପର୍ଯ୍ୟନ୍ତ ଦିଆଯାଇଛି', 'இதுவரை கொடுத்தது', 'ఇప్పటివరకు ఇచ్చింది', 'ಇದುವರೆಗೆ ನೀಡಿದ್ದು', 'ഇതുവരെ നൽകിയത്', 'Paid so far', 'आतापर्यंत दिले', 'અત્યાર સુધી આપ્યા', 'ਹੁਣ ਤੱਕ ਦਿੱਤਾ', 'এতিয়ালৈকে দিয়া হৈছে'),
  pending: m('बाकी', 'বাকি', 'ବାକି', 'நிலுவை', 'బాకీ', 'ಬಾಕಿ', 'ബാക്കി', 'Pending', 'बाकी', 'બાકી', 'ਬਾਕੀ', 'বাকী'),
  yes: m('✔ यह सही है', '✔ এটা ঠিক', '✔ ଏହା ଠିକ୍', '✔ இது சரி', '✔ ఇది సరైనది', '✔ ಇದು ಸರಿ', '✔ ഇത് ശരിയാണ്', '✔ This is correct', '✔ हे बरोबर आहे', '✔ આ સાચું છે', '✔ ਇਹ ਸਹੀ ਹੈ', '✔ এইটো শুদ্ধ'),
  no: m('✘ यह सही नहीं है', '✘ এটা ঠিক নয়', '✘ ଏହା ଠିକ୍ ନୁହେଁ', '✘ இது சரியல்ல', '✘ ఇది సరైనది కాదు', '✘ ಇದು ಸರಿಯಲ್ಲ', '✘ ഇത് ശരിയല്ല', '✘ Not correct', '✘ हे बरोबर नाही', '✘ આ સાચું નથી', '✘ ਇਹ ਸਹੀ ਨਹੀਂ', '✘ এইটো শুদ্ধ নহয়'),
  reason: m('अगर सही नहीं है, तो क्या गलत है? (वैकल्पिक)', 'ঠিক না হলে কী ভুল? (ঐচ্ছিক)', 'ଠିକ୍ ନ ହେଲେ କ\'ଣ ଭୁଲ? (ଇଚ୍ଛାଧୀନ)', 'சரியில்லையெனில் என்ன தவறு? (விருப்பம்)', 'సరైనది కాకపోతే ఏది తప్పు? (ఐచ్ఛికం)', 'ಸರಿಯಿಲ್ಲದಿದ್ದರೆ ಏನು ತಪ್ಪು? (ಐಚ್ಛಿಕ)', 'ശരിയല്ലെങ്കിൽ എന്താണ് തെറ്റ്? (ഓപ്ഷണൽ)', 'If not correct, what is wrong? (optional)', 'बरोबर नसल्यास काय चुकले? (ऐच्छिक)', 'સાચું ન હોય તો શું ખોટું છે? (વૈકલ્પિક)', 'ਸਹੀ ਨਾ ਹੋਵੇ ਤਾਂ ਕੀ ਗਲਤ ਹੈ? (ਵਿਕਲਪਿਕ)', 'শুদ্ধ নহ\'লে কি ভুল? (ঐচ্ছিক)'),
  name: m('आपका नाम (वैकल्पिक)', 'আপনার নাম (ঐচ্ছিক)', 'ଆପଣଙ୍କ ନାମ (ଇଚ୍ଛାଧୀନ)', 'உங்கள் பெயர் (விருப்பம்)', 'మీ పేరు (ఐచ్ఛికం)', 'ನಿಮ್ಮ ಹೆಸರು (ಐಚ್ಛಿಕ)', 'നിങ്ങളുടെ പേര് (ഓപ്ഷണൽ)', 'Your name (optional)', 'तुमचे नाव (ऐच्छिक)', 'તમારું નામ (વૈકલ્પિક)', 'ਤੁਹਾਡਾ ਨਾਂ (ਵਿਕਲਪਿਕ)', 'আপোনাৰ নাম (ঐচ্ছিক)'),
  phone: m('आपका फोन (वैकल्पिक)', 'আপনার ফোন (ঐচ্ছিক)', 'ଆପଣଙ୍କ ଫୋନ୍ (ଇଚ୍ଛାଧୀନ)', 'உங்கள் தொலைபேசி (விருப்பம்)', 'మీ ఫోన్ (ఐచ్ఛికం)', 'ನಿಮ್ಮ ಫೋನ್ (ಐಚ್ಛಿಕ)', 'നിങ്ങളുടെ ഫോൺ (ഓപ്ഷണൽ)', 'Your phone (optional)', 'तुमचा फोन (ऐच्छिक)', 'તમારો ફોન (વૈકલ્પિક)', 'ਤੁਹਾਡਾ ਫ਼ੋਨ (ਵਿਕਲਪਿਕ)', 'আপোনাৰ ফোন (ঐচ্ছিক)'),
  thanks_yes: m('धन्यवाद। आपकी पुष्टि दर्ज हो गई।', 'ধন্যবাদ। আপনার নিশ্চিতকরণ নথিভুক্ত হয়েছে।', 'ଧନ୍ୟବାଦ। ଆପଣଙ୍କ ନିଶ୍ଚିତକରଣ ଦର୍ଜ ହେଲା।', 'நன்றி. உங்கள் உறுதி பதிவானது.', 'ధన్యవాదాలు. మీ ధృవీకరణ నమోదైంది.', 'ಧನ್ಯವಾದ. ನಿಮ್ಮ ದೃಢೀಕರಣ ದಾಖಲಾಗಿದೆ.', 'നന്ദി. നിങ്ങളുടെ സ്ഥിരീകരണം രേഖപ്പെടുത്തി.', 'Thank you. Your confirmation is recorded.', 'धन्यवाद. तुमची पुष्टी नोंदवली गेली.', 'આભાર. તમારી પુષ્ટિ નોંધાઈ ગઈ.', 'ਧੰਨਵਾਦ। ਤੁਹਾਡੀ ਪੁਸ਼ਟੀ ਦਰਜ ਹੋ ਗਈ।', 'ধন্যবাদ। আপোনাৰ নিশ্চিতকৰণ নথিভুক্ত হ\'ল।'),
  thanks_no: m('धन्यवाद। आपका जवाब दर्ज हो गया।', 'ধন্যবাদ। আপনার উত্তর নথিভুক্ত হয়েছে।', 'ଧନ୍ୟବାଦ। ଆପଣଙ୍କ ଉତ୍ତର ଦର୍ଜ ହେଲା।', 'நன்றி. உங்கள் பதில் பதிவானது.', 'ధన్యవాదాలు. మీ సమాధానం నమోదైంది.', 'ಧನ್ಯವಾದ. ನಿಮ್ಮ ಉತ್ತರ ದಾಖಲಾಗಿದೆ.', 'നന്ദി. നിങ്ങളുടെ മറുപടി രേഖപ്പെടുത്തി.', 'Thank you. Your answer is recorded.', 'धन्यवाद. तुमचे उत्तर नोंदवले गेले.', 'આભાર. તમારો જવાબ નોંધાઈ ગયો.', 'ਧੰਨਵਾਦ। ਤੁਹਾਡਾ ਜਵਾਬ ਦਰਜ ਹੋ ਗਿਆ।', 'ধন্যবাদ। আপোনাৰ উত্তৰ নথিভুক্ত হ\'ল।'),
  done: m('इस लिंक से पहले ही जवाब दिया जा चुका है।', 'এই লিংক দিয়ে আগেই উত্তর দেওয়া হয়েছে।', 'ଏହି ଲିଙ୍କ୍ ଦ୍ୱାରା ପୂର୍ବରୁ ଉତ୍ତର ଦିଆଯାଇଛି।', 'இந்த இணைப்பில் ஏற்கனவே பதில் அளிக்கப்பட்டுள்ளது.', 'ఈ లింక్‌తో ఇప్పటికే సమాధానం ఇచ్చారు.', 'ಈ ಲಿಂಕ್‌ನಲ್ಲಿ ಈಗಾಗಲೇ ಉತ್ತರಿಸಲಾಗಿದೆ.', 'ഈ ലിങ്കിൽ ഇതിനകം മറുപടി നൽകി.', 'This link has already been answered.', 'या लिंकवर आधीच उत्तर दिले आहे.', 'આ લિંક પર પહેલેથી જવાબ અપાઈ ગયો છે.', 'ਇਸ ਲਿੰਕ ਤੇ ਪਹਿਲਾਂ ਹੀ ਜਵਾਬ ਦਿੱਤਾ ਜਾ ਚੁੱਕਾ ਹੈ।', 'এই লিংকত আগতেই উত্তৰ দিয়া হৈছে।'),
  expired: m('यह लिंक पुराना हो गया है। कृपया भेजने वाले से नया लिंक माँगें।', 'এই লিংকের মেয়াদ শেষ। প্রেরকের কাছে নতুন লিংক চান।', 'ଏହି ଲିଙ୍କ୍ ର ମିଆଦ ଶେଷ। ପଠାଇଥିବା ବ୍ୟକ୍ତିଙ୍କଠାରୁ ନୂଆ ଲିଙ୍କ୍ ମାଗନ୍ତୁ।', 'இந்த இணைப்பு காலாவதியானது. அனுப்பியவரிடம் புதிய இணைப்பு கேளுங்கள்.', 'ఈ లింక్ గడువు ముగిసింది. పంపినవారిని కొత్త లింక్ అడగండి.', 'ಈ ಲಿಂಕ್ ಅವಧಿ ಮುಗಿದಿದೆ. ಕಳುಹಿಸಿದವರಿಂದ ಹೊಸ ಲಿಂಕ್ ಕೇಳಿ.', 'ഈ ലിങ്കിന്റെ കാലാവധി കഴിഞ്ഞു. അയച്ചയാളോട് പുതിയ ലിങ്ക് ചോദിക്കൂ.', 'This link has expired. Please ask the sender for a new one.', 'ही लिंक जुनी झाली आहे. कृपया पाठवणाऱ्याकडून नवीन लिंक मागा.', 'આ લિંકની મુદત પૂરી થઈ છે. મોકલનાર પાસે નવી લિંક માંગો.', 'ਇਸ ਲਿੰਕ ਦੀ ਮਿਆਦ ਪੁੱਗ ਗਈ ਹੈ। ਭੇਜਣ ਵਾਲੇ ਤੋਂ ਨਵਾਂ ਲਿੰਕ ਮੰਗੋ।', 'এই লিংকৰ মিয়াদ শেষ। পঠোৱাজনৰ পৰা নতুন লিংক বিচাৰক।'),
  revoked: m('भेजने वाले ने यह लिंक बंद कर दिया है।', 'প্রেরক এই লিংক বন্ধ করে দিয়েছেন।', 'ପଠାଇଥିବା ବ୍ୟକ୍ତି ଏହି ଲିଙ୍କ୍ ବନ୍ଦ କରିଛନ୍ତି।', 'அனுப்பியவர் இந்த இணைப்பை நிறுத்திவிட்டார்.', 'పంపినవారు ఈ లింక్‌ను ఆపివేశారు.', 'ಕಳುಹಿಸಿದವರು ಈ ಲಿಂಕ್ ನಿಲ್ಲಿಸಿದ್ದಾರೆ.', 'അയച്ചയാൾ ഈ ലിങ്ക് നിർത്തി.', 'The sender has stopped this link.', 'पाठवणाऱ्याने ही लिंक बंद केली आहे.', 'મોકલનારે આ લિંક બંધ કરી છે.', 'ਭੇਜਣ ਵਾਲੇ ਨੇ ਇਹ ਲਿੰਕ ਬੰਦ ਕਰ ਦਿੱਤਾ ਹੈ।', 'পঠোৱাজনে এই লিংক বন্ধ কৰিছে।'),
  bad: m('यह लिंक सही नहीं है।', 'এই লিংকটি সঠিক নয়।', 'ଏହି ଲିଙ୍କ୍ ସଠିକ୍ ନୁହେଁ।', 'இந்த இணைப்பு சரியில்லை.', 'ఈ లింక్ సరైనది కాదు.', 'ಈ ಲಿಂಕ್ ಸರಿಯಲ್ಲ.', 'ഈ ലിങ്ക് ശരിയല്ല.', 'This link is not valid.', 'ही लिंक बरोबर नाही.', 'આ લિંક સાચી નથી.', 'ਇਹ ਲਿੰਕ ਸਹੀ ਨਹੀਂ ਹੈ।', 'এই লিংক শুদ্ধ নহয়।'),
  busy: m('बहुत बार कोशिश हुई। थोड़ी देर बाद फिर करें।', 'অনেকবার চেষ্টা হয়েছে। একটু পরে আবার করুন।', 'ଅନେକ ଥର ଚେଷ୍ଟା ହୋଇଛି। କିଛି ସମୟ ପରେ ପୁଣି କରନ୍ତୁ।', 'பலமுறை முயற்சிக்கப்பட்டது. சிறிது நேரம் கழித்து முயற்சிக்கவும்.', 'చాలాసార్లు ప్రయత్నించారు. కాసేపటి తర్వాత మళ్ళీ ప్రయత్నించండి.', 'ಬಹಳ ಬಾರಿ ಪ್ರಯತ್ನಿಸಲಾಗಿದೆ. ಸ್ವಲ್ಪ ಸಮಯದ ನಂತರ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.', 'ഒരുപാട് തവണ ശ്രമിച്ചു. കുറച്ച് കഴിഞ്ഞ് വീണ്ടും ശ്രമിക്കൂ.', 'Too many tries. Please try again in a minute.', 'खूप वेळा प्रयत्न झाले. थोड्या वेळाने पुन्हा करा.', 'ઘણી વાર પ્રયાસ થયો. થોડી વાર પછી ફરી કરો.', 'ਬਹੁਤ ਵਾਰ ਕੋਸ਼ਿਸ਼ ਹੋਈ। ਥੋੜ੍ਹੀ ਦੇਰ ਬਾਅਦ ਦੁਬਾਰਾ ਕਰੋ।', 'বহুবাৰ চেষ্টা হৈছে। অলপ পিছত আকৌ কৰক।'),
  error: m('कुछ गड़बड़ हुई। फिर कोशिश करें।', 'কিছু ভুল হয়েছে। আবার চেষ্টা করুন।', 'କିଛି ଭୁଲ ହେଲା। ପୁଣି ଚେଷ୍ଟା କରନ୍ତୁ।', 'ஏதோ தவறு நடந்தது. மீண்டும் முயற்சிக்கவும்.', 'ఏదో పొరపాటు జరిగింది. మళ్ళీ ప్రయత్నించండి.', 'ಏನೋ ತಪ್ಪಾಗಿದೆ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.', 'എന്തോ പിശക് സംഭവിച്ചു. വീണ്ടും ശ്രമിക്കൂ.', 'Something went wrong. Please try again.', 'काहीतरी चुकले. पुन्हा प्रयत्न करा.', 'કંઈક ખોટું થયું. ફરી પ્રયાસ કરો.', 'ਕੁਝ ਗਲਤ ਹੋ ਗਿਆ। ਦੁਬਾਰਾ ਕੋਸ਼ਿਸ਼ ਕਰੋ।', 'কিবা ভুল হ\'ল। আকৌ চেষ্টা কৰক।'),
  note: m('सिर्फ यही सार दिखाया गया है। आपका जवाब समय और फोन की जानकारी के साथ दर्ज होता है, ताकि दोनों तरफ़ का रिकॉर्ड सच्चा रहे। लॉगिन या ऐप की ज़रूरत नहीं।',
    'শুধু এই সারাংশই দেখানো হয়েছে। আপনার উত্তর সময় ও ফোনের তথ্য সহ নথিভুক্ত হয়, যাতে দুই পক্ষেরই রেকর্ড সঠিক থাকে। লগইন বা অ্যাপ লাগবে না।',
    'କେବଳ ଏହି ସାରାଂଶ ଦେଖାଯାଇଛି। ଆପଣଙ୍କ ଉତ୍ତର ସମୟ ଓ ଫୋନ୍ ତଥ୍ୟ ସହ ଦର୍ଜ ହୁଏ, ଯେପରି ଉଭୟ ପକ୍ଷର ରେକର୍ଡ ସତ ରହେ। ଲଗଇନ୍ ବା ଆପ୍ ଦରକାର ନାହିଁ।',
    'இந்தச் சுருக்கம் மட்டுமே காட்டப்படுகிறது. உங்கள் பதில் நேரம் மற்றும் தொலைபேசித் தகவலுடன் பதிவாகிறது; இரு தரப்பின் பதிவும் உண்மையாக இருக்கும். உள்நுழைவு அல்லது செயலி தேவையில்லை.',
    'ఈ సారాంశం మాత్రమే చూపబడింది. మీ సమాధానం సమయం, ఫోన్ వివరాలతో నమోదవుతుంది, ఇరు వైపుల రికార్డు నిజంగా ఉండేందుకు. లాగిన్ లేదా యాప్ అవసరం లేదు.',
    'ಈ ಸಾರಾಂಶ ಮಾತ್ರ ತೋರಿಸಲಾಗಿದೆ. ನಿಮ್ಮ ಉತ್ತರ ಸಮಯ ಮತ್ತು ಫೋನ್ ವಿವರಗಳೊಂದಿಗೆ ದಾಖಲಾಗುತ್ತದೆ, ಇಬ್ಬರ ದಾಖಲೆಯೂ ನಿಜವಾಗಿರಲು. ಲಾಗಿನ್ ಅಥವಾ ಆ್ಯಪ್ ಬೇಕಿಲ್ಲ.',
    'ഈ സംഗ്രഹം മാത്രമാണ് കാണിക്കുന്നത്. നിങ്ങളുടെ മറുപടി സമയവും ഫോൺ വിവരങ്ങളും സഹിതം രേഖപ്പെടുത്തുന്നു, ഇരുവരുടെയും രേഖ സത്യമായിരിക്കാൻ. ലോഗിനോ ആപ്പോ വേണ്ട.',
    'Only this summary is shown. Your answer is saved with the time and your device, so both sides have an honest record. No login or app is needed.',
    'फक्त हा सारांश दाखवला आहे. तुमचे उत्तर वेळ आणि फोनच्या माहितीसह नोंदवले जाते, म्हणजे दोन्ही बाजूंची नोंद खरी राहते. लॉगिन किंवा ॲप लागत नाही.',
    'ફક્ત આ સારાંશ બતાવ્યો છે. તમારો જવાબ સમય અને ફોનની માહિતી સાથે નોંધાય છે, જેથી બંને બાજુની નોંધ સાચી રહે. લૉગિન કે ઍપની જરૂર નથી.',
    'ਸਿਰਫ਼ ਇਹੀ ਸਾਰ ਦਿਖਾਇਆ ਗਿਆ ਹੈ। ਤੁਹਾਡਾ ਜਵਾਬ ਸਮੇਂ ਅਤੇ ਫ਼ੋਨ ਦੀ ਜਾਣਕਾਰੀ ਨਾਲ ਦਰਜ ਹੁੰਦਾ ਹੈ, ਤਾਂ ਜੋ ਦੋਵਾਂ ਪਾਸਿਆਂ ਦਾ ਰਿਕਾਰਡ ਸੱਚਾ ਰਹੇ। ਲੌਗਇਨ ਜਾਂ ਐਪ ਦੀ ਲੋੜ ਨਹੀਂ।',
    'কেৱল এই সাৰাংশ দেখুওৱা হৈছে। আপোনাৰ উত্তৰ সময় আৰু ফোনৰ তথ্যসহ নথিভুক্ত হয়, যাতে দুয়োপক্ষৰ ৰেকৰ্ড সঁচা থাকে। লগইন বা এপৰ প্ৰয়োজন নাই।'),
};

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const token = (new URLSearchParams(location.search).get('t') || '').trim();
let lang = 'hi-IN', info = null, state = 'load', busy = false, verdict = null;
const T = (k, v) => { let s = (S[k] && (S[k][lang] || S[k]['hi-IN'] || S[k]['en-IN'])) || k; for (const x in (v || {})) s = s.replace('{' + x + '}', v[x]); return s; };
const inr = (n) => '₹' + new Intl.NumberFormat('en-IN').format(Number(n) || 0);
const dt = (iso) => { try { return new Intl.DateTimeFormat(lang.slice(0, 2) === 'od' ? 'or-IN' : lang, { day: 'numeric', month: 'short', year: 'numeric' }).format(new Date(iso + 'T00:00:00')); } catch (e) { return iso; } };

function pickLang(preferred) {
  const saved = (() => { try { return localStorage.getItem('hisaab_contractor_lang'); } catch (e) { return null; } })();
  const nav = (navigator.language || '').slice(0, 2).toLowerCase();
  const byNav = { hi: 'hi-IN', bn: 'bn-IN', or: 'od-IN', ta: 'ta-IN', te: 'te-IN', kn: 'kn-IN', ml: 'ml-IN', en: 'en-IN', mr: 'mr-IN', gu: 'gu-IN', pa: 'pa-IN', as: 'as-IN' }[nav];
  lang = [saved, preferred, byNav, 'hi-IN'].find((l) => L.includes(l));
}

function render() {
  const root = $('#ct-body');
  document.documentElement.lang = lang.slice(0, 2);
  document.title = 'Hisaab — ' + T('title');
  if (state === 'load') { root.innerHTML = '<div class="ct-msg">…</div>'; return; }
  if (['bad', 'expired', 'revoked', 'done', 'busy'].includes(state)) { root.innerHTML = `<div class="ct-msg"><span class="ct-big">${state === 'done' ? 'ℹ️' : '⚠️'}</span>${esc(T(state))}</div>`; return; }
  if (state === 'thanks') { root.innerHTML = `<div class="ct-msg"><span class="ct-big">✅</span>${esc(T(verdict === 'correct' ? 'thanks_yes' : 'thanks_no'))}</div>`; return; }
  const s = info.summary;
  const row = (cls, k, v) => `<div class="ct-row ${cls}"><span>${esc(T(k))}</span><b>${esc(v)}</b></div>`;
  const keep = { name: ($('#ct-name') || {}).value || '', phone: ($('#ct-phone') || {}).value || '', reason: ($('#ct-reason') || {}).value || '' };
  root.innerHTML = `<h1>🧾 ${esc(T('title'))}</h1><p>${esc(T('intro', { name: s.first_name || '…' }))}</p>
    <div class="ct-card">${row('', 'site', s.site)}${row('', 'period', `${dt(s.from)} – ${dt(s.to)}`)}${row('', 'days', String(s.days))}
    ${row('ct-paid', 'paid', inr(s.paid))}${row('ct-owed', 'pending', inr(s.pending))}</div>
    <label class="ct-field" for="ct-reason">${esc(T('reason'))}</label><textarea class="ct-in" id="ct-reason" maxlength="300">${esc(keep.reason)}</textarea>
    <label class="ct-field" for="ct-name">${esc(T('name'))}</label><input class="ct-in" id="ct-name" autocomplete="name" maxlength="80" value="${esc(keep.name)}">
    <label class="ct-field" for="ct-phone">${esc(T('phone'))}</label><input class="ct-in" id="ct-phone" type="tel" inputmode="tel" autocomplete="tel" maxlength="20" value="${esc(keep.phone)}">
    <button class="ct-btn ct-yes" id="ct-yes" ${busy ? 'disabled' : ''}>${esc(T('yes'))}</button>
    <button class="ct-btn ct-no" id="ct-no" ${busy ? 'disabled' : ''}>${esc(T('no'))}</button>
    <p class="ct-note" id="ct-msg" aria-live="polite"></p><p class="ct-note">${esc(T('note'))}</p>`;
  $('#ct-yes').onclick = () => submit('correct');
  $('#ct-no').onclick = () => submit('disputed');
}
const say = (msg) => { const el = $('#ct-msg'); if (el) { el.textContent = msg; el.className = 'ct-note ct-err'; } };

async function submit(v) {
  if (busy) return;
  const body = { verdict: v, reason: ($('#ct-reason').value || '').trim(), name: ($('#ct-name').value || '').trim(), phone: ($('#ct-phone').value || '').trim() };
  if (v === 'correct') body.reason = '';
  busy = true; render();
  try {
    const res = await fetch(`/api/contractor/${encodeURIComponent(token)}/respond`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    if (res.status === 409) state = 'done'; else if (res.status === 410) state = 'expired'; else if (res.status === 404) state = 'bad'; else if (res.status === 429) state = 'busy';
    else if (!res.ok) throw new Error('HTTP ' + res.status);
    else { state = 'thanks'; verdict = v; }
  } catch (e) { busy = false; render(); say(T('error')); return; }
  busy = false; render();
}

async function init() {
  const sel = $('#ct-lang');
  sel.innerHTML = LANGS.map(([c, n]) => `<option value="${c}">${n}</option>`).join('');
  pickLang(null); sel.value = lang;
  sel.onchange = () => { lang = sel.value; try { localStorage.setItem('hisaab_contractor_lang', lang); } catch (e) { /* ignore */ } render(); };
  render();
  if (token.length < 20) { state = 'bad'; render(); return; }
  try {
    const res = await fetch(`/api/contractor/${encodeURIComponent(token)}`);
    if (res.status === 429) { state = 'busy'; render(); return; }
    if (!res.ok) { state = 'bad'; render(); return; }
    info = await res.json();
    pickLang(info.lang); sel.value = lang;
    state = info.state === 'ask' ? 'ask' : info.state;
    if (!['ask', 'expired', 'revoked', 'done'].includes(state)) state = 'bad';
  } catch (e) { state = 'bad'; }
  render();
}
init();
