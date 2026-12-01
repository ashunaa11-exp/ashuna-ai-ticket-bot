# Ashuna AI Ticket Bot

Bot Discord sistem ticket yang dijaga oleh **Ashuna**, karakter AI anime
perempuan yang ceria, imut, dan ramah. Berbahasa Indonesia, outfit Korean style.

Bot ini BARU dan terpisah dari bot ticket lama (`discord-ticket-bot`) dan
bot chat Ashuna (`ashuna-ai-discord-bot`).

## Fitur

1. **Panel ticket** — `/setup-ticket` (admin saja), user klik tombol untuk buat ticket
2. **Kategori ticket** — Bantuan, Laporan, Pembelian, Lainnya
3. **Channel ticket pribadi** — hanya pemilik ticket + staff yang bisa lihat
4. **Ashuna menyambut di ticket** — sapaan ceria khas Ashuna saat ticket baru dibuka,
   lalu dia menjawab pertanyaan dulu sebelum staff masuk
5. **Tutup + transkrip** — tombol Tutup Ticket atau `/tutup`, transkrip `.txt`
   tersimpan di folder `transcripts/` dan dikirim ke channel log (kalau diisi)
6. **Role staff** — staff mengambil alih otomatis saat membalas, atau lewat
   tombol Panggil Staff
7. **AI** — kalau `OPENAI_API_KEY` diisi, pakai OpenAI `gpt-4o-mini` dengan
   kepribadian Ashuna. Kalau kosong, pakai jawaban dari `faq.json` +
   `persona.json` (tanpa API key, gratis). Edit kedua file itu untuk
   menambah jawaban otomatis.
8. **`/tanya`** — tanya apa saja ke Ashuna
9. **`/ashuna`** — kartu perkenalan Ashuna
10. **`/ai on|off`** — staff bisa nyalakan/matikan AI di ticket itu
11. **Mention** — Ashuna menyapa singkat dan mengarahkan user ke panel ticket
12. **DM** — Ashuna membalas DM dan mengarahkan user ke panel ticket di server
13. **QR pembayaran (QRIS)** — `/qris` (atau `/bayar`) menampilkan kode QR
    pembayaran server, plus tombol **Pembayaran** di panel ticket
14. **Custom QR oleh admin** — `/set-qris` (admin saja) untuk mengganti QR
    kapan saja lewat lampiran gambar atau URL; `/hapus-qris` untuk menghapusnya
15. **Rating bintang** — setelah ticket ditutup, pemilik ticket menerima DM
    Ashuna dengan 5 tombol bintang (1–5), bisa tambah komentar; tersimpan
    di `ratings.json`. `/bintang` untuk menilai ticket terakhir yang terlewat
16. **Riwayat rating** — `/riwayat-bintang` (staff), `/rating-saya` (sendiri),
    `/top-staff` (staff, leaderboard rata-rata bintang per staff)

## 1. Buat bot di Discord (aplikasi BARU)

1. Buka https://discord.com/developers/applications > New Application,
   beri nama **"Ashuna AI Ticket Bot"** (jangan pakai aplikasi bot lain!)
2. Bot > Reset Token, salin tokennya
3. Di Bot, aktifkan **Server Members Intent** dan **Message Content Intent**
4. OAuth2 > URL Generator: scope `bot` + `applications.commands`,
   permission `Administrator` (paling mudah), lalu invite ke server kamu

> ⚠️ Jangan pernah membagikan Bot Token ke siapa pun, dan jangan ditempel
> di chat. Kalau token sudah terlanjur tersebar, segera **Reset Token**
> di menu Bot pada aplikasi ini.

## 2. Jalankan

```bash
pip install -r requirements.txt
cp .env.example .env
# edit .env, isi DISCORD_TOKEN
python main.py
```

Di Discord, aktifkan Developer Mode dulu (Settings > Advanced),
klik kanan role/channel > Copy ID untuk mengisi `STAFF_ROLE_ID`,
`TICKET_CATEGORY_ID`, dan `LOG_CHANNEL_ID` di `.env` (opsional).

## 3. Pakai di server

- Jalankan `/setup-ticket` (admin saja) — isi opsi `channel` dengan channel yang
  mau dipakai untuk panel (mis. `#tiket`), atau kosongkan supaya panel dipasang
  di channel tempat command dijalankan. Panel hanya ada di satu channel:
  kalau `/setup-ticket` dijalankan lagi dengan channel lain, panel lama
  otomatis dihapus dan panel baru dipasang di channel yang baru.
