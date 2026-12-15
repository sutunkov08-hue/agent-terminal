#!/usr/bin/env python3
"""Builds site/download.html: a self-contained page that packs the agent
into a ZIP entirely in the browser (no server, no GitHub)."""
import base64
import html
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent

FILES = [
    "agent.py",
    "tools.py",
    "ui.py",
    "desktop/app.py",
    "desktop/ui.html",
    "requirements.txt",
    "README.md",
    "install.sh",
    "Запустить (Windows).bat",
    "Запустить (Linux и Mac).sh",
    "Открыть Аврору (Windows).bat",
    "Открыть Аврору (Linux и Mac).sh",
]


def load(name: str) -> str:
    data = (ROOT / name).read_bytes()
    if name.endswith(".bat"):
        text = data.decode("utf-8").replace("\r\n", "\n").replace("\n", "\r\n")
        data = text.encode("utf-8")
    return base64.b64encode(data).decode("ascii")


payload = "\n".join(
    f'<script type="text/plain" data-name="{html.escape(name)}">{load(name)}</script>'
    for name in FILES
)

JS_HELPERS = r"""
const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
    t[i] = c >>> 0;
  }
  return t;
})();

function crc32(u8) {
  let c = 0xFFFFFFFF;
  for (let i = 0; i < u8.length; i++) c = CRC_TABLE[(c ^ u8[i]) & 0xFF] ^ (c >>> 8);
  return (c ^ 0xFFFFFFFF) >>> 0;
}

function dosDateTime() {
  const d = new Date();
  const dosTime = (d.getHours() << 11) | (d.getMinutes() << 5) | (d.getSeconds() >> 1);
  const dosDate = ((d.getFullYear() - 1980) << 9) | ((d.getMonth() + 1) << 5) | d.getDate();
  return [dosTime, dosDate];
}

function buildZip(files) {
  const enc = new TextEncoder();
  const [dosTime, dosDate] = dosDateTime();
  const chunks = [];
  const central = [];
  let offset = 0;
  for (const f of files) {
    const nameU8 = enc.encode(f.name);
    const crc = crc32(f.u8);
    const size = f.u8.length;
    const local = new Uint8Array(30 + nameU8.length);
    const lv = new DataView(local.buffer);
    lv.setUint32(0, 0x04034b50, true);
    lv.setUint16(4, 20, true);
    lv.setUint16(6, 0x0800, true);
    lv.setUint16(8, 0, true);
    lv.setUint16(10, dosTime, true);
    lv.setUint16(12, dosDate, true);
    lv.setUint32(14, crc, true);
    lv.setUint32(18, size, true);
    lv.setUint32(22, size, true);
    lv.setUint16(26, nameU8.length, true);
    lv.setUint16(28, 0, true);
    local.set(nameU8, 30);
    chunks.push(local, f.u8);
    const cen = new Uint8Array(46 + nameU8.length);
    const cv = new DataView(cen.buffer);
    cv.setUint32(0, 0x02014b50, true);
    cv.setUint16(4, 20, true);
    cv.setUint16(6, 20, true);
    cv.setUint16(8, 0x0800, true);
    cv.setUint16(10, 0, true);
    cv.setUint16(12, dosTime, true);
    cv.setUint16(14, dosDate, true);
    cv.setUint32(16, crc, true);
    cv.setUint32(20, size, true);
    cv.setUint32(24, size, true);
    cv.setUint16(28, nameU8.length, true);
    cv.setUint32(42, offset, true);
    cen.set(nameU8, 46);
    central.push(cen);
    offset += local.length + size;
  }
  const centralSize = central.reduce((a, c) => a + c.length, 0);
  const eocd = new Uint8Array(22);
  const ev = new DataView(eocd.buffer);
  ev.setUint32(0, 0x06054b50, true);
  ev.setUint16(8, files.length, true);
  ev.setUint16(10, files.length, true);
  ev.setUint32(12, centralSize, true);
  ev.setUint32(16, offset, true);
  return new Blob([...chunks, ...central, eocd], { type: "application/zip" });
}

function b64ToU8(b64) {
  const bin = atob(b64);
  const u8 = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  return u8;
}

function collectFiles() {
  const nodes = document.querySelectorAll('script[type="text/plain"][data-name]');
  const files = [];
  for (const node of nodes) {
    files.push({ name: node.dataset.name, u8: b64ToU8(node.textContent.trim()) });
  }
  return files;
}

function downloadZip() {
  const btn = document.getElementById("dl-btn");
  const status = document.getElementById("dl-status");
  try {
    const blob = buildZip(collectFiles());
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "ai-agent.zip";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    status.textContent = "Готово! Файл ai-agent.zip в загрузках — распакуй и запусти лаунчер.";
    status.className = "status ok";
  } catch (e) {
    status.textContent = "Ошибка: " + e.message;
    status.className = "status err";
  }
}
"""

