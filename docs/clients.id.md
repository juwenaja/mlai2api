# Konfigurasi klien

[English](clients.md) | [Bahasa Indonesia](clients.id.md)

Semua integrasi memakai API Chat Completions. Bridge hanya menyediakan `/v1/models` dan `/v1/chat/completions`; bridge tidak menyediakan `/v1/responses`, Anthropic `/v1/messages`, atau embeddings. Tool calling, input gambar, dan SSE bergantung pada dukungan model. Konfigurasikan setiap klien secara terpisah; konektor tidak mengubah file konfigurasi klien.

| | Langsung ke bridge (`--mode direct`) | Melalui 9Router (`--mode router`) |
|---|---|---|
| Base URL | `http://127.0.0.1:18021/v1` | `http://127.0.0.1:20128/v1` atau URL 9Router Anda |
| Key | Key bridge di `~/.mlai/bridge-api-key` | Key klien dari dashboard 9Router |
| Model | ID yang tercantum di `/v1/models`, misalnya `pixis` jika tersedia | Nama model terdaftar, misalnya `ml/pixis` jika tersedia |

Klien OpenAI-compatible lain memerlukan base URL `/v1`, header `Authorization: Bearer <key>`, dan ID model dari bridge. Klien cloud tidak dapat menjangkau alamat loopback Anda. Lihat [Keamanan](security.id.md).

## OpenCode

Periksa versi dengan `opencode --version`, lalu gunakan satu contoh konfigurasi yang sesuai. Jangan gabungkan kedua file:

- OpenCode 2.x: [`opencode-v2.json`](../examples/opencode-v2.json)
- OpenCode 1.x: [`opencode-v1.json`](../examples/opencode-v1.json)

Gabungkan contoh yang dipilih ke `opencode.json` project tanpa menghapus pengaturan lain. Berikan key bridge kepada proses OpenCode:

```sh
export MLAI_BRIDGE_API_KEY="$(cat "$HOME/.mlai/bridge-api-key")"
opencode run --model mlai/pixis "Reply OK."
```

Model juga dapat dipilih melalui picker. `mlai/pixis` adalah nama provider ditambah model di OpenCode; model yang dikirim ke bridge hanya `pixis`. Gunakan ID yang muncul pada `/v1/models`.

Untuk mode 9Router, gunakan base URL `http://127.0.0.1:20128/v1`, key klien 9Router, serta nama model terdaftar seperti `ml/pixis`. Nama lengkap di OpenCode dapat berupa `mlai/ml/pixis`.

Dokumentasi OpenCode: [Providers](https://opencode.ai/docs/providers/). Contoh 1.x mengikuti dokumentasi provider [v1.14.19](https://github.com/anomalyco/opencode/blob/v1.14.19/packages/web/src/content/docs/providers.mdx). Contoh adalah referensi konfigurasi; ini bukan bukti bahwa setiap alur UI OpenCode sudah diuji secara live.

## Paradev

Dokumentasi Paradev: [Agent integration](https://docs.paradev.com/agent-integration) dan [Providers](https://docs.paradev.com/providers). Jalur yang didokumentasikan adalah menjalankan OpenCode dari terminal workspace Paradev pada mesin yang sama dengan bridge, lalu memakai konfigurasi OpenCode di atas. Jalur ini masih bersyarat dan belum diuji langsung melalui Paradev. Provider Anthropic bawaan Paradev tidak memakai API OpenAI Chat Completions yang disediakan bridge ini.

## T3 Code

Panduan T3 Code: [Using OpenCode as a provider](https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-opencode.md). Pada Settings > Providers > OpenCode, gunakan versi OpenCode yang didukung panduan tersebut, misalnya 1.14.19 atau versi 2.x yang kompatibel.

Biarkan kolom OpenCode Server URL kosong kecuali Anda memang menjalankan OpenCode server. Kolom tersebut menunjuk ke OpenCode server, bukan URL `/v1` bridge. Konfigurasikan model pada mesin yang menjalankan OpenCode dan berikan key kepada proses tersebut. Segarkan status provider atau daftar model sebelum memilih model. Alur UI ini belum diuji langsung.
