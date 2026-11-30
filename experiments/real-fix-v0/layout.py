"""Conservative flat message-panel evidence in original RGB coordinates.

No UI theme colors, case names, fixed coordinates or OCR text are used here.
An image-border background component is never a message panel.
"""
import cv2
import numpy as np


def box(unit):
    points=[p for polygon in unit.get('polygons',[]) for p in polygon]
    if unit.get('location_status','valid')!='valid' or not points:return None
    return [min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points)]


class Panels:
    def __init__(self,rgb):
        self.rgb=np.asarray(rgb)
        self.cache={}

    def for_unit(self,unit):
        b=box(unit)
        if b is None:return None
        height,width=self.rgb.shape[:2]
        left,top,right,bottom=[int(round(v)) for v in b]
        if not 1<=left<right<width-1 or not 1<=top<bottom<height-1:return None
        # Ring samples just outside the OCR crop; text colors are not inferred.
        points=[(x,y) for x in (left-1,left,right,right+1) for y in (top-1,bottom+1)]
        points += [(left-1,y) for y in range(top,bottom+1)]
        points += [(right+1,y) for y in range(top,bottom+1)]
        colors=np.array([self.rgb[y,x,:3] for x,y in points],dtype=np.uint8)
        quant=colors//8
        unique,counts=np.unique(quant,axis=0,return_counts=True)
        q=unique[counts.argmax()]
        selected=np.all(quant==q,axis=1)
        if selected.mean()<.5:return None
        color=np.median(colors[selected],axis=0).astype(np.int16)
        key=tuple(int(v) for v in color)
        if key not in self.cache:
            # Bound retained label maps independently of OCR fragmentation.
            if len(self.cache)>=4:return None
            mask=np.all(np.abs(self.rgb[:,:,:3].astype(np.int16)-color)<=12,axis=2).astype(np.uint8)
            _,labels,stats,_=cv2.connectedComponentsWithStats(mask,8)
            self.cache[key]=(labels,stats)
        labels,stats=self.cache[key]
        ids=[int(labels[y,x]) for x,y in points if np.max(np.abs(self.rgb[y,x,:3].astype(np.int16)-color))<=12]
        if not ids:return None
        label=max(set(ids),key=ids.count)
        if not label or ids.count(label)<.8*len(ids):return None
        x,y,w,h,area=[int(v) for v in stats[label]]
        if x<=0 or y<=0 or x+w>=width or y+h>=height or area<.6*w*h:return None
        if not (x<=left<right<x+w and y<=top<bottom<y+h):return None
        return dict(box=[x,y,x+w,y+h],background=list(key),area=area)

    def same(self,units):
        panels=[self.for_unit(unit) for unit in units]
        return panels[0] if panels and all(p==panels[0] and p is not None for p in panels) else None