PAGE = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Скачать ИИ-агента — бесплатно, без регистрации</title>
<meta name="description" content="Скачай бесплатного ИИ-агента одним файлом: видит экран, управляет мышью и клавиатурой. Работает локально, без GitHub и API-ключей.">
<style>
  :root {
    --bg: #0a0a0f; --card: #16161f; --border: #23232f; --text: #e8e8f0;
    --dim: #8a8a9a; --accent: #22d3ee; --accent2: #a78bfa; --green: #34d399;
    --mono: 'Consolas', 'JetBrains Mono', monospace;
  }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    background: var(--bg); color: var(--text);
    font-family: -apple-system, 'Segoe UI', Roboto, sans-serif;
    line-height: 1.6; min-height: 100vh;
    display: flex; align-items: center; justify-content: center; padding: 24px;
  }
  .glow { position: fixed; border-radius: 50%; filter: blur(130px); opacity: .16; pointer-events: none; }
  .g1 { width: 480px; height: 480px; background: var(--accent); top: -140px; left: -140px; }
  .g2 { width: 520px; height: 520px; background: var(--accent2); bottom: -200px; right: -160px; }
  .wrap { position: relative; max-width: 720px; width: 100%; }
  .card {
    background: var(--card); border: 1px solid var(--border); border-radius: 22px;
    padding: 46px 42px; box-shadow: 0 40px 100px rgba(0,0,0,.55);
  }
  .logo { display: flex; align-items: center; gap: 12px; margin-bottom: 30px; }
  .logo .star {
    width: 36px; height: 36px; border-radius: 10px; display: grid; place-items: center;
    background: linear-gradient(135deg, var(--accent), var(--accent2));
    color: #0a0a0f; font-size: 18px;
  }
  .logo .name {
    font-weight: 700; font-size: 19px;
    background: linear-gradient(90deg, var(--accent), var(--accent2));
    -webkit-background-clip: text; background-clip: text; color: transparent;
  }
  .tag {
    display: inline-flex; align-items: center; gap: 8px; margin-bottom: 20px;
    background: rgba(52,211,153,.08); border: 1px solid rgba(52,211,153,.3);
    color: var(--green); font-size: 13px; padding: 6px 14px; border-radius: 999px;
  }
  .tag .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--green); animation: pulse 1.6s infinite; }
  @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: .3; } }
  h1 { font-size: clamp(26px, 4vw, 38px); letter-spacing: -.5px; line-height: 1.2; }
  h1 .grad {
    background: linear-gradient(90deg, var(--accent), var(--accent2));
    -webkit-background-clip: text; background-clip: text; color: transparent;
  }
  .sub { color: var(--dim); margin: 16px 0 30px; font-size: 15.5px; }
  #dl-btn {
    width: 100%; padding: 18px; font-size: 17px; font-weight: 700; cursor: pointer;
    border: none; border-radius: 14px; color: #0a0a0f;
    background: linear-gradient(135deg, var(--accent), var(--accent2));
    transition: transform .15s, box-shadow .2s;
  }
  #dl-btn:hover { transform: translateY(-2px); box-shadow: 0 12px 36px rgba(34,211,238,.35); }
  #dl-btn:active { transform: translateY(0); }
  .status { margin-top: 14px; font-size: 14px; min-height: 22px; color: var(--dim); }
  .status.ok { color: var(--green); }
  .status.err { color: #f87171; }
  .files {
    margin-top: 26px; padding-top: 22px; border-top: 1px solid var(--border);
    font-family: var(--mono); font-size: 13px; color: var(--dim);
  }
  .files b { color: var(--text); font-size: 14px; }
  .files ul { list-style: none; margin-top: 10px; }
  .files li { padding: 2px 0; }
  .files li::before { content: "📄 "; }
  .steps { margin-top: 24px; color: var(--dim); font-size: 14px; }
  .steps b { color: var(--text); }
  .steps code {
    font-family: var(--mono); color: var(--accent); background: #0d0d14;
    padding: 1px 7px; border-radius: 6px; border: 1px solid var(--border); font-size: 12.5px;
  }
  .note { margin-top: 20px; font-size: 13px; color: #fbbf24; }
</style>
</head>
<body>
<div class="glow g1"></div>
<div class="glow g2"></div>
<div class="wrap">
  <div class="card">
    <div class="logo"><div class="star">✻</div><div class="name">ИИ-агент</div></div>
    <div class="tag"><span class="dot"></span> Прямая загрузка — без GitHub, без регистрации</div>
    <h1>Скачай агента <span class="grad">одним файлом</span></h1>
    <p class="sub">ZIP соберётся прямо у тебя в браузере — все файлы уже зашиты в эту страницу. Ничего не качается из интернета, работает даже офлайн.</p>

    <button id="dl-btn" onclick="downloadZip()">⬇ Скачать агента (ai-agent.zip)</button>
    <div id="dl-status" class="status"></div>

    <div class="files">
      <b>Внутри архива:</b>
      <ul id="file-list"></ul>
    </div>

    <div class="steps">
      <b>Что дальше:</b><br>
      1. Распакуй архив в папку<br>
      2. Windows: дважды кликни <code>Запустить (Windows).bat</code> ·
         Linux/macOS: <code>Запустить (Linux и Mac).sh</code><br>
      3. При первом запуске лаунчер сам скачает нейросеть (~8 ГБ, один раз)
    </div>
    <p class="note">⚠ Нужен ~8 ГБ ОЗУ и ~10 ГБ места на диске. Windows 10/11, Linux или macOS.</p>
  </div>
</div>

<script>PAYLOAD_JS_HELPERS_PLACEHOLDER</script>
<script>
  const list = document.getElementById("file-list");
  let total = 0;
  for (const node of document.querySelectorAll('script[type="text/plain"][data-name]')) {
    const li = document.createElement("li");
    const kb = Math.round(b64ToU8(node.textContent.trim()).length / 102.4) / 10;
    li.textContent = node.dataset.name + "  (" + kb + " КБ)";
    list.appendChild(li);
    total++;
  }
  document.getElementById("dl-btn").textContent = "⬇ Скачать агента (ai-agent.zip, " + total + " файлов)";
</script>
</body>
</html>
"""

payload_block = payload + f"\n<script>{JS_HELPERS}</script>"
page = PAGE.replace("<script>PAYLOAD_JS_HELPERS_PLACEHOLDER</script>", payload_block)

out = ROOT / "site" / "download.html"
out.parent.mkdir(exist_ok=True)
out.write_text(page, encoding="utf-8")
print(f"OK -> {out} ({out.stat().st_size // 1024} КБ)")
