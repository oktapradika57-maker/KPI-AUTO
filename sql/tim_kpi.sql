-- Daftar tim untuk menu "Kelola Tim". Setiap penyimpanan menambah satu versi baru, sehingga riwayat tetap ada
-- dan dua orang yang menyimpan bersamaan tidak saling menimpa (nomor versi yang sama ditolak).
create table if not exists public.tim_kpi (
    versi         bigint primary key,
    anggota       jsonb not null check (jsonb_typeof(anggota) = 'array'),
    catatan       text,
    disimpan_pada timestamptz not null default now()
);
-- Hanya kunci rahasia (service_role) yang boleh membaca dan menulis; tidak ada akses publik.
alter table public.tim_kpi enable row level security;
revoke all on public.tim_kpi from anon, authenticated;
grant select, insert on public.tim_kpi to service_role;
comment on table public.tim_kpi is 'Riwayat daftar tim aplikasi KPI (menu Kelola Tim).';
