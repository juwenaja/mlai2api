# Referensi protokol HTTP

[English](protocol.md) | [Bahasa Indonesia](protocol.id.md)

Issuer default adalah `https://code.ml.ai`. Request Device API menyertakan `Content-Type: application/json`, `Accept: application/json`, `X-MLAI-Client: laptop`, `X-MLAI-Version`, dan `X-MLAI-Protocol: 1`. Gunakan issuer yang sama sejak login hingga pencabutan token.

- `GET /api/clients`: menemukan katalog dan kapabilitas model. [Katalog contoh](../references/catalog.json) tidak menjamin akun memiliki akses ke semua model.
- `GET /clients/auth`: menyajikan halaman persetujuan browser. Lihat [alur PKCE](oauth-flow.id.md) untuk penanganan state dan challenge.
- `POST /api/clients` dengan `action: exchange`: mengirim authorization `code` dan `verifier`. Respons berisi device `token`, masa berlaku dalam epoch milliseconds, dan informasi perangkat.
- `POST /api/laptop` dengan `action: whoami`: mengautentikasi device token dan memverifikasi akun melalui issuer.
- `POST /api/clients` dengan `action: renew`: memperbarui device token yang memenuhi syarat. Simpan token pengganti secara privat sebelum mengandalkannya setelah restart.
- `POST /api/laptop` dengan `action: start`: mengirim project ID saat ini dan model yang dipilih. Respons berisi gateway URL, session token, kapabilitas, dan masa berlaku. Jangan memakai ulang project ID dari akun lain.
- `POST <gateway>/chat/completions`: mengirim request chat dengan session token dan `model: main`. Bridge memetakan nama model klien ke sesi tersebut lalu meneruskan respons JSON atau SSE.
- `POST /api/laptop` dengan `action: finish`: melepas sesi menggunakan session token setelah proses selesai.

## Data yang diterima 9Router

Bagian ini hanya berlaku pada mode router. Dashboard yang sudah berjalan menerima provider bertipe `openai-compatible` dengan `apiType: chat`. Koneksinya menyimpan **key API bridge**, bukan device token atau kode PKCE. Nama model klien memakai prefix terdaftar, misalnya `ml/pixis`; registrasi model kustom memakai ID node provider sebagai `providerAlias`.

9Router tidak mengembalikan `apiKey` pada daftar provider atau respons koneksi. Setiap konektor dimulai, ia mengirim satu `PUT` yang berisi `{apiKey}` hanya ke koneksi khusus bernama `mlai2api:<prefix>`. Operasi ini dapat diulang dan tidak membuat node, koneksi, atau model tambahan. Referensi API konektor adalah [source 9Router v0.5.123](https://github.com/decolua/9router/tree/v0.5.123/src/app/api). Ini bukan login OAuth bawaan 9Router.

## Mode Direct

Mode Direct tidak mengirim request ke 9Router atau dashboard-nya. Klien memanggil bridge lokal melalui `GET /v1/models` atau `POST /v1/chat/completions` dengan key bridge. `GET /health` hanya memeriksa liveness; `/ready` dan endpoint API memerlukan key bridge.
