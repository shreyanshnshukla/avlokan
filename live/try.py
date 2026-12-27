import json, time
from playwright.sync_api import sync_playwright
U = "https://shreyanshnshukla.github.io/avlokan/photo.html"
out = []
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    for w, h in ((1440, 1000), (390, 844)):
        q = b.new_page(viewport={"width": w, "height": h})
        q.on("pageerror", lambda e: out.append(["pageerror", str(e)[:300]]))
        q.on("console", lambda m: out.append([m.type, m.text[:300]]) if m.type in ("error", "warning") else None)
        q.goto(U)
        q.wait_for_selector("#samples img", state="attached", timeout=60000)
        for n in range(1, 7 if w > 1000 else 3):
            q.evaluate("window.lastCheck=null")
            t = time.time()
            q.click(f"#samples button:nth-child({n})")
            q.wait_for_function("window.lastCheck", timeout=300000)
            q.wait_for_timeout(800)
            out.append([w, n, q.evaluate("window.lastCheck.map(a=>a.name+' '+a.p.toFixed(3)).join(', ')"), round(time.time() - t, 1), q.evaluate("!document.querySelector('#where').hidden")])
            q.screenshot(path=f"/tmp/out/{w}_{n}.png", full_page=w < 1000)
    b.close()
open("/tmp/out/result.json", "w").write(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
