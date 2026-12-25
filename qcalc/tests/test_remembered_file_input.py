# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

import io
import json

import pytest
import qsett

qsett.init()

from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.middleware import SessionMiddleware
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.test import RequestFactory

from calc import QPref
from qcore import FileInput, QFile, QFunc, QEncoderBase, qf2img, qfile, qimage
from qcore.qf_qforms import RememberedFileInput
from qutil.timed_thread import QThread


def _qfile(name='demo.txt', data=b'hello world'):
    upload = InMemoryUploadedFile(io.BytesIO(data), 'f', name, 'text/plain', len(data), None)
    return FileInput.from_upload('f', upload)


def test_raw_upload_survives_closed_stream_and_serialization():
    upload = InMemoryUploadedFile(io.BytesIO(b'hello'), 'f', 'demo.txt', 'text/plain', 5, 'utf-8')
    upload.seek(2)
    raw = FileInput.from_upload('f', upload)
    assert upload.tell() == 2
    upload.close()
    assert not isinstance(raw, QFile)
    assert not issubclass(qfile, QFile) and not issubclass(qimage, QFile)
    assert 'hello' not in json.dumps(raw, cls=QEncoderBase)
    wrapped = QFile(raw)
    assert wrapped.text() == 'hello'
    assert wrapped.file_type == 'txt'
    assert wrapped.charset == 'utf-8'
    restored = QFile.from_dict('fallback', json.loads(wrapped.to_json()))
    assert restored.field_name == 'f'
    assert restored.to_dict() == wrapped.to_dict()
    assert QFunc(lambda f: QFile(f).txt_buf().read(), f=raw).outputs == 'hello'


def test_missing_and_zero_length_files_are_distinct():
    assert not QFile(None)
    assert not QFile('')
    empty = QFile(_qfile(data=b''))
    assert empty and empty.bin_buf().read() == b''


def test_previous_session_upload_can_be_wrapped():
    old = QFile.__new__(QFile)
    old.field_name, old.file_name, old.file_bytes = 'f', 'old.txt', b'old'
    old.file_mem = InMemoryUploadedFile(io.BytesIO(b'old'), 'f', 'old.txt', 'text/plain', 3, None)
    assert QFile(old).text() == 'old'
    assert QFile(old).content_type == 'text/plain'


def test_image_helper_accepts_raw_and_wrapped_uploads():
    from PIL import Image

    buffer = io.BytesIO()
    Image.new('RGB', (2, 3)).save(buffer, format='PNG')
    raw = FileInput('photo', 'test.png', buffer.getvalue(), 'image/png')
    for value in (raw, QFile(raw)):
        assert qf2img(value).imagePIL().size == (2, 3)


def test_remembered_file_name_is_rendered():
    html = RememberedFileInput().render('upload_file', _qfile())
    assert '<input type="file"' in html
    assert 'Remembered: demo.txt (11\xa0bytes)' in html


def test_remembered_file_name_is_escaped():
    html = RememberedFileInput().render('upload_file', _qfile(name='<b>x.txt'))
    assert '<b>x' not in html
    assert '&lt;b&gt;x.txt' in html


def test_no_label_without_remembered_file():
    for value in (None, ''):
        assert 'remembered-file' not in RememberedFileInput().render('upload_file', value)


@pytest.fixture
def mem_request():
    request = RequestFactory().get('/')
    SessionMiddleware(lambda r: None).process_request(request)
    request.session.save()
    request.user = AnonymousUser()
    QThread.set_req(request)
    yield request
    QThread.set_req(None)


def _remember(sfunc, kb, size):
    from calc import QMem
    QPref.setp1('remember_file_kb', kb)
    mem = {'upload_file': _qfile(data=b'x' * size)}
    QMem.setf(sfunc, mem)
    return QMem.getf(sfunc)['upload_file']


def test_remember_limit_default_is_300_kb(mem_request):
    from calc import QMem
    assert QMem.file_limit_bytes() == 300 * 1024


def test_file_within_limit_is_remembered(mem_request):
    assert isinstance(_remember('f1', 400, 400 * 1024), FileInput)


def test_file_over_limit_is_not_remembered(mem_request):
    assert _remember('f2', 400, 400 * 1024 + 1) == ''


def test_zero_limit_never_remembers_files(mem_request):
    assert _remember('f3', 0, 10) == ''
