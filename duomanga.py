#!/usr/bin/env python3
"""Convert image directories, ZIP/CBZ or image-only EPUB into Japanese fixed-layout EPUB3.
Requires Pillow. Default layout matches Apple Books test J: 1129x1600 logical
viewport, automatic spreads, and original raster dimensions. JPEG/PNG bytes
are preserved unless splitting, orientation correction, or conversion is needed.
Use --spread landscape --match-viewport for the tested H configuration.
"""
import argparse, io, posixpath, re, sys, uuid, zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
from PIL import Image, ImageOps

OPF = 'http://www.idpf.org/2007/opf'
DC = 'http://purl.org/dc/elements/1.1/'
XLINK = 'http://www.w3.org/1999/xlink'
EXTS = {'.jpg','.jpeg','.png','.webp','.gif','.bmp','.tif','.tiff','.avif'}

def tag(e): return e.tag.rsplit('}', 1)[-1]
def natural(s): return [int(x) if x.isdigit() else x.casefold() for x in re.split(r'(\d+)',s)]
def resolve(base, href):
    u = urlsplit(href)
    if u.scheme or u.netloc: raise ValueError('External image reference not supported: '+href)
    return posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(u.path)))

def read_source(z):
    names = set(z.namelist())
    if 'META-INF/container.xml' not in names:
        imgs = sorted((n for n in names if Path(n).suffix.lower() in EXTS and not any(p.startswith('.') or p=='__MACOSX' for p in n.split('/'))), key=natural)
        return [(n, z.read(n)) for n in imgs], None, [], 'ja', False
    root = ET.fromstring(z.read('META-INF/container.xml'))
    op = next(e.get('full-path') for e in root.iter() if tag(e)=='rootfile')
    r = ET.fromstring(z.read(op))
    manifest = {e.get('id'):e for e in r.find(f'{{{OPF}}}manifest')}
    md = r.find(f'{{{OPF}}}metadata')
    title = md.findtext(f'{{{DC}}}title')
    authors = [e.text for e in md.findall(f'{{{DC}}}creator') if e.text]
    lang = md.findtext(f'{{{DC}}}language') or 'ja'
    pages = []
    for ref in r.find(f'{{{OPF}}}spine'):
        if ref.get('linear') == 'no': continue
        item = manifest[ref.get('idref')]
        name = resolve(op,item.get('href'))
        if item.get('media-type','').startswith('image/'):
            pages.append((name,z.read(name))); continue
        doc = ET.fromstring(z.read(name))
        refs = []
        for el in doc.iter():
            if tag(el)=='img': href=el.get('src')
            elif tag(el)=='image': href=el.get(f'{{{XLINK}}}href') or el.get('href')
            else: continue
            if href: refs.append(resolve(name,href))
        refs = list(dict.fromkeys(refs))
        if len(refs)!=1:
            raise ValueError(f'{name}: expected one distinct image, got {len(refs)}. Use original ZIP/CBZ for multi-image or tiled EPUBs.')
        pages.append((refs[0],z.read(refs[0])))
    return pages,title,authors,lang,True

def read_input(source):
    """Read pages, filling missing metadata from an input named '[Author] Title'."""
    inferred_title, inferred_authors = None, []
    match = re.fullmatch(r'\[([^\[\]]+)\]\s*(\S.*)', input_name(source).strip())
    if match and match[1].strip():
        inferred_title, inferred_authors = match[2].strip(), [match[1].strip()]
    if source.is_dir():
        files = []
        for path in source.rglob('*'):
            rel = path.relative_to(source)
            if (path.is_file() and path.suffix.lower() in EXTS
                    and not any(part.startswith('.') or part == '__MACOSX' for part in rel.parts)):
                files.append((rel.as_posix(), path))
        files.sort(key=lambda entry: (natural(entry[0]), entry[0]))
        return [(name, path.read_bytes()) for name, path in files], inferred_title, inferred_authors, 'ja', False
    with zipfile.ZipFile(source) as zin:
        pages, title, authors, lang, is_epub = read_source(zin)
    return pages, book_title(title, inferred_title), authors or inferred_authors, lang, is_epub


