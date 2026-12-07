import csv, json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / 'إعدادات.json').read_text(encoding='utf-8'))

def normalize(s):
    return re.sub(r'[\u064b-\u065fـ]', '', str(s or '').lower()).replace('أ','ا').replace('إ','ا').replace('آ','ا')

def classify(text):
    text = normalize(text)
    signals = []
    for group in CONFIG['signals']:
        hits = [w for w in group['words'] if normalize(w) in text]
        if hits:
            signals.append((group, hits[0]))
    if not signals:
        return None
    points = min(100, sum(g['points'] for g, _ in signals))
    reasons = '؛ '.join(f"{g['label']}: {w}" for g, w in signals)
    course = 'الاحتراف' if any(g['label'] == 'إنتاج متقدم' for g, _ in signals) else 'المبتدئ'
    return points, reasons, course

def parse(platform, item):
    if platform == 'instagram':
        username = item.get('ownerUsername', '')
        text = item.get('caption', '')
        url = item.get('url', '')
    else:
        username = (item.get('authorMeta') or {}).get('name', '')
        text = item.get('text', '')
        url = item.get('webVideoUrl', '')
    username = str(username).strip().lstrip('@')
    if not re.fullmatch(r'[A-Za-z0-9._]{1,64}', username) or not str(url).startswith('https://'):
        return None
    scored = classify(text)
    if not scored:
        return None
    score, reasons, course = scored
    base = 'https://www.instagram.com/' if platform == 'instagram' else 'https://www.tiktok.com/@'
    return {'المنصة': platform, 'الحساب': '@'+username, 'الرابط': base+username, 'رابط الدليل': url,
            'المؤشرات': reasons, 'التقييم': score, 'الدورة المقترحة': course,
            'الموقع الجغرافي': 'غير معروف', 'نوع النتيجة': 'صاحب منشور عام — اهتمام محتمل',
            'الحالة': 'جديد', 'تاريخ الرصد': datetime.now(timezone.utc).isoformat()}

def run_task(task, token):
    params = urllib.parse.urlencode({'maxItems': CONFIG['max_items'], 'maxTotalChargeUsd': CONFIG['max_usd_per_task'], 'timeout': 240})
    url = 'https://api.apify.com/v2/actor-tasks/' + urllib.parse.quote(task, safe='~') + '/run-sync-get-dataset-items?' + params
    req = urllib.request.Request(url, data=b'{}', headers={'Authorization':'Bearer '+token, 'Content-Type':'application/json'}, method='POST')
    with urllib.request.urlopen(req, timeout=280) as response:
        result = json.load(response)
    if not isinstance(result, list):
        raise ValueError('لم ترجع المهمة قائمة نتائج')
    return result[:CONFIG['max_items']]

def main():
    sample = '--تجربة' in sys.argv
    if sample:
        datasets = json.loads((ROOT / 'بيانات-تجريبية.json').read_text(encoding='utf-8'))
    else:
        token = os.environ.get('APIFY_TOKEN', '')
        tasks = {'instagram':os.environ.get('APIFY_INSTAGRAM_TASK',''), 'tiktok':os.environ.get('APIFY_TIKTOK_TASK','')}
        if not token or not all(tasks.values()):
            raise SystemExit('يلزم إعداد APIFY_TOKEN و APIFY_INSTAGRAM_TASK و APIFY_TIKTOK_TASK؛ اقرأ دليل التشغيل.')
        datasets = {p:run_task(task, token) for p, task in tasks.items()}
    leads = {}
    for platform, data in datasets.items():
        for item in data:
            row = parse(platform, item)
            if row:
                key = (platform, row['الحساب'].lower())
                if key not in leads or row['التقييم'] > leads[key]['التقييم']:
                    leads[key] = row
    result = sorted(leads.values(), key=lambda x:x['التقييم'], reverse=True)
    dest = ROOT / 'نتائج'
    dest.mkdir(exist_ok=True)
    path = dest / 'عملاء-محتملون.csv'
    columns = ['المنصة','الحساب','الرابط','رابط الدليل','المؤشرات','التقييم','الدورة المقترحة','الموقع الجغرافي','نوع النتيجة','الحالة','تاريخ الرصد']
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        # CSV formula injection protection, including spreadsheet whitespace prefixes.
        for row in result:
            writer.writerow({k: ("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for k,v in row.items()})
    print(f'تم تجهيز {len(result)} نتيجة في {path}' + (' (بيانات تجريبية)' if sample else ''))

if __name__ == '__main__':
    main()
