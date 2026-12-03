# Keamanan

## Apa yang dilindungi

- `GET /health` di bridge hanya menjawab `{"status":"ok"}` (liveness). `/ready`, `/v1/models`, dan `/v1/chat/completions` membutuhkan key bridge; perbandingan key memakai panjang byte dan `timingSafeEqual`.
- Bridge menolak start tanpa `API_KEY` non-placeholder. Saat dijalankan lewat konektor, bridge hanya bind ke `127.0.0.1` (ditambah satu alamat privat numerik jika kamu memintanya), dan konektor menghapus `BIND_HOSTS`, `HOST`, serta `PORT` dari lingkungan child. Bridge yang dijalankan langsung menerima `BIND_HOSTS`/`HOST`; jangan pernah mengisinya dengan `0.0.0.0`, dan jangan mengekspos port ke internet atau tunnel publik.
- Device token ML AI hanya dikirim ke server penerbit yang dipin (`MLAI_BASE`, default `https://code.ml.ai`). Permintaan berkredensial tidak mengikuti redirect dan tidak lewat proxy HTTP bawaan.

## Perisai (shield)

- `POST /v1/chat/completions` melewati tiga gerbang sebelum menyentuh penyedia: circuit breaker, kapasitas in-flight, lalu batas RPM per peer. `GET /v1/models`, `/ready`, dan `/health` tidak dihitung.
- **RPM**: `MLAI_RPM_LIMIT` (default 60/menit, `0` mematikan) per alamat peer langsung — klien di balik satu reverse proxy berbagi kuota peer yang sama; `X-Forwarded-For` tidak dipercaya. Kelebihan dijawab `429` + `Retry-After`.
- **In-flight**: `MLAI_MAX_INFLIGHT` (default 8). Penuh → `503` `bridge_busy` + `Retry-After`, tanpa antre.
- **Breaker**: `MLAI_BREAKER_THRESHOLD` (default 3) kegagalan upstream beruntun — HTTP 429/5xx, sesi start rusak, timeout, atau error transport — membuka sirkuit selama `MLAI_BREAKER_COOLDOWN_MS` (default 60 detik). Selama terbuka, panggilan gagal cepat `503` `upstream_cooldown` tanpa menyentuh code.ml.ai; satu keberhasilan atau berakhirnya cooldown menutupnya lagi. Penolakan lokal (kapasitas penuh, body salah) dan kegagalan 4xx validasi klien tidak menghitung breaker.
- Keempat variabel diteruskan apa adanya ke proses bridge saat di-set di lingkungan konektor; `MLAI_*` lain tetap dilucuti. Ini pembatas laju lokal, bukan jaminan kuota akun di penyedia.

+- Jika endpoint start mengembalikan `401` atau `403`, bridge memblokir chat untuk token perangkat itu dan menyimpan fingerprint SHA-256 (bukan token) ke `bridge-auth-rejected.json` di folder yang sama dengan berkas auth. Blokir tetap berlaku setelah bridge dimulai ulang. Setelah akses akun dipulihkan, lakukan login melalui alur resmi untuk memasang token yang valid. Ini menghentikan percobaan berulang, bukan melewati pembatasan akun.
- Header `Retry-After` upstream yang valid diteruskan ke klien untuk membantu mereka menunggu sebelum mencoba lagi.

## Login dan akun

- PKCE S256: `verifier` acak 32 byte, `state` acak 24 byte. Listener callback hanya di `127.0.0.1`, memeriksa path dan state, dan menerima satu callback valid. Pesan di browser hanya menyatakan kode diterima, bukan login sukses.
- Token baru diperiksa dengan `whoami` **sebelum** dipasang. Hasil whoami tidak dicetak oleh alur otomatis. Setiap pergantian akun memakai project ID baru dalam berkas auth yang sama.
- Callback lewat SSH: gunakan `ssh -L 127.0.0.1:PORT:127.0.0.1:PORT` dan `--callback-port PORT`; jangan membuka port callback di firewall.
- Password akun tidak melewati konektor. Tidak ada otomasi password atau OTP.

## Kunci dan berkas

- Key bridge (`bridge-api-key`) dibuat acak 32 byte, tersimpan 0600 di state dan **tidak pernah dicetak**; hanya lokasinya. Satu key untuk satu instalasi; hapus berkasnya untuk membuat ulang (klien harus diperbarui).
- Gunakan state terpisah (`--state-dir`) untuk akun ML AI yang berbeda, dan jangan menukar berkas antar akun.
- Cabut akses perangkat lewat dashboard penyedia jika token tidak dipakai lagi. Jangan menempelkan token, key, URL persetujuan, atau hasil whoami ke issue publik atau chat.
- Di POSIX, direktori state harus dimiliki pengguna saat ini dan bermode 0700; konektor menolak mode yang lebih terbuka. Di Windows, state harus berada di bawah profil pengguna yang sudah di-resolve; konektor menolak reparse point/symlink pada direktori state dan berkas auth, key, serta lock. Konektor tidak memeriksa atau mengubah ACL Windows dan tidak mendeteksi profil yang diarahkan ke jaringan. Atur ACL profil agar akses state terbatas pada akun yang semestinya.

## Klien cloud

Klien yang berjalan di server orang lain tidak dapat menjangkau `127.0.0.1` milikmu. Jangan menggeser bind ke publik atau menempelkan key bridge ke layanan cloud agar "terhubung". Pakai klien lokal, atau tunnel privat yang kamu kendalikan penuh.