def input_name(source):
    return source.name if source.is_dir() else source.stem


def png(im):
    b=io.BytesIO(); im.save(b,format='PNG'); return b.getvalue()

def prepare(name, data, split):
    with Image.open(io.BytesIO(data)) as src:
        fmt=src.format; orientation=src.getexif().get(274,1)
        im=ImageOps.exif_transpose(src); w,h=im.size
        if im.mode not in ('RGB','RGBA','L','LA','P','1','I','I;16'):
            im=im.convert('RGB')
        if split and w>h:
            for part in (im.crop((w//2,0,w,h)),im.crop((0,0,w//2,h))):
                yield png(part), 'png', *part.size
        elif fmt in ('JPEG','PNG') and orientation==1 and src.mode not in ('CMYK','YCbCr'):
            yield data, 'jpg' if fmt=='JPEG' else 'png', w,h
        else: yield png(im), 'png', w,h

def match_viewport(data, ext, w, h, W, H):
    """Fit the raster to the logical page without cropping or stretching."""
    if (w, h) == (W, H):
        return data, ext, w, h
    with Image.open(io.BytesIO(data)) as im:
        # Composite transparent images over white rather than losing alpha to black.
        rgba = im.convert('RGBA')
        rgb = Image.new('RGB', rgba.size, 'white')
        rgb.paste(rgba, mask=rgba.getchannel('A'))
        fitted = ImageOps.pad(rgb, (W, H), method=Image.Resampling.LANCZOS, color='white')
        if ext == 'png':
            return png(fitted), 'png', W, H
        out = io.BytesIO()
        fitted.save(out, format='JPEG', quality=95, subsampling=0)
        return out.getvalue(), 'jpg', W, H


def book_title(override, embedded):
    return next((t.strip() for t in (override, embedded) if t and t.strip()), None)

def safe_filename(title):
    # Keep Unicode/Japanese titles, but replace characters invalid on Windows.
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', title).strip().rstrip('. ')
    if not name or name in ('.', '..'):
        return None
    if re.match(r'^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)', name, re.I):
        name = '_' + name
    return name

def write_epub(source, out, args, source_data=None):
    if source_data is None:
        source_data = read_input(source)
    raw,title,authors,lang,is_epub=source_data
    if not raw: raise ValueError('No page images found')
    title=escape(book_title(args.title, title) or input_name(source))
    authors=[args.author] if args.author else authors
    lang=escape(args.language or lang)
    W,H=args.width,args.height
    ident='urn:uuid:'+str(uuid.uuid4())
    now=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    manifest=[]; spine=[]; toc=[]; count=0; inserted_blank=False
    container='''<?xml version="1.0" encoding="UTF-8"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="item/standard.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'''
    css='@charset "UTF-8";\r\n\r\nhtml,\r\nbody {\r\n  margin:    0;\r\n  padding:   0;\r\n  font-size: 0;\r\n}\r\nsvg {\r\n  margin:    0;\r\n  padding:   0;\r\n}\r\n'
    with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('mimetype','application/epub+zip',compress_type=zipfile.ZIP_STORED)
        z.writestr('META-INF/container.xml',container)
        z.writestr('item/style/fixed-layout.css',css)
        def add(data,ext,w,h):
            nonlocal count
            count+=1; n=f'{count:05d}'; image=f'i-{n}'; page=f'p-{n}'
            cover=count==1
            # In single-page mode explicitly center every page. In automatic
            # mode let the reader decide, unless the user requests page sides.
            assign_sides = args.page_sides if args.page_sides is not None else args.spread in ('landscape', 'both')
            if cover or args.spread == 'none':
                side = 'rendition:page-spread-center'
            elif assign_sides:
                side = 'page-spread-right' if count % 2 == 0 else 'page-spread-left'
            else:
                side = None
            # Uniform logical viewport; SVG preserves original aspect ratio without cropping.
            imagepath=f'image/{image}.{ext}'
            z.writestr('item/'+imagepath,data,compress_type=zipfile.ZIP_STORED)
            body=' epub:type="cover"' if cover else ''
            doc=f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{lang}"><head><meta charset="UTF-8"/><title>{title}</title><meta name="viewport" content="width={W}, height={H}"/><link rel="stylesheet" type="text/css" href="../style/fixed-layout.css"/></head><body{body}><div class="main"><svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" version="1.1" width="100%" height="100%" viewBox="0 0 {W} {H}"><image width="{W}" height="{H}" xlink:href="../{imagepath}"/></svg></div></body></html>'''
            z.writestr(f'item/xhtml/{page}.xhtml',doc)
            mime='image/jpeg' if ext=='jpg' else 'image/png'
            prop=' properties="cover-image"' if cover else ''
            manifest.append(f'<item id="{image}" href="{imagepath}" media-type="{mime}"{prop}/>')
            manifest.append(f'<item id="{page}" href="xhtml/{page}.xhtml" media-type="application/xhtml+xml" properties="svg" fallback="{image}"/>')
            side_attr = f' properties="{side}"' if side else ''
            spine.append(f'<itemref idref="{page}" linear="yes"{side_attr}/>')
            toc.append(page)
        for i,(name,data) in enumerate(raw):
            for page in prepare(name,data,not args.keep_spreads):
                if getattr(args, "match_viewport", False):
                    page = match_viewport(*page, W, H)
                add(*page)
                if count==1 and (args.blank_after_cover or (not is_epub and not args.no_blank)):
                    add(png(Image.new('L',(W,H),255)),'png',W,H)
                    inserted_blank=True
        if count==0: raise ValueError('No output pages')
        creators=''.join(f'<dc:creator>{escape(a)}</dc:creator>' for a in authors)
        opf=f'''<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="{OPF}" version="3.0" xml:lang="{lang}" unique-identifier="book-id" prefix="rendition: http://www.idpf.org/vocab/rendition/# fixed-layout-jp: http://www.digital-comic.jp/ ebpaj: http://www.ebpaj.jp/ ibooks: http://vocabulary.itunes.apple.com/rdf/ibooks/vocabulary-extensions-1.0/">
<metadata xmlns:dc="{DC}"><dc:identifier id="book-id">{ident}</dc:identifier><dc:title>{title}</dc:title>{creators}<dc:language>{lang}</dc:language><meta property="dcterms:modified">{now}</meta><meta property="rendition:layout">pre-paginated</meta><meta property="rendition:orientation">auto</meta><meta property="rendition:spread">{args.spread}</meta><meta property="ibooks:binding">false</meta><meta name="book-type" content="comic"/><meta name="original-resolution" content="{W}x{H}"/><meta name="orientation-lock" content="none"/><meta property="ebpaj:guide-version">1.1.3</meta><meta property="ibooks:specified-fonts">true</meta><meta property="fixed-layout-jp:viewport">width={W}, height={H}</meta></metadata>
<manifest><item id="nav" href="navigation.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="css" href="style/fixed-layout.css" media-type="text/css"/>{''.join(manifest)}</manifest>
<spine page-progression-direction="rtl">{''.join(spine)}</spine></package>'''
        z.writestr('item/standard.opf',opf)
        start=toc[min(2 if inserted_blank else 1, len(toc)-1)]
        nav=f'''<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{lang}"><head><title>{title}</title></head><body><nav epub:type="toc" id="toc"><h1>Contents</h1><ol><li><a href="xhtml/{toc[0]}.xhtml">{title}</a></li></ol></nav><nav epub:type="landmarks" id="guide"><h1>Guide</h1><ol><li><a epub:type="cover" href="xhtml/{toc[0]}.xhtml">Cover</a></li><li><a epub:type="bodymatter" href="xhtml/{start}.xhtml">Start</a></li></ol></nav></body></html>'''
        z.writestr('item/navigation.xhtml',nav)
    print(f'{out}: {count} pages, {W}x{H} viewport, RTL, spread={args.spread}')

def convert_input(source, args, output=None, output_dir=None):
    if source.is_dir():
        source = source.resolve()
    source_data = read_input(source)
    title = book_title(args.title, source_data[1])
    filename = safe_filename(title) if title else None
    if output is not None:
        out = output
    else:
        out = source.with_name((filename or input_name(source)+'-japanese')+'.epub')
        if output_dir is not None:
            out = output_dir / out.name
        # When rebuilding an EPUB with a matching title, never overwrite the input.
        if source.resolve()==out.resolve():
            out = out.with_name(out.stem+'-japanese.epub')
    if source.resolve()==out.resolve(): raise ValueError('Output must be different from input')
    if out.exists(): raise FileExistsError(f'Output already exists: {out}')
    try: write_epub(source,out,args,source_data)
    except Exception:
        if out.exists(): out.unlink()
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path,help='Image directory (including subfolders), ZIP, CBZ or image-only EPUB; parent directory with --batch')
    p.add_argument('-o','--output',type=Path,help='Output EPUB filename, or output directory with --batch')
    p.add_argument('--batch',action='store_true',help='Create one EPUB per immediate image directory or ZIP/CBZ in input; ignore existing EPUBs')
    p.add_argument('--iphone-duo', action=argparse.BooleanOptionalAction, default=False,
                   help='Use optional 1878x2670 logical viewport; default 1129x1600 matches Apple Books tests C/E')
    p.add_argument('--width', type=int, help='Override preset viewport width')
    p.add_argument('--height', type=int, help='Override preset viewport height')
    p.add_argument('--title'); p.add_argument('--author'); p.add_argument('--language')
    p.add_argument('--spread',choices=['landscape','auto','none','both'],default='auto',
                   help='auto (default): tested Apple Books layout J; landscape: Japanese layout C/H; none: single pages; both: spreads in both orientations')
    p.add_argument('--page-sides', action=argparse.BooleanOptionalAction, default=None,
                   help='Explicit alternating left/right page assignments (default on for landscape/both, off for auto; never used with none)')
    p.add_argument('--match-viewport', action=argparse.BooleanOptionalAction, default=False, help='Match raster pages to the logical viewport (off by default, test J). Resized JPEGs are re-encoded. Combine with --spread landscape for test H.')
    p.add_argument('--keep-spreads',action='store_true',help='Do not split landscape source images')
    g=p.add_mutually_exclusive_group(); g.add_argument('--no-blank',action='store_true',help='Do not insert the default blank after cover for directories or ZIP/CBZ'); g.add_argument('--blank-after-cover',action='store_true',help='Insert blank after cover even for EPUB input')
    a=p.parse_args()
    default_w, default_h = (1878,2670) if a.iphone_duo else (1129,1600)
    a.width = default_w if a.width is None else a.width
    a.height = default_h if a.height is None else a.height
    if a.width<=0 or a.height<=0: p.error('Viewport dimensions must be positive')
    if a.batch:
        if not a.input.is_dir(): p.error('--batch input must be a directory')
        try:
            sources = sorted(
                (path for path in a.input.iterdir()
                 if not path.name.startswith('.') and path.name != '__MACOSX'
                 and (a.output is None or path.resolve() != a.output.resolve())
                 and (path.is_dir() or (path.is_file() and path.suffix.lower() in ('.zip', '.cbz')))),
                key=lambda path: (natural(path.name), path.name))
            if not sources: raise ValueError('No image directories or ZIP/CBZ files found')
            if a.output is not None:
                a.output.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            p.exit(1, f'Error: {e}\n')
        failed = 0
        for source in sources:
            try: convert_input(source,a,output_dir=a.output)
            except Exception as e:
                failed += 1
                print(f'Error: {source}: {e}', file=sys.stderr)
        print(f'Batch complete: {len(sources)-failed} created, {failed} failed.')
        if failed: p.exit(1)
    else:
        try: convert_input(a.input,a,output=a.output)
        except Exception as e:
            p.exit(1,f'Error: {e}\n')
if __name__=='__main__': main()
