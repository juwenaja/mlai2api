# Keamanan

[English](security.md) | [Bahasa Indonesia](security.id.md)

## Kontrol

- `GET /health` mengembalikan `{"status":"ok"}` sebagai pemeriksaan liveness. `/ready`, `/v1/models`, dan `/v1/chat/completions` memerlukan key bridge. Perbandingan key memakai panjang byte dan `timingSafeEqual`.
- Bridge menolak untuk berjalan tanpa `API_KEY` yang bukan placeholder. Saat diluncurkan oleh konektor, bridge bind ke `127.0.0.1` dan dapat bind ke satu alamat privat numerik tambahan jika diminta. Konektor menghapus `BIND_HOSTS`, `HOST`, dan `PORT` dari environment proses anak. Bridge yang dijalankan langsung menerima `BIND_HOSTS` dan `HOST`; jangan mengaturnya ke `0.0.0.0` atau mengekspos port ke internet publik.
- Device token hanya dikirim ke issuer yang dikonfigurasi dan dipatok melalui `MLAI_BASE` (default `https://code.ml.ai`). Request berkredensial tidak mengikuti redirect dan tidak memakai pengaturan proxy HTTP ambient.

## Batas request lokal

- `POST /v1/chat/completions` melewati circuit breaker, batas in-flight, dan batas request per peer sebelum menghubungi issuer. `GET /v1/models`, `/ready`, dan `/health` tidak dihitung.
- **RPM:** `MLAI_RPM_LIMIT` secara default membatasi 60 request per rolling minute untuk setiap peer langsung. Isi `0` untuk menonaktifkan batas ini. Klien di balik satu reverse proxy berbagi bucket peer; bridge tidak memercayai `X-Forwarded-For`. Request berlebih mendapat `429` dengan `Retry-After`. Nilai negatif, pecahan, atau integer yang tidak aman menghentikan startup bridge.
- **In-flight:** `MLAI_MAX_INFLIGHT` secara default mengizinkan 8 request chat bersamaan. Bridge tidak mengantrikan request berlebih dan mengembalikan `503 bridge_busy` dengan `Retry-After`.
- **Circuit breaker:** `MLAI_BREAKER_THRESHOLD` secara default membuka sirkuit setelah 3 kegagalan upstream berturut-turut. HTTP 429/5xx, sesi start yang tidak valid, timeout, dan error transport membuka sirkuit selama `MLAI_BREAKER_COOLDOWN_MS` (default 60 detik). Selama sirkuit terbuka, bridge mengembalikan `503 upstream_cooldown` tanpa menghubungi issuer. Request sukses atau cooldown yang berakhir menutupnya. Error kapasitas lokal, body klien yang salah, dan error validasi klien tidak dihitung.
- Konektor meneruskan empat pengaturan shield tersebut jika disetel pada environment-nya. Variabel `MLAI_*` lain dihapus. Kontrol ini hanya mengatur traffic lokal, bukan kuota penyedia dan bukan jaminan bahwa akun bebas pembatasan.
- Header `Retry-After` upstream yang valid diteruskan ke klien.

## Token perangkat yang ditolak

Jika issuer mengembalikan `401` atau `403` dari endpoint session start, bridge memblokir request chat berikutnya yang memakai device token tersebut. Bridge menyimpan fingerprint SHA-256, bukan token, ke `bridge-auth-rejected.json` di sebelah file auth. Blokir bertahan setelah restart jika marker berhasil disimpan. Jika penyimpanan marker gagal, proses saat ini tetap memblokir token dan mencatat kegagalan penulisan.

Pulihkan akses akun melalui alur resmi ML.AI sebelum memasang token pengganti yang valid. Perlindungan ini menghentikan request berulang; ini bukan cara melewati pembatasan penyedia.

## Login dan state akun

- PKCE memakai `verifier` acak 32 byte dan `state` acak 24 byte. Listener callback hanya bind ke `127.0.0.1`, memeriksa path dan state, serta menerima satu callback valid. Halaman browser hanya mengonfirmasi bahwa code diterima, bukan bahwa login berhasil.
- Konektor memverifikasi token baru dengan `whoami` sebelum memasangnya. Output otomatis tidak mencetak identitas akun. Setiap akun memakai project ID berbeda di file auth.
- `--expected-email` secara opsional mensyaratkan kecocokan persis tanpa membedakan huruf besar-kecil dengan email hasil verifikasi. Jika tidak cocok, instalasi berhenti sebelum file auth diganti.
- File token untuk login lintas komputer adalah bearer credential. Transfer melalui kanal aman dan hapus salinan sementara setelah instalasi.
- Untuk callback SSH, teruskan port loopback dengan `ssh -L 127.0.0.1:PORT:127.0.0.1:PORT` dan gunakan nilai yang sama untuk `--callback-port`. Jangan membuka port callback di firewall.
- Konektor tidak menangani password akun atau mengotomatisasi input OTP.

## Key dan file state

- Key bridge berisi 32 byte acak. Konektor menyimpannya di `bridge-api-key` dengan mode POSIX `0600` dan hanya mencetak lokasinya. Hapus file untuk membuat key pengganti; konfigurasi klien harus diperbarui.
- Config OpenCode menunjuk ke file key bridge. Pada mode router, key klien 9Router disimpan terpisah sebagai `9router-client-api-key`; konektor tidak menampilkan isinya. Password dashboard tidak digunakan sebagai key inference.
- Gunakan `--state-dir` terpisah untuk setiap akun yang diotorisasi. Jangan menyalin file state antar akun.
- Cabut sesi perangkat yang sudah tidak digunakan melalui kontrol penyedia. Jangan menempelkan token, key, URL persetujuan, atau output `whoami` pada issue publik maupun chat.
- Pada POSIX, direktori state harus dimiliki pengguna saat ini dan bermode `0700`; konektor menolak izin yang lebih terbuka. Pada Windows, state harus berada di bawah profil pengguna yang sudah di-resolve. Konektor menolak reparse point atau symlink pada direktori state, file auth, key bridge, dan lock. Konektor tidak memeriksa atau mengubah ACL Windows dan tidak mendeteksi profil yang diarahkan ke penyimpanan jaringan. Atur ACL profil untuk membatasi akses.

## Klien cloud

Klien di server lain tidak dapat menjangkau `127.0.0.1` milik Anda. Jangan bind bridge ke alamat publik atau mengirim key bridge ke layanan cloud yang tidak terkait. Gunakan klien lokal atau tunnel privat yang sepenuhnya Anda kendalikan.
