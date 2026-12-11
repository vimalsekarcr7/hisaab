// lang: Marathi / Gujarati / Punjabi / Assamese overlay for js/setpin.js SETPIN_STRINGS (draft, needs native review).
// Same shape as SETPIN_STRINGS: { key: { lang: text } }. Merge with:
//   for (const k in SETPIN_OVERLAY) Object.assign(SETPIN_STRINGS[k], SETPIN_OVERLAY[k]);
// "PIN" stays in Latin letters, as in the Hindi source (it is also the word the user types on WhatsApp).
export const SETPIN_STRINGS = {
  title: {
    'mr-IN': "तुमचा PIN सेट करा", 'gu-IN': "તમારો PIN સેટ કરો", 'pa-IN': "ਆਪਣਾ PIN ਸੈੱਟ ਕਰੋ", 'as-IN': "আপোনাৰ PIN ছেট কৰক",
  },
  your_id: {
    'mr-IN': "तुमचा हिसाब ID", 'gu-IN': "તમારો હિસાબ ID", 'pa-IN': "ਤੁਹਾਡੀ ਹਿਸਾਬ ID", 'as-IN': "আপোনাৰ হিচাব ID",
  },
  pin1: {
    'mr-IN': "4 अंकांचा नवीन PIN", 'gu-IN': "4 અંકનો નવો PIN", 'pa-IN': "4 ਅੰਕਾਂ ਦਾ ਨਵਾਂ PIN", 'as-IN': "4 অংকৰ নতুন PIN",
  },
  pin2: {
    'mr-IN': "तोच PIN पुन्हा", 'gu-IN': "એ જ PIN ફરી", 'pa-IN': "ਉਹੀ PIN ਦੁਬਾਰਾ", 'as-IN': "একে PIN আকৌ",
  },
  save: {
    'mr-IN': "PIN सेव्ह करा", 'gu-IN': "PIN સેવ કરો", 'pa-IN': "PIN ਸੇਵ ਕਰੋ", 'as-IN': "PIN ছেভ কৰক",
  },
  mismatch: {
    'mr-IN': "दोन्ही PIN सारखे नाहीत.",
    'gu-IN': "બંને PIN એકસરખા નથી.",
    'pa-IN': "ਦੋਵੇਂ PIN ਇੱਕੋ ਜਿਹੇ ਨਹੀਂ ਹਨ।",
    'as-IN': "দুয়োটা PIN একে নহয়।",
  },
  digits: {
    'mr-IN': "PIN मध्ये अगदी 4 अंक असायला हवेत.",
    'gu-IN': "PIN માં બરાબર 4 અંક હોવા જોઈએ.",
    'pa-IN': "PIN ਵਿੱਚ ਠੀਕ 4 ਅੰਕ ਹੋਣੇ ਚਾਹੀਦੇ ਹਨ।",
    'as-IN': "PIN ত ঠিক 4 টা অংক থাকিব লাগিব।",
  },
  in_use: {
    'mr-IN': "हा PIN वापरता येणार नाही. दुसरा निवडा.",
    'gu-IN': "આ PIN વાપરી શકાતો નથી. બીજો પસંદ કરો.",
    'pa-IN': "ਇਹ PIN ਵਰਤਿਆ ਨਹੀਂ ਜਾ ਸਕਦਾ। ਦੂਜਾ ਚੁਣੋ।",
    'as-IN': "এই PIN ব্যৱহাৰ কৰিব নোৱাৰি। আন এটা বাছক।",
  },
  bad_link: {
    'mr-IN': "ही लिंक एकदाच चालते आणि 10 मिनिटांत संपते. WhatsApp वर \"PIN\" लिहून नवीन लिंक मागवा.",
    'gu-IN': "આ લિંક એક જ વાર ચાલે છે અને 10 મિનિટમાં પૂરી થઈ જાય છે. WhatsApp પર \"PIN\" લખીને નવી લિંક મંગાવો.",
    'pa-IN': "ਇਹ ਲਿੰਕ ਇੱਕ ਵਾਰ ਹੀ ਚੱਲਦਾ ਹੈ ਅਤੇ 10 ਮਿੰਟ ਵਿੱਚ ਖ਼ਤਮ ਹੋ ਜਾਂਦਾ ਹੈ। WhatsApp 'ਤੇ \"PIN\" ਲਿਖ ਕੇ ਨਵਾਂ ਲਿੰਕ ਮੰਗਵਾਓ।",
    'as-IN': "এই লিংক এবাৰ মাত্ৰ চলে আৰু 10 মিনিটত শেষ হয়। WhatsApp ত \"PIN\" লিখি নতুন লিংক আনক।",
  },
  done: {
    'mr-IN': "तुमचा PIN सेट झाला.", 'gu-IN': "તમારો PIN સેટ થઈ ગયો.", 'pa-IN': "ਤੁਹਾਡਾ PIN ਸੈੱਟ ਹੋ ਗਿਆ।", 'as-IN': "আপোনাৰ PIN ছেট হ'ল।",
  },
  next: {
    'mr-IN': "आता अ‍ॅप उघडा. सुरुवातीला \"मी PIN WhatsApp वर सेट केला\" निवडा आणि तुमचा हिसाब ID व PIN टाका.",
    'gu-IN': "હવે એપ ખોલો. શરૂઆતમાં \"મેં PIN WhatsApp પર સેટ કર્યો\" પસંદ કરો અને તમારો હિસાબ ID અને PIN નાખો.",
    'pa-IN': "ਹੁਣ ਐਪ ਖੋਲ੍ਹੋ। ਸ਼ੁਰੂ ਵਿੱਚ \"ਮੈਂ PIN WhatsApp 'ਤੇ ਸੈੱਟ ਕੀਤਾ\" ਚੁਣੋ ਅਤੇ ਆਪਣੀ ਹਿਸਾਬ ID ਤੇ PIN ਪਾਓ।",
    'as-IN': "এতিয়া এপ খোলক। আৰম্ভণিতে \"মই PIN WhatsApp ত ছেট কৰিলোঁ\" বাছক আৰু আপোনাৰ হিচাব ID আৰু PIN দিয়ক।",
  },
  open_app: {
    'mr-IN': "अ‍ॅप उघडा", 'gu-IN': "એપ ખોલો", 'pa-IN': "ਐਪ ਖੋਲ੍ਹੋ", 'as-IN': "এপ খোলক",
  },
  safe: {
    'mr-IN': "हा PIN फक्त याच पानावर टाका, WhatsApp चॅटमध्ये कधीही नाही.",
    'gu-IN': "આ PIN ફક્ત આ પેજ પર નાખો, WhatsApp ચેટમાં ક્યારેય નહીં.",
    'pa-IN': "ਇਹ PIN ਸਿਰਫ਼ ਇਸੇ ਪੰਨੇ 'ਤੇ ਪਾਓ, WhatsApp ਚੈਟ ਵਿੱਚ ਕਦੇ ਨਹੀਂ।",
    'as-IN': "এই PIN কেৱল এই পৃষ্ঠাতে দিয়ক, WhatsApp চেটত কেতিয়াও নহয়।",
  },
  error: {
    'mr-IN': "काहीतरी चुकले. पुन्हा प्रयत्न करा.",
    'gu-IN': "કંઈક ખોટું થયું. ફરી પ્રયાસ કરો.",
    'pa-IN': "ਕੁਝ ਗੜਬੜ ਹੋਈ। ਫਿਰ ਕੋਸ਼ਿਸ਼ ਕਰੋ।",
    'as-IN': "কিবা ভুল হ'ল। আকৌ চেষ্টা কৰক।",
  },
};
