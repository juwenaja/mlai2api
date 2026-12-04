# mlai2api

[English](README.md) | [Bahasa Indonesia](README.id.md)

![API](https://img.shields.io/badge/API-OpenAI%20Chat%20Completions-blue)
![Auth](https://img.shields.io/badge/Auth-PKCE%20S256-green)
![Mode default](https://img.shields.io/badge/Mode%20default-Direct-informational)
![Runtime](https://img.shields.io/badge/Runtime-Python%203.8%2B%20%7C%20Node.js%2018%2B-lightgrey)
![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Ubuntu%20%7C%20Windows-lightgrey)

mlai2api menghubungkan sesi perangkat ML AI Code ke klien lokal melalui API Chat Completions yang kompatibel dengan OpenAI. Login PKCE dibuka di browser default sistem. Token perangkat tetap berada di host bridge, dan API secara default hanya mendengarkan pada loopback.

Gunakan [akun ML AI Code](https://code.ml.ai/) dan setujui perangkat melalui [halaman login](https://code.ml.ai/sign-in). Baca [Ketentuan Layanan ML AI Code](https://code.ml.ai/terms) sebelum menghubungkan akun. Source project tersedia di [GitHub](https://github.com/juwenaja/mlai2api).

Autentikasi memakai persetujuan OAuth perangkat; project ini tidak menerbitkan API key ML AI publik. Token perangkat tetap di host bridge. Klien menggunakan key lokal yang terpisah untuk mengakses bridge.

> ⚠️ **Pemberitahuan risiko:** Proyek komunitas ini menggunakan sesi langganan/OAuth ML AI Code melalui proxy atau router lokal. Ketentuan layanan ML.AI yang dipublikasikan tidak secara eksplisit mengizinkan penggunaan ini dan melarang upaya melewati batas paket. Akses akun dapat dibatasi, ditangguhkan, atau diblokir. Gunakan dengan risiko Anda sendiri.

Akses model, ketentuan paket, kredit, dan batas penggunaan mengikuti akun yang menyetujui login. Bridge tidak menambah akses atau melewati batas paket.

## Persyaratan

- Python 3.8 atau lebih baru
- Node.js 18 atau lebih baru
- macOS, Ubuntu, atau Windows 10/11 x64 maupun ARM64
- Akun ML AI Code yang memiliki akses ke model yang ingin digunakan

Bridge tidak memerlukan paket pip atau npm. Jika runtime belum tersedia, setup akan menawarkan langkah pemasangan yang didukung dan meminta persetujuan Anda sebelum melanjutkan.

## Dapatkan source project

Clone repository lalu jalankan setup dari direktori project:

```sh
git clone https://github.com/juwenaja/mlai2api.git
cd mlai2api
```

Jika Git belum terpasang, [unduh arsip source](https://github.com/juwenaja/mlai2api/archive/refs/heads/main.zip), ekstrak, lalu buka terminal di direktori hasil ekstraksi `mlai2api-main`. Project tidak memerlukan tahap build, `pip install`, atau `npm install`.

Skrip setup memeriksa Python 3.8+ dan Node.js 18+. Di macOS dan Ubuntu, setup dapat menawarkan pemasangan Node.js versi tertentu ke direktori setup pengguna. Di Windows, launcher dapat menawarkan pemasangan Python dan Node.js melalui `winget`. Tinjau setiap prompt sebelum menyetujuinya. Detail Windows native ada di [panduan setup Windows](docs/windows.id.md).

## Pilih mode

| | Direct | 9Router |
|---|---|---|
| Default | Ya | Tidak |
| Koneksi ke 9Router | Tidak ada. Mode Direct tidak menghubungi 9Router. | Mendaftarkan bridge ke dashboard 9Router yang sudah berjalan. |
| Base URL klien | `http://127.0.0.1:18021/v1` | URL 9Router Anda, umumnya `http://127.0.0.1:20128/v1` |
| ID model klien | ID dari `GET /v1/models`, misalnya `pixis` jika tersedia | Nama model terdaftar, misalnya `ml/pixis` jika tersedia |
| Key klien | Key bridge di `~/.mlai/bridge-api-key` | Key klien dari dashboard 9Router |

Menjalankan setup tanpa opsi mode memulai Direct. Gunakan router hanya jika instance 9Router milik Anda sudah berjalan. Setup tidak memasang, memulai, menghentikan, atau merestart 9Router. Jika registrasi router gagal, setup berhenti dan menampilkan masalahnya tanpa berpindah mode.

Port default bridge sekarang `18021`. Perbarui klien yang masih memakai port lama `8091`. Jika `18021` sudah digunakan, teruskan port lain dengan `--port` ke `setup.sh`; di Windows, gunakan `py -3 scripts/connect.py --mode direct --port 18022` setelah runtime yang diperlukan terpasang.

Token perangkat ML AI tetap di host bridge. 9Router hanya menerima key bridge yang terpisah saat registrasi. Key klien 9Router digunakan oleh aplikasi yang memanggil 9Router. Password dashboard hanya untuk administrasi, bukan untuk inference.

## Mulai cepat

### macOS dan Ubuntu

```sh
bash setup.sh
```

Perintah ini memulai mode Direct. Untuk mendaftarkan bridge ke 9Router yang sudah berjalan:

```sh
bash setup.sh --mode router
```

Tambahkan `--check` untuk memeriksa persyaratan tanpa memasang runtime atau menulis state. Jika runtime belum tersedia, setup menampilkan rencana dan meminta persetujuan sebelum pemasangan.

### Windows

```powershell
.\setup-windows.bat
```

Tanpa argumen, launcher Windows memulai mode Direct. Untuk menggunakan instance 9Router yang sudah berjalan, jalankan `setup-windows.bat --router`. Gunakan `--check` untuk memeriksa persyaratan. Launcher berjalan langsung di Windows dan tidak memerlukan WSL.

## Login pertama

1. Setup memeriksa Python dan Node.js. Pemasangan runtime memerlukan persetujuan; persetujuan ini bukan persetujuan login akun.
2. Browser default sistem membuka halaman otorisasi ML AI. Masuk ke akun yang benar dan setujui permintaan sendiri. Jika browser tidak terbuka, salin `AUTH_URL` dari terminal ke browser.
3. Konektor memverifikasi akun melalui issuer lalu menyimpan token perangkat di direktori state privat.
4. Bridge berjalan di foreground. Tekan `Ctrl+C` untuk menghentikannya. Pemakaian berikutnya menggunakan sesi tersimpan; gunakan `--login` untuk meminta otorisasi baru.

### Konfigurasi OpenCode atau T3 Code

Tambahkan `--opencode` untuk menulis model yang tersedia ke konfigurasi global OpenCode. Gunakan `--t3code` untuk menyiapkan konfigurasi yang sama bagi provider OpenCode di T3 Code:

```sh
bash setup.sh --opencode
bash setup.sh --mode router --t3code
```

Di Windows, gunakan `setup-windows.bat --opencode` atau `setup-windows.bat --router --t3code`. Mode router tetap memerlukan instance 9Router milik Anda yang sudah berjalan. Skrip tidak memasang atau memperbarui OpenCode. OpenCode 1.14.19+ atau 2.0.18+ harus tersedia di mesin dan profil pengguna yang menjalankan klien.

Untuk T3 Code, aktifkan OpenCode sekali di **Settings > Providers**, lalu segarkan status provider. T3 Code tidak menyediakan pengaturan yang didukung untuk mengaktifkan provider UI dari program lain. Skrip menyiapkan konfigurasi OpenCode, tetapi tidak dapat mengaktifkan toggle tersebut. Jika T3 Code berjalan di mesin lain, jalankan setup di environment server itu.

`API ready` berarti bridge Direct sedang mendengarkan. `9Router ready` berarti registrasi provider selesai. Keduanya belum membuktikan inference berhasil. Daftarkan model, lalu kirim satu request chat untuk memverifikasi akun dan model.

## API Direct

| Metode | Endpoint | Kegunaan |
|---|---|---|
| `GET` | `/v1/models` | Melihat ID model yang tersedia |
| `POST` | `/v1/chat/completions` | Mengirim chat dalam format JSON atau SSE |

Bridge tidak menyediakan `/v1/responses`, Anthropic `/v1/messages`, atau embeddings. Tool calling, input gambar, dan streaming bergantung pada dukungan model.

```sh
export MLAI_BRIDGE_API_KEY="$(cat "$HOME/.mlai/bridge-api-key")"

curl --fail --silent --show-error http://127.0.0.1:18021/v1/models \
  -H "Authorization: Bearer $MLAI_BRIDGE_API_KEY"

curl --fail --silent --show-error http://127.0.0.1:18021/v1/chat/completions \
  -H "Authorization: Bearer $MLAI_BRIDGE_API_KEY" \
  -H "Content-Type: application/json" \
  --data-binary '{"model":"pixis","messages":[{"role":"user","content":"Balas OK."}]}'
```

Gunakan ID yang benar-benar dikembalikan oleh `GET /v1/models`. `pixis` hanya contoh dan mungkin tidak tersedia untuk setiap akun. Request chat dapat menggunakan kredit atau batas penggunaan akun.

## ID model

Bridge mengambil katalog model ML AI saat mulai dan memperbaruinya secara berkala. Empat ID berikut adalah model fallback bawaan jika katalog tidak dapat dimuat:

| ID model | Nama tampilan |
|---|---|
| `pixis` | Pixis |
| `pixis-opus` | Opus 5.5R |
| `pixis-sol` | GPT 6.1R Sol |
| `ml-ai-forge` | ML.ai Forge |

Katalog live dapat memberikan daftar berbeda. Secara default bridge tidak menampilkan model frontier. [Katalog referensi](references/catalog.json) yang disertakan juga bukan jaminan bahwa akun dapat memakai setiap model di dalamnya. Gunakan ID dari `GET /v1/models` pada bridge yang sedang berjalan untuk konfigurasi klien. Endpoint itu dapat menampilkan varian reasoning effort yang didukung, misalnya `pixis-high`.

Katalog referensi yang disertakan juga mencantumkan model frontier berikut, tetapi bridge tidak menampilkannya secara default: `gpt-6-astra` (GPT 6 Astra), `grok-4.7` (Grok 4.7), `kimi-k3` (ML.ai Coder), `glm-5.3` (GLM 5.3), `claude-sonnet-5.5` (Claude Sonnet 5.5), dan `claude-fable-5.2` (Claude Fable 5.2). Anggap daftar ini sebagai referensi katalog, bukan jaminan bahwa model tersedia di bridge atau akun Anda.

## Mode 9Router

Jalankan instance 9Router milik Anda sebelum memulai konektor:

```sh
python3 scripts/connect.py --mode router --router-url http://127.0.0.1:20128
```

Konektor mendaftarkan provider OpenAI-compatible, koneksi, dan model melalui API dashboard. Klien 9Router menggunakan key kliennya sendiri dan ID model seperti `ml/pixis`. Token perangkat tetap di host bridge; 9Router menerima key bridge yang berbeda. Password dashboard bukan key inference.

## Batas request lokal

Bridge menerapkan batas lokal terhadap request yang masuk ke proses. Batas ini tidak mengetahui ambang akun ML.AI dan tidak menjamin akun bebas dari pembatasan.

- `MLAI_RPM_LIMIT`: request per peer langsung dalam jendela 60 detik; default `60`, nilai `0` menonaktifkan batas ini
- `MLAI_MAX_INFLIGHT`: request chat serentak; default `8`
- `MLAI_BREAKER_THRESHOLD` dan `MLAI_BREAKER_COOLDOWN_MS`: membuka circuit breaker setelah tiga kegagalan upstream beruntun, dengan jeda default 60 detik

Saat batas lokal tercapai, bridge mengirim `429` atau `503` dengan `Retry-After`. Detail perilakunya ada di [Keamanan](docs/security.id.md).

## Ubuntu tanpa desktop

Teruskan port callback melalui SSH dan biarkan tunnel tetap terbuka selama login.

Di laptop:

```sh
ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 bridge-host
```

Di Ubuntu:

```sh
bash setup.sh --no-open --callback-port 8765
```

Buka `AUTH_URL` di laptop dan setujui login. Gunakan port callback yang sama pada kedua sisi. Untuk layanan systemd user yang persisten, lihat [panduan layanan Ubuntu](docs/ubuntu-service.id.md).

## Konfigurasi klien

Klien OpenAI-compatible memakai base URL Direct, Bearer key dari bridge, dan ID model dari `GET /v1/models`. Label provider pada UI dapat menambahkan prefix yang tidak dikirim ke bridge. Setup dapat menambahkan provider ke konfigurasi global OpenCode dan menyiapkan konfigurasi yang dipakai T3 Code. Lihat [panduan klien](docs/clients.id.md) untuk toggle T3 Code yang masih perlu dilakukan sekali dan cara konfigurasi manual.

## Keamanan

- Bridge bind ke `127.0.0.1` secara default. Jangan mengeksposnya ke antarmuka publik.
- Key bridge, token perangkat, key klien 9Router, dan password dashboard adalah kredensial yang berbeda. Untuk OpenCode melalui 9Router, skrip meminta key klien tanpa menampilkannya lalu menyimpannya terpisah di `~/.mlai/9router-client-api-key`.
- Lindungi direktori state `~/.mlai`. Di Windows, konektor tidak memeriksa atau mengubah ACL filesystem; amankan profil pengguna dengan izin Windows yang sesuai.
- Jangan tempel token perangkat, key bridge, password, URL persetujuan, atau URL callback ke chat maupun issue publik.
- Cabut sesi perangkat yang tidak digunakan lagi melalui kontrol akun penyedia.

Baca [Keamanan](docs/security.id.md), [Alur OAuth](docs/oauth-flow.id.md), dan [Protokol HTTP](docs/protocol.id.md).

## Status verifikasi

Pada revisi lebih awal, 114 tes otomatis lulus tanpa skip dengan issuer ML AI dan dashboard 9Router simulasi. Tes tersebut tidak memakai kredensial live dan tidak membuktikan inference live. Penulis konfigurasi OpenCode dan opsi launcher Windows yang baru belum dicoba di Windows asli maupun melalui UI OpenCode dan T3 Code. Perubahan ini tidak memakai akun live, key klien 9Router, atau request inference.

## Dokumentasi

- [Setup Windows dan contoh PowerShell](docs/windows.id.md)
- [Konfigurasi klien](docs/clients.id.md)
- [Keamanan](docs/security.id.md)
- [Alur OAuth](docs/oauth-flow.id.md)
- [Protokol HTTP](docs/protocol.id.md)
- [Layanan systemd Ubuntu](docs/ubuntu-service.id.md)
- [Pemecahan masalah](docs/troubleshooting.id.md)
- [Publikasi source](docs/publishing.id.md)

## Lisensi

[MIT](LICENSE).
