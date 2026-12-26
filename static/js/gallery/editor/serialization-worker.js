const BASE64_CHUNK = 0x8000;

async function dataUrlBlob(png) {
  if (typeof FileReaderSync === 'function') {
    return new Blob([new FileReaderSync().readAsDataURL(png)]);
  }
  const bytes = new Uint8Array(await png.arrayBuffer());
  let binary = '';
  for (let i = 0; i < bytes.length; i += BASE64_CHUNK) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + BASE64_CHUNK));
  }
  return new Blob([`data:${png.type || 'image/png'};base64,`, btoa(binary)]);
}

self.onmessage = async event => {
  const bitmaps = Array.isArray(event.data?.bitmaps) ? event.data.bitmaps : [];
  const dataUrls = !!event.data?.dataUrls;
  try {
    const blobs = [];
    for (const bitmap of bitmaps) {
      if (!bitmap?.width || !bitmap?.height) {
        blobs.push(null);
        continue;
      }
      const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
      canvas.getContext('2d').drawImage(bitmap, 0, 0);
      const png = await canvas.convertToBlob({ type: 'image/png' });
      blobs.push(dataUrls ? await dataUrlBlob(png) : png);
      bitmap.close?.();
    }
    self.postMessage({ blobs });
  } catch (error) {
    for (const bitmap of bitmaps) bitmap?.close?.();
    self.postMessage({ error: String(error?.message || error) });
  }
};
