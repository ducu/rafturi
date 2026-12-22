#!/usr/bin/env python3
"""Pagini de recenzie salvate din Goodreads (HTML) -> data/books.json.

Goodreads nu mai are feed RSS, iar exportul CSV cere cont și acoperă tot raftul. Pentru o recenzie
nouă sau modificată e mai simplu: deschizi pagina recenziei (goodreads.com/review/show/…) în Chrome,
logat, apeși Cmd+S („Webpage, HTML Only”) și o salvezi în data/, apoi:

    python3 import_review.py data/review_5476404337.html [alt.html …] [--dry-run]

Pentru fiecare pagină se citesc: cartea (id, titlu, autor), nota, data citirii (ultimul „Finished
Reading” din Reading Progress), rafturile proprii și textul recenziei, adus la formatul din books.json
(același ca la import_csv.py: paragrafe separate prin <br/>, <i> păstrat, link-urile devin URL simplu,
mențiunile de autori/cărți devin doar numele).

Cartea existentă (după book_id) își păstrează link-ul, media Goodreads, titlul și coperta; una nouă
se adaugă în față, cu coperta descărcată în covers/. Dacă recenzia a fost mutată pe altă ediție (același
id de recenzie, alt book_id), cartea rămâne la locul ei, cu id-ul și coperta ediției noi. Ca la import_csv.py, books.json se scrie întreg:
dacă faci după aceea un import CSV dintr-un export mai vechi, recenzia revine la textul din export.
"""
import html
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from email.utils import format_datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data', 'books.json')
COVERS = os.path.join(ROOT, 'covers')
UA = {'User-Agent': 'Mozilla/5.0 (rafturi; +https://ducu.github.io/rafturi/)'}
KEEP_TAGS = {'i', 'b', 'em', 'strong', 'u', 's'}


def rfc_date(s):
    """'April 29, 2023' / 'Apr 29, 2023' -> data RFC 2822, ca în feed-ul RSS vechi."""
    for fmt in ('%B %d, %Y', '%b %d, %Y'):
        try:
            return format_datetime(datetime.strptime(s.strip(), fmt).replace(tzinfo=timezone.utc))
        except ValueError:
            pass
    return ''


def clean_review(raw):
    def anchor(m):
        href, inner = html.unescape(m.group(1)), m.group(2)
        # mențiunile de autori/cărți devin numele; restul link-urilor, URL-ul întreg
        if re.search(r'goodreads\.com/(author|book|series)/show/|^/(author|book)/show/', href):
            return inner
        return href

    s = re.sub(r'<a\s[^>]*?href="([^"]*)"[^>]*>(.*?)</a>', anchor, raw, flags=re.S)
    s = re.sub(r'<br\s*/?>', '<br/>', s)
    s = re.sub(r'</?([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>',
               lambda m: m.group(0) if m.group(1).lower() in KEEP_TAGS | {'br'} else '', s)
    s = html.unescape(s).strip()
    return re.sub(r'^(\s*<br/>)+|(<br/>\s*)+$', '', s).strip()


def parse(page):
    def one(pat, what, flags=re.S):
        m = re.search(pat, page, flags)
        if not m:
            sys.exit(f'Nu găsesc {what} în pagină — e pagina unei recenzii, salvată cât ești logat?')
        return m.group(1)

    review_id = one(r"<meta content='https://www\.goodreads\.com/review/show/(\d+)'\s+property='og:url'", 'id-ul recenziei')
    book_id = one(r'/review/edit/(\d+)', 'id-ul cărții')
    title = html.unescape(one(r'<a class="bookTitle"[^>]*>(.*?)</a>', 'titlul'))
    author = html.unescape(one(r'<a class="authorName"[^>]*><span itemprop="name">([^<]*)</span>', 'autorul'))
    m = re.search(r'<meta itemprop="ratingValue" content="(\d)"', page)
    rating = m.group(1) if m else '0'
    shelves = ', '.join(html.unescape(t) for t in re.findall(
        r'<a class="actionLinkLite" href="[^"]*\?tag=[^"]*">([^<]*)</a>', page))
    finished = re.findall(r"([A-Z][a-z]+ \d+, \d{4})\s*&ndash;\s*<span>\s*Finished Reading", page)
    timeline = re.findall(r"readingTimeline__text'>\s*([A-Z][a-z]+ \d+, \d{4})", page)
    body = re.search(r"itemprop='reviewBody'>(.*?)</div>", page, re.S)
    cover = re.search(r'<img border="0" alt="[^"]*" src="([^"]+)"', page)
    return {
        'review_id': review_id,
        'book_id': book_id,
        'title': title,
        'author_name': author,
        'user_rating': rating,
        'user_shelves': shelves,
        'user_read_at': rfc_date(finished[-1]) if finished else '',
        'user_date_added': rfc_date(timeline[0]) if timeline else '',
        'user_review': clean_review(body.group(1)) if body else '',
        'book_medium_image_url': cover.group(1) if cover else '',
    }


