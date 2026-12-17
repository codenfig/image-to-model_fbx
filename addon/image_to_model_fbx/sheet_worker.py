"""Split a 2x2 contact sheet into four independent PNG inputs using engine Pillow."""
import argparse
from pathlib import Path
from PIL import Image, ImageOps


def split_sheet(source, output, margins=(0, 0, 0, 0), gaps=(0, 0)):
    # Margins are percentages of full image width/height; gaps are full
    # separator widths/heights about the center of the remaining rectangle.
    l, t, r, b = (float(x)/100 for x in margins)
    gx, gy = (float(x)/100 for x in gaps)
    if min(l,t,r,b,gx,gy)<0 or l+r+gx>=.9 or t+b+gy>=.9:
        raise ValueError("Sheet margins/gutters leave too little image area")
    with Image.open(source) as original:
        image=ImageOps.exif_transpose(original).convert("RGBA")
    w,h=image.size
    left,top,right,bottom=round(w*l),round(h*t),round(w*(1-r)),round(h*(1-b))
    cx,cy=(left+right)/2,(top+bottom)/2
    dx,dy=w*gx/2,h*gy/2
    boxes=[(left,top,round(cx-dx),round(cy-dy)),
           (round(cx+dx),top,right,round(cy-dy)),
           (left,round(cy+dy),round(cx-dx),bottom),
           (round(cx+dx),round(cy+dy),right,bottom)]
    output=Path(output)
    output.mkdir(parents=True,exist_ok=True)
    files=[]
    for label,box in zip("ABCD",boxes):
        if min(box[2]-box[0],box[3]-box[1])<2:
            raise ValueError("Sheet crop is too small")
        dest=output/("character_"+label+".png")
        image.crop(box).save(dest)
        files.append(dest)
    return files


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("source");p.add_argument("output")
    p.add_argument("--margins",nargs=4,type=float,default=(0,0,0,0))
    p.add_argument("--gaps",nargs=2,type=float,default=(0,0))
    a=p.parse_args()
    split_sheet(a.source,a.output,a.margins,a.gaps)
