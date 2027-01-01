"""Adds dark colours to the end of each CSS file. Run from the project root. Safe to run again."""
import re,colorsys
import glob,os
SKIP={'base','theme','theme-public','footer','navbar','public-navbar'}
files=sorted(os.path.basename(f)[:-4] for f in glob.glob('static/css/*.css'))
files=[f for f in files if f not in SKIP and f != 'theme_js']
HEX=re.compile(r'#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|\bwhite\b(?!-)|rgba?\([^)]*\)')
def conv(tok,kind):
    a=1
    if tok=='white': r=g=b=255
    elif tok[0]=='#':
        h=tok[1:]; h=''.join(c*2 for c in h) if len(h)==3 else h
        r,g,b=(int(h[i:i+2],16) for i in (0,2,4))
    else:
        n=re.findall(r'[\d.]+',tok)
        if len(n)<3: return tok
        r,g,b=(float(x) for x in n[:3]); a=float(n[3]) if len(n)>3 else 1
    H,L,S=colorsys.rgb_to_hls(r/255,g/255,b/255)
    grey=max(r,g,b)-min(r,g,b)<40
    new=None
    if kind=='bg' and L>.8 and a>.3: new=.09+(1-L)*.9
    elif kind=='border' and L>.7: new=.21
    elif kind=='border' and L<.3 and grey and a>.5: new=.45
    elif kind=='text' and L<.55 and grey and a>.3: new=.92-L*.5
    elif kind=='text' and L<.45: return out(H,.55,S,a)
    if new is None: return tok
    if grey: H,S=150/360,.10
    else: S=min(S,.35)
    return out(H,new,S,a)
def out(H,L,S,a):
    r,g,b=(round(x*255) for x in colorsys.hls_to_rgb(H,L,S))
    return f'#{r:02x}{g:02x}{b:02x}' if a==1 else f'rgba({r},{g},{b},{a})'
def blocks(css):
    i=0
    while (j:=css.find('{',i))!=-1:
        head=css[i:j].split(';')[-1].strip(); d=1; k=j+1
        while d and k<len(css):
            d+={'{':1,'}':-1}.get(css[k],0); k+=1
        yield head,css[j+1:k-1]; i=k
def split(s):
    res=[];d=0;cur=''
    for c in s:
        d+={'(':1,')':-1}.get(c,0)
        if c==',' and not d: res.append(cur);cur=''
        else: cur+=c
    return res+[cur]
P=':where(html[data-theme="dark"]) '
def walk(css):
    o=''
    for head,body in blocks(css):
        if head.startswith(('@media','@supports')):
            inner=walk(body)
            if inner: o+=f'{head} {{\n{inner}}}\n'
            continue
        if head.startswith('@'): continue
        decl=[]
        for d in body.split(';'):
            if ':' not in d: continue
            p,v=(x.strip() for x in d.split(':',1))
            if p.startswith('--'):
                if not HEX.search(v): continue
                if re.search(r'line|border|-bd',p): kind='border'
                elif re.search(r'ink|text|-fg|-(h|p|mute|muted|ico)$',p): kind='text'
                elif re.search(r'bg|surface|canvas|hover|active|wash|soft',p): kind='bg'
                else: continue
            elif p in ('background','background-color','background-image'): kind='bg'
            elif p=='color': kind='text'
            elif re.fullmatch(r'border(-(top|right|bottom|left))?(-color)?',p): kind='border'
            else: continue
            nv=HEX.sub(lambda m:conv(m[0],kind),v)
            if kind=='border' and not p.endswith('color') and not p.startswith('--'):
                c=HEX.search(nv) or re.search(r'var\([^)]*\)',nv)
                if not c: continue
                p,nv=p+'-color',c[0]+(' !important' if '!important' in v else '')
            decl.append(f'{p}: {nv};')
        if decl:
            sels=[]
            for x in split(head):
                x=x.strip()
                if x in (':root','html'): sels.append('html[data-theme="dark"]')
                elif re.match(r'html(?![\w-])',x): sels.append('html:where([data-theme="dark"])'+x[4:])
                else: sels.append(P+x)
            o+=', '.join(sels)+' { '+' '.join(decl)+' }\n'
    return o
MARK='/* dark:start (made by tools/make_dark_css.py) */'
for f in files:
    path=f'static/css/{f}.css'
    raw=open(path,'rb').read().decode('utf-8')
    nl='\r\n' if '\r\n' in raw else '\n'
    light=raw.split(MARK)[0].rstrip()
    dark=walk(re.sub(r'/\*.*?\*/','',light,flags=re.S))
    if dark: open(path,'wb').write((light+nl+nl+MARK+nl+dark.replace('\n',nl)).encode('utf-8'))

# styles that JavaScript adds to the page: their dark colours go in one extra file
def injected(path):
    code = open(path, encoding='utf-8').read()
    css = ''
    for block in re.findall(r"createElement\('style'\)(.*?)appendChild", code, flags=re.S):
        css += ''.join(a or b or c for a, b, c in re.findall(r"'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"|`([^`]*)`", block))
    return css.replace("\\'", "'")

sheet = '/* dark colours for styles inside JavaScript. Made by tools/make_dark_css.py */\n'
for path in sorted(glob.glob('static/js/*.js')):
    dark = walk(injected(path))
    if dark:
        # one step stronger than the injected rule, which loads later
        dark = dark.replace('html:where([data-theme="dark"])', 'html[data-theme="dark"]').replace(':where(html[data-theme="dark"])', 'html[data-theme="dark"]')
        sheet += f'\n/* {os.path.basename(path)} */\n{dark}'
open('static/css/theme_js.css', 'w', encoding='utf-8', newline='\n').write(sheet)
