import tkinter as tk
from tkinter import ttk,messagebox
import os,json,subprocess,shutil,re,shlex,queue,threading,sys,struct
from pathlib import Path
from urllib.parse import urlencode
from plexapi.server import PlexServer
import keyring,updater
VERSION='0.6.1'
FEED='https://raw.githubusercontent.com/brandondh-11/plex-home-control-updates/main/latest.json'
ROOT=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'PlexHomeControl'
ROOT.mkdir(parents=True,exist_ok=True)
CONFIG=ROOT/'settings.json'
try: cfg=json.loads(CONFIG.read_text())
except Exception: cfg={}
app=tk.Tk(); app.title('Plex Home Control '+VERSION); app.geometry('940x850'); app.minsize(880,760); app.configure(bg='#101722')
style=ttk.Style(app); style.theme_use('clam')
app.option_add('*Font',('Segoe UI',11))
style.configure('.',font=('Segoe UI',11),background='#101722',foreground='#edf2fa')
images=[]
def rounded(color):
 im=tk.PhotoImage(width=28,height=28)
 for y in range(28):
  dy=max(0,9-y,y-18); inset=int(9-(81-dy*dy)**.5+.5) if dy else 0
  im.put(color,to=(inset,y,28-inset,y+1))
 images.append(im); return im
for name,colors in [('TButton',('#26374b','#354d67','#1c2b3d','#526b88')),('Accent.TButton',('#087f9b','#099ab5','#08677e','#31b6d0'))]:
 normal,hover,pressed,focus=map(rounded,colors)
 element='Modern.'+name
 style.element_create(element,'image',normal,('pressed',pressed),('active',hover),('focus',focus),border=10,sticky='nsew')
 style.layout(name,[(element,{'sticky':'nsew','children':[('Button.padding',{'sticky':'nsew','children':[('Button.label',{'sticky':'nsew'})]})]})])
 style.configure(name,font=('Segoe UI Semibold',10),foreground='white',padding=(12,9))
style.configure('TEntry',fieldbackground='#202c3b',foreground='white',insertcolor='white',padding=8)
style.configure('TCombobox',fieldbackground='#202c3b',foreground='white',padding=7)
style.map('TCombobox',fieldbackground=[('readonly','#202c3b')],foreground=[('readonly','white')])
style.configure('Section.TLabel',foreground='#79d7e8',font=('Segoe UI Semibold',12))
style.configure('Muted.TLabel',foreground='#a5b4c7',font=('Segoe UI',10))
frame=ttk.Frame(app,padding=(24,16)); frame.pack(fill='both',expand=True)
server=None; results=[]
url=tk.StringVar(value=cfg.get('url','http://127.0.0.1:32400')); token=tk.StringVar()
status=tk.StringVar(value='Connect to your Plex server to begin.')
rooms={r:tk.StringVar(value=cfg.get('adb_rooms',{}).get(r,'')) for r in ['Living room','Bedroom']}
room=tk.StringVar(value='Living room'); query=tk.StringVar()
def task(fn):
 try:
  status.set('Working…'); app.update_idletasks(); fn()
 except Exception as e:
  msg=str(e)
  try: secret=token.get() or keyring.get_password('PlexHomeControl',url.get().strip())
  except Exception: secret=token.get()
  status.set(msg.replace(secret,'[redacted]') if secret else msg)
def connect():
 global server
 u=url.get().strip(); t=token.get().strip() or keyring.get_password('PlexHomeControl',u)
 if not t: raise ValueError('Enter your Plex token locally.')
 s=PlexServer(u,t,timeout=10); keyring.set_password('PlexHomeControl',u,t); server=s
 token.set(''); status.set('Connected to '+s.friendlyName)
def save():
 cfg.update({'url':url.get(),'adb_rooms':{r:v.get() for r,v in rooms.items()}})
 CONFIG.write_text(json.dumps(cfg,indent=2)); status.set('Room assignments saved.')
