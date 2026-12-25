/**
 * The Mermaid diagram page for the preview WebView: built once with the
 * vendored library and loaded from a file (lib/preview/previewPageFile.ts); each block
 * hands it its diagram with `mermaidPreviewConfig`.
 */
import { previewPageStartScript, type PreviewPage } from "@/lib/preview/previewPage";
import { injectPreviewCsp, inlineScript } from "@/lib/preview/previewSandbox";
import type { Theme } from "@/lib/theme/colors";
import { MERMAID_MAX_HEIGHT } from "@/lib/mermaid/previewHeight";

type MermaidPreviewTheme = Pick<Theme, "surface" | "danger" | "isDark">;

/** Runs in the WebView with one block's config. */
const START = `function (config) {
  var START_TRIES = 20;
  var START_RETRY_MS = 100;
  var style = document.documentElement.style;
  style.setProperty('--bg', config.colors.bg);
  style.setProperty('--danger', config.colors.danger);
  function reportError(msg) {
    try { window.ReactNativeWebView && window.ReactNativeWebView.postMessage(JSON.stringify({ kind: 'mermaid-error', message: msg })); } catch (e) {}
    var el = document.getElementById('err');
    el.textContent = 'Diagram error: ' + msg;
    el.style.display = 'block';
  }
  // Fitted to a phone's width, a wide flowchart's words shrank to about 6 pt. A card fits the
  // diagram down to MIN_SCALE of its own size and no further: past that it keeps that size and
  // scrolls sideways (the page says it is wide, so the card lets it scroll).
  function keepReadable(svg) {
    var natural = parseFloat(svg.style.maxWidth) || (svg.viewBox && svg.viewBox.baseVal && svg.viewBox.baseVal.width) || 0;
    var room = document.body.clientWidth - 16;
    if (!natural || !room || room / natural >= config.minScale) return false;
    svg.style.maxWidth = 'none';
    svg.style.width = Math.round(natural * config.minScale) + 'px';
    svg.style.height = 'auto';
    return true;
  }
  // Where a diagram wider than the view should open: its first rows (the nodes within one
  // card's height of the top) centred, or, wider than the view, from their left. The canvas's
  // own left edge was blank beside a tall flowchart's trunk, its nodes cut off at the right.
  function startOffset() {
    var nodes = document.querySelectorAll ? document.querySelectorAll('#diagram .node') : [];
    var boxes = [];
    var top = Infinity;
    for (var i = 0; i < nodes.length; i++) {
      var b = nodes[i].getBoundingClientRect();
      if (!b.width) continue;
      boxes.push(b);
      top = Math.min(top, b.top);
    }
    var page = document.documentElement;
    var view = page.clientWidth;
    var room = page.scrollWidth - view;
    if (!boxes.length || !(room > 0)) return 0;
    var left = Infinity;
    var right = -Infinity;
    for (var j = 0; j < boxes.length; j++) {
      if (boxes[j].top > top + config.firstView) continue;
      left = Math.min(left, boxes[j].left);
      right = Math.max(right, boxes[j].right);
    }
    var x = (window.scrollX || 0) + (right - left <= view ? (left + right - view) / 2 : left - 8);
    return Math.round(Math.max(0, Math.min(room, x)));
  }
  // The app turns the card's sideways scroll on only once it hears the diagram is wide, and
  // until then iOS puts the page back at its left: the offset is set again until it holds,
  // and never after the reader touches the diagram.
  function openAtStart() {
    var x = startOffset();
    if (!x) return;
    var touched = false;
    var tries = 0;
    window.addEventListener('touchstart', function () { touched = true; }, { once: true, passive: true });
    // The app resizes the card as it takes the page's height, with its sideways scroll on: a
    // busy app can do so after the tries end, so that resize places it once more.
    window.addEventListener('resize', function () {
      if (!touched && Math.abs((window.scrollX || 0) - x) > 1) window.scrollTo(x, 0);
    }, { once: true });
    (function place() {
      if (touched || tries >= START_TRIES) return;
      if (tries > 0 && Math.abs((window.scrollX || 0) - x) <= 1) return;
      tries += 1;
      window.scrollTo(x, 0);
      setTimeout(place, START_RETRY_MS);
    })();
  }
  function reportSize() {
    var svg = document.querySelector('#diagram svg');
    var h = 0;
    var wide = false;
    if (svg) {
      if (fit) wide = keepReadable(svg);
      var box = svg.getBoundingClientRect();
      h = box.height;
    }
    if (!h) h = document.body.scrollHeight;
    try { window.ReactNativeWebView && window.ReactNativeWebView.postMessage(JSON.stringify({ kind: 'mermaid-size', height: Math.ceil(h + 16), wide: wide })); } catch (e) {}
    if (wide || !fit) requestAnimationFrame(openAtStart);
  }
  var el = document.getElementById('diagram');
  el.textContent = config.source;
  // A card fits the diagram to its width, down to MIN_SCALE (then it scrolls sideways);
  // the full-screen view draws it at its own size, to pan and pinch.
  var fit = !config.natural;
  mermaid.initialize({
    startOnLoad: false,
    theme: config.theme,
    securityLevel: 'strict',
    flowchart: { useMaxWidth: fit, htmlLabels: false },
    sequence: { useMaxWidth: fit },
    er: { useMaxWidth: fit },
    class: { useMaxWidth: fit },
    state: { useMaxWidth: fit },
    gantt: { useMaxWidth: fit },
    pie: { useMaxWidth: fit },
    mindmap: { useMaxWidth: fit },
    timeline: { useMaxWidth: fit },
    journey: { useMaxWidth: fit },
  });
  mermaid.run({ nodes: [el] }).then(function() {
    requestAnimationFrame(reportSize);
  }).catch(function(err) { reportError(err && err.message ? err.message : String(err)); });
}`;

