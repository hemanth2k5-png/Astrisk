import { api } from './api.js';
import { toast } from './ui.js';

async function pdfFile(billNo, base) {
  const res = await api(`${base}/${encodeURIComponent(billNo)}/pdf`, { raw: true });
  const blob = await res.blob();
  return new File([blob], `${billNo}.pdf`, { type: 'application/pdf' });
}

export function saveToDevice(file) {
  const url = URL.createObjectURL(file);
  const a = Object.assign(document.createElement('a'), { href: url, download: file.name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** Phone share sheet with the PDF attached; falls back to a download. */
export async function sharePdf(billNo, base = '/bills') {
  const file = await pdfFile(billNo, base);
  if (navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file], title: billNo });
      return;
    } catch (e) {
      if (e.name === 'AbortError') return; // the worker closed the sheet
      // Otherwise (e.g. the browser wants a fresh tap) fall through to download.
    }
  }
  saveToDevice(file);
  toast('PDF downloaded. Attach it in WhatsApp or Messenger.');
}

export async function downloadPdf(billNo, base = '/bills') {
  saveToDevice(await pdfFile(billNo, base));
}

export async function printPdf(billNo, base = '/bills') {
  const file = await pdfFile(billNo, base);
  const url = URL.createObjectURL(file);
  const frame = document.createElement('iframe');
  frame.className = 'sr-only';
  frame.src = url;
  frame.onload = () => {
    try {
      frame.contentWindow.focus();
      frame.contentWindow.print();
    } catch {
      window.open(url, '_blank'); // some phones can't print from a frame
    }
  };
  document.body.append(frame);
  setTimeout(() => {
    frame.remove();
    URL.revokeObjectURL(url);
  }, 120_000);
}
