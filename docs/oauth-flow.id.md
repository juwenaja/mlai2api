# Login perangkat dengan PKCE

[English](oauth-flow.md) | [Bahasa Indonesia](oauth-flow.id.md)

Gunakan perintah login mandiri untuk menguji pertukaran authorization code tanpa memulai 9Router. Pilih salah satu implementasi. Token disimpan di luar repository:

```sh
python3 scripts/mlai-login.py --out ~/.mlai-bridge-token.json
# atau, jika Node.js tersedia:
node scripts/mlai-login.mjs --out ~/.mlai-bridge-token.json
```

1. Klien membuat `verifier` acak 32 byte, `state` acak 24 byte, dan `challenge = base64url(SHA256(verifier))` tanpa padding. Listener callback hanya bind ke `127.0.0.1`.
2. Browser default sistem membuka `/clients/auth` pada server ML AI dengan port, state, challenge, surface, dan label. Pilih akun yang dimaksud lalu setujui permintaan sendiri. Konektor tidak menangani password akun.
3. Browser kembali ke `/callback` pada port loopback. Klien memeriksa path dan state callback. Login yang dibatalkan tidak memasang token. Authorization code hanya dapat digunakan sekali.
4. Klien mengirim code dan verifier langsung ke issuer untuk menerima device token. Code dan token bukan kredensial 9Router. Jangan membagikan URL persetujuan, URL callback, atau identitas akun di issue publik.
5. Untuk memverifikasi akun dan memulai API lokal, jalankan `python3 scripts/connect.py` untuk mode Direct. Untuk mendaftar ke 9Router yang sudah berjalan, tambahkan `--mode router`. Konektor menyimpan state autentikasi di direktori privat. Cabut akses perangkat melalui penyedia jika sesi sudah tidak diperlukan.

## Login di satu komputer, jalankan bridge di komputer lain

Jalankan helper PKCE di komputer yang memiliki profil browser dengan sesi akun yang dimaksud. Biarkan listener callback berjalan saat Anda menyetujui URL terbaru:

```sh
node scripts/mlai-login.mjs --no-open --expected-email you@example.com \
  --out ~/.mlai-bridge-token.json
```

Buka `AUTH_URL` yang dicetak di browser tersebut. Helper memeriksa `whoami` dan email yang diharapkan sebelum menulis file token. Kalau listener dimulai ulang, gunakan URL baru karena state dan challenge sebelumnya hanya berlaku untuk satu kali.

Di host bridge, pasang file melalui alias SSH yang bisa membacanya dari komputer browser:

```sh
MLAI_EXPECTED_EMAIL=you@example.com \
  scripts/switch-account.sh browser-host --remote .mlai-bridge-token.json
```

Importer memverifikasi akun sekali lagi dan membuat project ID baru sebelum mengganti file auth. Jika email tidak cocok, file auth yang terpasang tetap utuh. `switch-account.sh` tidak memulai atau memulai ulang service. Mulai ulang proses bridge Anda sendiri setelah impor berhasil. Jika SSH pull tidak tersedia, transfer file melalui kanal aman lalu berikan path lokalnya ke `scripts/switch-account.sh`.

File token adalah bearer credential. Jangan tempelkan ke chat, commit, atau membiarkan salinan tambahan setelah instalasi. Email yang diharapkan bersifat opsional; jika diberikan, email harus sama persis dengan hasil verifikasi, tanpa membedakan huruf besar-kecil.

Untuk login dari host Ubuntu tanpa desktop, browser dan konektor dapat berada di mesin berbeda hanya jika callback diteruskan melalui tunnel yang dikonfigurasi dengan benar. Lihat [Ubuntu tanpa desktop](../README.id.md#ubuntu-tanpa-desktop).
