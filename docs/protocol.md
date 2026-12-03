# Referensi HTTP

Server penerbit default: `https://code.ml.ai`. Header API perangkat mencakup `Content-Type: application/json`, `Accept: application/json`, `X-MLAI-Client: laptop`, `X-MLAI-Version` dan `X-MLAI-Protocol: 1`. Pakai server penerbit yang sama sejak login sampai token dicabut.

- `GET /api/clients`: discovery katalog dan kemampuan. [Contoh katalog](../references/catalog.json) bukan jaminan hak akses akun.
- `GET /clients/auth`: halaman persetujuan browser. Detail state dan challenge ada di [alur PKCE](oauth-flow.md).
- `POST /api/clients`, `action: exchange`: kirim `code` dan `verifier`; respons membawa `token`, `expires` (epoch milidetik) dan informasi perangkat.
- `POST /api/laptop`, `action: whoami`: autentikasi dengan device token ke penerbit untuk memeriksa akun.
- `POST /api/clients`, `action: renew`: untuk token yang bisa diperbarui. Simpan token pengganti secara privat sebelum mengandalkannya setelah restart.
- `POST /api/laptop`, `action: start`: kirim project ID milik akun ini dan model yang dipilih. Hasilnya mencakup gateway, token sesi, kemampuan dan kedaluwarsa. Jangan memakai project ID akun sebelumnya.
- `POST <gateway>/chat/completions`: gunakan token sesi dan `model: main`. Bridge memetakan nama model klien ke sesi serta meneruskan hasil chat atau SSE.
- `POST /api/laptop`, `action: finish`: lepaskan sesi menggunakan token sesi saat selesai.

## Apa yang diterima 9Router? (hanya mode router)

Dashboard yang **sudah berjalan** menerima node bertipe `openai-compatible` dan `apiType: chat`. Koneksi menyimpan **key bridge**, bukan device token atau kode PKCE. Nama model untuk klien memakai prefix seperti `ml/pixis`, sedangkan `providerAlias` saat registrasi model kustom menggunakan ID node. 9Router tidak mengembalikan `apiKey` pada daftar atau respons koneksi, jadi pada setiap start konektor mengirim satu `PUT` berisi `{apiKey}` hanya ke koneksi khusus miliknya (nama `mlai2api:<prefix>`, unik) untuk menyamakan key; hasilnya sama setiap kali dan tidak menambah node, koneksi, atau model. Rute administrasi yang menjadi acuan: [source 9Router v0.5.123](https://github.com/decolua/9router/tree/v0.5.123/src/app/api). Ini bukan login OAuth bawaan 9Router.

## Mode direct

Tidak ada permintaan ke 9Router atau dashboard-nya. Klien memanggil bridge lokal (`GET /v1/models`, `POST /v1/chat/completions`) dengan key bridge. `GET /health` hanya liveness; `/ready` dan lainnya butuh key.
