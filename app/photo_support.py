"""Bounded, local photo intake using only the Python standard library.

Browsers convert JPG/PNG selections to PNG before posting. The server validates
PNG structure, CRCs, dimensions and the bounded decompressed scanline stream,
then retains only rendering chunks (no EXIF, comments or arbitrary metadata).
"""
from __future__ import annotations
import hashlib
import struct
import zlib
from email import policy
from email.parser import BytesParser
from urllib.parse import parse_qs

MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_REQUEST_BYTES = 16 * 1024 * 1024
MAX_BATCH = 3
MAX_TICKET_PHOTOS = 6
MAX_DIMENSION = 1600
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'


def prepare_photos(files):
    if len(files) > MAX_BATCH:
        raise ValueError('Choose at most 3 photos per upload.')
    return [validate_png(raw) for raw in files]


def validate_png(raw):
    if not isinstance(raw, bytes) or not 45 <= len(raw) <= MAX_PHOTO_BYTES:
        raise ValueError('Each photo must be a valid image no larger than 5 MB.')
    if not raw.startswith(PNG_SIGNATURE):
        raise ValueError('Photo conversion is required. Enable JavaScript and choose a JPG or PNG again; HEIC, GIF and SVG are not supported.')
    position = 8
    chunks = []
    seen = []
    pixels = bytearray()
    width = height = channels = 0
    ended_data = False
    while position < len(raw):
        if len(seen) >= 1024 or position + 12 > len(raw):
            raise ValueError('Invalid PNG structure.')
        size = struct.unpack('>I', raw[position:position+4])[0]
        kind = raw[position+4:position+8]
        end = position + size + 12
        if end > len(raw) or not all(65 <= b <= 90 or 97 <= b <= 122 for b in kind):
            raise ValueError('Invalid PNG chunk.')
        data = raw[position+8:end-4]
        crc = struct.unpack('>I', raw[end-4:end])[0]
        if zlib.crc32(kind+data) & 0xffffffff != crc:
            raise ValueError('The photo is damaged (PNG checksum mismatch).')
        if not seen and kind != b'IHDR':
            raise ValueError('Missing PNG image header.')
        if kind == b'IHDR':
            if seen or size != 13:
                raise ValueError('Invalid PNG image header.')
            width,height,depth,color,compression,filter_method,interlace = struct.unpack('>IIBBBBB', data)
            if not (0 < width <= MAX_DIMENSION and 0 < height <= MAX_DIMENSION):
                raise ValueError('Photo must be resized to at most 1600 pixels per side. Please choose it again with JavaScript enabled.')
            if depth != 8 or color not in (0,2,4,6) or (compression,filter_method,interlace) != (0,0,0):
                raise ValueError('Unsupported PNG encoding. Please choose the photo again to convert it in your browser.')
            channels = {0:1,2:3,4:2,6:4}[color]
        elif kind == b'IDAT':
            if ended_data:
                raise ValueError('Invalid PNG data order.')
            pixels.extend(data)
        elif kind == b'IEND':
            if size or b'IDAT' not in seen or end != len(raw):
                raise ValueError('Invalid PNG image ending.')
        elif kind == b'PLTE':
            if b'IDAT' in seen or kind in seen or not size or size % 3 or size > 768:
                raise ValueError('Invalid PNG palette.')
        elif kind == b'tRNS':
            if b'IDAT' in seen or kind in seen or color not in (0,2) or size != (2 if color == 0 else 6):
                raise ValueError('Invalid PNG transparency.')
        elif kind[0] < 97:
            raise ValueError('Unsupported critical PNG chunk.')
        if b'IDAT' in seen and kind != b'IDAT':
            ended_data = True
        if kind in (b'IHDR',b'PLTE',b'IDAT',b'tRNS',b'IEND'):
            chunks.append(raw[position:end])
        seen.append(kind)
        position = end
    if not seen or seen[-1] != b'IEND':
        raise ValueError('Incomplete PNG photo.')
    expected = height * (1 + width * channels)
    decoder = zlib.decompressobj()
    try:
        decoded = decoder.decompress(bytes(pixels), expected + 1)
    except zlib.error as exc:
        raise ValueError('The photo contains invalid compressed pixels.') from exc
    if len(decoded) != expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise ValueError('Invalid or oversized decompressed photo.')
    stride = 1 + width * channels
    if any(decoded[i] > 4 for i in range(0,expected,stride)):
        raise ValueError('Invalid PNG row filter.')
    cleaned = PNG_SIGNATURE + b''.join(chunks)
    return dict(content=cleaned,sha256=hashlib.sha256(cleaned).hexdigest(),width=width,height=height)


def parse_form(headers, stream):
    try:
        size = int(headers.get('Content-Length','0'))
    except ValueError as exc:
        raise ValueError('Invalid request length.') from exc
    if not 0 <= size <= MAX_REQUEST_BYTES:
        raise ValueError('Upload is too large. Choose at most 3 photos, each under 5 MB.')
    if headers.get('Transfer-Encoding'):
        raise ValueError('Unsupported request encoding.')
    raw = stream.read(size)
    if len(raw) != size:
        raise ValueError('The upload was interrupted. Please try again.')
    content_type = headers.get('Content-Type','application/x-www-form-urlencoded')
    if content_type.lower().startswith('application/x-www-form-urlencoded'):
        pairs = parse_qs(raw.decode('utf-8'),keep_blank_values=True,max_num_fields=40)
        if any(len(v) != 1 for v in pairs.values()):
            raise ValueError('Duplicate form fields are not supported.')
        return {k:v[0] for k,v in pairs.items()}, []
    if not content_type.lower().startswith('multipart/form-data') or '\r' in content_type or '\n' in content_type:
        raise ValueError('Unsupported form format.')
    message = BytesParser(policy=policy.default).parsebytes(('Content-Type: '+content_type+'\r\nMIME-Version: 1.0\r\n\r\n').encode()+raw)
    if not message.is_multipart() or message.defects:
        raise ValueError('Invalid multipart upload.')
    fields,files = {},[]
    parts = list(message.iter_parts())
    if len(parts) > 40:
        raise ValueError('Too many form parts.')
    for part in parts:
        if part.is_multipart() or part.defects or part.get_content_disposition() != 'form-data':
            raise ValueError('Invalid multipart field.')
        name = part.get_param('name',header='content-disposition')
        data = part.get_payload(decode=True) or b''
        filename = part.get_filename()
        if filename is not None:
            if name != 'photos':
                raise ValueError('Unexpected file field.')
            if filename or data:
                files.append(data)
        else:
            if not name or name in fields or len(data)>16000:
                raise ValueError('Invalid or duplicate text field.')
            fields[name] = data.decode('utf-8')
    return fields, files
