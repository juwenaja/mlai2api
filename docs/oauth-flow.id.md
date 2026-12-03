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

Untuk login dari host Ubuntu tanpa desktop, browser dan konektor dapat berada di mesin berbeda hanya jika callback diteruskan melalui tunnel yang dikonfigurasi dengan benar. Lihat [Ubuntu tanpa desktop](../README.id.md#ubuntu-tanpa-desktop).
