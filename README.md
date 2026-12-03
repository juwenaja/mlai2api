# mlai2api

![API](https://img.shields.io/badge/API-OpenAI%20Chat%20Completions-blue)
![Auth](https://img.shields.io/badge/Auth-PKCE%20S256-green)
![Mode](https://img.shields.io/badge/Mode-direct%20%7C%209Router-informational)
![Runtime](https://img.shields.io/badge/Runtime-Python%203.8%2B%20%7C%20Node.js%2018%2B-lightgrey)
![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Ubuntu%20%7C%20Windows-lightgrey)
![Tested](https://img.shields.io/badge/Tested%20with-OpenCode%20%C2%B7%20T3%20Code%20%C2%B7%20Hermes-success)

mlai2api menjembatani akun ML AI Code ke klien lokal lewat API OpenAI-compatible. Login memakai PKCE di browser default, lalu bridge berjalan di komputermu. Butuh Python 3.8+ dan Node.js 18+, tanpa paket pip atau npm.

> ⚠️ **Risk Notice:** This community project uses an ML AI Code subscription/OAuth session through a local proxy or router. ML.AI's published [Terms of Service](https://code.ml.ai/terms) do not explicitly approve this proxy/router use. The terms prohibit attempts to bypass plan limits and allow account suspension or blocking for violations. Account access may be restricted or suspended if ML.AI considers this use a violation. Use at your own risk.

Akses model, syarat langganan, kredit, dan batas penggunaan mengikuti akun yang menyetujui login. Bridge tidak menambah akses atau melewati batas paket.

## Sebelum mulai

Pastikan akunmu bisa masuk di [code.ml.ai](https://code.ml.ai) dan punya akses ke model yang dituju. Setup membuka halaman persetujuan di akun itu; kalau login akun gagal, bridge tidak akan berjalan.

Persyaratan:

- Python 3.8 atau lebih baru
- Node.js 18 atau lebih baru
- macOS, Ubuntu, atau Windows 10/11 x64/ARM64
- Akun ML AI Code dengan akses ke model tujuan

## Cara kerja

```text
Mode direct
Klien -- key bridge --> bridge lokal (127.0.0.1:8091) -- token perangkat --> ML AI Code

Mode 9Router
Klien -- key klien 9Router --> 9Router aktif -- key bridge --> bridge lokal --> ML AI Code
```

Token perangkat ML AI tersimpan di host bridge (`~/.mlai`). Klien dan dashboard 9Router hanya memegang key masing-masing. Password dashboard 9Router dipakai untuk administrasi dashboard, bukan inference.

## Pilih mode

| | Direct | 9Router |
|---|---|---|
| Koneksi ke 9Router | Tidak. Bridge tidak mengirim request ke 9Router. | Ya. 9Router harus sudah berjalan. |
| Base URL klien | `http://127.0.0.1:8091/v1` | URL 9Router, biasanya `http://127.0.0.1:20128/v1` |
| ID model klien | ID dari `GET /v1/models`, misalnya `pixis` jika tersedia | Nama model terdaftar, misalnya `ml/pixis` jika tersedia |
| Key klien | Key bridge di `~/.mlai/bridge-api-key` | Key klien dari dashboard 9Router |
| Setup | Menjalankan API lokal | Mendaftarkan provider, koneksi, dan model melalui API dashboard |

Setup tidak memasang, menjalankan, menghentikan, atau merestart 9Router, dan tidak berpindah ke mode direct secara otomatis. Jika dashboard 9Router tidak tersedia, mode router berhenti dengan petunjuk.

## Setup

### macOS atau Ubuntu

```sh
bash setup.sh --mode direct   # API lokal tanpa 9Router
bash setup.sh --mode router   # hubungkan ke 9Router yang sudah berjalan
bash setup.sh --check         # cek persyaratan tanpa memasang runtime atau menulis state
```

### Windows

```powershell
.\setup-windows.bat --check --direct
.\setup-windows.bat --direct
.\setup-windows.bat --router   # jalankan 9Router sendiri terlebih dahulu
```

Windows memakai launcher native tanpa WSL; jalur ini belum diuji langsung pada Windows asli. Lihat [panduan Windows dan contoh PowerShell](docs/windows.md).

### Login pertama

1. Setup memeriksa Python dan Node.js. Pemasangan runtime selalu meminta persetujuan terlebih dahulu.
2. Browser default membuka halaman persetujuan ML AI. Masuk ke akun yang benar dan setujui permintaan sendiri. Jika browser tidak terbuka, salin `AUTH_URL` dari terminal ke browser.
3. Bridge memverifikasi akun, lalu menyimpan token perangkat di `~/.mlai`.
4. Bridge berjalan di foreground; `Ctrl+C` menghentikannya. Run berikutnya memakai login tersimpan. Gunakan `--login` untuk meminta persetujuan baru.

`API ready` berarti bridge direct sudah mendengarkan request; `9Router ready` berarti registrasi provider selesai. Keduanya belum membuktikan inference berhasil. Ambil daftar model, lalu kirim satu request chat untuk memverifikasi.

## API direct

| Method | Endpoint | Kegunaan |
|---|---|---|
| `GET` | `/v1/models` | Melihat ID model yang tersedia |
| `POST` | `/v1/chat/completions` | Mengirim chat dan menerima JSON atau SSE |

Tool calling dan input gambar bergantung pada dukungan model. Bridge tidak menyediakan `/v1/responses`, Anthropic `/v1/messages`, atau embeddings.

```sh
export MLAI_BRIDGE_API_KEY="$(cat "$HOME/.mlai/bridge-api-key")"

curl --fail --silent --show-error http://127.0.0.1:8091/v1/models \
  -H "Authorization: Bearer $MLAI_BRIDGE_API_KEY"

curl --fail --silent --show-error http://127.0.0.1:8091/v1/chat/completions \
  -H "Authorization: Bearer $MLAI_BRIDGE_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"model":"pixis","messages":[{"role":"user","content":"Balas OK."}]}'
```

Gunakan ID yang benar-benar muncul di `GET /v1/models`; `pixis` hanya contoh. Request chat dapat memakai kuota atau kredit akun ML AI.

## Perisai bawaan

Batas bawaan ini mengendalikan laju request yang masuk ke proses bridge. Nilainya bukan kebijakan resmi ML.AI dan tidak menjamin akun bebas dari pembatasan:

- `MLAI_RPM_LIMIT`: batas request per peer, sliding window 60 detik (default 60, `0` mematikan)
- `MLAI_MAX_INFLIGHT`: batas request serentak (default 8)
- `MLAI_BREAKER_THRESHOLD` dan `MLAI_BREAKER_COOLDOWN_MS`: circuit breaker yang membuka setelah 3 kegagalan upstream beruntun dan menahan request selama 60 detik

Kelebihan dijawab `429` atau `503` dengan `Retry-After`, tanpa menyentuh code.ml.ai. Detail di [docs/security.md](docs/security.md).

## Integrasi 9Router

Jalankan 9Router sendiri sebelum memulai konektor. Konektor memeriksa dashboard API, lalu mendaftarkan provider OpenAI-compatible beserta koneksi dan model. Setup normal tidak mengedit database SQLite 9Router.

```sh
python3 scripts/connect.py --mode router --router-url http://127.0.0.1:PORT
```

Gunakan key klien 9Router pada aplikasi yang memanggil 9Router. Key bridge disimpan di koneksi 9Router; token perangkat ML AI tetap di host bridge. Registrasi mengikuti [API 9Router v0.5.123](https://github.com/decolua/9router/tree/v0.5.123/src/app/api). Jika dashboard tidak tersedia atau registrasi gagal, konektor berhenti dan menampilkan masalahnya.

## Login Ubuntu tanpa desktop

Teruskan port callback lewat SSH dari laptop, dan biarkan sesi SSH terbuka selama proses persetujuan. Token disimpan di host Ubuntu.

Di laptop:

```sh
ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 bridge-host
```

Di sesi Ubuntu:

```sh
bash setup.sh --mode direct --no-open --callback-port 8765
```

Buka `AUTH_URL` di laptop dan setujui login. Jika port `8765` sudah dipakai, ganti port pada kedua perintah. Untuk layanan tanpa prompt, gunakan `--reuse-auth`; lihat [panduan systemd Ubuntu](docs/ubuntu-service.md).

## Container dan klien jarak jauh

Bridge hanya bind ke loopback secara default. `127.0.0.1` di dalam container menunjuk ke container itu sendiri, bukan host. Jika container di mesin yang sama perlu mengakses bridge, bind ke alamat privat host yang dapat dijangkau container dan iklankan alamat itu ke 9Router:

```sh
python3 scripts/connect.py --mode router \
  --bind-host 172.17.0.1 \
  --bridge-url http://172.17.0.1:8091/v1
```

Gunakan contoh ini hanya jika alamat tersebut memang milik host bridge dan dapat dijangkau dari container. Jangan bind ke semua antarmuka atau mengekspos bridge ke internet publik. Untuk klien cloud, baca [Keamanan](docs/security.md).

## Klien

Bridge diuji bersama OpenCode, T3 Code, dan Hermes. Contoh `opencode.json` untuk OpenCode 1.x dan 2.x tersedia di `examples/`; langkah per klien ada di [panduan klien](docs/clients.md).

Klien OpenAI-compatible lain bekerja dengan base URL `/v1`, header `Authorization: Bearer <key>`, dan model dari `GET /v1/models`. Label provider/model di UI klien dapat memiliki prefix yang tidak dikirim ke bridge.

## Keamanan dan state akun

- Key bridge berbeda dari token perangkat ML AI, key klien 9Router, dan password dashboard.
- Bridge bind ke `127.0.0.1` secara default. Batasi akses tambahan pada jaringan privat yang kamu kendalikan.
- Jaga direktori state `~/.mlai`. Di Windows, konektor tidak mengatur atau memeriksa ACL filesystem; amankan izin profil pengguna secara terpisah.
- Jangan tempel token perangkat, key bridge, password dashboard, URL persetujuan, atau URL callback ke chat maupun issue publik.
- Cabut sesi perangkat yang tidak dipakai lagi melalui kontrol akun penyedia.

Baca [Keamanan](docs/security.md) dan [Alur OAuth](docs/oauth-flow.md) untuk detailnya.

## Dokumentasi

- [Windows dan contoh PowerShell](docs/windows.md)
- [Konfigurasi klien](docs/clients.md)
- [Keamanan](docs/security.md)
- [Alur OAuth](docs/oauth-flow.md)
- [Referensi HTTP](docs/protocol.md)
- [Layanan systemd Ubuntu](docs/ubuntu-service.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Paket source publik](docs/publishing.md)

## Tes

```sh
python3 -B -m unittest discover -s tests -v
```

Suite memakai issuer dan dashboard sintetis. Suite tidak login ke akun ML AI atau mengirim request inference live.

## Lisensi

[MIT](LICENSE). Bebas dipakai, dimodifikasi, dan didistribusikan ulang.