def adb(*args):
 exe=Path(__file__).parent/'platform-tools'/'adb.exe'; exe=str(exe) if exe.exists() else shutil.which('adb')
 if not exe: raise ValueError('Install Android platform-tools beside this app or add adb to PATH.')
 p=subprocess.run([exe,*args],capture_output=True,text=True,timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 out=(p.stdout+' '+p.stderr).strip()
 if p.returncode or any(x in out.lower() for x in ('failed','unable to','error:','unauthorized','offline','cannot connect')): raise RuntimeError(out or 'ADB failed')
 return out
def address(value):
 value=value.strip()
 if not re.fullmatch(r'[0-9.]+:[0-9]+',value): raise ValueError('Enter device IPv4 address and debugging port.')
 return value
def pair():
 target=address(pair_addr.get()); code=pair_code.get().strip()
 if not re.fullmatch(r'[0-9]{6}',code): raise ValueError('Enter the six-digit pairing code.')
 out=adb('pair',target,code); pair_code.set(''); status.set(out)
def search():
 global results
 if server is None: raise ValueError('Connect first.')
 q=query.get().strip()
 if not q: raise ValueError('Enter a title.')
 results=[x for x in server.library.search(title=q) if x.type in ('movie','show','episode')]
 listing.delete(0,'end')
 for x in results: listing.insert('end',f'{x.title} ({getattr(x,"year",None) or x.type})')
 status.set(f'{len(results)} results. Select a title.')
def command(action):
 target=address(rooms[room.get()].get()); adb('connect',target); adb('-s',target,'get-state')
 if action in ('play','open'):
  link='plezy://open'
  if action=='play':
   if server is None: raise ValueError('Connect to Plex first.')
   sel=listing.curselection()
   if not sel: raise ValueError('Select a title first.')
   media=results[sel[0]]
   link='plezy://play?'+urlencode({'server':server.machineIdentifier,'id':media.ratingKey,**({'mode':'next'} if media.type=='show' else {})})
  out=adb('-s',target,'shell','am start -W -a android.intent.action.VIEW -d '+shlex.quote(link)+' -p com.edde746.plezy')
  if 'error' in out.lower(): raise RuntimeError(out)
 elif action=='test': out='Device connected: '+target
 else:
  adb('-s',target,'shell','input','keyevent',{'pause':'KEYCODE_MEDIA_PAUSE','resume':'KEYCODE_MEDIA_PLAY','stop':'KEYCODE_MEDIA_STOP'}[action]); out='Media key sent.'
 status.set(action.title()+': '+out+' — verify on TV.')
def icon_file():
 p=ROOT/'PlexHomeControl.ico'; n=64; pixels=bytearray()
 for y in reversed(range(n)):
  for x in range(n):
   inside= max(abs(x-31.5)-22,0)**2+max(abs(y-31.5)-22,0)**2<=81
   screen=10<=x<=53 and 12<=y<=44
   play=24<=x<=42 and abs(y-28)<= (42-x)*.72
   stand=(29<=x<=34 and 45<=y<=51) or (21<=x<=42 and 51<=y<=54)
   rgb=(255,255,255) if play else (33,190,207) if screen or stand else (20,32,49)
   pixels.extend((*rgb[::-1],255 if inside else 0))
 mask=bytes(n*((n+31)//32)*4)
 dib=struct.pack('<IIIHHIIIIII',40,n,n*2,1,32,0,len(pixels),0,0,0,0)+pixels+mask
 p.write_bytes(struct.pack('<HHHBBBBHHII',0,1,1,n,n,0,0,1,32,len(dib),22)+dib)
 return p
def shortcut():
 if os.name!='nt': raise ValueError('Windows only.')
 icon=icon_file(); exe=Path(sys.executable).with_name('pythonw.exe')
 if not exe.exists(): raise ValueError('pythonw.exe not found.')
 env=dict(os.environ,PHC_EXE=str(exe),PHC_APP=str(Path(__file__).resolve()),PHC_ICON=str(icon))
 ps="$w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Plex Home Control.lnk')); $s.TargetPath=$env:PHC_EXE; $s.Arguments=[char]34+$env:PHC_APP+[char]34; $s.WorkingDirectory=Split-Path $env:PHC_APP; $s.IconLocation=$env:PHC_ICON+',0'; $s.Save()"
 subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',ps],env=env,check=True,timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 status.set('Desktop shortcut created.')
try: app.iconbitmap(str(icon_file()))
except Exception: pass
ttk.Label(frame,text='Plex Home Control',font=('Segoe UI Semibold',28)).pack(anchor='w')
ttk.Label(frame,text='PLEX MEDIA SERVER  /  PLEZY PLAYBACK',style='Muted.TLabel').pack(anchor='w',pady=(0,12))
setup=ttk.Frame(frame); setup.pack(fill='x'); setup.columnconfigure(0,weight=1); setup.columnconfigure(1,weight=1)
left=ttk.Frame(setup,padding=(0,0,12,0)); left.grid(row=0,column=0,sticky='nsew')
right=ttk.Frame(setup,padding=(12,0,0,0)); right.grid(row=0,column=1,sticky='nsew')
ttk.Label(left,text='01  Media server',style='Section.TLabel').pack(anchor='w')
for label,var,secret in [('Server address',url,False),('Plex token · Windows credential vault',token,True)]:
 ttk.Label(left,text=label,style='Muted.TLabel').pack(anchor='w',pady=(6,2)); ttk.Entry(left,textvariable=var,show='*' if secret else '').pack(fill='x')
ttk.Button(left,text='Connect to Plex',style='Accent.TButton',command=lambda:task(connect)).pack(anchor='w',pady=8)
ttk.Label(right,text='02  Room devices',style='Section.TLabel').pack(anchor='w')
for r,v in rooms.items():
 ttk.Label(right,text=r+(' · Shield Pro' if r=='Living room' else ' · Google TV Streamer'),style='Muted.TLabel').pack(anchor='w',pady=(6,2)); ttk.Entry(right,textvariable=v).pack(fill='x')
ttk.Button(right,text='Save rooms',command=save).pack(anchor='w',pady=8)
pair_addr=tk.StringVar(); pair_code=tk.StringVar()
ttk.Label(frame,text='Wireless pairing · IP:pairing port and six-digit code',style='Muted.TLabel').pack(anchor='w')
pr=ttk.Frame(frame); pr.pack(fill='x'); ttk.Entry(pr,textvariable=pair_addr).pack(side='left',fill='x',expand=True); ttk.Entry(pr,textvariable=pair_code,width=10,show='*').pack(side='left',padx=6); ttk.Button(pr,text='Pair device',command=lambda:task(pair)).pack(side='left')
ttk.Separator(frame).pack(fill='x',pady=14)
ttk.Label(frame,text='03  Find something to watch',style='Section.TLabel').pack(anchor='w')
row=ttk.Frame(frame); row.pack(fill='x',pady=8); entry=ttk.Entry(row,textvariable=query); entry.pack(side='left',fill='x',expand=True); entry.bind('<Return>',lambda e:task(search)); ttk.Button(row,text='Search library',style='Accent.TButton',command=lambda:task(search)).pack(side='left',padx=8)
listing=tk.Listbox(frame,height=5,bg='#202c3b',fg='#e6edf7',selectbackground='#087f9b',font=('Segoe UI',11),highlightthickness=0,bd=0,exportselection=False); listing.pack(fill='both',expand=True)
ttk.Label(frame,text='04  Playback controls',style='Section.TLabel').pack(anchor='w',pady=(12,0))
row=ttk.Frame(frame); row.pack(fill='x',pady=8); ttk.Combobox(row,textvariable=room,values=list(rooms),state='readonly',width=15).pack(side='left',padx=(0,8))
for a in ['play','pause','resume','stop','open','test']: ttk.Button(row,text={'open':'Open Plezy','test':'Test device'}.get(a,a.title()),style='Accent.TButton' if a=='play' else 'TButton',command=lambda a=a:task(lambda:command(a))).pack(side='left',padx=2)
ttk.Label(frame,textvariable=status,wraplength=730,style='Muted.TLabel').pack(anchor='w')
events=queue.Queue(); checking=False
def check_updates(automatic=False):
 global checking
 if checking:return
 checking=True
 def worker():
  try: events.put(('checked',updater.check(FEED,VERSION),automatic))
  except Exception as e: events.put(('error',str(e),automatic))
 threading.Thread(target=worker,daemon=True).start()
def poll():
 global checking
 try:
  while True:
   kind,value,automatic=events.get_nowait(); checking=False
   if kind=='error':
    status.set('Update failed: '+value)
    if not automatic: messagebox.showerror('Update failed',value)
   elif kind=='checked':
    if not value:
     if not automatic: messagebox.showinfo('Updates','You are up to date.')
    elif messagebox.askyesno('Update available','Version '+value['version']+' is available.\n\n'+value.get('notes','')+'\n\nUpdate now? Choose No to update later.'):
     checking=True
     def download(m=value):
      try: events.put(('ready',updater.stage(m,Path(__file__).resolve()),False))
      except Exception as e: events.put(('error',str(e),False))
     threading.Thread(target=download,daemon=True).start()
   elif kind=='ready':
    subprocess.Popen([sys.executable,str(Path(__file__).with_name('updater.py')),value,str(Path(__file__).resolve()),str(os.getpid())]); app.destroy(); return
 except queue.Empty: pass
 except Exception as e: messagebox.showerror('Update failed',str(e))
 app.after(200,poll)
bar=ttk.Frame(frame); bar.pack(fill='x',pady=8)
ttk.Button(bar,text='Version '+VERSION,command=check_updates).pack(side='left')
ttk.Button(bar,text='Check for updates',command=check_updates).pack(side='left',padx=6)
ttk.Button(bar,text='Create desktop shortcut',command=lambda:task(shortcut)).pack(side='right')
app.after(200,poll); app.after(1200,lambda:check_updates(True))
app.mainloop()
