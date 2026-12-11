// Feature module: WhatsApp. "Link WhatsApp" (More menu): shows a one-time 6-digit code (valid 10 min)
// that the worker sends to the Hisaab number as "LINK 123456". Backend: routes/whatsapp.py.
export function register(app) {
  const { state, esc, T } = app;
  const W = state.whatsapp = { data: null, code: null, until: 0, loading: false, error: null, timer: null };
  const L = (en, hi, bn, od, ta, te, kn, ml) => ({ 'en-IN': en, 'hi-IN': hi, 'bn-IN': bn, 'od-IN': od, 'ta-IN': ta, 'te-IN': te, 'kn-IN': kn, 'ml-IN': ml });
  app.addStrings({
    wa_title: L('Link WhatsApp', 'WhatsApp जोड़ें', 'WhatsApp যুক্ত করুন', 'WhatsApp ଯୋଡ଼ନ୍ତୁ', 'WhatsApp இணைக்கவும்', 'WhatsApp కలపండి', 'WhatsApp ಜೋಡಿಸಿ', 'WhatsApp ബന്ധിപ്പിക്കുക'),
    wa_lead: L('Talk to Hisaab on WhatsApp with voice notes, text and photos. Link this phone number to your diary.', 'WhatsApp पर आवाज़, लिखकर और फ़ोटो से हिसाब से बात करें। अपना नंबर अपनी बही से जोड़ें।', 'WhatsApp-এ ভয়েস, লেখা ও ছবি দিয়ে হিসাবের সাথে কথা বলুন। আপনার নম্বর খাতার সাথে যুক্ত করুন।', 'WhatsApp ରେ ଭଏସ୍, ଲେଖା ଓ ଫଟୋ ଦ୍ୱାରା ହିସାବ ସହ କଥା ହୁଅନ୍ତୁ। ଆପଣଙ୍କ ନମ୍ବର ଖାତା ସହ ଯୋଡ଼ନ୍ତୁ।', 'WhatsApp-ல் குரல், எழுத்து, புகைப்படம் மூலம் ஹிசாப்புடன் பேசுங்கள். உங்கள் எண்ணை கணக்குடன் இணைக்கவும்.', 'WhatsApp లో వాయిస్, రాత, ఫోటోలతో హిసాబ్‌తో మాట్లాడండి. మీ నంబర్‌ను డైరీతో కలపండి.', 'WhatsApp ನಲ್ಲಿ ವಾಯ್ಸ್, ಬರಹ, ಫೋಟೋ ಮೂಲಕ ಹಿಸಾಬ್ ಜೊತೆ ಮಾತನಾಡಿ. ನಿಮ್ಮ ಸಂಖ್ಯೆಯನ್ನು ಡೈರಿಗೆ ಜೋಡಿಸಿ.', 'WhatsApp-ൽ ശബ്ദം, എഴുത്ത്, ഫോട്ടോ വഴി ഹിസാബുമായി സംസാരിക്കൂ. നിങ്ങളുടെ നമ്പർ ഡയറിയുമായി ബന്ധിപ്പിക്കൂ.'),
    wa_get: L('Get my code', 'मेरा कोड लें', 'আমার কোড নিন', 'ମୋ କୋଡ୍ ନିଅନ୍ତୁ', 'என் குறியீட்டைப் பெறு', 'నా కోడ్ తీసుకోండి', 'ನನ್ನ ಕೋಡ್ ಪಡೆಯಿರಿ', 'എന്റെ കോഡ് എടുക്കുക'),
    wa_send: L('Send this on WhatsApp to the Hisaab number:', 'यह WhatsApp पर हिसाब के नंबर पर भेजें:', 'এটি WhatsApp-এ হিসাবের নম্বরে পাঠান:', 'ଏହା WhatsApp ରେ ହିସାବ ନମ୍ବରକୁ ପଠାନ୍ତୁ:', 'இதை WhatsApp-ல் ஹிசாப் எண்ணுக்கு அனுப்புங்கள்:', 'దీన్ని WhatsApp లో హిసాబ్ నంబర్‌కు పంపండి:', 'ಇದನ್ನು WhatsApp ನಲ್ಲಿ ಹಿಸಾಬ್ ಸಂಖ್ಯೆಗೆ ಕಳುಹಿಸಿ:', 'ഇത് WhatsApp-ൽ ഹിസാബ് നമ്പറിലേക്ക് അയയ്ക്കൂ:'),
    wa_valid: L('Valid for 10 minutes', '10 मिनट तक चलेगा', '১০ মিনিট বৈধ', '୧୦ ମିନିଟ୍ ବୈଧ', '10 நிமிடங்கள் செல்லும்', '10 నిమిషాలు చెల్లుతుంది', '10 ನಿಮಿಷ ಮಾನ್ಯ', '10 മിനിറ്റ് സാധുത'),
    wa_open: L('Open WhatsApp', 'WhatsApp खोलें', 'WhatsApp খুলুন', 'WhatsApp ଖୋଲନ୍ତୁ', 'WhatsApp திற', 'WhatsApp తెరవండి', 'WhatsApp ತೆರೆಯಿರಿ', 'WhatsApp തുറക്കുക'),
    wa_number: L('Hisaab WhatsApp number', 'हिसाब का WhatsApp नंबर', 'হিসাবের WhatsApp নম্বর', 'ହିସାବ WhatsApp ନମ୍ବର', 'ஹிசாப் WhatsApp எண்', 'హిసాబ్ WhatsApp నంబర్', 'ಹಿಸಾಬ್ WhatsApp ಸಂಖ್ಯೆ', 'ഹിസാബ് WhatsApp നമ്പർ'),
    wa_linked: L('Linked numbers', 'जुड़े हुए नंबर', 'যুক্ত নম্বর', 'ଯୋଡ଼ାଯାଇଥିବା ନମ୍ବର', 'இணைக்கப்பட்ட எண்கள்', 'కలిపిన నంబర్లు', 'ಜೋಡಿಸಿದ ಸಂಖ್ಯೆಗಳು', 'ബന്ധിപ്പിച്ച നമ്പറുകൾ'),
    wa_unlink: L('Unlink all', 'सब हटाएँ', 'সব সরান', 'ସବୁ ହଟାନ୍ତୁ', 'அனைத்தையும் நீக்கு', 'అన్నీ తొలగించు', 'ಎಲ್ಲವನ್ನೂ ತೆಗೆಯಿರಿ', 'എല്ലാം നീക്കുക'),
    wa_unlinked: L('Unlinked. Your diary stays safe.', 'हटा दिया। आपकी बही सुरक्षित है।', 'সরানো হয়েছে। আপনার খাতা নিরাপদ।', 'ହଟାଗଲା। ଆପଣଙ୍କ ଖାତା ସୁରକ୍ଷିତ।', 'நீக்கப்பட்டது. உங்கள் கணக்கு பாதுகாப்பாக உள்ளது.', 'తొలగించాం. మీ డైరీ సురక్షితం.', 'ತೆಗೆಯಲಾಗಿದೆ. ನಿಮ್ಮ ಡೈರಿ ಸುರಕ್ಷಿತ.', 'നീക്കി. നിങ്ങളുടെ ഡയറി സുരക്ഷിതം.'),
    wa_off: L('WhatsApp is not switched on for this Hisaab yet.', 'इस हिसाब में WhatsApp अभी चालू नहीं है।', 'এই হিসাবে WhatsApp এখনো চালু নেই।', 'ଏହି ହିସାବରେ WhatsApp ଏପର୍ଯ୍ୟନ୍ତ ଚାଲୁ ହୋଇନାହିଁ।', 'இந்த ஹிசாப்பில் WhatsApp இன்னும் இயக்கப்படவில்லை.', 'ఈ హిసాబ్‌లో WhatsApp ఇంకా ఆన్ కాలేదు.', 'ಈ ಹಿಸಾಬ್‌ನಲ್ಲಿ WhatsApp ಇನ್ನೂ ಆನ್ ಆಗಿಲ್ಲ.', 'ഈ ഹിസാബിൽ WhatsApp ഇതുവരെ ഓണാക്കിയിട്ടില്ല.'),
    wa_never_pin: L('Never send your PIN on WhatsApp.', 'PIN कभी WhatsApp पर न भेजें।', 'PIN কখনো WhatsApp-এ পাঠাবেন না।', 'PIN କେବେ WhatsApp ରେ ପଠାନ୍ତୁ ନାହିଁ।', 'PIN-ஐ WhatsApp-ல் அனுப்ப வேண்டாம்.', 'PIN ను WhatsApp లో ఎప్పుడూ పంపకండి.', 'PIN ಅನ್ನು WhatsApp ನಲ್ಲಿ ಎಂದಿಗೂ ಕಳುಹಿಸಬೇಡಿ.', 'PIN ഒരിക്കലും WhatsApp-ൽ അയയ്ക്കരുത്.'),
  });

  const wid = () => state.worker && state.worker.id;
  const left = () => Math.max(0, Math.round((W.until - Date.now()) / 1000));
  const mmss = () => { const s = left(); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };

  async function load() {
    if (!wid() || W.loading) return;
    W.loading = true;
    try { W.data = await app.api.get(`/whatsapp/workers/${wid()}/links`); W.error = null; }
    catch (e) { W.error = app.errMsg(e); }
    W.loading = false;
    if (state.screen === 'whatsapp') app.render();
  }
  app.loaders.whatsapp = () => { W.code = null; load(); };

  function tick() {
    clearInterval(W.timer);
    W.timer = setInterval(() => {
      if (state.screen !== 'whatsapp') { clearInterval(W.timer); return; }
      if (!left()) { W.code = null; clearInterval(W.timer); app.render(); return; }
      const el = document.getElementById('wa-left');
      if (el) el.textContent = mmss();
    }, 1000);
  }

  app.slots.moreItems.push({ id: 'whatsapp', icon: '💬', labelKey: 'wa_title', screen: 'whatsapp' });
  app.screens.whatsapp = () => {
    const d = W.data || {};
    let body = '';
    if (d.enabled === false) body += `<div class="card wa-off">${esc(T('wa_off'))}</div>`;
    if (W.code) {
      const msg = `LINK ${W.code}`;
      const link = d.bot_number ? `https://wa.me/${d.bot_number}?text=${encodeURIComponent(msg)}` : '';
      body += `<div class="card wa-code-card"><p>${esc(T('wa_send'))}</p><div class="wa-code" aria-live="polite">${esc(msg)}</div>`
        + `<p class="muted">${esc(T('wa_valid'))} · <span id="wa-left">${mmss()}</span></p>`
        + (d.bot_number ? `<p>${esc(T('wa_number'))}: <b>+${esc(d.bot_number)}</b></p>` : '')
        + (link ? `<a class="btn btn-green" href="${esc(link)}" target="_blank" rel="noopener">💬 ${esc(T('wa_open'))}</a>` : '')
        + `</div>`;
    } else {
      body += `<button class="btn btn-primary" data-action="wa-code">🔢 ${esc(T('wa_get'))}</button>`;
    }
    if (d.linked && d.linked.length) {
      body += `<div class="card"><b>${esc(T('wa_linked'))}</b>${d.linked.map((l) => `<div class="wa-num">${esc(l.number)}</div>`).join('')}`
        + `<button class="btn btn-ghost" data-action="wa-unlink">${esc(T('wa_unlink'))}</button></div>`;
    }
    if (W.error) body += `<div class="card wa-off">${esc(W.error)}</div>`;
    return `<h1>💬 ${esc(T('wa_title'))}</h1><p class="muted">${esc(T('wa_lead'))}</p>${body}<p class="muted">🔒 ${esc(T('wa_never_pin'))}</p>`;
  };
  app.actions['wa-code'] = async (el) => {
    await app.guard(el, async () => {
      try {
        const r = await app.api.post(`/whatsapp/workers/${wid()}/link-code`, {});
        W.code = r.code; W.until = Date.now() + (r.expires_in || 600) * 1000; W.data = { ...(W.data || {}), ...r };
        W.error = null; tick();
      } catch (e) { W.error = app.errMsg(e); }
      app.render();
    });
  };
  app.actions['wa-unlink'] = async (el) => {
    await app.guard(el, async () => {
      try { await app.api.post(`/whatsapp/workers/${wid()}/unlink`, {}); app.toast(T('wa_unlinked'), 'ok'); W.code = null; await load(); }
      catch (e) { W.error = app.errMsg(e); app.render(); }
    });
  };
}
