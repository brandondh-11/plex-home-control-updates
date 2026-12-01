import tkinter as tk
from tkinter import ttk,messagebox
import os,json,subprocess,shutil,re,shlex,queue,threading,sys,struct,datetime
from pathlib import Path
from urllib.parse import urlencode
from plexapi.server import PlexServer
import keyring,updater
VERSION='0.6.4'
FEED='https://raw.githubusercontent.com/brandondh-11/plex-home-control-updates/main/latest.json'
ROOT=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'PlexHomeControl'
ROOT.mkdir(parents=True,exist_ok=True)
CONFIG=ROOT/'settings.json'
try: cfg=json.loads(CONFIG.read_text())
except Exception: cfg={}
if os.name=='nt':
 try:
  import ctypes
  ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('PlexHomeControl.Windows')
  ctypes.windll.shcore.SetProcessDpiAwareness(1)
 except Exception: pass
app=tk.Tk(); app.title('Plex Home Control '+VERSION); app.geometry('980x850'); app.minsize(760,650); app.configure(bg='#141218')
style=ttk.Style(app); style.theme_use('clam')
app.option_add('*Font',('Segoe UI',11))
style.configure('.',font=('Segoe UI',11),background='#141218',foreground='#edf2fa')
for name,bg,hover,fg in [('TButton','#36303f','#494153','white'),('Accent.TButton','#d0bcff','#e1d3ff','#352451')]:
 style.configure(name,font=('Segoe UI',11,'bold'),foreground=fg,background=bg,padding=(12,9),anchor='center',relief='flat',borderwidth=1)
 style.map(name,background=[('active',hover)],foreground=[('disabled','#8795a8')])
style.configure('TEntry',fieldbackground='#24212a',foreground='white',insertcolor='white',padding=8)
style.configure('TCombobox',fieldbackground='#24212a',foreground='white',padding=7)
style.map('TCombobox',fieldbackground=[('readonly','#24212a')],foreground=[('readonly','white')])
style.configure('Section.TLabel',foreground='#d0bcff',font=('Segoe UI Semibold',12))
style.configure('Muted.TLabel',foreground='#a5b4c7',font=('Segoe UI',10))
canvas=tk.Canvas(app,bg='#141218',highlightthickness=0); canvas.pack(side='left',fill='both',expand=True)
vs=ttk.Scrollbar(app,orient='vertical',command=canvas.yview); vs.pack(side='right',fill='y'); canvas.configure(yscrollcommand=vs.set)
frame=ttk.Frame(canvas,padding=(24,16)); win=canvas.create_window((0,0),window=frame,anchor='nw'); frame.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all'))); canvas.bind('<Configure>',lambda e:canvas.itemconfigure(win,width=e.width))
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
  msg=msg.replace(secret,'[redacted]') if secret else msg; status.set(msg); log_error(msg)
def connect():
 global server
 u=url.get().strip(); t=token.get().strip() or keyring.get_password('PlexHomeControl',u)
 if not t: raise ValueError('Enter your Plex token locally.')
 s=PlexServer(u,t,timeout=10); keyring.set_password('PlexHomeControl',u,t); server=s
 token.set(''); cfg['url']=u; CONFIG.write_text(json.dumps(cfg,indent=2)); status.set('Connected to '+s.friendlyName); refresh_dashboard()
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
LOG=ROOT/'problems.log'
def log_error(msg):
 try:
  secret=token.get() or keyring.get_password('PlexHomeControl',url.get().strip())
 except Exception: secret=token.get()
 msg=str(msg)
 if secret: msg=msg.replace(secret,'[redacted]')
 msg=re.sub(r'(?i)(X-Plex-Token[=:]\s*)[^&\s]+',r'\1[redacted]',msg)
 with LOG.open('a',encoding='utf-8') as f: f.write(datetime.datetime.now().isoformat(timespec='seconds')+' '+msg+'\n')
