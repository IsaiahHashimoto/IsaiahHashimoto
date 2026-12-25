"""Generate the profile and replace only completed outputs. Run from the repository root."""
import argparse
import hashlib
import datetime as dt
import itertools
import json
import os
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, GifImagePlugin
from github_data import fetch

ONE = dt.timedelta(days=1)
GREENS = ['#e7e9ee','#b3dfa2','#73c66b','#34924d','#145731']
COLORS = ['#5599d9','#e98b66','#f5cd53','#b48bdb','#6db787','#82cbd2']
HEAD = '#ffa430'
BODY = '#6264df'
INK = '#151526'


def streaks(counts):
    runs = [sum(1 for _ in group) for active,group in itertools.groupby(counts,bool) if active]
    return (runs[-1] if any(counts[-2:]) else 0, max(runs,default=0))


def calendar_grid(day, counts):
    first = day - ONE*(len(counts)-1)
    pad = (first.weekday()+1)%7
    return first-ONE*pad, [None]*pad + counts


def route(grid):
    # Pick the starting edge so the last (possibly partial) week starts at row zero.
    weeks = [grid[i:i+7] for i in range(0,len(grid),7)]
    row = 6 if sum(any(w) for w in weeks[:-1]) % 2 else 0
    path = []
    for col,week in enumerate(weeks):
        path.append(7*col+row)
        if any(week):
            end = len(week)-1 if row == 0 else 0
            while row != end:
                row += 1 if row < end else -1
                path.append(7*col+row)
    return path


