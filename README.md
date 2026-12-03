# mlai2api

![API](https://img.shields.io/badge/API-OpenAI%20Chat%20Completions-blue)
![Auth](https://img.shields.io/badge/Auth-PKCE%20S256-green)
![Mode](https://img.shields.io/badge/Mode-direct%20%7C%209Router-informational)
![Runtime](https://img.shields.io/badge/Runtime-Python%203.8%2B%20%7C%20Node.js%2018%2B-lightgrey)
![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Ubuntu%20%7C%20Windows-lightgrey)

mlai2api menghubungkan akun ML AI Code ke klien lokal melalui API OpenAI-compatible. Login memakai PKCE di browser default, lalu bridge berjalan di komputer pengguna. Runtime Python 3.8+ dan Node.js 18+ diperlukan; bridge tidak membutuhkan paket pip atau npm.

> ⚠️ **Risk Notice:** This community project uses an ML AI Code subscription/OAuth session through a local proxy or router. ML.AI's published [Terms of Service](https://code.ml.ai/terms) do not explicitly approve this proxy/router use. The terms prohibit attempts to bypass plan limits and allow account suspension or blocking for violations. Account access may be restricted or suspended if ML.AI considers this use a violation. Use at your own risk.

Akses model, syarat langganan, kredit, dan batas penggunaan mengikuti akun yang menyetujui login. Bridge tidak menambah akses atau melewati batas paket.

## Cara kerja

```text
Mode direct
Klien -- key bridge --> Bridge lokal (127.0.0.1:8091) -- token perangkat/sesi --> ML AI Code

Mode 9Router
Klien -- key klien 9Router --> 9Router aktif -- key bridge --> Bridge lokal --> ML AI Code
```

Token perangkat ML AI tersimpan di host bridge. Dalam mode 9Router, dashboard hanya menerima key bridge yang terpisah. Password dashboard hanya untuk administrasi dashboard, bukan untuk inference.

## Pilih mode

| | Direct | 9Router |
|---|---|---|
| Koneksi ke 9Router | Tidak. Bridge tidak mengirim request ke 9Router. | Ya. 9Router harus sudah berjalan. |
| Base URL klien | `http://127.0.0.1:8091/v1` | URL 9Router, biasanya `http://127.0.0.1:20128/v1` |
| ID model klien | ID dari `GET /v1/models`, misalnya `pixis` jika tersedia | Nama model terdaftar, misalnya `ml/pixis` jika tersedia |
| Key klien | Key bridge di `~/.mlai/bridge-api-key` | Key klien dari dashboard 9Router |
| Setup | Menjalankan API lokal | Mendaftarkan provider, koneksi, dan model melalui API dashboard |

Jika dashboard 9Router tidak tersedia, mode router berhenti dengan petunjuk. Setup tidak memasang, menjalankan, menghentikan, atau merestart 9Router dan tidak berpindah ke mode direct secara otomatis.

## Persyaratan

- Python 3.8 atau lebih baru
- Node.js 18 atau lebih baru
- macOS, Ubuntu, atau Windows 10/11 x64 atau ARM64
- Akun ML AI Code yang memiliki akses ke model tujuan

Setup dapat menawarkan pemasangan Python atau Node.js setelah meminta persetujuan. Setup tidak memasang 9Router. Windows memakai launcher native tanpa WSL, tetapi belum diuji langsung pada Windows asli.

## Mulai cepat

Ekstrak proyek atau ZIP publik ke folder tersendiri, lalu buka terminal di folder tersebut.

### macOS atau Ubuntu

Jalankan API lokal tanpa 9Router:

```sh
bash setup.sh --mode direct
```

Hubungkan ke 9Router yang sudah berjalan:

```sh
bash setup.sh --mode router
```

Periksa persyaratan tanpa memasang runtime atau menulis state:

```sh
bash setup.sh --check --mode direct
```

### Windows

Dari PowerShell, periksa persyaratan lalu jalankan mode direct:

```powershell
.\setup-windows.bat --check --direct
.\setup-windows.bat --direct
```

Untuk mode router, jalankan 9Router sendiri terlebih dahulu:

```powershell
.\setup-windows.bat --router
```

Lihat [panduan Windows dan contoh API](docs/windows.md) untuk langkah lanjutan.

### Login pertama

1. Setup memeriksa Python dan Node.js. Jika runtime belum tersedia, setup meminta persetujuan sebelum menawarkan pemasangan.
2. Browser default membuka halaman persetujuan ML AI. Masuk ke akun yang benar dan setujui permintaan sendiri. Jika browser tidak terbuka, salin `AUTH_URL` dari terminal ke browser.
3. Bridge memverifikasi akun sebelum menyimpan token perangkat di `~/.mlai`.
4. Bridge berjalan di foreground. Tekan `Ctrl+C` untuk menghentikannya. Run berikutnya memakai login tersimpan; gunakan `--login` untuk meminta persetujuan baru.

`API ready` berarti bridge direct sudah mendengarkan request. `9Router ready` berarti registrasi provider selesai. Keduanya belum membuktikan inference berhasil. Ambil daftar model, lalu kirim satu request chat.

## API direct

Bridge menyediakan endpoint berikut:

| Method | Endpoint | Kegunaan |
|---|---|---|
| `GET` | `/v1/models` | Melihat ID model yang tersedia |
| `POST` | `/v1/chat/completions` | Mengirim chat dan menerima JSON atau SSE |

Tool calling dan input gambar bergantung pada dukungan model. Bridge tidak menyediakan `/v1/responses`, Anthropic `/v1/messages`, atau embeddings.

Gunakan ID yang benar-benar muncul di `GET /v1/models`. Contoh berikut memakai `pixis`; ganti jika ID tersebut tidak tersedia di akunmu.

```sh
export MLAI_BRIDGE_API_KEY="$(cat "$HOME/.mlai/bridge-api-key")"

curl --fail --silent --show-error http://127.0.0.1:8091/v1/models \
  -H "Authorization: Bearer $MLAI_BRIDGE_API_KEY"

curl --fail --silent --show-error http://127.0.0.1:8091/v1/chat/completions \
  -H "Authorization: Bearer $MLAI_BRIDGE_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"model":"pixis","messages":[{"role":"user","content":"Balas OK."}]}'
```

Request chat dapat memakai kuota atau kredit akun ML AI.

Bridge membatasi laju secara bawaan untuk menjaga akunmu: RPM per peer (`MLAI_RPM_LIMIT`, default 60, `0` mematikan), permintaan serentak (`MLAI_MAX_INFLIGHT`, default 8), dan circuit breaker upstream setelah 3 kegagalan beruntun (`MLAI_BREAKER_THRESHOLD`, `MLAI_BREAKER_COOLDOWN_MS`, default 60 detik). Kelebihan dijawab `429`/`503` dengan `Retry-After`. Detail di [docs/security.md](docs/security.md).

## Integrasi 9Router

Jalankan 9Router sendiri sebelum memulai konektor. Konektor memeriksa dashboard API, lalu mendaftarkan provider OpenAI-compatible beserta koneksi dan model. Setup normal tidak mengedit database SQLite 9Router.

Gunakan key klien 9Router pada aplikasi yang memanggil 9Router. Password dashboard hanya untuk administrasi. Key bridge disimpan di koneksi 9Router, sedangkan token perangkat ML AI tetap di host bridge.

Untuk dashboard pada port lain, gunakan `--router-url`:

```sh
python3 scripts/connect.py --mode router --router-url http://127.0.0.1:PORT
```

Registrasi mengikuti [API 9Router v0.5.123](https://github.com/decolua/9router/tree/v0.5.123/src/app/api). Jika dashboard tidak tersedia atau registrasi gagal, konektor berhenti dan menampilkan masalahnya.

## Login Ubuntu tanpa desktop

Jalankan konektor di Ubuntu dan teruskan port callback lewat SSH dari laptop. Biarkan sesi SSH terbuka selama proses persetujuan; token disimpan di Ubuntu.

Di laptop:

```sh
ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 bridge-host
```

Di sesi Ubuntu:

```sh
bash setup.sh --mode direct --no-open --callback-port 8765
```

Buka `AUTH_URL` di laptop dan setujui login. Jika port `8765` sudah dipakai, ganti port pada kedua perintah. Untuk menjalankan layanan tanpa prompt, gunakan `--reuse-auth`; lihat [panduan systemd Ubuntu](docs/ubuntu-service.md).

## Container dan klien jarak jauh

Secara default bridge hanya bind ke loopback. `127.0.0.1` di dalam container menunjuk ke container itu sendiri, bukan host. Jika container di mesin yang sama perlu mengakses bridge, gunakan alamat privat host yang dapat dijangkau container dan iklankan alamat itu ke 9Router:

```sh
python3 scripts/connect.py --mode router \
  --bind-host 172.17.0.1 \
  --bridge-url http://172.17.0.1:8091/v1
```

Gunakan contoh ini hanya jika alamat tersebut memang milik host bridge dan dapat dijangkau dari container. Jangan bind ke semua antarmuka atau mengekspos bridge ke internet publik. Untuk klien cloud, baca [Keamanan](docs/security.md).

## Konfigurasi klien

Contoh untuk OpenCode 1.x/2.x serta catatan Paradev dan T3 Code tersedia di [panduan klien](docs/clients.md). ID model yang dikirim ke bridge harus cocok dengan hasil `GET /v1/models`. Label provider/model di UI klien dapat memiliki prefix yang tidak dikirim ke bridge.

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

Jalankan suite offline dari root repositori:

```sh
python3 -B -m unittest discover -s tests -v
```

Suite memakai issuer dan dashboard sintetis. Suite tidak login ke akun ML AI atau mengirim request inference live.

## Lisensi

[MIT](LICENSE) — bebas dipakai, dimodifikasi, dan didistribusikan ulang.
