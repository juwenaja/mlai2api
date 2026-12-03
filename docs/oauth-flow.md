# Login perangkat dengan PKCE

Jalankan login tanpa 9Router jika hanya ingin menguji pertukaran kode. Pilih **satu** implementasi. Perintah ini menyimpan token di home, bukan di repo:

```sh
python3 scripts/mlai-login.py --out ~/.mlai-bridge-token.json
# atau, jika Node tersedia:
node scripts/mlai-login.mjs --out ~/.mlai-bridge-token.json
```

1. Klien membuat `verifier` acak 32 byte, `state` acak 24 byte, dan `challenge = base64url(SHA256(verifier))` tanpa padding. Listener hanya mendengarkan di `127.0.0.1`.
2. Browser default sistemmu membuka `/clients/auth` di server ML AI dengan `port`, `state`, `challenge`, `surface` dan `label`. Pilih akun yang benar sebelum menyetujui akses. Password akun tidak melewati konektor.
3. Browser kembali ke `/callback` pada port loopback. Klien memeriksa path dan state; pembatalan tidak memasang token. Kode hanya boleh dipakai sekali.
4. Klien mengirim kode dan verifier langsung ke server penerbit untuk ditukar dengan device token. Keduanya bukan kredensial untuk 9Router. Jangan unggah URL persetujuan, URL callback, atau hasil whoami ke issue publik.
5. Untuk memasang sekaligus memeriksa akun dan menyambungkannya ke 9Router, gunakan `python3 scripts/connect.py --mode direct` (API lokal saja) atau `python3 scripts/connect.py` (daftarkan ke 9Router yang sudah berjalan), seperti di [quickstart](../README.md). File auth berisi rahasia; biarkan di direktori privat. Cabut akses perangkat lewat dashboard penyedia jika token tidak dipakai lagi.

SSH tanpa GUI: browser dan konektor boleh berbeda mesin **hanya** bila callback bisa kembali melalui tunnel yang benar. Lihat [contoh Ubuntu](../README.md#ubuntu-tanpa-desktop-browser-di-laptop).
