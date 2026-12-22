"""Authenticated school library: descriptor-relative access; create-only uploads."""
from contextlib import contextmanager
from html import escape
import os
from pathlib import Path
import re
import secrets
import stat
from urllib.parse import parse_qsl, quote

from .settings import SCHOOL as ROOT
LIMIT = 100 * 1024 * 1024
DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
TYPES = {'.pdf':('application/pdf',b'%PDF-'), '.jpg':('image/jpeg',b'\xff\xd8\xff'),
         '.png':('image/png',b'\x89PNG\r\n\x1a\n'), '.gif':('image/gif',b'GIF8'),
         '.webp':('image/webp',b'RIFF')}
TYPES['.jpeg'] = TYPES['.jpg']


def valid(name):
    return bool(name and not name.startswith('.') and name.isprintable() and
                not re.search(r'[/\\:\x00]',name) and len(name.encode())<=255)


@contextmanager
def directory(parts):
    fd = os.open(ROOT, DIR)
    try:
        device = os.fstat(fd).st_dev
        for part in parts:
            child = os.open(part, DIR, dir_fd=fd)
            os.close(fd)
            fd = child
            if os.fstat(fd).st_dev != device:
                raise ValueError
        yield fd
    finally:
        os.close(fd)


def link(parts, action='path'):
    if not parts and action=='path':
        return '/files'
    return '/files?' + action + '=' + quote('/'.join(parts), safe='/')


def module_titles(snapshot):
    data = snapshot or {}
    titles = {'gsp165': ('GSP165', 'The Law and You'),
              'gsp171': ('GSP171', 'Fundamentals of Intellectual Property Law in Singapore'),
              'gsp177': ('GSP177', 'Fundamentals of Investing'),
              'gsp185': ('GSP185', 'Recruitment and Selection (Practice)'),
              'sde101': ('SDE101', 'Essential English Skills for Academic Success'),
              'cdo303': ('CDO303', 'Impact Startup Challenge in Singapore')}
    for term in sorted(data.get('terms') or [], key=lambda t:t.get('start','')):
        for row in term.get('modules') or []:
            if row.get('code') and row.get('title'):
                titles[row['code'].casefold()] = (row['code'],row['title'])
    for row in data.get('enrollments') or []:
        if row.get('code') and row.get('title'):
            titles[row['code'].casefold()] = (row['code'],row['title'])
    return titles


def label_text(text):
    return escape(text.replace('\u2013','-').replace('\u2014','-'))


SEMESTER = re.compile(r'y([1-9][0-9]*)-s([1-9][0-9]*)', re.I)
MODULE = re.compile(r'^[A-Z]{2,4}[0-9]{3}', re.I | re.ASCII)


def display_folder(name, titles, top=False, crumb=False):
    # HTML only. Never feed aliases back into link(), directory() or uploads.
    if top:
        match = SEMESTER.fullmatch(name)
        if match or name=='acadnode-inbox':
            label = f'Year {match[1]} · Sem {match[2]}' if match else 'Fees &amp; Receipts Inbox'
            if crumb:
                return label
            return f'{label} <small class="folder-slug">{escape(name)}</small>'
    prefix = MODULE.match(name)
    key = prefix[0].casefold() if prefix else name.casefold()
    if key in titles:
        code,title = titles[key]
        if crumb:
            return escape(code)
        return f'{escape(code)} · {label_text(title)}'
    return label_text(name)


def listing(fd, parts, titles):
    crumbs = [f'<a href="{link([])}">School</a>']
    for i,part in enumerate(parts,1):
        crumbs.append(f'<a href="{link(parts[:i])}">{display_folder(part,titles,i==1,crumb=True)}</a>')
    rows = []
    for name in os.listdir(fd):
        if not valid(name):
            continue
        try:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        except OSError:
            continue
        path = parts+[name]
        title = escape(name)
        if stat.S_ISDIR(info.st_mode):
            if parts==['y3-s1'] and name.casefold()=='planning':
                continue
            row = f'<a class="folder" href="{link(path)}"><span>{display_folder(name,titles,not parts)}</span><span aria-hidden="true">›</span></a>'
            semester = SEMESTER.fullmatch(name) if not parts else None
            if semester:
                order = (0,-int(semester[1]),-int(semester[2]))
            elif not parts and name=='acadnode-inbox':
                order = (3,)
            else:
                order = (1,)
        elif stat.S_ISREG(info.st_mode) and info.st_nlink==1:
            order = (2,)
            preview = ''
            if Path(name).suffix.lower() in TYPES:
                preview = f'<a target="_blank" rel="noopener" href="{link(path,"view")}">Preview</a>'
            row = (f'<span>{title}</span><div class="actions">{preview}'
                   f'<a href="{link(path,"download")}">Download</a></div>')
        else:
            continue
        rows.append((order,name.casefold(),f'<li class="line">{row}</li>'))
    back = parent = ''
    if parts:
        up = link(parts[:-1])
        back = f'<a class="folder-back" href="{up}" aria-label="Parent folder">←</a>'
        parent = (f'<li class="line parent-row"><a class="parent-link" href="{up}">'
                  '<b>..</b> (Parent folder)</a></li>')
    items = ''.join(r[2] for r in sorted(rows)) or '<li>This folder is empty.</li>'
    return ('<div class="line"><h1>Files</h1><button class="primary" id="upload">Upload file to current folder</button></div>'
            f'<section class="card"><div class="folder-nav">{back}<div class="crumbs">{" / ".join(crumbs)}</div></div>'
            f'<input hidden type="file" id="picker" data-folder="{link(parts,"upload")}">'
            '<p id="file-msg" role="status">New files only · 100 MiB maximum</p>'
            f'<ul class="library">{parent}{items}</ul></section>')


