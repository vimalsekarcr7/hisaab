// All UI strings in the four worker languages (native script).
export const LANGS = [
  { code: 'hi-IN', label: 'हिन्दी / भोजपुरी', short: 'हिं' },
  { code: 'bn-IN', label: 'বাংলা', short: 'বাং' },
  { code: 'od-IN', label: 'ଓଡ଼ିଆ', short: 'ଓଡ଼' },
  { code: 'en-IN', label: 'English', short: 'EN' },
];

export const CITIES = [
  { name: 'Bengaluru', official: 'kn-IN', names: { 'hi-IN': 'बेंगलुरु', 'bn-IN': 'বেঙ্গালুরু', 'od-IN': 'ବେଙ୍ଗାଲୁରୁ', 'en-IN': 'Bengaluru' } },
  { name: 'Hyderabad', official: 'te-IN', names: { 'hi-IN': 'हैदराबाद', 'bn-IN': 'হায়দরাবাদ', 'od-IN': 'ହାଇଦ୍ରାବାଦ', 'en-IN': 'Hyderabad' } },
  { name: 'Chennai', official: 'ta-IN', names: { 'hi-IN': 'चेन्नई', 'bn-IN': 'চেন্নাই', 'od-IN': 'ଚେନ୍ନାଇ', 'en-IN': 'Chennai' } },
  { name: 'Kochi', official: 'ml-IN', names: { 'hi-IN': 'कोच्चि', 'bn-IN': 'কোচি', 'od-IN': 'କୋଚି', 'en-IN': 'Kochi' } },
];

export const OFFICIAL = [
  { code: 'kn-IN', label: 'ಕನ್ನಡ' },
  { code: 'te-IN', label: 'తెలుగు' },
  { code: 'ta-IN', label: 'தமிழ்' },
  { code: 'ml-IN', label: 'മലയാളം' },
];

