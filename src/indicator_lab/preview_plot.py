"""Embedded candle/feature inspection using the existing Qt Widgets runtime."""
import math

import numpy as np
import pandas as pd
from PySide6.QtCore import Qt,QPointF,QRectF,Signal
from PySide6.QtGui import QColor,QPainter,QPainterPath,QPen,QPolygonF
from PySide6.QtWidgets import QWidget


class PreviewPlot(QWidget):
    selected=Signal(int)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.frame=None;self.column=None;self.label='';self.role='unknown_numeric';self.start=0;self.visible=80;self.marked=None
        self.drag=None
        self.setMinimumHeight(260)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setToolTip('Wheel: zoom. Drag or Left/Right: pan. Home/End: edges. Click: inspect bar. Gaps remain actual-bar gaps; source clock is not assumed UTC.')

    def set_series(self,frame,column,label='',role='unknown_numeric'):
        self.frame=frame;self.column=column;self.label=label or column;self.role=role
        self.start=max(0,len(frame)-self.visible);self.marked=None;self.update()

    def bounds(self):
        n=len(self.frame) if self.frame is not None else 0
        self.visible=max(5,min(self.visible,max(5,n)))
        self.start=max(0,min(self.start,max(0,n-self.visible)))
        return self.start,min(n,self.start+self.visible)

    def wheelEvent(self,event):
        self.visible=int(self.visible*(.8 if event.angleDelta().y()>0 else 1.25))
        self.bounds();self.update();event.accept()

    def keyPressEvent(self,event):
        if self.frame is None:return
        if event.key()==Qt.Key_Left:self.start-=max(1,self.visible//8)
        elif event.key()==Qt.Key_Right:self.start+=max(1,self.visible//8)
        elif event.key()==Qt.Key_Home:self.start=0
        elif event.key()==Qt.Key_End:self.start=len(self.frame)-self.visible
        elif event.key()==Qt.Key_Up:self.visible=int(self.visible*.8)
        elif event.key()==Qt.Key_Down:self.visible=int(self.visible*1.25)
        else:return super().keyPressEvent(event)
        self.bounds();self.update()

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.drag=(event.position().x(),self.start);self.setFocus()

    def mouseMoveEvent(self,event):
        if self.drag is not None:
            self.start=self.drag[1]-round((event.position().x()-self.drag[0])*self.visible/max(1,self.width()-130))
            self.bounds();self.update()

    def mouseReleaseEvent(self,event):
        if self.drag is not None and self.frame is not None:
            if abs(event.position().x()-self.drag[0])<3:
                first,last=self.bounds()
                index=first+int((event.position().x()-60)*(last-first)/max(1,self.width()-130))
                if first<=index<last:
                    self.marked=index;self.selected.emit(index)
            self.drag=None;self.update()

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(),QColor('#ffffff'))
        if self.frame is None or self.frame.empty:
            painter.setPen(QColor('#444444'));painter.drawText(self.rect(),Qt.AlignCenter,'No computed preview yet')
            return
        first,last=self.bounds();data=self.frame.iloc[first:last]
        if data.empty:return
        width=max(10,self.width()-130);height=max(100,self.height()-74)
        price=QRectF(60,22,width,height*.58);feature=QRectF(60,price.bottom()+27,width,height*.33)
        painter.setPen(QColor('#404040'))
        painter.drawText(60,15,'Price (OHLC) — long ▲ / short ▼ / ambiguous ×; research only')
        painter.drawText(60,int(feature.top()-7),self.label+' (own scale)')
        def limits(series):
            finite=np.asarray(series,dtype=float);finite=finite[np.isfinite(finite)]
            if not len(finite):return -1.,1.
            low,high=float(finite.min()),float(finite.max())
            margin=max((high-low)*.08,abs(high)*.001,1e-8)
            return low-margin,high+margin
        low,high=limits(pd.concat([data.low,data.high]))
        histogram=self.role=='numeric_histogram'
        flo,fhi=limits(pd.concat([data[self.column],pd.Series([0.])]) if histogram else data[self.column])
        slot=width/len(data)
        def y(value,rectangle,lo,hi):return rectangle.bottom()-(float(value)-lo)*rectangle.height()/(hi-lo)
        for rectangle,lo,hi in [(price,low,high),(feature,flo,fhi)]:
            painter.setPen(QPen(QColor('#d0d5da'),1));painter.drawRect(rectangle)
            painter.setPen(QColor('#303030'))
            painter.drawText(int(rectangle.right()+5),int(rectangle.top()+12),format(hi,'.6g'))
            painter.drawText(int(rectangle.right()+5),int(rectangle.bottom()),format(lo,'.6g'))
        if histogram:
            painter.setPen(QPen(QColor('#d0d5da'),1,Qt.DashLine))
            baseline=y(0.,feature,flo,fhi)
            painter.drawLine(QPointF(feature.left(),baseline),QPointF(feature.right(),baseline))
        path=QPainterPath();connected=False
        for i,(_,row) in enumerate(data.iterrows()):
            x=price.left()+(i+.5)*slot
            color=QColor('#1e8860' if row.close>=row.open else '#c34242')
            painter.setPen(QPen(color,1));painter.setBrush(color)
            painter.drawLine(QPointF(x,y(row.low,price,low,high)),QPointF(x,y(row.high,price,low,high)))
            top=y(max(row.open,row.close),price,low,high);bottom=y(min(row.open,row.close),price,low,high)
            painter.drawRect(QRectF(x-max(.5,slot*.28),top,max(1.,slot*.56),max(1.,bottom-top)))
            action=row.get('signal_action',np.nan)
            ambiguous=row.get('signal_ambiguous',False) and row.get('signal_eligible',True)
            if ambiguous:
                painter.setPen(QPen(QColor('#aa7a00'),2));yy=y(row.high,price,low,high)-8
                painter.drawLine(QPointF(x-3,yy-3),QPointF(x+3,yy+3));painter.drawLine(QPointF(x-3,yy+3),QPointF(x+3,yy-3))
            elif action in (-1,1):
                color=QColor('#086d2d' if action==1 else '#ac1a38');painter.setBrush(color);painter.setPen(color)
                yy=y(row.low if action==1 else row.high,price,low,high)+(8 if action==1 else -8)
                painter.drawPolygon(QPolygonF([QPointF(x,yy-4*action),QPointF(x-4,yy+3*action),QPointF(x+4,yy+3*action)]))
            value=row[self.column]
            if pd.notna(value) and math.isfinite(float(value)):
                point=QPointF(x,y(value,feature,flo,fhi))
                if histogram:
                    painter.setPen(Qt.NoPen);painter.setBrush(QColor('#2855a2'))
                    painter.drawRect(QRectF(x-max(.5,slot*.28),min(point.y(),baseline),max(1.,slot*.56),abs(point.y()-baseline)))
                else:
                    if connected:path.lineTo(point)
                    else:path.moveTo(point)
                    connected=True
            else:connected=False
        painter.setBrush(Qt.NoBrush);painter.setPen(QPen(QColor('#2855a2'),1.4));painter.drawPath(path)
        if self.marked is not None and first<=self.marked<last:
            x=price.left()+(self.marked-first+.5)*slot
            painter.setPen(QPen(QColor('#555555'),1,Qt.DashLine));painter.drawLine(QPointF(x,price.top()),QPointF(x,feature.bottom()))
        painter.setPen(QColor('#404040'))
        for i in sorted({0,len(data)//2,len(data)-1}):
            label=pd.to_datetime(int(data.bar_open_timestamp.iloc[i]),unit='s').strftime('%m-%d %H:%M')
            x=price.left()+i*slot
            painter.drawText(int(min(x,self.width()-115)),self.height()-16,label)
        painter.drawText(60,self.height()-2,'Source clock; actual successive bars. Wheel zoom / drag pan / click inspect.')
