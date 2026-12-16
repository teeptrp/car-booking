"""Redraw the link preview (preview.png and the og: tags) from the booking sheet.

Reads SHEET_ID and CHROME from the environment. Only totals are ever written
or printed: the repository and its logs are public, the customer rows are not.
"""
import colorsys, csv, datetime, html, io, os, pathlib, re, subprocess, sys, tempfile, urllib.request, zipfile
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
MONTHS = 'ม.ค. ก.พ. มี.ค. เม.ย. พ.ค. มิ.ย. ก.ค. ส.ค. ก.ย. ต.ค. พ.ย. ธ.ค.'.split()
FONT = 'https://fonts.googleapis.com/css2?family=Sarabun:wght@600;700&display=swap'
CSS = '''*{box-sizing:border-box}
body{margin:0;width:1200px;height:630px;background:#fff;color:#000;font-family:Sarabun,"Noto Sans Thai",sans-serif;font-weight:700;padding:4px 36px 0;overflow:hidden}
h1{font-size:62px;line-height:1.55;margin:0;text-align:center;white-space:nowrap}
.g{display:grid;grid-template-columns:repeat(12,1fr);border:solid #000;border-width:4px 0 0 4px}
.g div{border:solid #000;border-width:0 4px 4px 0;text-align:center;white-space:nowrap}
.g div{height:221px}
b{display:block;font-size:118px;line-height:1.15}
span{display:block;font-size:46px;line-height:1.35}.four span{font-size:36px;line-height:1.7}
p{margin:4px 0 0;text-align:center;font-size:34px;font-weight:600}'''


def export(sheet_id, kind):
    url = f'https://docs.google.com/spreadsheets/d/{sheet_id}/export?format={kind}'
    with urllib.request.urlopen(url, timeout=60) as r:
        if 'html' in r.headers.get('Content-Type', ''):
            sys.exit('The sheet could not be read. Is link sharing still on?')
        return r.read()


def read_fills(data):
    """Cell address -> 'rrggbb' for every cell filled with a plain colour."""
    book = zipfile.ZipFile(io.BytesIO(data))
    ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    drawing = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
    scheme = next(ET.fromstring(book.read('xl/theme/theme1.xml')).iter(drawing + 'clrScheme'))
    theme = [c[0].get('lastClr') or c[0].get('val') for c in scheme]
    order = [1, 0, 3, 2, 4, 5, 6, 7, 8, 9, 10, 11]

    def rgb(fill):
        pattern = fill.find(ns + 'patternFill')
        colour = pattern.find(ns + 'fgColor') if pattern is not None and pattern.get('patternType') == 'solid' else None
        if colour is None:
            return ''
        if colour.get('rgb'):
            return colour.get('rgb')[-6:].lower()
        if colour.get('theme') is None:
            return ''
        tint = float(colour.get('tint') or 0)
        base = [int(theme[order[int(colour.get('theme'))]][i:i + 2], 16) for i in (0, 2, 4)]
        return ''.join(f'{round(v * (1 + tint) if tint < 0 else v + (255 - v) * tint):02x}' for v in base)

    styles = ET.fromstring(book.read('xl/styles.xml'))
    fills = [rgb(f) for f in styles.find(ns + 'fills')]
    formats = [fills[int(x.get('fillId') or 0)] for x in styles.find(ns + 'cellXfs')]
    cells = ET.fromstring(book.read('xl/worksheets/sheet1.xml')).iter(ns + 'c')
    return {c.get('r'): formats[int(c.get('s') or 0)] for c in cells}


def tone(colour):
    """Same ranges as tone() in index.html."""
    if not colour:
        return ''
    r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (0, 2, 4))
    if max(r, g, b) - min(r, g, b) < .12:
        return ''
    hue, light, _ = colorsys.rgb_to_hls(r, g, b)
    hue *= 360
    if hue <= 15 or hue >= 340:
        return 'done' if light < .75 else ''
    return ('wait' if light >= .65 else 'ready') if 38 <= hue <= 70 else ''


