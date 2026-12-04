"""Build the public report and optional private student-identity submission copy.

Requires reportlab and a locally licensed Korean TrueType font. Font files are
not copied into the repository. Only the report's used glyphs are embedded.
"""
import argparse
import html
import json
from pathlib import Path
import re

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, PageBreak,
                               Table, TableStyle, Image, KeepTogether)
from reportlab.graphics.shapes import Drawing, Rect, String, Line, Polygon

ROOT = Path(__file__).resolve().parents[1]
BLUE = colors.HexColor('#16324F')
TEAL = colors.HexColor('#087E8B')


def inline(text, relative):
    text = html.escape(text)
    def link(match):
        label, href = match.group(1), html.unescape(match.group(2))
        if not href.startswith(('https://', 'http://')):
            path, _, anchor = href.partition('#')
            target = (relative / path).resolve().relative_to(ROOT).as_posix()
            href = 'https://github.com/HighKcal/capture-masking/blob/main/' + target
            if anchor:
                href += '#' + anchor
        return '<link color="#086A87" href="' + html.escape(href, quote=True) + '">' + label + '</link>'
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', link, text)
    text = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', text)
    return re.sub(r'`([^`]+)`', r'<font color="#285C68">\1</font>', text)


def diagram(compact=False):
    shift = 20 if compact else 0
    drawing = Drawing(510, 116-shift)
    labels = ['캡처 / PNG', 'OCR', '후보와 좌표', '사용자 선택', '픽셀 출력']
    for i, label in enumerate(labels):
        x = i * 104
        drawing.add(Rect(x, 57-shift, 94, 42, strokeColor=BLUE, fillColor=colors.HexColor('#EAF1F6'), strokeWidth=.6))
        drawing.add(String(x+47, 73-shift, label, fontName='Body', fontSize=10, textAnchor='middle', fillColor=BLUE))
        if i < 4:
            drawing.add(Line(x+94, 78-shift, x+103, 78-shift, strokeColor=TEAL))
            drawing.add(Polygon([x+103,78-shift,x+99,81-shift,x+99,75-shift],fillColor=TEAL,strokeColor=TEAL))
    drawing.add(String(255, 27-shift, '원본 픽셀 좌표와 현재 입력·선택의 소속을 끝까지 확인',
                       fontName='Body', fontSize=10, textAnchor='middle', fillColor=BLUE))
    return drawing