def paint(data):
    day = dt.date.fromisoformat(data["day"])
    counts = data["counts"]
    first,grid = calendar_grid(day,counts)
    current,best = streaks(counts)
    image = Image.open("background.png").convert("RGB")
    layer = Image.new("L", (image.width*3,image.height*3))
    typography = ImageDraw.Draw(layer)
    draw = ImageDraw.Draw(image)
    font_path = next(p for p in ["/System/Library/Fonts/Geneva.ttf",
        "/System/Library/Fonts/Supplemental/Tahoma.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"] if Path(p).exists())
    font = ImageFont.truetype(font_path,48)
    title = ImageFont.truetype("Evanston.ttf",66)

    def text(x,y,value,align='l',bold=False,face=font,width=None):
        value = str(value)
        if width and face.getlength(value)>width*3:
            while value and face.getlength(value+'…')>width*3:
                value=value[:-1]
            value+='…'
        typography.text((x*3,y*3),value,font=face,fill=255,anchor=align+'s')
        if bold:
            typography.text((x*3+2,y*3),value,font=face,fill=255,anchor=align+'s')

    text(878,24,day.strftime('%b %d, %Y'),'r',face=title)
    metrics=[('Commits',data['commits']),('PRs opened',data['opened']),
             ('PR reviews',data['reviews']),('Repositories',data['repos']),
             ('Current streak',current),('Best streak',best)]
    for j,(name,n) in enumerate(metrics):
        text(515,116+j*29,name)
        val = f'{n:,}' if j<4 else f"{n} day" + ('s' if n!=1 else '')
        text(736,116+j*29,val,'r',True)
    text(625,295,day.strftime('%Y through %b %d'),'m')
    total = sum(counts)
    active = sum(map(bool,counts))
    text(48,404,f"{total:,} contribution{'s' if total!=1 else ''} in the last year",bold=True)
    text(848,404,f"{active} active day{'s' if active!=1 else ''}",'r',True)
    for i,label in enumerate(['Mon','Wed','Fri']):
        text(46,472+i*28,label)
    for col in range((len(grid)+6)//7):
        start = first+ONE*(7*col)
        if start.day<=7 and col<=50:
            text(90+14*col,439,start.strftime('%b'))
    for i,n in enumerate(grid):
        if n is not None:
            x,y=point(i)
            draw.rectangle((x,y,x+11,y+11),GREENS[(n>0)+(n>2)+(n>6)+(n>12)])
    peak = max(counts)
    peak_day = day - ONE*(len(counts)-1-counts.index(peak))
    text(48,606,"Busiest day",bold=True)
    text(160,606,(f"{peak:,} contribution{'s' if peak!=1 else ''} on {peak_day:%b %d}" if peak else "No contributions"))
    # Combine source bytes before ranking and rounding the six largest categories.
    languages = data['languages'].copy()
    combined = languages.pop('C', 0) + languages.pop('C++', 0)
    if combined:
        languages['C/C++'] = languages.get('C/C++', 0) + combined
    entries=sorted(languages.items(),key=lambda pair:(-pair[1],pair[0]))
    size=sum(v for _,v in entries)
    if size<=0:
        raise ValueError("No language bytes")
    left,used=52,0
    draw.rectangle((52,727,846,760),'#dedee6',outline='black')
    for j,(name,n) in enumerate(entries[:6]):
        used+=n
        right=52+round(794*used/size)
        if right>left:
            draw.rectangle((left,727,right,760),COLORS[j],outline='black')
        left=right
        x=53+j%3*280
        y=803+j//3*39
        draw.rectangle((x,y-15,x+16,y+1),COLORS[j],outline='black')
        text(x+27,y,name,width=130)
        text(x+232,y,f'{n/size:.1%}','r',True)
    image.paste('black', (0,0,*image.size), layer.resize(image.size, Image.Resampling.LANCZOS))
    # Keep the black Macintosh frame visible on both light and dark canvases.
    edge = '#939ba5'
    frames = [(31,77,433,205), (500,54,251,253), (24,331,850,307),
              (24,668,850,203), (24,901,850,456)]
    for x,y,w,h in frames:
        # Follow the existing three-pixel offset shadow at both corners.
        right,bottom = x+w,y+h
        draw.polygon([(x-3,y-3),(right+2,y-3),(right+2,y),
                      (right+5,y),(right+5,bottom+5),(x,bottom+5),
                      (x,bottom+2),(x-3,bottom+2)], outline=edge, width=2)
        draw.rectangle((x-1,y-1,right,bottom),outline='black',width=2)

    # Enclose the menu and desktop captions, including their side edges.
    draw.rectangle((0,0,899,38),outline=edge,width=2)
    draw.rectangle((2,2,897,36),outline='black',width=2)
    for x,y,w,h in [(778,142,84,23),(802,252,36,23)]:
        draw.rectangle((x-4,y-4,x+w+3,y+h+3),outline=edge,width=2)
        draw.rectangle((x-2,y-2,x+w+1,y+h+1),outline='black',width=2)
    return image,grid


def point(index):
    return 90+14*(index//7),447+14*(index%7)


def animate(image,grid,target):
    # Use one global palette and encode only the small rectangle that changed.
    patch=Image.new('RGB',(900,8))
    palette_source=Image.new('RGB',(900,image.height+8))
    palette_source.paste(image)
    for i,col in enumerate([INK,BODY,HEAD,'black']+GREENS):
        patch.paste(col,(i*100,0,i*100+100,8))
    palette_source.paste(patch,(0,image.height))
    palette=palette_source.quantize(colors=255)
    def indexed(pic):
        return pic.quantize(palette=palette,dither=Image.Dither.NONE)
    base=indexed(image)
    # Reserve index 255 for the two desktop stipple colors only.
    if base.getextrema()[1] == 255:
        raise ValueError("Transparency index is in use")
    colors = {(225,227,239), (150,153,170)}
    mask = Image.frombytes('L', image.size, bytes(255 if p in colors else 0 for p in image.getdata()))
    base.paste(255, (0,0,*image.size), mask)
    path=route(grid)
    with open(target,'wb') as out:
        for block in GifImagePlugin.getheader(base,info={'loop':0})[0]:
            out.write(block)
        for block in GifImagePlugin.getdata(base,duration=1100,disposal=1,transparency=255):
            out.write(block)
        for step in range(len(path)+8):
            recent=path[max(0,step-8):step+1]
            coords=[point(i) for i in recent]
            x=min(a for a,b in coords)-1
            y=min(b for a,b in coords)-1
            right=max(a for a,b in coords)+13
            bottom=max(b for a,b in coords)+13
            if step<len(path):
                a,b=point(path[step])
                if grid[path[step]] is not None:
                    image.paste(GREENS[0],(a,b,a+12,b+12))
            frame=image.crop((x,y,right,bottom))
            draw=ImageDraw.Draw(frame)
            for j in range(max(0,step-7),min(len(path),step+1)):
                a,b=point(path[j])
                a-=x
                b-=y
                draw.rectangle((a-1,b-1,a+12,b+12),INK)
                draw.rectangle((a+1,b+1,a+10,b+10),HEAD if j==step else BODY)
                if j==step:
                    for dx in [2,7]:
                        draw.rectangle((a+dx,b+3,a+dx+2,b+5),'black')
            for block in GifImagePlugin.getdata(indexed(frame),offset=(x,y),duration=80,disposal=1):
                out.write(block)
        out.write(b';')
    with Image.open(target) as check:
        if check.size!=image.size or check.n_frames!=len(path)+9 or check.info.get('loop')!=0:
            raise ValueError("Failed GIF verification")
        check.seek(check.n_frames-1)
        check.load()


def generate(data,output):
    image,grid=paint(data)
    output.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        temp=Path(tmp)
        animate(image,grid,temp/'desktop.gif')
        alt=f"Isaiah Hashimoto, Computer Science at Northwestern. {sum(data['counts']):,} contributions across {sum(map(bool,data['counts']))} active days. Language usage and technical stack."
        content=Path('README.template').read_text().replace('{alt}',alt)
        # Change the image URL only when the generated bytes change.
        version=hashlib.sha256((temp/'desktop.gif').read_bytes()).hexdigest()[:16]
        content=content.replace('(desktop.gif)', f'(https://raw.githubusercontent.com/IsaiahHashimoto/IsaiahHashimoto/main/desktop.gif?v={version})')
        (temp/'README.md').write_text(content)
        for name in ['desktop.gif','README.md']:
            os.replace(temp/name,output/name)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--snapshot',type=Path)
    parser.add_argument('--out',type=Path,default=Path('preview'))
    args=parser.parse_args()
    data=json.loads(args.snapshot.read_text()) if args.snapshot else fetch(
        'IsaiahHashimoto',dt.datetime.now(dt.timezone.utc))
    generate(data,args.out)
