// Browser-side helpers: SHA-256 (crypto.subtle) and photo compression (canvas, max 1600 px JPEG).
export async function sha256Hex(blob) {
  try {
    if (!(window.crypto && crypto.subtle && blob && blob.arrayBuffer)) return null;   // needs https / localhost
    const buf = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer());
    return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, '0')).join('');
  } catch (e) { return null; }
}

function loadImage(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file); const img = new Image();
    img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('image')); };
    img.src = url;
  });
}

const toBlob = (canvas, q) => new Promise((res, rej) => canvas.toBlob((b) => (b ? res(b) : rej(new Error('blob'))), 'image/jpeg', q));

// File -> JPEG Blob, longest side <= maxSide, quality ~0.7 (lowered if still over maxBytes).
export async function compressImage(file, maxSide = 1600, quality = 0.7, maxBytes = 2.5 * 1024 * 1024) {
  let src;
  try { src = await createImageBitmap(file, { imageOrientation: 'from-image' }); }
  catch (e) { src = await loadImage(file); }
  const w0 = src.width || src.naturalWidth, h0 = src.height || src.naturalHeight;
  const k = Math.min(1, maxSide / Math.max(w0, h0));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(w0 * k)); canvas.height = Math.max(1, Math.round(h0 * k));
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, canvas.width, canvas.height);   // PNG screenshots: no black background
  ctx.drawImage(src, 0, 0, canvas.width, canvas.height);
  if (src.close) src.close();
  let q = quality, blob = await toBlob(canvas, q);
  while (blob.size > maxBytes && q > 0.35) { q -= 0.1; blob = await toBlob(canvas, q); }
  return blob;
}
