# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Represent calculator files and convert their contents to in-memory streams.

import io
import uuid
import os
from dataclasses import dataclass, field
from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
import base64
import json
from qutil.mod_url import fetch_url
from qutil.mod_file import decode_text

# https://docs.djangoproject.com/en/4.0/ref/settings/#std-setting-DATA_UPLOAD_MAX_MEMORY_SIZE
# https://docs.djangoproject.com/en/4.0/ref/settings/#std-setting-FILE_UPLOAD_MAX_MEMORY_SIZE
# nginx client_max_body_size


@dataclass(frozen=True)
class FileInput:
    """Transport a validated upload without retaining a request or open stream."""

    field_name: str
    file_name: str
    file_bytes: bytes = field(repr=False)
    content_type: str | None = None
    charset: str | None = None

    @classmethod
    def from_upload(cls, name: str, upload: UploadedFile):
        position = upload.tell()
        try:
            upload.seek(0)
            return cls(name, upload.name, upload.read(), upload.content_type, upload.charset)
        finally:
            upload.seek(position)

    def __str__(self):
        return f'File {self.file_name}'


class QFile:
    """Represent a file supplied to a calculator through a file input.

    Wrap a ``qfile`` or ``qimage`` argument with ``QFile(value)``. Missing uploads
    produce a falsey wrapper. Use ``text()`` for decoded text, ``txt_buf()`` for a text
    buffer, or ``bin_buf()`` for a binary buffer. ``file_name``, ``file_bytes``
    and ``file_type`` provide information about the upload.
    """

    def __init__(self, field_name=None, file_data: UploadedFile | None = None):
        value = FileInput.from_upload(field_name, file_data) if file_data is not None else field_name
        if isinstance(value, dict):
            value = FileInput(value.get('field_name', ''), value['name'], base64.b64decode(value['file']),
                              value.get('content_type'), value.get('charset'))
        if value is None or value == '':
            value = FileInput('', '', b'')
        if not isinstance(value, (FileInput, QFile)):
            raise TypeError('QFile expects a file or image field, saved file dictionary, or None.')
        self.field_name = value.field_name
        self.file_name = value.file_name
        self.file_bytes = value.file_bytes
        # Sessions saved before FileInput stored metadata on the Django upload.
        metadata = getattr(value, 'file_mem', value)
        self.content_type = metadata.content_type
        self.charset = metadata.charset

    def __bool__(self):
        return bool(self.file_name)

    @classmethod
    def from_request(cls, request, field_name: str):
        # | if posted in body (returns an UploadedFile object)
        file_data = request.FILES.get(field_name)

        if file_data:
            return cls(field_name, file_data)
        return None

    @classmethod
    def from_dict(cls, sfunc, content: dict):
        """Recreate a ``QFile`` from a dictionary produced by ``to_dict()``.

        ``sfunc`` is the field name to use when the content has no field name.
        """
        return cls({'field_name': sfunc, **content})

    def __str__(self):
        return f'File {self.file_name}'

    def text(self):
        """Return the uploaded file's contents decoded as text."""
        return decode_text(self.file_bytes)

    def txt_buf(self):
        """Return a new readable text buffer containing the uploaded file."""
        return io.StringIO(decode_text(self.file_bytes))

    def bin_buf(self):
        """Return a new binary buffer containing the uploaded file's bytes."""
        return io.BytesIO(self.file_bytes)  # base64.b64encode

    @property
    def file_type(self):
        """Return a lowercase file-type name based on the filename and content type."""
        ctypes = {
            'application/vnd.ms-excel': 'csv',
            'text/plain': 'txt',
            'text/xml': 'xml',
            'text/html': 'html',
            'text/markdown': 'md',
            'application/json': 'json',
            'application/msaccess': 'accdb',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'docx',
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'xlsx',
            # 'sqlite, unknown - application/octet-stream'
        }
        ext = os.path.splitext(self.file_name)[1].lower().lstrip('.')
        if ext in ('md', 'markdown'):  # browsers often send .md as text/plain
            return ext
        ct = self.content_type
        if ct in ctypes:
            return ctypes[ct]
        return ext or 'unknown'

    def save2temp(self):
        """Save the upload to a temporary file and return its generated filename."""
        temp_filename = str(uuid.uuid4())  # Use a unique identifier
        temp_filepath = os.path.join(settings.FILE_UPLOAD_TEMP_DIR, temp_filename)
        with open(temp_filepath, 'wb') as temp_file:
            with open(temp_filepath, 'wb') as temp_file:
                temp_file.write(self.file_bytes)
        return temp_filename

    def to_dict(self):
        """Return file metadata and base64-encoded content in a dictionary."""
        content = {
            'file': base64.b64encode(self.file_bytes).decode('utf-8'),
            'field_name': self.field_name,
            'name': self.file_name,
            'content_type': self.content_type,
            'size': len(self.file_bytes),
        }
        if self.charset is not None:
            content['charset'] = self.charset
        return content

    def to_json(self):
        """Return the file metadata and base64-encoded content as JSON text."""
        return json.dumps(self.to_dict())  # | simple json dumps


def qf2bio(qf: QFile | FileInput | None, url=''):
    """Return a binary buffer containing an uploaded file or downloaded resource.

    Pass a raw upload, a ``QFile``, or a non-empty ``url``. When both are supplied,
    the URL takes precedence. An error is raised when neither source is valid.
    """
    if url != '':  # url precedence
        bio = io.BytesIO(fetch_url(url).content)
    elif qf:
        bio = QFile(qf).bin_buf()
    else:
        raise Exception('Error (QF2BIO): A valid file or URL is not found')
    return bio