const S = {
  tagline: { 'hi-IN': 'आपका काम, आपका हिसाब', 'bn-IN': 'আপনার কাজ, আপনার হিসাব', 'od-IN': 'ଆପଣଙ୍କ କାମ, ଆପଣଙ୍କ ହିସାବ', 'en-IN': 'Your work, your record' },
  choose_lang: { 'hi-IN': 'अपनी भाषा चुनें', 'bn-IN': 'আপনার ভাষা বাছুন', 'od-IN': 'ଆପଣଙ୍କ ଭାଷା ବାଛନ୍ତୁ', 'en-IN': 'Choose your language' },
  choose_city: { 'hi-IN': 'आप किस शहर में काम करते हैं?', 'bn-IN': 'আপনি কোন শহরে কাজ করেন?', 'od-IN': 'ଆପଣ କେଉଁ ସହରରେ କାମ କରନ୍ତି?', 'en-IN': 'Which city do you work in?' },
  your_name: { 'hi-IN': 'आपका नाम (ज़रूरी नहीं)', 'bn-IN': 'আপনার নাম (ঐচ্ছিক)', 'od-IN': 'ଆପଣଙ୍କ ନାମ (ଇଚ୍ଛାଧୀନ)', 'en-IN': 'Your name (optional)' },
  name_ph: { 'hi-IN': 'नाम लिखें', 'bn-IN': 'নাম লিখুন', 'od-IN': 'ନାମ ଲେଖନ୍ତୁ', 'en-IN': 'Type your name' },
  start: { 'hi-IN': 'शुरू करें', 'bn-IN': 'শুরু করুন', 'od-IN': 'ଆରମ୍ଭ କରନ୍ତୁ', 'en-IN': 'Start' },
  demo_worker: { 'hi-IN': 'डेमो वर्कर (रमेश) से देखें', 'bn-IN': 'ডেমো কর্মী (রমেশ) ব্যবহার করুন', 'od-IN': 'ଡେମୋ କର୍ମୀ (ରମେଶ) ବ୍ୟବହାର କରନ୍ତୁ', 'en-IN': 'Use demo worker (Ramesh)' },
  switch_worker: { 'hi-IN': 'दूसरा व्यक्ति', 'bn-IN': 'অন্য ব্যক্তি', 'od-IN': 'ଅନ୍ୟ ବ୍ୟକ୍ତି', 'en-IN': 'Switch worker' },
  existing_workers: { 'hi-IN': 'या पहले से बने नाम चुनें', 'bn-IN': 'অথবা আগের নাম বাছুন', 'od-IN': 'କିମ୍ବା ପୂର୍ବ ନାମ ବାଛନ୍ତୁ', 'en-IN': 'Or pick an existing worker' },
  home: { 'hi-IN': 'होम', 'bn-IN': 'হোম', 'od-IN': 'ହୋମ', 'en-IN': 'Home' },
  ledger: { 'hi-IN': 'बही-खाता', 'bn-IN': 'খাতা', 'od-IN': 'ଖାତା', 'en-IN': 'Ledger' },
  complaint: { 'hi-IN': 'शिकायत', 'bn-IN': 'অভিযোগ', 'od-IN': 'ଅଭିଯୋଗ', 'en-IN': 'Complaint' },
  owed: { 'hi-IN': 'आपका बकाया', 'bn-IN': 'আপনার পাওনা', 'od-IN': 'ଆପଣଙ୍କ ପାଇବାକୁ ଅଛି', 'en-IN': 'You are owed' },
  paid: { 'hi-IN': 'मिला', 'bn-IN': 'পেয়েছেন', 'od-IN': 'ମିଳିଛି', 'en-IN': 'Paid' },
  pending: { 'hi-IN': 'बाकी', 'bn-IN': 'বাকি', 'od-IN': 'ବାକି', 'en-IN': 'Pending' },
  advance: { 'hi-IN': 'एडवांस', 'bn-IN': 'অগ্রিম', 'od-IN': 'ଅଗ୍ରିମ', 'en-IN': 'Advance' },
  days: { 'hi-IN': 'दिन', 'bn-IN': 'দিন', 'od-IN': 'ଦିନ', 'en-IN': 'Days' },
  hours: { 'hi-IN': 'घंटे', 'bn-IN': 'ঘণ্টা', 'od-IN': 'ଘଣ୍ଟା', 'en-IN': 'Hours' },
  rupees: { 'hi-IN': 'रुपये', 'bn-IN': 'টাকা', 'od-IN': 'ଟଙ୍କା', 'en-IN': 'rupees' },
  hold_to_speak: { 'hi-IN': 'आज का हिसाब बोलो', 'bn-IN': 'আজকের হিসাব বলুন', 'od-IN': 'ଆଜିର ହିସାବ କୁହନ୍ତୁ', 'en-IN': "Speak today's record" },
  tap_hint: { 'hi-IN': 'दबाकर रखें और बोलें, या एक बार दबाएँ', 'bn-IN': 'চেপে ধরে বলুন, অথবা একবার চাপুন', 'od-IN': 'ଦବାଇ ଧରି କୁହନ୍ତୁ, କିମ୍ବା ଥରେ ଦବାନ୍ତୁ', 'en-IN': 'Hold and speak, or tap once' },
  listening: { 'hi-IN': 'सुन रहे हैं…', 'bn-IN': 'শুনছি…', 'od-IN': 'ଶୁଣୁଛୁ…', 'en-IN': 'Listening…' },
  release_hint: { 'hi-IN': 'छोड़ें या रोकने के लिए दबाएँ', 'bn-IN': 'ছাড়ুন বা থামাতে চাপুন', 'od-IN': 'ଛାଡ଼ନ୍ତୁ କିମ୍ବା ବନ୍ଦ କରିବାକୁ ଦବାନ୍ତୁ', 'en-IN': 'Release, or tap to stop' },
  stop: { 'hi-IN': 'रोकें', 'bn-IN': 'থামান', 'od-IN': 'ବନ୍ଦ କରନ୍ତୁ', 'en-IN': 'Stop' },
  transcribing: { 'hi-IN': 'आपकी बात लिख रहे हैं…', 'bn-IN': 'আপনার কথা লিখছি…', 'od-IN': 'ଆପଣଙ୍କ କଥା ଲେଖୁଛୁ…', 'en-IN': 'Writing down what you said…' },
  understanding: { 'hi-IN': 'हिसाब समझ रहे हैं…', 'bn-IN': 'হিসাব বুঝছি…', 'od-IN': 'ହିସାब ବୁଝୁଛୁ…', 'en-IN': 'Working out the details…' },
  demo_banner: { 'hi-IN': 'डेमो मोड — बोलने की कुंजी सेट नहीं है। नीचे नमूना आज़माएँ।', 'bn-IN': 'ডেমো মোড — স্পিচ কী সেট করা নেই। নিচের নমুনা চেষ্টা করুন।', 'od-IN': 'ଡେମୋ ମୋଡ୍ — ସ୍ପିଚ୍ କି ସେଟ୍ ନାହିଁ। ତଳେ ନମୁନା ଚେଷ୍ଟା କରନ୍ତୁ।', 'en-IN': 'Demo mode — speech key not set. Try a sample below.' },
  try_sample: { 'hi-IN': 'नमूना आज़माएँ', 'bn-IN': 'নমুনা চেষ্টা করুন', 'od-IN': 'ନମୁନା ଚେଷ୍ଟା କରନ୍ତୁ', 'en-IN': 'Try a demo sample' },
  key_missing: { 'hi-IN': 'बोलने की कुंजी सेट नहीं है — कोई नमूना आज़माएँ', 'bn-IN': 'স্পিচ কী সেট নেই — একটি নমুনা চেষ্টা করুন', 'od-IN': 'ସ୍ପିଚ୍ କି ସେଟ୍ ନାହିଁ — ଗୋଟିଏ ନମୁନା ଚେଷ୍ଟା କରନ୍ତୁ', 'en-IN': 'Speech key not set — try a demo sample' },
  confirm_title: { 'hi-IN': 'क्या यह सही है?', 'bn-IN': 'এটা কি ঠিক?', 'od-IN': 'ଏହା ଠିକ୍ ଅଛି କି?', 'en-IN': 'Is this correct?' },
  you_said: { 'hi-IN': 'आपने कहा', 'bn-IN': 'আপনি বলেছেন', 'od-IN': 'ଆପଣ କହିଲେ', 'en-IN': 'You said' },
  date: { 'hi-IN': 'तारीख़', 'bn-IN': 'তারিখ', 'od-IN': 'ତାରିଖ', 'en-IN': 'Date' },
  site: { 'hi-IN': 'साइट', 'bn-IN': 'সাইট', 'od-IN': 'ସାଇଟ୍', 'en-IN': 'Site' },
  contractor: { 'hi-IN': 'ठेकेदार', 'bn-IN': 'ঠিকাদার', 'od-IN': 'ଠିକାଦାର', 'en-IN': 'Contractor' },
  start_time: { 'hi-IN': 'शुरू', 'bn-IN': 'শুরু', 'od-IN': 'ଆରମ୍ଭ', 'en-IN': 'Start' },
  end_time: { 'hi-IN': 'खत्म', 'bn-IN': 'শেষ', 'od-IN': 'ଶେଷ', 'en-IN': 'End' },
  edit: { 'hi-IN': 'बदलें', 'bn-IN': 'বদলান', 'od-IN': 'ବଦଳାନ୍ତୁ', 'en-IN': 'Edit' },
  done_edit: { 'hi-IN': 'हो गया', 'bn-IN': 'হয়েছে', 'od-IN': 'ହେଲା', 'en-IN': 'Done' },
  save: { 'hi-IN': 'सही है, सेव करें', 'bn-IN': 'ঠিক আছে, সেভ করুন', 'od-IN': 'ଠିକ୍ ଅଛି, ସେଭ୍ କରନ୍ତୁ', 'en-IN': 'Correct, save' },
  say_again: { 'hi-IN': 'फिर से बोलें', 'bn-IN': 'আবার বলুন', 'od-IN': 'ପୁଣି କୁହନ୍ତୁ', 'en-IN': 'Say again' },
  need_details: { 'hi-IN': 'घंटे या रुपये सुनाई नहीं दिए। फिर से बोलें या नीचे भरें।', 'bn-IN': 'ঘণ্টা বা টাকার কথা শোনা যায়নি। আবার বলুন বা নিচে লিখুন।', 'od-IN': 'ଘଣ୍ଟା କିମ୍ବା ଟଙ୍କା ଶୁଣାଗଲା ନାହିଁ। ପୁଣି କୁହନ୍ତୁ କିମ୍ବା ତଳେ ଲେଖନ୍ତୁ।', 'en-IN': 'Hours or amount not heard. Say it again or fill it in below.' },
  saved: { 'hi-IN': 'सेव हो गया', 'bn-IN': 'সেভ হয়েছে', 'od-IN': 'ସେଭ୍ ହେଲା', 'en-IN': 'Saved' },
  underpaid: { 'hi-IN': 'कम मज़दूरी! {amt} कम मिले', 'bn-IN': 'কম মজুরি! {amt} কম পেয়েছেন', 'od-IN': 'କମ୍ ମଜୁରି! {amt} କମ୍ ମିଳିଛି', 'en-IN': 'Underpaid by {amt}' },
  underpaid_sub: { 'hi-IN': 'न्यूनतम मज़दूरी से कम', 'bn-IN': 'নূন্যতম মজুরির চেয়ে কম', 'od-IN': 'ନ୍ୟୂନତମ ମଜୁରିଠାରୁ କମ୍', 'en-IN': 'Below minimum wage' },
  missing: { 'hi-IN': 'यह जानकारी नहीं मिली — बदलें दबाकर भरें', 'bn-IN': 'এই তথ্য পাওয়া যায়নি — বদলান চেপে ভরুন', 'od-IN': 'ଏହି ସୂଚନା ମିଳିଲା ନାହିଁ — ବଦଳାନ୍ତୁ ଦବାଇ ଭରନ୍ତୁ', 'en-IN': 'Not found — tap Edit to fill in' },
  replay: { 'hi-IN': 'फिर से सुनें', 'bn-IN': 'আবার শুনুন', 'od-IN': 'ପୁଣି ଶୁଣନ୍ତୁ', 'en-IN': 'Hear again' },
  hear_summary: { 'hi-IN': 'हिसाब सुनें', 'bn-IN': 'হিসাব শুনুন', 'od-IN': 'ହିସାବ ଶୁଣନ୍ତୁ', 'en-IN': 'Hear my balance' },
  hear_week: { 'hi-IN': 'यह हफ़्ता सुनें', 'bn-IN': 'এই সপ্তাহ শুনুন', 'od-IN': 'ଏହି ସପ୍ତାହ ଶୁଣନ୍ତୁ', 'en-IN': 'Hear this week' },
  week_say: { 'hi-IN': 'इस हफ़्ते {days} दिन काम किया। {paid} मिले, {pending} बाकी, {advance} एडवांस।', 'bn-IN': 'এই সপ্তাহে {days} দিন কাজ। {paid} পেয়েছেন, {pending} বাকি, {advance} অগ্রিম।', 'od-IN': 'ଏହି ସପ୍ତାହରେ {days} ଦିନ କାମ। {paid} ମିଳିଛି, {pending} ବାକି, {advance} ଅଗ୍ରିମ।', 'en-IN': 'This week: {days} days worked. Received {paid}, pending {pending}, advance {advance}.' },
  locked: { 'hi-IN': 'रिकॉर्ड सुरक्षित — बदला नहीं जा सकता', 'bn-IN': 'রেকর্ড সুরক্ষিত — বদলানো যাবে না', 'od-IN': 'ରେକର୍ଡ ସୁରକ୍ଷିତ — ବଦଳାଯାଇପାରିବ ନାହିଁ', 'en-IN': 'Record locked — cannot be edited' },
  broken: { 'hi-IN': 'चेतावनी: रिकॉर्ड में छेड़छाड़ मिली', 'bn-IN': 'সতর্কতা: রেকর্ডে গড়বড় পাওয়া গেছে', 'od-IN': 'ସତର୍କ: ରେକର୍ଡରେ ଛେଡ଼ଛାଡ଼ ମିଳିଛି', 'en-IN': 'Warning: record tampering detected' },
  week: { 'hi-IN': 'हफ़्ता', 'bn-IN': 'সপ্তাহ', 'od-IN': 'ସପ୍ତାହ', 'en-IN': 'Week' },
  no_entries: { 'hi-IN': 'अभी कोई एंट्री नहीं। माइक दबाकर आज का हिसाब बोलें।', 'bn-IN': 'এখনও কোনো এন্ট্রি নেই। মাইক চেপে আজকের হিসাব বলুন।', 'od-IN': 'ଏପର୍ଯ୍ୟନ୍ତ କୌଣସି ଏଣ୍ଟ୍ରି ନାହିଁ। ମାଇକ୍ ଦବାଇ ଆଜିର ହିସାବ କୁହନ୍ତୁ।', 'en-IN': 'No entries yet. Tap the mic and speak today’s record.' },
  short: { 'hi-IN': 'कम', 'bn-IN': 'কম', 'od-IN': 'କମ୍', 'en-IN': 'short' },
  total_short: { 'hi-IN': 'कुल कम मिला', 'bn-IN': 'মোট কম পেয়েছেন', 'od-IN': 'ମୋଟ କମ୍ ମିଳିଛି', 'en-IN': 'Total underpaid' },
  official_lang: { 'hi-IN': 'सरकारी दफ़्तर की भाषा', 'bn-IN': 'সরকারি দফতরের ভাষা', 'od-IN': 'ସରକାରୀ କାର୍ଯ୍ୟାଳୟର ଭାଷା', 'en-IN': 'Official language of the office' },
  complaint_intro: { 'hi-IN': 'आपके बही-खाते से तैयार शिकायत — तीन भाषाओं में, लेबर विभाग / लेबरलाइन (1800-833-9020) के लिए।', 'bn-IN': 'আপনার খাতা থেকে তৈরি অভিযোগ — তিন ভাষায়, শ্রম দফতর / লেবারলাইন (1800-833-9020) এর জন্য।', 'od-IN': 'ଆପଣଙ୍କ ଖାତାରୁ ପ୍ରସ୍ତୁତ ଅଭିଯୋଗ — ତିନି ଭାଷାରେ, ଶ୍ରମ ବିଭାଗ / ଲେବରଲାଇନ୍ (1800-833-9020) ପାଇଁ।', 'en-IN': 'A complaint built from your ledger — in three languages, for the Labour Department / Labourline (1800-833-9020).' },
  hear_complaint: { 'hi-IN': 'शिकायत का सार सुनें', 'bn-IN': 'অভিযোগের সারাংশ শুনুন', 'od-IN': 'ଅଭିଯୋଗର ସାରାଂଶ ଶୁଣନ୍ତୁ', 'en-IN': 'Hear complaint summary' },
  open_pdf: { 'hi-IN': 'प्रिंट करने लायक शिकायत (PDF) खोलें', 'bn-IN': 'প্রিন্টযোগ্য অভিযোগ (PDF) খুলুন', 'od-IN': 'ପ୍ରିଣ୍ଟ ଯୋଗ୍ୟ ଅଭିଯୋଗ (PDF) ଖୋଲନ୍ତୁ', 'en-IN': 'Open printable complaint (PDF)' },
  share_wa: { 'hi-IN': 'WhatsApp पर भेजें', 'bn-IN': 'WhatsApp-এ পাঠান', 'od-IN': 'WhatsApp ରେ ପଠାନ୍ତୁ', 'en-IN': 'Share on WhatsApp' },
  loading: { 'hi-IN': 'लोड हो रहा है…', 'bn-IN': 'লোড হচ্ছে…', 'od-IN': 'ଲୋଡ୍ ହେଉଛି…', 'en-IN': 'Loading…' },
  error: { 'hi-IN': 'कुछ गड़बड़ हुई। फिर कोशिश करें।', 'bn-IN': 'কিছু ভুল হয়েছে। আবার চেষ্টা করুন।', 'od-IN': 'କିଛି ଭୁଲ ହେଲା। ପୁଣି ଚେଷ୍ଟା କରନ୍ତୁ।', 'en-IN': 'Something went wrong. Please try again.' },
  api_down: { 'hi-IN': 'सर्वर से जुड़ नहीं पाए। इंटरनेट देखें।', 'bn-IN': 'সার্ভারে সংযোগ হয়নি। ইন্টারনেট দেখুন।', 'od-IN': 'ସର୍ଭରରେ ସଂଯୋଗ ହେଲା ନାହିଁ। ଇଣ୍ଟରନେଟ୍ ଦେଖନ୍ତୁ।', 'en-IN': 'Cannot reach the server. Check your internet.' },
  retry: { 'hi-IN': 'फिर कोशिश करें', 'bn-IN': 'আবার চেষ্টা করুন', 'od-IN': 'ପୁଣି ଚେଷ୍ଟା କରନ୍ତୁ', 'en-IN': 'Try again' },
  mic_denied: { 'hi-IN': 'माइक की अनुमति नहीं मिली। ब्राउज़र में माइक चालू करें, या नमूना आज़माएँ।', 'bn-IN': 'মাইকের অনুমতি মেলেনি। ব্রাউজারে মাইক চালু করুন, বা নমুনা চেষ্টা করুন।', 'od-IN': 'ମାଇକ୍ ଅନୁମତି ମିଳିଲା ନାହିଁ। ବ୍ରାଉଜରରେ ମାଇକ୍ ଚାଲୁ କରନ୍ତୁ, କିମ୍ବା ନମୁନା ଚେଷ୍ଟା କରନ୍ତୁ।', 'en-IN': 'Microphone permission denied. Enable it in the browser, or try a sample.' },
  too_short: { 'hi-IN': 'रिकॉर्डिंग बहुत छोटी थी। फिर बोलें।', 'bn-IN': 'রেকর্ডিং খুব ছোট ছিল। আবার বলুন।', 'od-IN': 'ରେକର୍ଡିଂ ବହୁତ ଛୋଟ ଥିଲା। ପୁଣି କୁହନ୍ତୁ।', 'en-IN': 'Recording was too short. Please speak again.' },
  empty_transcript: { 'hi-IN': 'कुछ सुनाई नहीं दिया। फिर बोलें।', 'bn-IN': 'কিছু শোনা যায়নি। আবার বলুন।', 'od-IN': 'କିଛି ଶୁଣାଗଲା ନାହିଁ। ପୁଣି କୁହନ୍ତୁ।', 'en-IN': 'Could not hear anything. Please speak again.' },
  no_demo: { 'hi-IN': 'डेमो वर्कर नहीं मिला। नया बनाएँ।', 'bn-IN': 'ডেমো কর্মী পাওয়া যায়নি। নতুন বানান।', 'od-IN': 'ଡେମୋ କର୍ମୀ ମିଳିଲା ନାହିଁ। ନୂଆ ତିଆରି କରନ୍ତୁ।', 'en-IN': 'Demo worker not found. Create a new one.' },
  net_negative: { 'hi-IN': 'एडवांस ज़्यादा है', 'bn-IN': 'অগ্রিম বেশি', 'od-IN': 'ଅଗ୍ରିମ ଅଧିକ', 'en-IN': 'Advance exceeds pending' },
  tts_unavailable: { 'hi-IN': 'आवाज़ उपलब्ध नहीं', 'bn-IN': 'আওয়াজ উপলব্ধ নয়', 'od-IN': 'ଧ୍ୱନି ଉପଲବ୍ଧ ନୁହେଁ', 'en-IN': 'Voice playback not available' },
  language: { 'hi-IN': 'भाषा', 'bn-IN': 'ভাষা', 'od-IN': 'ଭାଷା', 'en-IN': 'Language' },
  playing: { 'hi-IN': 'सुना रहे हैं…', 'bn-IN': 'শোনাচ্ছি…', 'od-IN': 'ଶୁଣାଉଛୁ…', 'en-IN': 'Playing…' },
  location_note: { 'hi-IN': 'जगह सेव होगी (अगर अनुमति हो)', 'bn-IN': 'জায়গা সেভ হবে (অনুমতি দিলে)', 'od-IN': 'ସ୍ଥାନ ସେଭ୍ ହେବ (ଅନୁମତି ଥିଲେ)', 'en-IN': 'Location saved if allowed' },
  minwage_note: { 'hi-IN': 'न्यूनतम मज़दूरी उदाहरण मात्र है', 'bn-IN': 'নূন্যতম মজুরি উদাহরণ মাত্র', 'od-IN': 'ନ୍ୟୂନତମ ମଜୁରି ଉଦାହରଣ ମାତ୍ର', 'en-IN': 'Minimum wage values are placeholders' },
};
// fix a typo-prone entry explicitly (Odia "ହିସାବ")
S.understanding['od-IN'] = 'ହିସାବ ବୁଝୁଛୁ…';

export function t(key, lang, vars) {
  const e = S[key];
  let s = (e && (e[lang] || e['en-IN'])) || key;
  if (vars) for (const k in vars) s = s.replaceAll('{' + k + '}', vars[k]);
  return s;
}

const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 });
export function inr(n) {
  const v = Number(n);
  if (!isFinite(v)) return '₹0';
  return (v < 0 ? '-₹' : '₹') + nf.format(Math.abs(v));
}
export function num(n) { const v = Number(n); return isFinite(v) ? nf.format(v) : '0'; }

export function fmtDate(iso, lang, opts) {
  if (!iso) return '—';
  const d = new Date(iso + (iso.length <= 10 ? 'T00:00:00' : ''));
  if (isNaN(d)) return iso;
  const o = opts || { day: 'numeric', month: 'short' };
  for (const loc of [lang, 'en-IN']) {
    try { return d.toLocaleDateString(loc, o); } catch (e) { /* try next */ }
  }
  return iso;
}