def report():
 w=tk.Toplevel(app); w.title('Report a problem'); w.geometry('720x440')
 t=tk.Text(w,wrap='word',bg='#24212a',fg='#e8e0ec',font=('Consolas',10)); t.pack(fill='both',expand=True,padx=16,pady=16)
 def reload():
  t.configure(state='normal'); t.delete('1.0','end'); t.insert('1.0','Plex Home Control '+VERSION+'\n'+(LOG.read_text(encoding='utf-8') if LOG.exists() else 'No errors recorded.')); t.configure(state='disabled')
 def copy(): w.clipboard_clear(); w.clipboard_append(t.get('1.0','end-1c'))
 def share():
  from tkinter import filedialog
  path=filedialog.asksaveasfilename(parent=w,defaultextension='.txt',initialfile='PlexHomeControl-report.txt')
  if path: Path(path).write_text(t.get('1.0','end-1c'),encoding='utf-8')
 def clear():
  if messagebox.askyesno('Clear log','Clear all recorded errors?',parent=w): LOG.write_text('',encoding='utf-8'); reload()
 bar=ttk.Frame(w); bar.pack(fill='x',padx=16,pady=8)
 for label,fn in [('Share',share),('Copy',copy),('Clear',clear)]: ttk.Button(bar,text=label,command=fn).pack(side='left',expand=True,fill='x',padx=4)
 reload()
header=ttk.Frame(frame); header.pack(fill='x',pady=(0,12))
settings_window=tk.Toplevel(app); settings_window.title('Settings'); settings_window.geometry('820x620'); settings_window.withdraw(); settings_window.protocol('WM_DELETE_WINDOW',settings_window.withdraw)
settings_body=ttk.Frame(settings_window,padding=20); settings_body.pack(fill='both',expand=True)
ttk.Label(header,text='Plex Home Control',font=('Segoe UI Semibold',24)).pack(side='left')
ttk.Button(header,text='⚙ Settings',command=lambda:(settings_window.deiconify(),settings_window.lift())).pack(side='right')
setup=ttk.Frame(settings_body); setup.pack(fill='x'); setup.columnconfigure(0,weight=1); setup.columnconfigure(1,weight=1)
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
ttk.Label(settings_body,text='Wireless pairing · IP:pairing port and six-digit code',style='Muted.TLabel').pack(anchor='w')
pr=ttk.Frame(settings_body); pr.pack(fill='x'); ttk.Entry(pr,textvariable=pair_addr).pack(side='left',fill='x',expand=True); ttk.Entry(pr,textvariable=pair_code,width=10,show='*').pack(side='left',padx=6); ttk.Button(pr,text='Pair device',command=lambda:task(pair)).pack(side='left')
ttk.Label(settings_body,text='Maintenance',style='Section.TLabel').pack(anchor='w',pady=8)
maint=ttk.Frame(settings_body); maint.pack(fill='x')
ttk.Button(maint,text='Check for updates',command=lambda:check_updates()).pack(side='left',padx=4)
ttk.Button(maint,text='Report a problem',command=report).pack(side='left',padx=4)
ttk.Label(settings_body,text='Version '+VERSION).pack(anchor='w',pady=8)
now_header=ttk.Frame(frame); now_header.pack(fill='x')
ttk.Label(now_header,text='Currently watching',style='Section.TLabel').pack(side='left')
ttk.Button(now_header,text='Refresh',command=lambda:refresh_dashboard()).pack(side='right')
now=ttk.Frame(frame,padding=8); now.pack(fill='x')
ttk.Label(now,text='Connect to Plex in Settings to see active streams.').pack(anchor='w')
ttk.Label(frame,text='Recently added · All libraries',style='Section.TLabel').pack(anchor='w')
recent=ttk.Treeview(frame,columns=('title','library','added'),show='headings',height=5)
for k,label,width in [('title','Title',350),('library','Library',170),('added','Added',130)]: recent.heading(k,text=label); recent.column(k,width=width)
style.configure('Treeview',background='#24212a',fieldbackground='#24212a',foreground='#e8e0ec',rowheight=28)
recent.pack(fill='x',pady=(6,12))
dash_events=queue.Queue(); refreshing=False
def refresh_dashboard():
 global refreshing
 if server is None or refreshing:return
 refreshing=True; srv=server
 def worker():
  try:
   sessions=srv.sessions(); items=[]; errors=[]
   for lib in srv.library.sections():
    try: items.extend((x,lib.title) for x in lib.recentlyAdded(maxresults=30))
    except Exception as e: errors.append(str(e))
   items.sort(key=lambda pair:str(getattr(pair[0],'addedAt','') or ''),reverse=True)
   dash_events.put((sessions,items[:100],errors))
  except Exception as e: dash_events.put((None,None,[str(e)]))
 threading.Thread(target=worker,daemon=True).start()
