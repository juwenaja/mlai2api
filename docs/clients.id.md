# Konfigurasi klien

[English](clients.md) | [Bahasa Indonesia](clients.id.md)

Bridge menyediakan `GET /v1/models` dan `POST /v1/chat/completions`. Bridge tidak menyediakan `/v1/responses`, Anthropic Messages, atau embeddings. Tool calling, input gambar, dan server-sent events bergantung pada dukungan model.

| | Direct (`--mode direct`) | Melalui 9Router (`--mode router`) |
|---|---|---|
| Base URL | `http://127.0.0.1:18021/v1` | URL 9Router Anda, biasanya `http://127.0.0.1:20128/v1` |
| Key klien | Key bridge di `~/.mlai/bridge-api-key` | Key klien 9Router |
| ID model | ID dari `/v1/models`, misalnya `pixis` jika tersedia | ID terdaftar seperti `ml/pixis` jika tersedia |

Klien OpenAI-compatible lain memerlukan base URL yang dipilih, header `Authorization: Bearer <key>`, dan ID model dari server terkait. Klien cloud tidak dapat mengakses alamat loopback. Lihat [Keamanan](security.id.md).

## OpenCode

Setup dapat menambahkan model bridge yang tersedia ke konfigurasi global OpenCode. OpenCode CLI 1.14.19+ atau 2.0.18+ harus sudah terpasang dan tersedia melalui `PATH`.

```sh
# Mode Direct. Tidak menghubungi 9Router.
bash setup.sh --opencode

# Daftarkan ke 9Router yang sudah berjalan lalu atur OpenCode memakainya.
bash setup.sh --mode router --opencode
```

Di Windows, gunakan `setup-windows.bat --opencode` atau `setup-windows.bat --router --opencode`.

Konektor mendeteksi versi utama OpenCode lalu memperbarui file config global yang sedang dipakai OpenCode. `OPENCODE_CONFIG` memilih file config tertentu; jika tidak diset, `OPENCODE_CONFIG_DIR` memilih direktori config, lalu `$XDG_CONFIG_HOME/opencode` atau `~/.config/opencode`. Konektor memperbarui `opencode.json` atau `opencode.jsonc`, memilih file dengan prioritas lebih tinggi jika keduanya ada, dan membuat `opencode.jsonc` jika belum ada. Konektor menambahkan provider `mlai2api` dan ID model dari bridge. Pengaturan lain tetap dipertahankan, model default tidak diubah, dan file config lama dicadangkan sebelum pembaruan. Konektor menolak mengambil alih ID `mlai2api` jika provider tersebut bukan milik konfigurasi yang dikelolanya. Key API tetap berada di file terpisah; config OpenCode hanya berisi referensi file. Jika `OPENCODE_CONFIG_CONTENT` diset, setup berhenti daripada menebak cara config virtual itu digabungkan.

Pada mode Direct, OpenCode memakai key dan endpoint bridge. Pada mode router, OpenCode memakai URL 9Router, key klien 9Router, dan model dengan prefix router. Konektor meminta key klien 9Router tanpa menampilkannya lalu menyimpannya terpisah di `~/.mlai/9router-client-api-key` atau direktori state yang dipilih. Alternatifnya, set `NINEROUTER_API_KEY` sebelum menjalankan setup. Password dashboard hanya untuk administrasi router. Key bridge dikirim ke 9Router saat registrasi provider. Token perangkat ML AI tetap di host bridge.

Pilih model melalui ID provider yang dibuat. Contohnya, `mlai2api/pixis` mengarah ke bridge jika `pixis` muncul di `/v1/models`; melalui 9Router, modelnya dapat berupa `mlai2api/ml/pixis`. OpenCode menambahkan ID provider saat memilih model. ID yang dikirim ke upstream tetap ID dari bridge atau model terdaftar di 9Router.

Jika daftar model berubah, hentikan bridge lalu jalankan setup lagi dengan mode dan flag klien yang sama. Pesan status mengonfirmasi registrasi provider atau penulisan konfigurasi, bukan keberhasilan inference. Balasan chat menjadi bukti request inference berhasil.

Jika ingin menggabungkan config sendiri, lihat contoh sesuai versi: [`opencode-v1.json`](../examples/opencode-v1.json) dan [`opencode-v2.json`](../examples/opencode-v2.json). Dokumentasi OpenCode menjelaskan [config global](https://opencode.ai/docs/config/) dan [custom provider](https://opencode.ai/docs/providers/).

## T3 Code

Gunakan `--t3code` untuk menulis config global OpenCode yang sama bagi T3 Code:

```sh
bash setup.sh --t3code
bash setup.sh --mode router --t3code
```

Di Windows, jalankan `setup-windows.bat --t3code` atau `setup-windows.bat --router --t3code`.

T3 Code menjalankan OpenCode di environment miliknya. OpenCode harus terpasang pada mesin tersebut, dan konektor harus dijalankan sebagai pengguna yang sama agar keduanya membaca config global serta file state yang sama. Jika T3 Code berjalan dari jarak jauh, jalankan setup di environment servernya.

T3 Code memerlukan OpenCode 1.14.19+ atau 2.0.18+. Setelah setup, aktifkan OpenCode di **Settings > Providers** lalu segarkan status provider. Panduan T3 Code mengharuskan toggle melalui UI dan tidak menyediakan API konfigurasi yang didukung agar konektor dapat mengubahnya. Kosongkan Server URL agar T3 Code memulai OpenCode lokal. Kolom itu untuk URL server OpenCode, bukan endpoint `/v1` bridge. Alur UI T3 Code di project ini belum diuji langsung.

Baca panduan T3 Code tentang [penggunaan OpenCode sebagai provider](https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-opencode.md).

## Paradev

Jalur yang didokumentasikan adalah menjalankan OpenCode dari terminal workspace Paradev pada mesin yang sama dengan bridge, lalu memakai config OpenCode di atas. Jalur ini belum diuji langsung di Paradev. Provider Anthropic bawaan Paradev memakai protokol lain.