def download_cover(b):
    path = os.path.join(COVERS, f'{b["book_id"]}.jpg')
    if os.path.exists(path) or not b['book_medium_image_url']:
        return False
    try:
        req = urllib.request.Request(b['book_medium_image_url'], headers=UA)
        with urllib.request.urlopen(req, timeout=60) as r:
            open(path, 'wb').write(r.read())
    except Exception as e:
        # Python de pe python.org nu are certificatele instalate: încearcă curl, care folosește cele din sistem
        print(f'  urllib a eșuat ({e}); încerc curl', file=sys.stderr)
        r = subprocess.run(['curl', '-fsSL', '-A', UA['User-Agent'], '-o', path, b['book_medium_image_url']])
        if r.returncode != 0:
            print(f'  nu am putut descărca coperta pentru {b["title"]}', file=sys.stderr)
            return False
    return True


def switch_edition(books, rid, new):
    """Recenzia rid e în books.json sub alt book_id: trece cartea pe ediția nouă. Întoarce id-ul vechi."""
    bid = new['book_id']
    everything = books['currently'] + books['read']
    if any(b['book_id'] == bid for b in everything):
        return None
    old = next((b for b in everything if re.search(rf'/review/show/{rid}(?!\d)', b['link'])), None)
    if not old:
        return None
    old_id = old['book_id']
    old.update(book_id=bid, book_medium_image_url=new['book_medium_image_url'])
    books['years'] = {y: [bid if i == old_id else i for i in ids] for y, ids in books['years'].items()}
    return old_id


def main(argv):
    dry = '--dry-run' in argv
    files = [a for a in argv if not a.startswith('--')]
    if not files:
        sys.exit(__doc__)
    books = json.load(open(DATA, encoding='utf-8'))
    for f in files:
        new = parse(open(f, encoding='utf-8').read())
        rid = new.pop('review_id')
        bid = new['book_id']
        old_id = switch_edition(books, rid, new)
        where = next((sec for sec in ('currently', 'read') if any(b['book_id'] == bid for b in books[sec])), None)
        if where:
            old = next(b for b in books[where] if b['book_id'] == bid)
            changed = [k for k in new if k not in ('book_medium_image_url',) and new[k] != old.get(k)
                       and not (k in ('title', 'author_name', 'user_date_added') and old.get(k))]
            # titlul, autorul, link-ul, media, coperta și data adăugării rămân cele din books.json
            old.update({k: new[k] for k in ('user_rating', 'user_shelves', 'user_review')})
            if new['user_read_at']:
                old['user_read_at'] = new['user_read_at']
            entry, action = old, f'actualizat ({", ".join(changed) or "nimic schimbat"})'
            if old_id:
                action += f', ediție schimbată ({old_id} -> {bid})'
                if not dry and download_cover(entry):
                    action += ', cu copertă nouă'
        else:
            entry = {'book_id': bid, 'title': new['title'], 'author_name': new['author_name'],
                     'link': f'https://www.goodreads.com/review/show/{rid}', 'user_rating': new['user_rating'],
                     'average_rating': '', 'user_read_at': new['user_read_at'],
                     'user_date_added': new['user_date_added'], 'user_shelves': new['user_shelves'],
                     'user_review': new['user_review'], 'book_medium_image_url': new['book_medium_image_url']}
            where = 'read' if new['user_read_at'] else 'currently'
            books[where].insert(0, entry)
            action = f'adăugat la „{where}”'
            if not dry and download_cover(entry):
                action += ', cu copertă nouă'
        if where == 'read':
            for y in re.findall(r'\b(\d{4})\b', entry['user_shelves']):
                ids = books['years'].setdefault(y, [])
                if bid not in ids:
                    ids.insert(0, bid)
                    action += f', pus pe raftul {y}'
            books['years'] = dict(sorted(books['years'].items(), reverse=True))
        print(f'{entry["author_name"]} — {entry["title"]}: {action}')

    books['fetched'] = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    if dry:
        print('(--dry-run: nu scriu nimic)')
        return
    with open(DATA, 'w', encoding='utf-8') as fh:
        json.dump(books, fh, ensure_ascii=False, indent=1)
        fh.write('\n')


if __name__ == '__main__':
    main(sys.argv[1:])
