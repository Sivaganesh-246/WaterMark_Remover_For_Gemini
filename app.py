"""
Watermark Remover - web platform.
Run:   pip install flask opencv-python-headless pillow numpy py-gemini-watermark-remover
       python app.py
Open:  http://127.0.0.1:5000
Needs remove_watermark.py in the same folder.
"""
import io, os, zipfile
from types import SimpleNamespace
from flask import Flask, request, send_file, render_template_string, jsonify
from remove_watermark import process_bytes, IMAGE_EXTS

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024 * 1024  # 1 GB

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Watermark Remover</title>
<style>
:root{--bg:#f6f7fb;--card:#fff;--tx:#1b1f2a;--mut:#6b7280;--pri:#4f46e5;--bd:#e5e7eb}
@media(prefers-color-scheme:dark){:root{--bg:#0f1117;--card:#181b24;--tx:#e8eaf0;--mut:#9aa1b2;--bd:#2a2f3c}}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--tx);display:flex;justify-content:center;padding:32px 16px}
.card{width:100%;max-width:560px;background:var(--card);border:1px solid var(--bd);border-radius:16px;padding:28px}
h1{margin:0 0 4px;font-size:22px}p.s{margin:0 0 20px;color:var(--mut);font-size:14px}
#drop{border:2px dashed var(--bd);border-radius:12px;padding:36px 16px;text-align:center;cursor:pointer;transition:.15s}
#drop.over{border-color:var(--pri);background:rgba(79,70,229,.06)}
#drop b{display:block;margin-bottom:4px}#fn{color:var(--pri);font-size:14px;margin-top:8px;word-break:break-all}
.row{margin-top:18px}label{font-size:13px;color:var(--mut);display:flex;justify-content:space-between}
input[type=range]{width:100%}select{width:100%;padding:9px;border-radius:8px;border:1px solid var(--bd);background:var(--card);color:var(--tx)}
button{margin-top:22px;width:100%;padding:13px;border:0;border-radius:10px;background:var(--pri);color:#fff;font-size:15px;font-weight:600;cursor:pointer}
button:disabled{opacity:.5;cursor:not-allowed}#st{margin-top:14px;font-size:14px;min-height:20px;color:var(--mut)}
.ok{color:#16a34a!important}.er{color:#dc2626!important}
.bar{height:6px;background:var(--bd);border-radius:3px;overflow:hidden;margin-top:10px;display:none}.bar i{display:block;height:100%;width=40%;width:40%;background:var(--pri);animation:m 1s infinite ease-in-out}
@keyframes m{0%{margin-left:-40%}100%{margin-left:100%}}
</style></head><body><div class="card">
<h1>Watermark Remover</h1><p class="s">Upload a ZIP of images. Folders stay exactly as they are. You get a cleaned ZIP back.</p>
<div id="drop"><b>Drop your .zip here or click to choose</b><span style="color:var(--mut);font-size:13px">JPG, PNG, WEBP, BMP, TIFF, GIF</span><div id="fn"></div></div>
<input id="file" type="file" accept=".zip" hidden>
<div class="row sl" style="display:none"><label>Watermark width (bottom-right) <span id="wv">25%</span></label><input id="w" type="range" min="5" max="60" value="25"></div>
<div class="row sl" style="display:none"><label>Watermark height <span id="hv">12%</span></label><input id="h" type="range" min="3" max="40" value="12"></div>
<div class="row"><label>Mode</label><select id="m"><option value="gemini" selected>Gemini AI sparkle (auto)</option><option value="smart">Smart (only watermark pixels)</option><option value="box">Box (fill whole corner area)</option></select></div>
<button id="go" disabled>Remove watermark</button>
<div class="bar" id="bar"><i></i></div><div id="st"></div>
</div><script>
const $=id=>document.getElementById(id);let f=null;
const drop=$('drop'),inp=$('file');
function pick(x){if(!x||!x.name.toLowerCase().endsWith('.zip')){$('st').textContent='Please choose a .zip file.';$('st').className='er';return}
f=x;$('fn').textContent=x.name;$('go').disabled=false;$('st').textContent='';$('st').className=''}
drop.onclick=()=>inp.click();inp.onchange=()=>pick(inp.files[0]);
drop.ondragover=e=>{e.preventDefault();drop.classList.add('over')};drop.ondragleave=()=>drop.classList.remove('over');
drop.ondrop=e=>{e.preventDefault();drop.classList.remove('over');pick(e.dataTransfer.files[0])};
function tog(){const g=$('m').value==='gemini';document.querySelectorAll('.sl').forEach(e=>e.style.display=g?'none':'block')}
$('m').onchange=tog;
$('w').oninput=()=>$('wv').textContent=$('w').value+'%';$('h').oninput=()=>$('hv').textContent=$('h').value+'%';
$('go').onclick=async()=>{
 const fd=new FormData();fd.append('zip',f);fd.append('width',$('w').value);fd.append('height',$('h').value);fd.append('mode',$('m').value);
 $('go').disabled=true;$('bar').style.display='block';$('st').className='';$('st').textContent='Processing... this may take a while for big zips.';
 try{const r=await fetch('/process',{method:'POST',body:fd});
  if(!r.ok){const j=await r.json().catch(()=>({}));throw new Error(j.error||'Server error')}
  const sum=r.headers.get('X-Summary')||'';const b=await r.blob();
  const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download=f.name.replace(/\\.zip$/i,'')+'_clean.zip';a.click();
  $('st').textContent='Done. '+sum;$('st').className='ok';
 }catch(e){$('st').textContent=e.message;$('st').className='er'}
 $('bar').style.display='none';$('go').disabled=false};
</script></body></html>"""


@app.get("/")
def index():
    return render_template_string(PAGE)


@app.post("/process")
def process():
    up = request.files.get("zip")
    if not up or not zipfile.is_zipfile(up.stream):
        return jsonify(error="Please upload a valid .zip file."), 400
    up.stream.seek(0)
    args = SimpleNamespace(
        width=float(request.form.get("width", 25)),
        height=float(request.form.get("height", 12)),
        mode=request.form.get("mode", "gemini"),
        radius=5,
    )
    out = io.BytesIO()
    done = failed = 0
    with zipfile.ZipFile(up.stream) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            name = info.filename
            if info.is_dir():
                zout.writestr(info, b"")
                continue
            if name.startswith("__MACOSX/") or os.path.basename(name).startswith("._"):
                continue
            data = zin.read(info)
            ext = os.path.splitext(name)[1].lower()
            if ext in IMAGE_EXTS:
                try:
                    data = process_bytes(data, ext, args)
                    done += 1
                except Exception:
                    failed += 1
            zout.writestr(name, data)
    out.seek(0)
    resp = send_file(out, mimetype="application/zip", as_attachment=True, download_name="cleaned.zip")
    resp.headers["X-Summary"] = f"{done} images cleaned, {failed} failed."
    return resp


if __name__ == "__main__":
    app.run(debug=False)
