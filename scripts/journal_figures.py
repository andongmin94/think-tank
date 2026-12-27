"""Render a paired-data figure at print resolution from the verified table cells."""
from io import BytesIO
from math import ceil, floor, log10
from pathlib import Path
import os
import sys

from journal_values import require


def font_path(bold=False):
    if sys.platform == "darwin":
        name = "Arial Bold.ttf" if bold else "Arial.ttf"
        face = Path("/System/Library/Fonts/Supplemental") / name
        return str(face) if face.is_file() else "Helvetica.ttc"
    face = Path(os.environ.get("WINDIR","C:/Windows")) / "Fonts" / ("arialbd.ttf" if bold else "arial.ttf")
    if face.is_file():
        return str(face)
    return "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"


def ticks(values):
    lo,hi = min(0,*values),max(0,*values)
    if lo==hi:
        lo,hi = -1,1
    unit = 10**floor(log10((hi-lo)/5))
    step = next(u*unit for u in (1,2,2.5,5,10) if u*unit >= (hi-lo)/6)
    return [step*i for i in range(floor(lo/step),ceil(hi/step)+1)]


def tiff_padding(encoded):
    """Zero the optional alignment byte libtiff leaves after the last compressed strip."""
    from PIL import Image, TiffImagePlugin
    with Image.open(BytesIO(encoded)) as image:
        tags=image.tag_v2
        end=tags[TiffImagePlugin.STRIPOFFSETS][-1]+tags[TiffImagePlugin.STRIPBYTECOUNTS][-1]
        if end%2 and tags.offset==end+1:
            return encoded[:end]+b"\0"+encoded[end+1:]
    return encoded


def pair_plot(figure):
    from PIL import Image,ImageDraw,ImageFont
    dpi = 400
    area = 2080
    gap = 167
    top = 210
    points = figure["points"]
    bottom = top+gap*(len(points)-1)+88
    height = bottom+190
    canvas = Image.new("RGB",(area,height),"white")
    draw = ImageDraw.Draw(canvas)
    ink,muted,grid = "#142638","#455662","#d2dade"
    blue,red = "#115579","#943700"
    normal = ImageFont.truetype(font_path(),round(9*dpi/72))
    small = ImageFont.truetype(font_path(),round(8.5*dpi/72))
    bold = ImageFont.truetype(font_path(bold=True),round(9*dpi/72))
    def label(x,y,text,face=normal,anchor="mm",color=ink):
        box = draw.textbbox((x,y),text,font=face,anchor=anchor)
        require(min(box[:2])>=0 and box[2]<area and box[3]<height,"Figure label exceeds canvas")
        draw.text((x,y),text,fill=color,font=face,anchor=anchor)
    def symbol(j,x,y):
        r = 21
        if j==0:
            draw.ellipse((x-r,y-r,x+r,y+r),fill=blue,outline=ink,width=3)
        else:
            draw.rectangle((x-r,y-r,x+r,y+r),fill="white",outline=red,width=8)
    values = [v for point in points for v in point["values"]]
    axis = ticks(values)
    left = max(375,ceil(max(draw.textlength(t["label"],font=normal) for t in points))+90)
    right = area-120
    def px(value):
        return round(left+(right-left)*(value-axis[0])/(axis[-1]-axis[0]))
    legends = [name for name,_ in figure["series"]]
    widths = [draw.textlength(s,font=normal)+75 for s in legends]
    x = (area-sum(widths)-136)/2
    for j,name in enumerate(legends):
        symbol(j,x+24,58)
        label(x+71,58,name,anchor="lm")
        x += widths[j]+136
    draw.line((10,120,area-10,120),fill=grid,width=3)
    for v in axis:
        x = px(v)
        draw.line((x,140,x,bottom),fill=muted if v==0 else grid,width=4 if v==0 else 3)
        label(x,bottom+54,f"{v:g}".replace("-","−"),small,color=muted)
    for i,p in enumerate(points):
        y = top+i*gap
        if i:
            draw.line((10,y-gap//2,area-10,y-gap//2),fill="#e1e6ea",width=2)
        label(left-58,y,p["label"],anchor="rm")
        a,b = map(px,p["values"])
        # A small vertical separation keeps identical values visibly coincident on the value axis.
        if abs(a-b) < 65:
            symbol(0,a,y-27)
            symbol(1,b,y+27)
        else:
            draw.line((a,y,b,y),fill=muted,width=6)
            symbol(0,a,y)
            symbol(1,b,y)
    draw.line((left,bottom,right,bottom),fill=ink,width=4)
    label(area//2,bottom+139,figure["axis"],bold)
    def encode(fmt,**kwargs):
        out = BytesIO()
        canvas.save(out,format=fmt,dpi=(dpi,dpi),**kwargs)
        return out.getvalue()
    return {"Fig1.png":encode("PNG"),"Fig1.tif":tiff_padding(encode("TIFF",compression="tiff_lzw"))}


def graphical_abstract(spec, size):
    """A common zero-based scale, printed values, and a capped range for a pair of endpoints."""
    from PIL import Image, ImageDraw, ImageFont

    require(len(size) == 2 and all(type(n) is int and 30 <= n <= 160 for n in size),
            "Specify the journal figure width and height in millimetres")
    width, height = (x * 24 for x in size)
    canvas = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(canvas)
    ink, muted = "#102f42", "#395465"
    colors = ("#137772", "#96510f", "#24578d")
    left, right = 30, width - 30

    def label(x, y, caption, px, color=ink, *, bold=False, limit=None, anchor="lm"):
        face = font_path(bold)
        for font_size in range(px, 42, -1):
            f = ImageFont.truetype(face, font_size)
            if draw.textlength(caption, font=f) <= (limit or right - left):
                draw.text((x, y), caption, fill=color, font=f, anchor=anchor)
                return
        raise ValueError("Shorten a graphical abstract label or enlarge the allowed figure")

    fields = spec["fields"]
    maximum = max(float(row[k]) for row in spec["values"] for k in fields) or 1.0
    require(maximum < float("inf"), "Graphical abstract values must be finite")
    label(left, 68, spec["title"], 82, bold=True)
    label(left, 162, spec["unit"], 60, muted)
    span = (height - 236) // len(spec["values"])
    step = (span - 145) // len(spec["labels"])
    require(step >= 108, "Too many groups for the journal's figure dimensions")

    def pos(value):
        return left + round((right - left) * (float(value) / maximum))

    for index, row in enumerate(spec["values"]):
        top = 230 + span * index
        draw.line((left, top, right, top), fill="#94a8b3", width=4)
        label(left, top + 58, spec["rows"][row[spec["by"]]], 68, ink, bold=True)
        for j, caption in enumerate(spec["labels"]):
            y, color = top + 158 + step * j, colors[j]
            low = row[fields[j]]
            high = row[fields[-1]] if j == 2 and len(fields) == 4 else low
            label(left, y, caption, 57, limit=int((right-left)*.70))
            label(right, y, low if low == high else low + "–" + high, 61, color, bold=True,
                  limit=int((right-left)*.285), anchor="rm")
            y += 57
            draw.rectangle((left, y-12, right, y+12), fill="#e2ebef")
            if low == high:
                draw.rectangle((left, y-12, pos(low), y+12), fill=color)
            else:
                draw.line((pos(low), y, pos(high), y), fill=color, width=18)
                for endpoint in (low, high):
                    draw.line((pos(endpoint), y-21, pos(endpoint), y+21), fill=color, width=9)
    buffer = BytesIO()
    canvas.save(buffer, format="PNG", dpi=(609.6, 609.6))
    return buffer.getvalue()