- Atur channel riwayat dengan `/set-log-channel channel:#riwayat-ticket`
  (admin saja). Setiap ticket ditutup, transkrip .txt-nya dikirim ke channel
  itu (lengkap dengan nama pemilik, kategori, dan staff yang menangani).
  Jalankan `/set-log-channel` tanpa isi channel untuk melihat pengaturan
  sekarang. Kalau belum diatur, transkrip hanya tersimpan sebagai file dan
  dikirim lewat DM ke pemilik ticket.
- User klik tombol kategori, channel ticket pribadi langsung dibuat dan
  Ashuna menyapa di dalamnya
- `/tutup` atau tombol **Tutup Ticket** untuk menutup
- `/tambah @user` untuk menambahkan orang ke ticket
- `/ai false` (staff) untuk mematikan AI di ticket itu
- `/tanya <pertanyaan>` untuk bertanya ke Ashuna di mana saja
- `/ashuna` untuk kenalan dengan Ashuna

## 4. Kode QR pembayaran (QRIS)

Perintah `/qris` (atau `/bayar`) menampilkan kode QR pembayaran server,
dan ada juga tombol **💳 Pembayaran** di panel ticket. Bot **tidak pernah**
membuat QR sendiri — yang ditampilkan selalu QR milik owner, dengan urutan
prioritas ini:

1. QR yang di-set lewat `/set-qris` (tersimpan di `qris_config.json`)
2. File `qris.png` di folder bot
3. `QRIS_IMAGE_URL` di file `.env`

Kalau ketiganya belum ada, `/qris` menampilkan penjelasan cara memasang QR.

### Mengganti QR kapan saja (admin saja)

Cara paling mudah, tanpa edit file sama sekali:

```
/set-qris
```
Lalu lampirkan gambar QRIS sebagai attachment — atau isi parameter `url`
dengan alamat URL gambar QRIS. Contoh: `/set-qris url: https://contoh.com/qris.png`.
Gambar yang dilampirkan maksimal 5 MB (PNG/JPG). QR yang baru langsung
aktif dan `/qris` menampilkannya.

Untuk menghapus QR dan kembali ke keadaan tanpa QR:

```
/hapus-qris
```

Cara lain (tanpa perintah): hapus file `qris.png.placeholder`, letakkan
gambar QRIS asli di folder bot dengan nama persis `qris.png` (kotak,
maksimal 5 MB), atau isi `QRIS_IMAGE_URL` di `.env`.

> ⚠️ Pakai QRIS milikmu sendiri. Pembayaran dari QR akan masuk ke
> pemilik QR tersebut — jangan memakai QR orang lain atau QR palsu.

## 5. Rating bintang ⭐

Setelah ticket ditutup, pemilik ticket menerima **DM dari Ashuna** berisi
5 tombol bintang (1–5) untuk menilai pelayanan. Begitu bintang diklik,
rating langsung tersimpan dan Ashuna mengucapkan terima kasih — lalu ada
tombol **Tambah Komentar** (opsional, boleh dikosongkan) untuk menulis
komentar singkat. Semua rating tersimpan di file `ratings.json`
(tanggal, user, nama ticket, kategori, staff yang menangani, bintang,
komentar).

Kalau DM-nya terlewat atau tombolnya sudah tidak aktif, user bisa menilai
ticket terakhirnya yang belum dinilai dengan:

```
/bintang
```

Melihat riwayat rating:

- `/riwayat-bintang` (staff saja) — 10 rating terbaru, total rating,
  dan rata-rata bintang
- `/rating-saya` — riwayat rating milik sendiri
- `/top-staff` (staff saja) — leaderboard rata-rata bintang per staff
  yang menangani ticket (hanya muncul kalau sudah ada data staff)

## File

- `main.py` — semua kode bot
- `persona.json` — kepribadian Ashuna, sapaan ticket, dan jawaban fallback
- `faq.json` — jawaban AI sederhana untuk pertanyaan ticket, edit sesukamu
- `requirements.txt` — library yang dibutuhkan
- `.env.example` — contoh konfigurasi, salin jadi `.env`
- `qris.png.placeholder` — penjelasan cara memasang QRIS asli (hapus file
  ini kalau sudah meletakkan `qris.png` yang asli)
- `qris_config.json` — dibuat otomatis saat admin memakai `/set-qris`,
  berisi QR yang sedang aktif (file atau URL)
- `ratings.json` — semua rating bintang (dibuat otomatis, awalnya kosong)
- `closed_tickets.json` — dibuat otomatis saat ticket ditutup, dipakai
  perintah `/bintang` untuk menemukan ticket terakhir yang belum dinilai
- `transcripts/` — transkrip ticket yang sudah ditutup
