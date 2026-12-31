-- Arsip tiket dari export Tiara, PM Site, dan PM Genset. Diisi aplikasi KPI, dibaca SiRapi (halaman Analisa Tiket).
create table if not exists public.tiket_tiara (
    kunci_utama   text primary key,            -- nomor iWFM tanpa tanda hubung; nomor TIARA bila iWFM kosong
    kunci         text[] not null,             -- semua nomor yang menunjuk ke tiket ini (iWFM dan TIARA)
    nomor         text not null,
    no_tiara      text,
    sumber        text not null,
    site_id       text,
    site_name     text,
    nop           text,
    pic           text,
    status        text,
    dibuat        timestamp,                   -- semua waktu dalam WIB, sama dengan export
    take_over     timestamp,
    check_in      timestamp,
    submit        timestamp,
    posisi_data   timestamp not null,          -- waktu export ditarik
    disimpan_pada timestamptz not null default now()
);
-- Kolom tambahan supaya dashboard KPI bisa dihitung dari data tersimpan tanpa mengunggah ulang.
alter table public.tiket_tiara
    add column if not exists grup text,
    add column if not exists kelas_site text,
    add column if not exists sla_status text,
    add column if not exists batas_sla timestamp,
    add column if not exists site_up timestamp,
    add column if not exists akun_sistem boolean not null default false,
    add column if not exists check_in_rusak boolean not null default false;
create index if not exists tiket_tiara_kunci_idx on public.tiket_tiara using gin (kunci);

-- Rentang tanggal yang sudah pernah diunggah: pembeda "tidak ada di Tiara" dan "datanya belum diunggah".
create table if not exists public.unggah_tiara (
    id            bigint generated always as identity primary key,
    sumber        text not null,
    nop           text[] not null,
    site          text[] not null default '{}',  -- site yang tercakup; site di luar daftar ini tidak boleh dinilai "tidak ada"
    tgl_awal      date,
    tgl_akhir     date,
    posisi_data   timestamp not null,
    jumlah        integer not null,
    disimpan_pada timestamptz not null default now()
);

-- Export lama yang diunggah belakangan tidak boleh menimpa data yang lebih baru; nomor-nomornya tetap digabung.
create or replace function public.tiket_tiara_jaga_terbaru() returns trigger
language plpgsql set search_path = '' as $$
declare
    gabung text[] := array(select distinct k from unnest(old.kunci || new.kunci) as k);
begin
    if new.posisi_data < old.posisi_data then new := old; end if;
    new.kunci := gabung;
    return new;
end $$;
create or replace trigger tiket_tiara_jaga_terbaru before update on public.tiket_tiara
    for each row execute function public.tiket_tiara_jaga_terbaru();

-- Hanya kunci rahasia (service_role) yang boleh membaca dan menulis; tidak ada akses publik.
alter table public.tiket_tiara enable row level security;
alter table public.unggah_tiara enable row level security;
revoke all on public.tiket_tiara, public.unggah_tiara from anon, authenticated;
revoke execute on function public.tiket_tiara_jaga_terbaru() from public, anon, authenticated;
grant select, insert, update on public.tiket_tiara to service_role;
grant select, insert on public.unggah_tiara to service_role;
