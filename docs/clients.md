# Menghubungkan klien

Semua klien di bawah memakai Chat Completions. Hanya `/v1/models` dan `/v1/chat/completions` yang disediakan; **tidak** ada `/v1/responses`, Anthropic `/v1/messages`, atau embeddings. Tool calling, gambar, dan SSE hanya bekerja pada model yang mendukungnya. Konfigurasi selalu di sisi klien; skrip ini tidak menulis konfigurasi aplikasi apa pun.

| | langsung ke bridge (`--mode direct`) | lewat 9Router (`--mode router`) |
|---|---|---|
| Base URL | `http://127.0.0.1:8091/v1` | `http://127.0.0.1:20128/v1` (alamat 9Router milikmu) |
| Kunci | key bridge dari `~/.mlai/bridge-api-key` | key klien 9Router (dashboard, API Keys) |
| Model | `pixis` (hanya jika ada di `/v1/models`) | `ml/pixis` |

Klien OpenAI-compatible lain: base URL `/v1`, header `Authorization: Bearer <key>`, model dari daftar. Klien cloud tidak dapat menjangkau loopback; lihat [keamanan](security.md).

## OpenCode

Cek versi: `opencode --version`. Pilih **satu** contoh sesuai versi dan **jangan** menggabungkan keduanya:

- OpenCode 2.x: [`examples/opencode-v2.json`](../examples/opencode-v2.json)
- OpenCode 1.x: [`examples/opencode-v1.json`](../examples/opencode-v1.json)

Gabungkan isinya ke `opencode.json` proyekmu tanpa menimpa isi yang ada. Atur key di lingkungan yang menjalankan OpenCode (nama variabel mengacu ke key **bridge lokal**):

```sh
export MLAI_BRIDGE_API_KEY="$(cat "$HOME/.mlai/bridge-api-key")"
opencode run --model mlai/pixis 'Balas OK.'
```

Atau pilih model lewat picker. `mlai/pixis` adalah id provider + model di OpenCode; nama yang dikirim ke bridge hanya `pixis`. Gunakan model yang benar-benar tercantum di `/v1/models`. Lewat 9Router: ganti `baseURL` ke `http://127.0.0.1:20128/v1`, ganti variabel lingkungan ke key klien 9Router, dan beri nama model `ml/pixis` (`--model mlai/ml/pixis`). Sumber: https://opencode.ai/docs/providers/ dan untuk 1.x https://github.com/anomalyco/opencode/blob/v1.14.19/packages/web/src/content/docs/providers.mdx .

## Paradev

Dokumentasi: https://docs.paradev.com/agent-integration dan https://docs.paradev.com/providers . Jalur yang masuk akal: jalankan **OpenCode di terminal** workspace Paradev yang berada di mesin yang sama dengan bridge, dengan konfigurasi dan variabel lingkungan di atas (bersyarat; belum diuji langsung). Penyedia Anthropic bawaan Paradev bukan endpoint OpenAI Chat Completions, jadi tidak dapat diarahkan ke bridge ini. Tidak ada pengaturan native yang diada-adakan di sini.

## T3 Code

Panduan resmi: https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-opencode.md . Di Settings > Providers > OpenCode pakai OpenCode versi yang disyaratkan panduan (1.14.19+ atau 2.0.18+; sebaiknya 2.x yang cocok dengan contoh). Kolom OpenCode Server URL bawaan **dibiarkan kosong**; itu alamat server OpenCode, **bukan** URL `/v1` bridge. Model dikonfigurasi di mesin yang menjalankan OpenCode (contoh di atas), dan key diberikan lewat lingkungan proses/instance OpenCode itu. Segarkan status provider/daftar model lalu pilih modelnya. Alur UI ini belum diuji langsung.