def dashboard_poll():
 global refreshing
 try:
  sessions,items,errors=dash_events.get_nowait(); refreshing=False
  for e in errors: log_error(e)
  if sessions is None: status.set('Dashboard refresh failed. See Report a problem.')
  else:
   for child in now.winfo_children(): child.destroy()
   if not sessions: ttk.Label(now,text='Nothing is currently playing.').pack(anchor='w')
   for x in sessions[:5]:
    users=getattr(x,'usernames',[]) or []; players=getattr(x,'players',[]) or []
    title=' · '.join(filter(None,[getattr(x,'grandparentTitle',None),x.title]))
    duration=getattr(x,'duration',0) or 0; offset=getattr(x,'viewOffset',0) or 0; percent=min(100,round(offset/duration*100)) if duration else 0
    account=', '.join(users) or 'Unknown account'; player=', '.join(str(getattr(y,'title','')) for y in players)
    ttk.Label(now,text=f'{title} — {account} · {player}').pack(anchor='w')
    ttk.Progressbar(now,value=percent,maximum=100).pack(fill='x',pady=3)
    ttk.Label(now,text=f'{offset//60000} / {duration//60000} min · {percent}%' if duration else 'Progress unavailable').pack(anchor='w')
   if len(sessions)>5: ttk.Label(now,text=f'{len(sessions)-5} more active streams').pack(anchor='w')
   recent.delete(*recent.get_children())
   for x,lib in items:
    title=' · '.join(filter(None,[getattr(x,'grandparentTitle',None),x.title])); recent.insert('','end',values=(title,lib,str(getattr(x,'addedAt','') or '')[:16]))
 except queue.Empty: pass
 except Exception as e: log_error(e)
 app.after(300,dashboard_poll)
def periodic(): refresh_dashboard(); app.after(30000,periodic)
ttk.Separator(frame).pack(fill='x',pady=14)
ttk.Label(frame,text='03  Find something to watch',style='Section.TLabel').pack(anchor='w')
row=ttk.Frame(frame); row.pack(fill='x',pady=8); entry=ttk.Entry(row,textvariable=query); entry.pack(side='left',fill='x',expand=True); entry.bind('<Return>',lambda e:task(search)); ttk.Button(row,text='Search library',style='Accent.TButton',command=lambda:task(search)).pack(side='left',padx=8)
listing=tk.Listbox(frame,height=5,bg='#24212a',fg='#e6edf7',selectbackground='#087f9b',font=('Segoe UI',11),highlightthickness=0,bd=0,exportselection=False); listing.pack(fill='both',expand=True)
ttk.Label(frame,text='04  Playback controls',style='Section.TLabel').pack(anchor='w',pady=(12,0))
row=ttk.Frame(frame); row.pack(fill='x',pady=8); ttk.Combobox(row,textvariable=room,values=list(rooms),state='readonly',width=15).pack(side='left',padx=(0,8))
controls=ttk.Frame(frame); controls.pack(fill='x')
for i,a in enumerate(['play','pause','resume','stop','open','test']):
 controls.columnconfigure(i%3,weight=1,uniform='playback')
 ttk.Button(controls,text={'open':'Open Plezy','test':'Test device'}.get(a,a.title()),style='Accent.TButton' if a=='play' else 'TButton',command=lambda a=a:task(lambda:command(a))).grid(row=i//3,column=i%3,sticky='ew',padx=3,pady=3)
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
    status.set('Update failed: '+value); log_error(value)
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
def auto_connect():
 try:
  if keyring.get_password('PlexHomeControl',url.get().strip()): task(connect)
 except Exception as e: log_error(e)
app.after(200,poll); app.after(500,lambda:task(shortcut)); app.after(1200,lambda:check_updates(True))
app.after(300,dashboard_poll); app.after(30000,periodic); app.after(700,auto_connect)
app.mainloop()