/**
 * Mermaid draws every `.mermaid` node on the window's load event unless told
 * not to. The diagram may arrive after that event (Android can run the early
 * injection late), and a node Mermaid already tried is never drawn again, so
 * auto-start is off before load and the diagram node has no `mermaid` class.
 */
const NO_AUTO_START = "mermaid.initialize({ startOnLoad: false });";

export function buildMermaidPageHtml(mermaidJs: string): string {
  return injectPreviewCsp(`<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<script>${inlineScript(mermaidJs)}</script>
<script>${NO_AUTO_START}</script>
<style>
  body { margin: 0; padding: 8px; font-family: -apple-system, sans-serif; background: var(--bg); }
  #err { color: var(--danger); font-size: 12px; display: none; white-space: pre-wrap; padding: 8px; }
  /* No pre margin: the page is exactly the height it reports, so a wide card scrolls only
     sideways and never takes a vertical swipe from the chat. */
  #diagram { display: flex; margin: 0; }
  /* Centred while it fits; a wider diagram starts at its left edge and scrolls. */
  #diagram svg { flex-shrink: 0; margin: 0 auto; }
</style>
</head>
<body>
<pre id="diagram"></pre>
<div id="err"></div>
<script>${previewPageStartScript(START)}</script>
</body>
</html>`);
}

export const MERMAID_PAGE: PreviewPage<"mermaid"> = {
  name: "mermaid",
  libraries: ["mermaid"],
  build: ({ mermaid }) => buildMermaidPageHtml(mermaid),
};

/** What one diagram's WebView hands the page. */
type MermaidPreviewConfig = {
  source: string;
  theme: "dark" | "neutral";
  colors: { bg: string; danger: string };
  /** Draw at the diagram's own size instead of fitting the width (full screen). */
  natural: boolean;
  /** The smallest a card shrinks the diagram to fit its width; past it the card scrolls. */
  minScale: number;
  /** How far down a wide diagram's opening view reaches: the card's height. */
  firstView: number;
};

/** About 11 pt words, from Mermaid's 16 px. */
export const MERMAID_MIN_SCALE = 0.7;

export function mermaidPreviewConfig(
  source: string,
  theme: MermaidPreviewTheme,
  { natural = false }: { natural?: boolean } = {},
): MermaidPreviewConfig {
  return {
    source: source.trim(),
    theme: theme.isDark ? "dark" : "neutral",
    colors: { bg: theme.surface, danger: theme.danger },
    natural,
    minScale: MERMAID_MIN_SCALE,
    firstView: MERMAID_MAX_HEIGHT,
  };
}