def build(output, identity=None):
    styles = {
        'body': ParagraphStyle('body', fontName='Body', fontSize=10, leading=16, spaceAfter=8, wordWrap='CJK', textColor=colors.HexColor('#263746')),
        'h1': ParagraphStyle('h1', fontName='Bold', fontSize=23, leading=31, spaceAfter=18, textColor=BLUE, keepWithNext=True),
        'h2': ParagraphStyle('h2', fontName='Bold', fontSize=14, leading=21, spaceBefore=14, spaceAfter=8, textColor=BLUE, keepWithNext=True),
        'small': ParagraphStyle('small', fontName='Body', fontSize=8.4, leading=12.6, wordWrap='CJK'),
        'cell': ParagraphStyle('cell', fontName='Body', fontSize=8.7, leading=13, wordWrap='CJK'),
        'cover': ParagraphStyle('cover', fontName='Bold', fontSize=36, leading=45, textColor=BLUE),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(output), pagesize=A4, rightMargin=42, leftMargin=42,
                            topMargin=45, bottomMargin=42, title='가림캡처 최종보고서',
                            author='오픈소스기초설계 3분반 12팀')
    story = [Spacer(1,45), Paragraph('가림캡처',styles['cover']), Spacer(1,12),
             Paragraph('공유 전 이미지의 개인정보 후보 탐지와 픽셀 가림',styles['h2']),
             Paragraph('오픈소스기초설계 최종보고서',styles['body']), Spacer(1,18),
             Paragraph('3분반(재수강반) · 12팀<br/>2026년 12월 4일',styles['body'])]
    if identity:
        story.append(Paragraph('<br/>'.join(html.escape(str(p['student_id'])+' '+p['name']) for p in identity), styles['body']))
    else:
        story.append(Paragraph('김응재 · 김지우 · 김현서 · 김민서', styles['body']))
    story += [Spacer(1,18), diagram(), Paragraph('Windows와 Linux의 최종 소스, 실행판, 실제 검증 및 한계를 연결한 기록',styles['body']),
              Paragraph('저장소: <link color="#086A87" href="https://github.com/HighKcal/capture-masking">github.com/HighKcal/capture-masking</link>',styles['body']),
              Paragraph('공개본에는 학번을 포함하지 않습니다.' if not identity else '수업 제출용 학번 포함본입니다. 공개 GitHub에는 올리지 않습니다.',styles['small']), PageBreak()]
    files = ['project-report.md', 'open-source.md', 'architecture.md', 'evaluation.md', 'collaboration.md']
    for file_index, name in enumerate(files):
        source = ROOT/'docs'/name
        if file_index:
            story.append(PageBreak())
        lines = source.read_text('utf-8').splitlines()
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if not line:
                i += 1; continue
            if line.startswith('```'):
                kind=line[3:]; block=[];i+=1
                while i<len(lines) and not lines[i].startswith('```'):
                    block.append(lines[i]);i+=1
                if kind=='mermaid': story.append(diagram(compact=True))
                elif block:
                    story.append(Paragraph('<br/>'.join(html.escape(s) for s in block),styles['small']))
                    story.append(Spacer(1,8))
                i+=1;continue
            if line.startswith('|'):
                rows=[]
                while i<len(lines) and lines[i].strip().startswith('|'):
                    cells=[s.strip() for s in lines[i].strip().strip('|').split('|')]
                    if not all(re.fullmatch(r':?-+:?',s or '-') for s in cells):
                        rows.append([Paragraph(inline(s,source.parent),styles['cell']) for s in cells])
                    i+=1
                count=len(rows[0]);width=doc.width/count
                table=Table(rows,colWidths=[width]*count,repeatRows=1,hAlign='LEFT')
                table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#EAF1F6')),
                    ('LINEBELOW',(0,0),(-1,0),.8,BLUE),('LINEBELOW',(0,1),(-1,-1),.3,colors.HexColor('#D3DDE5')),
                    ('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),7),('RIGHTPADDING',(0,0),(-1,-1),7),
                    ('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]))
                story.extend([KeepTogether([table]) if len(rows)<=6 else table,Spacer(1,10)]);continue
            image_match=re.match(r'!\[.*?\]\(([^)]+)\)',line)
            if image_match:
                from PIL import Image as PILImage
                path=source.parent/image_match[1]
                with PILImage.open(path) as im: w,h=im.size
                height=min(350,doc.width*h/w)
                figure=[Image(str(path),width=height*w/h,height=height),Spacer(1,8)]
                j=i+1
                while j<len(lines) and not lines[j].strip():j+=1
                if j<len(lines) and lines[j].startswith('그림 '):
                    figure.append(Paragraph(inline(lines[j],source.parent),styles['small']))
                    i=j
                story.append(KeepTogether(figure))
            elif line.startswith('# '): story.append(Paragraph(inline(line[2:],source.parent),styles['h1']))
            elif line.startswith('## '): story.append(Paragraph(inline(line[3:],source.parent),styles['h2']))
            else:
                if line.startswith('- '): line='• '+line[2:]
                story.append(Paragraph(inline(line,source.parent),styles['body']))
            i+=1
    def footer(canvas, doc):
        canvas.saveState();canvas.setFont('Body',8);canvas.setFillColor(BLUE)
        canvas.drawString(42,25,'가림캡처 · 3분반 12팀 · 2026-12-04')
        canvas.drawRightString(A4[0]-42,25,str(doc.page));canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--font',type=Path,required=True)
    parser.add_argument('--bold-font',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--identity-file',type=Path)
    args=parser.parse_args()
    pdfmetrics.registerFont(TTFont('Body',str(args.font)))
    pdfmetrics.registerFont(TTFont('Bold',str(args.bold_font)))
    pdfmetrics.registerFontFamily('Body',normal='Body',bold='Bold',italic='Body',boldItalic='Bold')
    identity=json.loads(args.identity_file.read_text('utf-8')) if args.identity_file else None
    build(args.output,identity)
    print(args.output.resolve())


if __name__=='__main__':main()
