import { PDF_PREVIEW_CSP, PREVIEW_VIEWPORT, inlineScript } from "@/lib/preview/previewSandbox";
import type { Theme } from "@/lib/theme/colors";

/** pdf.js and its worker, which the page inlines and runs (lib/vendorAssets.ts). */
export const PDF_LIBRARIES = ["pdf", "pdfWorker"] as const;
export type PdfSources = Readonly<Record<(typeof PDF_LIBRARIES)[number], string>>;

/** How one preview draws; the page reads it as `window.RECALL_PDF`. */
type PdfPreviewConfig = {
  size: number;
  colors: { bg: string; text: string };
};

export function pdfPreviewColors(theme: Theme): PdfPreviewConfig["colors"] {
  return { bg: theme.bg, text: theme.text };
}

// Runs inside the WebView. Pages are drawn when they come near the viewport and
// cleared when they move far away, so a long PDF never holds every page's pixels.
const PAGE_SCRIPT = `(function () {
  var cfg = window.RECALL_PDF || {};
  var colors = cfg.colors || {};
  var style = document.documentElement.style;
  if (colors.bg) style.setProperty('--bg', colors.bg);
  if (colors.text) style.setProperty('--text', colors.text);
  var pages = document.getElementById('pages');
  function post(message) { window.ReactNativeWebView.postMessage(message); }
  function fail(err) {
    post(err && err.name === 'PasswordException' ? 'password' : 'failed');
  }
  var restore;
  function readBytes(resolve, reject) {
    var bytes = new Uint8Array(cfg.size);
    var offset = 0;
    window.receivePdf = function (position, encoded, anchor) {
      try {
        if (position !== offset) throw Error();
        var raw = atob(encoded);
        if (!raw.length || raw.length + offset > cfg.size) throw Error();
        for (var i = 0; i < raw.length; i++) bytes[offset++] = raw.charCodeAt(i);
        if (offset < cfg.size) return post('read:' + offset);
        delete window.receivePdf;
        restore = anchor;
        resolve(bytes);
      } catch (error) { reject(error); }
    };
    post('read:0');
  }
  var ratio = Math.min(2, window.devicePixelRatio || 1);
  // The layout's width: iOS shrinks window.innerWidth to the part on screen as the reader zooms.
  function paperWidth() { return (document.documentElement.clientWidth || window.innerWidth) - 16; }
  function fit(page) { return paperWidth() / page.getViewport({ scale: 1 }).width; }
  function slot(page) {
    var canvas = document.createElement('canvas');
    var size = page.getViewport({ scale: fit(page) });
    canvas.style.width = size.width + 'px';
    canvas.style.height = size.height + 'px';
    pages.appendChild(canvas);
    return canvas;
  }
  function draw(page, canvas) {
    var css = page.getViewport({ scale: fit(page) });
    // Limit backing pixels independently of the paper aspect ratio.
    var density = Math.min(ratio, Math.sqrt(4000000 / (css.width * css.height)), 8192 / css.height);
    var viewport = page.getViewport({ scale: fit(page) * density });
    canvas.width = viewport.width;
    canvas.height = viewport.height;
    canvas.style.width = css.width + 'px';
    canvas.style.height = css.height + 'px';
    return page.render({ canvasContext: canvas.getContext('2d'), viewport: viewport });
  }
  // The largest area, on the paper, of the canvases pdf.js paints the page's black and white
  // scans through: the box around the scan, which a slant widens. None of them: 0.
  function widestMask(list) {
    var ops = pdfjsLib.OPS;
    var now = [1, 0, 0, 1];
    var saved = [];
    var widest = 0;
    function turn(m) {
      if (m) now = [
        now[0] * m[0] + now[2] * m[1], now[1] * m[0] + now[3] * m[1],
        now[0] * m[2] + now[2] * m[3], now[1] * m[2] + now[3] * m[3],
      ];
    }
    list.fnArray.forEach(function (op, i) {
      var args = list.argsArray[i];
      if (op === ops.save || op === ops.paintFormXObjectBegin) saved.push(now);
      if (op === ops.restore || op === ops.paintFormXObjectEnd) now = saved.pop() || [1, 0, 0, 1];
      if (op === ops.transform) turn(args);
      if (op === ops.paintFormXObjectBegin) turn(args[0]);
      if (op === ops.beginAnnotation) {
        // A stamp starts again from the bare page, then is fitted into its box on it.
        saved = [];
        now = [1, 0, 0, 1];
        turn(args[2]);
        turn(args[3]);
      }
      // A scan inside a repeated pattern is painted at the pattern's own scale, not known here:
      // such a page keeps its first drawing.
      if (args && args[0] === 'TilingPattern' && widestMask(args[2])) widest = Infinity;
      if (op !== ops.paintImageMaskXObject) return;
      var box = (Math.abs(now[0]) + Math.abs(now[2])) * (Math.abs(now[1]) + Math.abs(now[3]));
      widest = Math.max(widest, box);
    });
    return widest;
  }
  // Zoomed in, a page's own pixels are stretched. The part on screen is drawn again over it,
  // one pixel per screen pixel, once the pinch or pan settles: about a screenful of pixels at
  // any zoom, where the whole page would need sixteen times its own at 4x.
  function sharpener(live) {
    var view = window.visualViewport;
    var settle = 0;
    function drop(part) {
      if (part.task) part.task.cancel();
      part.canvas.width = part.canvas.height = 0;
      part.canvas.remove();
    }
    function unsharpen(item) {
      if (item.sharp) drop(item.sharp);
      if (item.next) drop(item.next);
      item.sharp = item.next = null;
    }
    // pdf.js paints a black and white scan through a canvas of the whole scan at the drawing's
    // size, however little of it shows: such a page is sharpened only as far as MASK_PIXELS.
    // The scan may reach past a cropped page, so its own size on the paper counts.
    var MASK_PIXELS = 16000000;
    function measureMasks(item) {
      if (item.asked) return;
      item.asked = true;
      item.page.getOperatorList().then(widestMask).catch(function () { return Infinity; }).then(function (widest) {
        item.mask = widest;
        // Only this page, and not while the fingers still move: the pause to come sees to it.
        if (!settle) refresh(item);
      });
    }
    function sharpen(item) {
      var box = item.canvas.getBoundingClientRect();
      var left = Math.max(box.left, view.offsetLeft);
      var top = Math.max(box.top, view.offsetTop);
      var width = Math.min(box.right, view.offsetLeft + view.width) - left;
      var height = Math.min(box.bottom, view.offsetTop + view.height) - top;
      if (width < 1 || height < 1) return unsharpen(item);
      if (item.mask === undefined) return measureMasks(item);
      var density = Math.min(
        (window.devicePixelRatio || 1) * view.scale,
        Math.sqrt(6000000 / (width * height))
      );
      var x = left - box.left;
      var y = top - box.top;
      var shown = (box.right - box.left) / item.page.getViewport({ scale: 1 }).width;
      if (item.mask) density = Math.min(density, Math.sqrt(MASK_PIXELS / item.mask) / shown);
      // Capped to no more than the page below it already has, it would only blur it.
      if (density <= item.canvas.width / (box.right - box.left)) return unsharpen(item);
      var canvas = document.createElement('canvas');
      canvas.width = Math.ceil(width * density);
      canvas.height = Math.ceil(height * density);
      canvas.style.position = 'absolute';
      canvas.style.width = width + 'px';
      canvas.style.height = height + 'px';
      canvas.style.left = (item.canvas.offsetLeft + x) + 'px';
      // The page's own top, not offsetTop: that one is rounded, and the text would jump.
      canvas.style.top = (parseFloat(item.canvas.style.top) + y) + 'px';
      if (item.next) drop(item.next);
      var part = item.next = { canvas: canvas, y: y };
      try {
        part.task = item.page.render({
          canvasContext: canvas.getContext('2d'),
          viewport: item.page.getViewport({
            scale: shown * density, offsetX: -x * density, offsetY: -y * density,
          }),
        });
      } catch (_) {
        // Out of canvas memory: the page below still shows, and the other pages are sharpened.
        drop(part);
        item.next = null;
        return;
      }
      // The last sharp part stays until this one is drawn: nothing blanks in between.
      part.task.promise.then(function () {
        if (item.next !== part) return;
        pages.appendChild(canvas);
        if (item.sharp) drop(item.sharp);
        item.sharp = part;
        item.next = null;
      }, function () {
        // Cancelled, or it cannot be drawn: the page below still shows.
        if (item.next === part) { drop(part); item.next = null; }
      });
    }
    // A page let go of, or broken, has no canvas on the document to sharpen.
    function refresh(item) {
      if (!item.canvas || !item.canvas.isConnected || item.broken) return;
      if (view.scale > 1.05) sharpen(item);
      else unsharpen(item);
    }
    function sharpenAll() {
      settle = 0;
      live.forEach(refresh);
    }
    function settling() {
      if (!view) return;
      clearTimeout(settle);
      settle = setTimeout(sharpenAll, 180);
    }
    if (view) {
      view.addEventListener('resize', settling);
      view.addEventListener('scroll', settling);
    }
    return {
      drop: unsharpen,
      refresh: function () { if (view && view.scale > 1.05) settling(); },
    };
  }
  function lazyPages(pdf, first) {
    // A fixed-height strip per page would distort mixed-size documents.
    // Keep measured heights and attach only the canvases around the viewport.
    var estimate = first.getViewport({ scale: fit(first) }).height + 8;
    var heights = new Map();
    var measured = new Map();
    // Snapshot a page, not the sum of all the preceding pages' estimated heights.
    function heightOf(n) { return heights.get(n) || estimate; }
    function locate() {
      var y = Math.max(0, window.scrollY);
      var n = 1;
      while (n < pdf.numPages && y >= heightOf(n)) y -= heightOf(n++);
      return { page: n, fraction: Math.min(0.999999, y / heightOf(n)) };
    }
    function offset(anchor) {
      var y = anchor.fraction * heightOf(anchor.page);
      for (var n = 1; n < anchor.page; n++) y += heightOf(n);
      return y;
    }
    var live = new Map();
    var frame = 0;
    var timer = 0;
    pages.style.position = 'relative';
    var sharp = sharpener(live);
    // The document and page 1 were read before any page is laid out: a later page that pdf.js
    // cannot get or draw keeps its place as a blank sheet, and the others still draw.
    function broken(n, item) {
      if (live.get(n) !== item || item.broken) return;
      if (item.task) item.task.cancel();
      sharp.drop(item);
      if (item.canvas) {
        item.canvas.width = item.canvas.height = 0;
        item.canvas.remove();
      }
      item.broken = document.createElement('div');
      item.broken.className = 'broken';
      item.broken.style.position = 'absolute';
      item.broken.style.width = paperWidth() + 'px';
      item.broken.style.height = (heightOf(n) - 8) + 'px';
      pages.appendChild(item.broken);
      schedule();
    }
    function failed(n, item, error) {
      if (n === 1) {
        if (live.get(n) === item) fail(error);
      } else broken(n, item);
    }
    function schedule() {
      if (!frame) frame = requestAnimationFrame(layout);
    }
    function show(n, top) {
      var item = live.get(n);
      if (!item) {
        item = {};
        live.set(n, item);
        pdf.getPage(n).then(function (page) {
          if (live.get(n) !== item) return;
          item.page = page;
          measured.set(n, page.getViewport({ scale: fit(page) }).height + 8);
          schedule();
        }).catch(function (error) { failed(n, item, error); });
      }
      if (item.broken) {
        item.broken.style.top = top + 'px';
        return;
      }
      // An unusually short cover can put dozens of tall pages in the estimated
      // window. Allocate pixels only after applying their actual measurements.
      if (!item.page) return;
      if (!item.canvas) {
        try {
          item.canvas = slot(item.page);
          item.canvas.style.position = 'absolute';
          item.task = draw(item.page, item.canvas);
          item.task.promise.catch(function (error) { failed(n, item, error); });
          // A page that opens after the pan settled is still sharpened.
          sharp.refresh();
        } catch (error) {
          failed(n, item, error);
          if (item.broken) item.broken.style.top = top + 'px';
          return;
        }
      }
      item.canvas.style.top = top + 'px';
      if (item.sharp) item.sharp.canvas.style.top = (top + item.sharp.y) + 'px';
      if (item.next) item.next.canvas.style.top = (top + item.next.y) + 'px';
    }
    function layout() {
      frame = 0;
      // Apply asynchronous measurements together, preserving the reader's anchor.
      var anchor = restore || (measured.size ? locate() : null);
      restore = null;
      measured.forEach(function (height, n) { heights.set(n, height); });
      measured.clear();
      var y = anchor ? offset(anchor) : window.scrollY;
      var edge = window.innerHeight || 800;
      var top = 0;
      var keep = new Set();
      for (var n = 1; n <= pdf.numPages; n++) {
        var end = top + heightOf(n);
        if (end >= y - edge && top <= y + 2 * edge) {
          keep.add(n);
          show(n, top);
        }
        top = end;
      }
      pages.style.height = top + 'px';
      if (anchor && Math.abs(window.scrollY - y) >= 0.5) window.scrollTo(window.scrollX, y);
      live.forEach(function (item, n) {
        if (keep.has(n)) return;
        live.delete(n);
        if (item.task) item.task.cancel();
        sharp.drop(item);
        if (item.page) item.page.cleanup();
        // Scrolled back, a broken page is tried again.
        if (item.broken) return item.broken.remove();
        if (!item.canvas) return;
        item.canvas.width = item.canvas.height = 0;
        item.canvas.remove();
      });
    }
    window.addEventListener('scroll', function () {
      if (restore) return;
      sharp.refresh();
      schedule();
      if (!timer) timer = setTimeout(function () {
        timer = 0;
        var anchor = locate();
        post('page:' + anchor.page + ':' + Math.floor(anchor.fraction * 1000000));
      }, 200);
    }, { passive: true });
    if (!restore || restore.page > pdf.numPages || (restore.page === 1 && !restore.fraction)) {
      restore = null;
      return layout();
    }
    // Measure the destination before scrolling. A short cover would otherwise
    // clamp an offset near the end of a taller page to the initial estimate.
    function measure(n, remaining) {
      // A page pdf.js cannot open keeps its estimate, as layout shows it: a blank sheet.
      return pdf.getPage(n).then(function (page) {
        return page.getViewport({ scale: fit(page) }).height + 8;
      }, function () { return heightOf(n); }).then(function (height) {
        heights.set(n, height);
        remaining -= height * (n === restore.page ? 1 - restore.fraction : 1);
        if (remaining > 0 && n < pdf.numPages) return measure(n + 1, remaining);
        layout();
      });
    }
    return measure(restore.page, window.innerHeight || 800);
  }
  new Promise(readBytes).then(function (bytes) {
    // No eval-compiled font paths: pdf.js 3.x runs a crafted font as script (CVE-2024-4367),
    // and a PDF is untrusted content.
    return pdfjsLib.getDocument({ data: bytes, isEvalSupported: false }).promise;
  }).then(function (pdf) {
    return pdf.getPage(1).then(function (first) {
      return lazyPages(pdf, first);
    });
  }).catch(fail);
})();`;

/** Inline only the trusted libraries. The sandbox receives bounded chunks on demand. */
export function buildPdfPreviewHtml(
  size: number,
  theme: Theme,
  sources: PdfSources,
): string {
  if (!Number.isSafeInteger(size) || size <= 0) throw new Error("Invalid PDF size");
  const config: PdfPreviewConfig = { size, colors: pdfPreviewColors(theme) };
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta http-equiv="Content-Security-Policy" content="${PDF_PREVIEW_CSP}">
<meta charset="UTF-8">
<meta name="viewport" content="${PREVIEW_VIEWPORT}">
<script>${inlineScript(`window.RECALL_PDF = ${JSON.stringify(config)};`)}</script>
<script>${inlineScript(sources.pdfWorker)}</script>
<script>${inlineScript(sources.pdf)}</script>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; padding: 8px; background: var(--bg, #fff); color: var(--text, #111); font-family: -apple-system, sans-serif; }
  canvas { display: block; margin: 0 auto 8px; max-width: 100%; background: #fff; }
  .broken { background: #fff; opacity: 0.5; }
</style>
</head>
<body>
<div id="pages"></div>
<script>${PAGE_SCRIPT}</script>
</body>
</html>`;
}