def publish(fd, name, stream, size):
    # Publish only complete files. link() is atomic and never replaces a destination.
    tmp = '.acadnode-' + secrets.token_hex(20)
    out = os.open(tmp, os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW, 0o600, dir_fd=fd)
    try:
        with os.fdopen(out,'wb') as dest:
            while size:
                block = stream.read(min(size, 256*1024))
                if not block:
                    raise ValueError
                dest.write(block)
                size -= len(block)
            dest.flush()
            os.fsync(dest.fileno())
        os.link(tmp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
    finally:
        os.unlink(tmp, dir_fd=fd)


def send_file(h, fd, name, view):
    info = os.stat(name,dir_fd=fd,follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError
    with os.fdopen(os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd),'rb') as src:
        actual = os.fstat(src.fileno())
        if not os.path.samestat(info,actual) or actual.st_nlink!=1 or actual.st_dev!=os.fstat(fd).st_dev:
            raise ValueError
        mime, disposition = 'application/octet-stream','attachment'
        if view:
            mime, magic = TYPES.get(Path(name).suffix.lower(), ('',None))
            head = src.read(12)
            if not magic or not head.startswith(magic) or (mime=='image/webp' and head[8:]!=b'WEBP'):
                return h.send_error(415)
            src.seek(0)
            disposition = 'inline'
        h.send_response(200)
        h.send_header('Content-Type',mime)
        h.send_header('Content-Disposition',disposition+"; filename*=UTF-8''"+quote(name,safe=''))
        h.send_header('Content-Length',str(actual.st_size))
        h.send_header('Cross-Origin-Resource-Policy','same-origin')
        h.end_headers()
        left = actual.st_size
        while left:
            chunk = src.read(min(left,256*1024))
            if not chunk:
                break
            h.wfile.write(chunk)
            left -= len(chunk)


def handle(h, render, latest):
    try:
        query = h.path.partition('?')[2]
        (action, raw), = parse_qsl(query,keep_blank_values=True,strict_parsing=True,errors='strict',max_num_fields=1) if query else [('browse','')]
        if action=='path':
            action='browse'
        parts = raw.split('/') if raw else []
        if not all(map(valid,parts)) or action not in ('browse','upload','view','download'):
            raise ValueError
        if h.command != ('POST' if action=='upload' else 'GET'):
            return h.send_error(405)
        name = parts.pop() if action!='browse' and parts else None
        if action!='browse' and not name:
            raise ValueError
        size = '0'
        if action=='upload':
            hdr = h.headers
            if (hdr.get_all('Origin')!=['https://'+hdr['Host']] or hdr.get_all('X-AcadNode')!=['files']
                    or hdr.get('Sec-Fetch-Site','same-origin')!='same-origin'):
                return h.send_error(403)
            if 'Transfer-Encoding' in hdr or hdr.get_content_type()!='application/octet-stream':
                raise ValueError
            size, = hdr.get_all('Content-Length',[])
            if not size.isdecimal() or not 0<int(size)<=LIMIT:
                return h.send_error(413)
        with directory(parts) as fd:
            if action=='browse':
                payload = render(listing(fd,parts,module_titles(latest())),'/files').encode()
                h.send_response(200)
                h.send_header('Content-Type','text/html; charset=utf-8')
                h.send_header('Content-Length',str(len(payload)))
                h.end_headers()
                h.wfile.write(payload)
            elif action=='upload':
                publish(fd,name,h.rfile,int(size))
                h.send_response(201)
                h.send_header('Content-Length','0')
                h.end_headers()
            else:
                send_file(h,fd,name,action=='view')
    except FileExistsError:
        h.send_error(409)
    except ValueError:
        h.send_error(400)
    except (ConnectionError,TimeoutError):
        h.close_connection=True
    except OSError:
        h.send_error(404)
