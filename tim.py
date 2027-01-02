"""Daftar tim (master PIC): aturan perubahan, pencocokan nama, dan penyimpanan.

Modul ini tanpa Streamlit supaya mudah diuji. Satu anggota adalah dict:
nama, role, nop, aktif, nama_lama (nama sebelumnya yang masih muncul di tiket).
"""
import os
import requests

VERSI_BERKAS = os.path.getmtime(__file__)     # dipakai app.py untuk mengenali modul lama setelah pembaruan

TABLE = 'tim_kpi'


class TimError(ValueError):
    """Perubahan ditolak; pesannya aman ditampilkan ke pengguna."""


class StoreError(RuntimeError):
    """Penyimpanan gagal dihubungi; pesannya aman ditampilkan ke pengguna."""


class ConflictError(StoreError):
    """Orang lain sudah menyimpan versi yang lebih baru."""


def clean_name(x):
    return ' '.join(str(x).split()).title()


def member(nama, nop, role='', aktif=True, nama_lama=()):
    return dict(nama=nama, role=role, nop=nop, aktif=aktif, nama_lama=list(nama_lama))


def _find(members, nama, nop):
    return next((i for i, m in enumerate(members) if m['nama'] == nama and m['nop'] == nop), None)


def _copy(members):
    return [dict(m, nama_lama=list(m['nama_lama'])) for m in members]


def add(members, names, nop, role=''):
    """Tambah satu atau beberapa nama. Nama nonaktif di NOP yang sama diaktifkan kembali."""
    names = list(dict.fromkeys(n for n in map(clean_name, names) if n))
    if not names: raise TimError('Nama belum diisi.')
    if not nop: raise TimError('NOP belum dipilih.')
    out = _copy(members)
    exists = []
    for n in names:
        i = _find(out, n, nop)
        if i is None: out.append(member(n, nop, role))
        elif out[i]['aktif']: exists.append(n)
        else: out[i].update(aktif=True, role=role or out[i]['role'])
    if exists: raise TimError(f"Sudah terdaftar di {nop}: {', '.join(exists)}.")
    return out


def edit(members, idx, nama, nop, role, aktif):
    """Perbaiki data orang yang sama. Nama lama disimpan supaya tiketnya tetap dihitung."""
    nama = clean_name(nama)
    if not nama: raise TimError('Nama belum diisi.')
    if not nop: raise TimError('NOP belum dipilih.')
    out = _copy(members)
    m = out[idx]
    clash = _find(out, nama, nop)
    if clash is not None and clash != idx:
        raise TimError(f"{nama} sudah terdaftar di {nop}{'' if out[clash]['aktif'] else ' (nonaktif)'}.")
    old = [n for n in dict.fromkeys(m['nama_lama'] + [m['nama']]) if n != nama]
    m.update(nama=nama, nop=nop, role=role, aktif=aktif, nama_lama=old)
    return out


def replace(members, idx, nama, role):
    """Orang baru menggantikan orang lama: yang lama dinonaktifkan, tiketnya tidak pindah ke orang baru."""
    old = members[idx]
    if clean_name(nama) == old['nama']: raise TimError('Nama pengganti sama dengan nama sekarang.')
    out = add(members, [nama], old['nop'], role)
    out[idx]['aktif'] = False
    return out


def resolver(members):
    """Kembalikan fungsi (nama, nop_tiket) -> nama master, atau None bila orangnya sudah nonaktif.

    Nama yang tidak dikenal dikembalikan apa adanya. NOP tiket didahulukan karena ada nama yang sama di beberapa NOP.
    """
    active = {(m['nama'], m['nop']) for m in members if m['aktif']}
    names = {n for n, _ in active}
    inactive = {(m['nama'], m['nop']) for m in members if not m['aktif']}
    # Tiket dengan nama lama milik orang nonaktif juga tidak boleh pindah ke orang lain
    inactive |= {(o, m['nop']) for m in members if not m['aktif'] for o in m['nama_lama']}
    at_nop, anywhere = {}, {}
    for m in members:
        if not m['aktif']: continue
        for o in m['nama_lama']:
            at_nop.setdefault((o, m['nop']), set()).add(m['nama'])
            anywhere.setdefault(o, set()).add(m['nama'])

    def resolve(nama, nop=None):
        key = (nama, nop)
        if key in active: return nama
        if len(at_nop.get(key, ())) == 1: return next(iter(at_nop[key]))
        if key in inactive: return None
        if nama not in names and len(anywhere.get(nama, ())) == 1: return next(iter(anywhere[nama]))
        return nama
    return resolve


def retired_names(members):
    """Nama yang hanya dimiliki orang nonaktif; jangan dicocokkan otomatis ke orang lain yang namanya mirip."""
    keep = {n for m in members if m['aktif'] for n in [m['nama'], *m['nama_lama']]}
    return {n for m in members if not m['aktif'] for n in [m['nama'], *m['nama_lama']]} - keep


class Store:
    """Simpan daftar tim di tabel Supabase `tim_kpi` lewat REST."""

    def __init__(self, url, key, timeout=10):
        self.url = f"{url.strip().rstrip('/')}/rest/v1/{TABLE}"
        self.headers = {'apikey': key.strip()}
        if key.strip().startswith('eyJ'):       # kunci service_role model lama (JWT)
            self.headers['Authorization'] = f'Bearer {key.strip()}'
        self.timeout = timeout

    def _call(self, method, **kw):
        headers = {**self.headers, **kw.pop('headers', {})}
        try:
            r = requests.request(method, self.url, headers=headers, timeout=self.timeout, **kw)
        except requests.RequestException:
            raise StoreError('database tidak dapat dihubungi') from None
        if r.status_code == 409: raise ConflictError('daftar tim baru saja diubah orang lain')
        if r.status_code in (401, 403): raise StoreError('kunci database ditolak')
        if r.status_code == 404: raise StoreError(f'tabel {TABLE} belum dibuat')
        if not r.ok: raise StoreError(f'database menjawab kode {r.status_code}')
        return r

    def load(self):
        """(versi, anggota); versi 0 dan None bila belum pernah ada yang disimpan."""
        r = self._call('GET', params={'select': 'versi,anggota', 'order': 'versi.desc', 'limit': 1})
        try:
            rows = r.json()
            return (rows[0]['versi'], rows[0]['anggota']) if rows else (0, None)
        except (ValueError, KeyError, TypeError):
            raise StoreError('jawaban database tidak dikenali') from None

    def save(self, base_version, members, catatan):
        self._call('POST', json={'versi': base_version + 1, 'anggota': members, 'catatan': catatan},
                   headers={'Prefer': 'return=minimal'})
        return base_version + 1
