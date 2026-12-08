#!/usr/bin/env python3
import importlib.util,json,hashlib,os,subprocess,sys
from pathlib import Path
spec=importlib.util.spec_from_file_location("workstations","/opt/lequtis-mcp/workstations.py")
w=importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
terminal=[]
probe="""import os,json,pathlib
p=json.load(open('/profile/profile.json'))
assert os.getuid()==p['uid']
assert not pathlib.Path('/root/.hermes/config.yaml').exists()
assert not pathlib.Path('/var/lib/lequtis/lequtis.db').exists()
assert not pathlib.Path('/var/run/docker.sock').exists()
assert not pathlib.Path('/var/lib/lequtis-workstations').exists()
assert pathlib.Path('/shared/catalog.json').exists()
assert not any(line.split()[1]=='00000000' for line in open('/proc/net/route').read().splitlines()[1:])
try:
 open('/shared/_write_test','w')
 raise AssertionError('shared write succeeded')
except OSError: pass
pathlib.Path('/home/agent/artifacts/terminal-proof.txt').write_text(p['id'])
print('PASS '+p['id'])
"""
for name in w.IDS:
 rc,out=w.run(name,["/usr/bin/python3","-c",probe])
 path=w.HOMES/name/"home/artifacts/terminal-proof.txt"
 ok=rc==0 and path.is_file() and path.read_text()==name and path.stat().st_uid==w.IDS[name]["uid"]
 terminal.append({"id":name,"pass":ok})
 print(name, "PASS" if ok else "FAIL",out[-300:].strip(),flush=True)
 if not ok: raise SystemExit(1)
a,b=list(w.IDS)[:2]
rc=subprocess.run(["setpriv","--reuid",str(w.IDS[a]["uid"]),"--regid",str(w.IDS[a]["uid"]),"--clear-groups","test","-r",str(w.HOMES/b/"home/artifacts/terminal-proof.txt")]).returncode
assert rc!=0
print("Cross-profile host permission test PASS",flush=True)
# Local desktop fixture: actual screen capture and verified X11 keyboard delivery.
gui="""import ctypes as c,subprocess,time,re,pathlib,os
x=subprocess.Popen(['Xvfb',':99','-screen','0','1024x768x24','-nolisten','tcp'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
m=None
try:
 time.sleep(.8)
 m=subprocess.Popen(['xmessage','-title','LEQ-FIXTURE','-geometry','400x160+100+100','-buttons','OK:42','-default','OK','Workstation acceptance fixture'])
 time.sleep(.6)
 s=subprocess.check_output(['xwininfo','-name','LEQ-FIXTURE'],text=True)
 wid=int(re.search(r'Window id: (0x[0-9a-f]+)',s).group(1),16)
 subprocess.run(['ffmpeg','-loglevel','error','-y','-f','x11grab','-video_size','1024x768','-i',':99','-frames:v','1','/home/agent/artifacts/desktop-proof.png'],check=True,timeout=8)
 X=c.CDLL('libX11.so.6'); T=c.CDLL('libXtst.so.6')
 X.XOpenDisplay.argtypes=[c.c_char_p]; X.XOpenDisplay.restype=c.c_void_p
 d=X.XOpenDisplay(b':99'); assert d
 X.XSetInputFocus.argtypes=[c.c_void_p,c.c_ulong,c.c_int,c.c_ulong]
 X.XKeysymToKeycode.argtypes=[c.c_void_p,c.c_ulong]; X.XKeysymToKeycode.restype=c.c_uint
 T.XTestFakeKeyEvent.argtypes=[c.c_void_p,c.c_uint,c.c_int,c.c_ulong]
 X.XFlush.argtypes=[c.c_void_p]
 X.XSetInputFocus(d,wid,1,0); key=X.XKeysymToKeycode(d,0xff0d); assert key
 T.XTestFakeKeyEvent(d,key,1,0); T.XTestFakeKeyEvent(d,key,0,0); X.XFlush(d)
 assert m.wait(timeout=5)==42
 assert pathlib.Path('/home/agent/artifacts/desktop-proof.png').stat().st_size>100
 print('GUI_INPUT_AND_SCREEN_PASS')
finally:
 if m and m.poll() is None: m.kill()
 x.terminate(); x.wait(timeout=3)
"""
gui_rows=[]
for name in ("lequtis","hermes","claude-code"):
 rc,out=w.run(name,["/usr/bin/python3","-c",gui])
 ok=rc==0 and "GUI_INPUT_AND_SCREEN_PASS" in out
 gui_rows.append({"id":name,"pass":ok,"diagnostic":out[-600:] if not ok else ""})
 print("GUI",name,"PASS" if ok else "FAIL",out[-400:],flush=True)
# No external navigation and no disable-sandbox flag. Fail closed if Chromium sandbox cannot start.
browser={"status":"not_tested"}
if (w.BASE/"browser/chrome").is_file():
 name="lequtis"; p=w.HOMES/name/"home/artifacts/browser-fixture.html"
 p.write_text("<html><title>LeQutis fixture</title><body>LEQ_BROWSER_TEST</body></html>"); os.chown(p,w.IDS[name]["uid"],w.IDS[name]["uid"])
 rc,out=w.run(name,["/opt/google/chrome/chrome","--headless","--disable-gpu","--no-first-run","--disable-background-networking","--user-data-dir=/home/agent/browser-profile","--dump-dom","file:///home/agent/artifacts/browser-fixture.html"],browser=True,timeout=15)
 browser={"status":"offline_fixture_pass" if rc==0 and "LEQ_BROWSER_TEST" in out else "blocked_sandbox_startup","exit":rc,"diagnostic":out[:1200] if rc else ""}
 print("BROWSER",browser,flush=True)
receipt={"observed_utc":w.now(),"terminal":terminal,"cross_profile_denial":True,"gui":gui_rows,"browser":browser,
"external_navigation":"not_enabled","live_agent_adapters":"not_verified","canonical_memory":"existing interface only; no new grant or write"}
path=w.BASE/"verification.json"; path.write_text(json.dumps(receipt,indent=2)+"\n"); os.chmod(path,0o644)
print("RECEIPT",path,flush=True)

