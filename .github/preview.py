"""Redraw the link preview (preview.png and the og: tags) from the booking sheet.

Reads SHEET_ID and CHROME from the environment. Only totals are ever written
or printed: the repository and its logs are public, the customer rows are not.
"""
import csv, datetime, html, io, os, pathlib, re, subprocess, sys, tempfile, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
MONTHS = 'ม.ค. ก.พ. มี.ค. เม.ย. พ.ค. มิ.ย. ก.ค. ส.ค. ก.ย. ต.ค. พ.ย. ธ.ค.'.split()
FONT = 'https://fonts.googleapis.com/css2?family=Sarabun:wght@600;700&display=swap'
CSS = '''*{box-sizing:border-box}
body{margin:0;width:1200px;height:630px;background:#fff;color:#000;font-family:Sarabun,"Noto Sans Thai",sans-serif;font-weight:700;padding:4px 36px 0;overflow:hidden}
h1{font-size:62px;line-height:1.55;margin:0;text-align:center;white-space:nowrap}
.g{display:grid;grid-template-columns:repeat(12,1fr);border:solid #000;border-width:4px 0 0 4px}
.g div{border:solid #000;border-width:0 4px 4px 0;text-align:center;white-space:nowrap}
.a{grid-column:span 6;height:236px}.b{height:206px}
b{display:block;font-size:136px;line-height:1.1}.b b{font-size:104px;line-height:1.2}
span{display:block;font-size:54px;line-height:1.3}.b span{font-size:46px}.four span{font-size:36px;line-height:1.7}
p{margin:4px 0 0;text-align:center;font-size:34px;font-weight:600}'''


def read_sheet(sheet_id):
    url = f'https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv'
    with urllib.request.urlopen(url, timeout=60) as r:
        if 'csv' not in r.headers.get('Content-Type', ''):
            sys.exit('The sheet did not return CSV. Is link sharing still on?')
        return list(csv.reader(io.StringIO(r.read().decode('utf-8'))))


def count(rows):
    at = next((i for i, r in enumerate(rows) if any('ชื่อ' in c for c in r) and any('เบอร์' in c for c in r)), None)
    if at is None:
        sys.exit('No header row with "ชื่อ" and "เบอร์" was found.')
    head = [c.strip() for c in rows[at]]
    n = dict(done=0, date=0, work=0, nofin=0, cancel=0)
    for row in rows[at + 1:]:
        def cell(*names):
            i = next((i for i, c in enumerate(head) if c.startswith(names)), None)
            return row[i].strip() if i is not None and i < len(row) else ''
        if not cell('ชื่อ'):
            continue
        # Same rules, in the same order, as status() in index.html.
        n['cancel' if cell('ยกเลิก')
          else 'done' if re.search('(รับ|ปล่อย|ส่งมอบ)(รถ)?แล้ว', cell('หมายเหตุ'))
          else 'date' if cell('วันที่รับรถ', 'วันรับรถ')
          else 'work' if cell('อนุมัติ') else 'nofin'] += 1
    n['all'] = sum(v for k, v in n.items() if k != 'cancel')
    title = next((c for r in rows[:at] for c in r if 'เดือน' in c), '')
    return n, title.split('เดือน')[-1].strip()


def draw(n, month, stamp):
    small = [('date', '#ff0', 'นัดรับรถแล้ว'), ('work', '#fff', 'กำลังดำเนินการ'), ('nofin', '#fff', 'ยังไม่ได้ไฟแนนซ์')]
    if n['cancel']:
        small.append(('cancel', '#d9d9d9', 'ยกเลิก'))
    box = lambda cls, key, bg, name, span: f'<div class="{cls}" style="background:{bg};grid-column:span {span}"><b>{n[key]}</b><span>{name}</span></div>'
    cells = box('a', 'all', '#fff', 'จองทั้งหมด', 6) + box('a', 'done', '#f00', 'ปล่อยแล้ว', 6)
    cells += ''.join(box('b four' if len(small) == 4 else 'b', k, bg, name, 12 // len(small)) for k, bg, name in small)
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
    n, month = count(read_sheet(os.environ['SHEET_ID']))
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7)))
    day = f'{now.day} {MONTHS[now.month - 1]} {(now.year + 543) % 100}'
    draw(n, month, f'{day} เวลา {now:%H:%M}')
    text = f"จองทั้งหมด {n['all']} คัน ปล่อยแล้ว {n['done']} นัดรับรถแล้ว {n['date']} กำลังดำเนินการ {n['work']} ยังไม่ได้ไฟแนนซ์ {n['nofin']}"
    text += (f" ยกเลิก {n['cancel']}" if n['cancel'] else '') + f' (ข้อมูล {day})'
    index = ROOT / 'index.html'
    page = index.read_text(encoding='utf-8')
    page = tag(page, 'og:description', text)
    # A new address each time, so a cached copy of the old picture is not reused.
    page = tag(page, 'og:image', f'https://teeptrp.github.io/car-booking/preview.png?t={now:%y%m%d%H%M}')
    page = tag(page, 'og:image:type', 'image/png')
    index.write_text(page, encoding='utf-8', newline='\n')
    print(n)


main()
