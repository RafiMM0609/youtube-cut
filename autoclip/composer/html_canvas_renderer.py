"""Deterministic HTML5/SVG -> MP4 renderer using local Headless Chrome CDP + Node.js.

Requires zero extra Python or npm dependencies (uses Node.js >=22 built-in `WebSocket` and
local Chrome/Edge). Exposes `render_html_to_mp4(...)` which calls `window.__setTime(t, duration)`
for each frame and pipes JPEG frames straight to FFmpeg.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

_BROWSER_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
)

_CDP_DRIVER_JS = r"""
const { spawn } = require('child_process');
const { pathToFileURL } = require('url');
const fs = require('fs');
const os = require('os');
const path = require('path');

const cfg = JSON.parse(process.argv[2]);
const {
  browserPath,
  htmlPath,
  width,
  height,
  fps,
  duration,
  activeWindows,
  outputMp4,
  preset,
  snapshotTimes,
  snapshotDir,
} = cfg;

function isInsideActive(t) {
  if (!activeWindows || activeWindows.length === 0) return true;
  for (const [a, b] of activeWindows) {
    if (t >= a && t <= b) return true;
  }
  return false;
}

async function sleep(ms) {
  return new Promise(r => setTimeout(r, ms));
}

async function waitForDevTools(port, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/list`);
      if (res.ok) {
        const list = await res.json();
        const page = list.find(x => x.type === 'page' && x.webSocketDebuggerUrl);
        if (page) return page.webSocketDebuggerUrl;
      }
    } catch (_) {}
    await sleep(120);
  }
  throw new Error('Timed out waiting for headless browser DevTools endpoint.');
}

async function main() {
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'autoclip-cdp-'));
  const port = 9222 + Math.floor(Math.random() * 600);
  const chrome = spawn(browserPath, [
    '--headless=new',
    '--disable-gpu',
    '--no-sandbox',
    '--disable-dev-shm-usage',
    '--hide-scrollbars',
    '--mute-audio',
    '--disable-background-timer-throttling',
    '--disable-renderer-backgrounding',
    `--remote-debugging-port=${port}`,
    `--user-data-dir=${userDataDir}`,
    `--window-size=${width},${height}`,
    'about:blank',
  ], { stdio: 'ignore' });

  const isSnapshotMode = Array.isArray(snapshotTimes) && snapshotTimes.length > 0;
  const ffmpeg = isSnapshotMode ? null : spawn('ffmpeg', [
    '-y', '-v', 'error',
    '-f', 'image2pipe',
    '-vcodec', 'mjpeg',
    '-framerate', String(fps),
    '-i', 'pipe:0',
    '-c:v', 'libx264',
    '-preset', preset || 'veryfast',
    '-crf', '18',
    '-pix_fmt', 'yuv420p',
    outputMp4,
  ], { stdio: ['pipe', 'ignore', 'pipe'] });

  let ffErr = '';
  if (ffmpeg) {
    ffmpeg.stderr.on('data', d => { ffErr += d.toString(); });
  }

  let ws;
  try {
    const wsUrl = await waitForDevTools(port);
    ws = new WebSocket(wsUrl);
    await new Promise((resolve, reject) => {
      ws.addEventListener('open', resolve);
      ws.addEventListener('error', reject);
    });

    let msgId = 0;
    const pending = new Map();
    const eventWaiters = new Map();
    ws.addEventListener('message', ev => {
      const msg = JSON.parse(ev.data);
      if (msg.id && pending.has(msg.id)) {
        const { resolve, reject } = pending.get(msg.id);
        pending.delete(msg.id);
        if (msg.error) reject(new Error(msg.error.message || JSON.stringify(msg.error)));
        else resolve(msg.result);
      } else if (msg.method && eventWaiters.has(msg.method)) {
        const list = eventWaiters.get(msg.method);
        eventWaiters.delete(msg.method);
        list.forEach(fn => fn(msg.params));
      }
    });

    function send(method, params = {}) {
      const id = ++msgId;
      return new Promise((resolve, reject) => {
        pending.set(id, { resolve, reject });
        ws.send(JSON.stringify({ id, method, params }));
      });
    }

    function waitEvent(method, timeoutMs = 15000) {
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error(`Timeout waiting for ${method}`)), timeoutMs);
        const list = eventWaiters.get(method) || [];
        list.push(p => { clearTimeout(timer); resolve(p); });
        eventWaiters.set(method, list);
      });
    }

    await send('Page.enable');
    await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', {
      width,
      height,
      deviceScaleFactor: 1,
      mobile: false,
    });

    const loadP = waitEvent('Page.loadEventFired');
    await send('Page.navigate', { url: pathToFileURL(htmlPath).href });
    await loadP;
    await sleep(80);

    if (isSnapshotMode) {
      fs.mkdirSync(snapshotDir, { recursive: true });
      for (let i = 0; i < snapshotTimes.length; i++) {
        const t = Number(snapshotTimes[i]);
        await send('Runtime.evaluate', {
          expression: `window.__setTime(${t.toFixed(4)}, ${duration.toFixed(4)})`,
          awaitPromise: false,
        });
        const shot = await send('Page.captureScreenshot', {
          format: 'jpeg',
          quality: 92,
        });
        const outFile = path.join(snapshotDir, `snap_${String(i).padStart(2, '0')}.jpg`);
        fs.writeFileSync(outFile, Buffer.from(shot.data, 'base64'));
      }
    } else {
      const totalFrames = Math.max(1, Math.round(duration * fps));
      let lastBuf = null;

      for (let i = 0; i < totalFrames; i++) {
        const t = i / fps;
        if (lastBuf !== null && !isInsideActive(t)) {
          if (!ffmpeg.stdin.write(lastBuf)) {
            await new Promise(r => ffmpeg.stdin.once('drain', r));
          }
          continue;
        }
        await send('Runtime.evaluate', {
          expression: `window.__setTime(${t.toFixed(4)}, ${duration.toFixed(4)})`,
          awaitPromise: false,
        });
        const shot = await send('Page.captureScreenshot', {
          format: 'jpeg',
          quality: 94,
        });
        const buf = Buffer.from(shot.data, 'base64');
        lastBuf = buf;
        if (!ffmpeg.stdin.write(buf)) {
          await new Promise(r => ffmpeg.stdin.once('drain', r));
        }
      }

      ffmpeg.stdin.end();
      const rc = await new Promise(resolve => ffmpeg.on('close', resolve));
      if (rc !== 0) {
        throw new Error(`FFmpeg failed (code ${rc}): ${ffErr}`);
      }
    }
  } finally {
    try { if (ws) ws.close(); } catch (_) {}
    try { chrome.kill(); } catch (_) {}
    try { fs.rmSync(userDataDir, { recursive: true, force: true }); } catch (_) {}
  }
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
"""


def find_headless_browser() -> Optional[str]:
    """Return path to a local Chromium/Chrome/Edge executable if available."""
    for candidate in _BROWSER_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    for name in ("chrome", "google-chrome", "chromium", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def can_render_html_canvas() -> bool:
    """Return True when both Node.js and a local headless Chromium browser are available."""
    return bool(shutil.which("node") and find_headless_browser())


def render_html_to_mp4(
    html_path: Path,
    output_mp4: Path,
    duration: float,
    *,
    width: int = 1080,
    height: int = 1920,
    fps: int = 25,
    active_windows: Optional[List[Tuple[float, float]]] = None,
    preset: str = "veryfast",
) -> Path:
    """Render a deterministic HTML5/SVG page (`window.__setTime(t, dur)`) into an MP4."""
    browser = find_headless_browser()
    node = shutil.which("node")
    if not browser or not node:
        raise RuntimeError("Headless Chrome/Edge and Node.js are required for HTML5/SVG rendering.")

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
        tf.write(_CDP_DRIVER_JS)
        driver_path = Path(tf.name)

    try:
        cfg = {
            "browserPath": browser,
            "htmlPath": str(Path(html_path).resolve()),
            "width": width,
            "height": height,
            "fps": fps,
            "duration": duration,
            "activeWindows": active_windows or [],
            "outputMp4": str(Path(output_mp4).resolve()),
            "preset": preset,
        }
        proc = subprocess.run(
            [node, str(driver_path), json.dumps(cfg)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"HTML5/SVG CDP renderer failed (code {proc.returncode}): {proc.stderr or proc.stdout}"
            )
    finally:
        driver_path.unlink(missing_ok=True)

    return output_mp4


def capture_html_snapshots(
    html_path: Path,
    timestamps: List[float],
    duration: float,
    output_dir: Path,
    *,
    width: int = 1080,
    height: int = 1920,
) -> List[Path]:
    """Capture deterministic 1-frame JPEG snapshots at `timestamps` via Headless Chrome CDP."""
    browser = find_headless_browser()
    node = shutil.which("node")
    if not browser or not node:
        raise RuntimeError("Headless Chrome/Edge and Node.js are required for HTML5/SVG snapshots.")

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
        tf.write(_CDP_DRIVER_JS)
        driver_path = Path(tf.name)

    try:
        cfg = {
            "browserPath": browser,
            "htmlPath": str(Path(html_path).resolve()),
            "width": width,
            "height": height,
            "fps": 25,
            "duration": duration,
            "snapshotTimes": [float(t) for t in timestamps],
            "snapshotDir": str(out_dir.resolve()),
        }
        proc = subprocess.run(
            [node, str(driver_path), json.dumps(cfg)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"HTML5/SVG CDP snapshot failed (code {proc.returncode}): {proc.stderr or proc.stdout}"
            )
    finally:
        driver_path.unlink(missing_ok=True)

    return [out_dir / f"snap_{i:02d}.jpg" for i in range(len(timestamps))]
