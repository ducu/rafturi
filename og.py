#!/usr/bin/env python3
"""Cardul de previzualizare (WhatsApp, Facebook etc.): data/books.json + covers/ -> og.jpg (1200x630).

Același desen ca cardul Rafturi de pe pagina principală: ultimele coperți pe un raft, titlul sub ele.
Se rulează din când în când, local (are nevoie de Pillow și de fonturile macOS), apoi se face commit la og.jpg:

    python3 og.py
"""
import json
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
W, H = 1200, 630
SPLIT = 372  # unde începe partea de jos (titlul)
COVERS, COVER_W, COVER_H, OVERLAP = 7, 160, 245, 14
PAPER, RAISED, INK, SOFT, FAINT, RULE = '#ffffff', '#f4f4f2', '#201f1b', '#5b594e', '#918f80', '#d3d0c1'
BODONI = ('/System/Library/Fonts/Supplemental/Bodoni 72.ttc', 1)  # Book Italic
SANS = ('/System/Library/Fonts/Helvetica.ttc', 0)
EMOJI = '/System/Library/Fonts/Apple Color Emoji.ttc'


def count(n, word):
    """'212 cărți', '138 de cărți': româna pune „de” după numerele care se termină în 20–99 sau 00."""
    s = f'{n:,}'.replace(',', '.')
    return f'{s} de {word}' if n % 100 >= 20 or (n and n % 100 == 0) else f'{s} {word}'


def font(spec, size):
    return ImageFont.truetype(spec[0], size, index=spec[1])


def emoji(char, size):
    """Apple Color Emoji există doar la 160 px (bitmap); se desenează mare și se micșorează."""
    im = Image.new('RGBA', (200, 200), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 0), char, font=ImageFont.truetype(EMOJI, 160), embedded_color=True)
    return im.crop(im.getbbox()).resize((size, size * im.getbbox()[3] // im.getbbox()[2]), Image.LANCZOS)


def card(paint_top, emoji_char, title, desc, meta, url):
    """Un card 1200x630: sus (fundal cald) ce desenează `paint_top(img)`, jos titlul cu emoji, descrierea și cifrele."""
    img = Image.new('RGB', (W, H), PAPER)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, SPLIT), fill=RAISED)
    d.line((0, SPLIT, W, SPLIT), fill=RULE, width=2)
    paint_top(img)
    d = ImageDraw.Draw(img)

    # titlul, ca pe card: emoji + titlul în Bodoni italic, apoi descrierea și cifrele
    pad = 64
    e = emoji(emoji_char, 92)
    img.paste(e, (pad, SPLIT + 36), e)
    d.text((pad + 92 + 22, SPLIT + 12), title, font=font(BODONI, 112), fill=INK)
    d.text((pad, SPLIT + 160), desc, font=font(SANS, 30), fill=SOFT)
    x = pad
    for ch in meta.upper():  # litere rărite, ca meta de pe card
        d.text((x, SPLIT + 214), ch, font=font(SANS, 21), fill=FAINT)
        x += d.textlength(ch, font=font(SANS, 21)) + 2.6
    d.text((W - pad, H - 52), url, font=font(SANS, 21), fill=FAINT, anchor='ra')
    return img


def save(img, path):
    img.save(path, quality=88, optimize=True)
    print(f'{path}: {os.path.getsize(path) // 1024} KB')


def main():
    data = json.load(open(os.path.join(ROOT, 'data', 'books.json'), encoding='utf-8'))
    books = [b for b in data['read'] if os.path.exists(os.path.join(ROOT, 'covers', b['book_id'] + '.jpg'))][:COVERS]

    def shelf(img):
        # raftul și coperțile, cu umbre moi
        total = COVER_W + (len(books) - 1) * (COVER_W - OVERLAP)
        x0, shelf_y = (W - total) // 2, SPLIT - 40
        ImageDraw.Draw(img).rounded_rectangle((x0 - 30, shelf_y, x0 + total + 30, shelf_y + 10), radius=5, fill=RULE)
        for i, b in enumerate(books):
            cover = Image.open(os.path.join(ROOT, 'covers', b['book_id'] + '.jpg')).convert('RGB')
            cover = cover.resize((COVER_W, COVER_H), Image.LANCZOS)
            x, y = x0 + i * (COVER_W - OVERLAP), shelf_y - COVER_H
            shadow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(shadow).rounded_rectangle((x + 2, y + 8, x + COVER_W + 2, y + COVER_H + 8), radius=6, fill=(32, 31, 27, 90))
            blurred = shadow.filter(ImageFilter.GaussianBlur(9))
            img.paste(blurred, (0, 0), blurred)
            mask = Image.new('L', cover.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, COVER_W - 1, COVER_H - 1), radius=5, fill=255)
            img.paste(cover, (x, y), mask)

    meta = count(len(data['read']), 'cărți citite') + f' · {len(data["currently"])} în curs'
    save(card(shelf, '📚', 'Rafturi', 'Ce citesc și ce am citit, cu recenziile mele.', meta, 'ducu.github.io/rafturi'),
         os.path.join(ROOT, 'og.jpg'))


if __name__ == '__main__':
    main()
