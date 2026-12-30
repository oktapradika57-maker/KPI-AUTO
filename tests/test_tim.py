"""Jalankan: python -m pytest tests"""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tim  # noqa: E402

A, B = 'NOP Palangkaraya', 'NOP Banjarmasin'
TEAM = [tim.member('Ahmad', A, 'TE'), tim.member('Ahmad', B), tim.member('Budi', A)]


def test_rename_keeps_old_tickets_per_nop():
    t = tim.edit(TEAM, 0, ' ahmad  fauzi ', A, 'TE', True)
    f = tim.resolver(t)
    assert f('Ahmad', A) == 'Ahmad Fauzi' and f('Ahmad', B) == 'Ahmad'
    assert f('Ahmad') == 'Ahmad'        # NOP tidak diketahui dan namanya masih dipakai orang lain
    assert TEAM[0]['nama'] == 'Ahmad'   # daftar asal tidak ikut berubah
    f = tim.resolver(tim.edit(t, 2, 'Budi Santoso', A, '', True))
    assert f('Budi') == f('Budi', B) == 'Budi Santoso'


def test_rename_back_and_chain():
    t = tim.edit(tim.edit(TEAM, 2, 'Budi S', A, '', True), 2, 'Budi Santoso', A, '', True)
    assert t[2]['nama_lama'] == ['Budi', 'Budi S'] and tim.resolver(t)('Budi') == 'Budi Santoso'
    assert tim.edit(t, 2, 'Budi', A, '', True)[2]['nama_lama'] == ['Budi S', 'Budi Santoso']


def test_replace_does_not_move_tickets():
    t = tim.replace(TEAM, 0, 'Candra', 'TE')
    f = tim.resolver(t)
    assert f('Ahmad', A) is None and f('Ahmad', B) == 'Ahmad' and f('Candra', A) == 'Candra'
    assert tim.retired_names(t) == set() and tim.retired_names(tim.replace(TEAM, 2, 'Candra', '')) == {'Budi'}


def test_add_and_reactivate():
    t = tim.add(TEAM, ['dewi', ' Dewi ', ''], 'NOP Baru')
    assert [m['nama'] for m in t[3:]] == ['Dewi']
    off = tim.edit(TEAM, 2, 'Budi', A, '', False)
    back = tim.add(off, ['Budi'], A)
    assert len(back) == 3 and back[2]['aktif']


@pytest.mark.parametrize('change', [
    lambda: tim.add(TEAM, ['Budi'], A), lambda: tim.add(TEAM, [' '], A), lambda: tim.add(TEAM, ['X'], ''),
    lambda: tim.edit(TEAM, 2, 'Ahmad', A, '', True), lambda: tim.replace(TEAM, 2, 'budi', '')])
def test_rejected(change):
    with pytest.raises(tim.TimError):
        change()


@pytest.fixture
def db():
    """Tiruan REST Supabase: tabel tim_kpi dengan primary key versi."""
    rows = []

    class H(BaseHTTPRequestHandler):
        def reply(self, code, body=b''):
            self.send_response(code)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers['apikey'] != 'sb_secret_x': return self.reply(401)
            self.reply(200, json.dumps(sorted(rows, key=lambda r: -r['versi'])[:1]).encode())

        def do_POST(self):
            row = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if any(r['versi'] == row['versi'] for r in rows): return self.reply(409)
            rows.append(row)
            self.reply(201)

        def log_message(self, *a): pass

    srv = HTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{srv.server_port}', rows
    srv.shutdown()


def test_store_roundtrip_conflict_and_bad_key(db):
    s = tim.Store(db[0], 'sb_secret_x')
    assert s.load() == (0, None)
    s.save(0, TEAM, 'awal')
    assert s.load() == (1, TEAM)
    with pytest.raises(tim.ConflictError):
        s.save(0, [], 'bentrok')
    with pytest.raises(tim.StoreError, match='kunci'):
        tim.Store(db[0], 'salah').load()


def open_app(db=None, **extra):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    st.cache_data.clear()
    st.cache_resource.clear()
    at = AppTest.from_file(os.path.join(ROOT, 'app.py'), default_timeout=60)
    for k, v in ({'SUPABASE_URL': db[0], 'SUPABASE_KEY': 'sb_secret_x', 'PIN_ADMIN': 'rahasia1', **extra} if db else {}).items():
        at.secrets[k] = v
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        return at.run()
    finally:
        os.chdir(cwd)


def click(at, label):
    return next(b for b in at.button if b.label == label).click().run()


def text(at):
    return ' '.join(m.value for m in at.markdown)


def test_app_without_secrets_is_read_only():
    at = open_app()
    assert not at.exception and 'Perubahan belum bisa disimpan' in text(at)
    assert not [b for b in at.button if b.label == 'Tambah ke tim']


def test_app_rename_replace_and_add(db, monkeypatch):
    monkeypatch.chdir(ROOT)
    at = open_app(db)
    pin = next(t for t in at.text_input if t.label == 'PIN admin')
    pin.input('salah')
    click(at, 'Buka menu perubahan')
    assert at.error[0].value == 'PIN salah.'
    next(t for t in at.text_input if t.label == 'PIN admin').input('rahasia1')
    click(at, 'Buka menu perubahan')

    def pick(name):
        box = next(s for s in at.selectbox if s.label == 'Pilih anggota')
        box.select(next(o for o in box.options if o.startswith(name))).run()

    pick('Sailillah ·')
    next(t for t in at.text_input if t.label == 'Nama').input('sailillah baru')
    click(at, 'Simpan perubahan')
    assert not at.exception and 'Tersimpan' in text(at)

    pick('Taklim ·')
    next(r for r in at.radio if r.label == 'Jenis perubahan').set_value('Diganti orang baru').run()
    next(t for t in at.text_input if t.label == 'Nama orang baru').input('Pengganti')
    click(at, 'Simpan perubahan')

    next(s for s in at.selectbox if s.label == 'NOP' and '+ NOP baru' in s.options).select('+ NOP baru').run()
    next(t for t in at.text_input if t.label == 'Nama NOP baru').input('balikpapan')
    at.text_area[0].input('Orang Satu\norang dua')
    click(at, 'Tambah ke tim')
    assert not at.exception and len(db[1]) == 3

    # Dibuka ulang dari nol (seperti setelah reboot): perubahan tetap ada
    fresh = open_app(db)
    got = {(m['nama'], m['nop']): m for m in db[1][-1]['anggota']}
    assert got['Sailillah Baru', A]['nama_lama'] == ['Sailillah']
    assert not got['Taklim', A]['aktif'] and got['Pengganti', A]['aktif']
    assert got['Orang Dua', 'NOP Balikpapan']['aktif']
    assert 'menu Kelola Tim' in text(fresh)
    nops = next(m for m in fresh.multiselect if m.label.startswith('Pilih NOP'))
    assert 'NOP Balikpapan' in nops.options


def test_app_database_down_falls_back(db):
    at = open_app(db, SUPABASE_KEY='salah')
    assert not at.exception and 'Daftar tim tidak terbaca' in text(at) and 'Perubahan sementara dikunci' in text(at)