def count(rows, fills):
    at = next((i for i, r in enumerate(rows) if any('ชื่อ' in c for c in r) and any('เบอร์' in c for c in r)), None)
    if at is None:
        sys.exit('No header row with "ชื่อ" and "เบอร์" was found.')
    head = [c.strip() for c in rows[at]]
    n = dict(done=0, ready=0, wait=0, work=0, nofin=0, cancel=0)
    for line, row in enumerate(rows[at + 1:], at + 2):
        col = lambda name: next((i for i, c in enumerate(head) if c.startswith(name)), None)
        cell = lambda name: row[col(name)].strip() if col(name) is not None and col(name) < len(row) else ''
        fill = lambda name: fills.get(f'{chr(65 + col(name))}{line}', '') if col(name) is not None else ''
        if not cell('ชื่อ'):
            continue
        colour = next((f for f in (fill('ชื่อ'), fill('ลำดับ')) if f not in ('', 'ffffff')), '')
        # Same rules, in the same order, as status() in index.html.
        n['cancel' if cell('ยกเลิก')
          else tone(colour)
          or ('done' if re.search('(รับ|ปล่อย|ส่งมอบ)(รถ)?แล้ว', cell('หมายเหตุ'))
              else 'work' if cell('อนุมัติ') else 'nofin')] += 1
    n['all'] = sum(v for k, v in n.items() if k != 'cancel')
    title = next((c for r in rows[:at] for c in r if 'เดือน' in c), '')
    return n, title.split('เดือน')[-1].strip()


BOXES = [('all', '#fff', 'จองทั้งหมด'), ('done', '#f00', 'ปล่อยรถแล้ว'), ('ready', '#ff0', 'มีรถ รอปล่อย'),
         ('wait', '#ffe599', 'รอรถ รอปล่อย'), ('work', '#fff', 'กำลังดำเนินการ'), ('nofin', '#fff', 'ยังไม่ได้ไฟแนนซ์'), ('cancel', '#d9d9d9', 'ยกเลิก')]


def draw(n, month, stamp):
    shown = [b for b in BOXES if b[0] != 'cancel' or n['cancel']]
    cells = ''
    for row in (shown[:3], shown[3:]):
        for key, bg, name in row:
            cells += f'<div class="{"four" if len(row) == 4 else ""}" style="background:{bg};grid-column:span {12 // len(row)}"><b>{n[key]}</b><span>{name}</span></div>'
    page = f'<!DOCTYPE html><meta charset="utf-8"><link rel="stylesheet" href="{FONT}"><style>{CSS}</style><h1>สรุปยอดจองรถ {html.escape(month)}</h1><div class="g">{cells}</div><p>ข้อมูลวันที่ {stamp} น.</p>'
    out = ROOT / 'preview.png'
    out.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        src = pathlib.Path(tmp, 'preview.html')
        src.write_text(page, encoding='utf-8')
        subprocess.run([os.environ.get('CHROME', 'google-chrome'), '--headless=new', '--disable-gpu', '--no-first-run', '--hide-scrollbars',
                        f'--user-data-dir={pathlib.Path(tmp, "profile")}', '--virtual-time-budget=10000', '--window-size=1200,630',
                        f'--screenshot={out}', src.as_uri()], check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not out.exists() or out.stat().st_size < 10000:
        sys.exit('Chrome did not write the preview image.')


def tag(page, name, value):
    page, hits = re.subn(rf'(<meta property="{name}" content=")[^"]*', lambda m: m[1] + html.escape(value), page)
    if hits != 1:
        sys.exit(f'{name} was found {hits} times in index.html.')
    return page


def main():
    sheet_id = os.environ['SHEET_ID']
    rows = list(csv.reader(io.StringIO(export(sheet_id, 'csv').decode('utf-8'))))
    n, month = count(rows, read_fills(export(sheet_id, 'xlsx')))
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7)))
    day = f'{now.day} {MONTHS[now.month - 1]} {(now.year + 543) % 100}'
    draw(n, month, f'{day} เวลา {now:%H:%M}')
    text = ' · '.join(f'{name} {n[key]}' for key, _, name in BOXES if key != 'cancel' or n['cancel']) + f' (ข้อมูล {day})'
    index = ROOT / 'index.html'
    page = index.read_text(encoding='utf-8')
    page = tag(page, 'og:description', text)
    # A new address each time, so a cached copy of the old picture is not reused.
    page = tag(page, 'og:image', f'https://teeptrp.github.io/car-booking/preview.png?t={now:%y%m%d%H%M}')
    page = tag(page, 'og:image:type', 'image/png')
    index.write_text(page, encoding='utf-8', newline='\n')
    print(n)


main()
