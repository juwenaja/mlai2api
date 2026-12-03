# Publikasi source

[English](publishing.md) | [Bahasa Indonesia](publishing.id.md)

Panduan ini menjelaskan penyiapan snapshot source untuk distribusi publik. Panduan ini tidak memublikasikan, melakukan commit, atau mengunggah apa pun.

## Lindungi identitas repository

Git menyimpan nama dan email author serta committer di setiap commit. `.gitignore` hanya memengaruhi file yang belum dilacak; aturan itu tidak menghapus informasi dari riwayat yang sudah ada. Sebelum menjadikan repository publik, periksa seluruh riwayat, tag, remote, konfigurasi signing, dan akun hosting.

Jika riwayat yang ada memuat identitas privat, jangan publikasikan riwayat tersebut. Buat repository baru dari snapshot source yang sudah ditinjau, lalu tetapkan identitas yang memang ditujukan untuk publik sebelum commit pertama.

## Tinjau snapshot source publik

Skrip ekspor menggunakan allowlist file eksplisit, bukan menyalin seluruh working tree. Skrip mengecualikan `.git`, state runtime, kredensial, file environment lokal, dan database. Untuk menyiapkan arsip opsional di lokasi staging privat:

```sh
python3 -B scripts/export-public.py --out /path/to/private-staging/mlai2api-bridge.zip
unzip -l /path/to/private-staging/mlai2api-bridge.zip
```

Ekstrak arsip ke direktori baru yang kosong dan tinjau isinya. Pastikan launcher, dokumentasi, contoh, lisensi, dan skrip yang diperlukan tersedia. Jangan sertakan arsip hasil generator dalam pembaruan source rutin kecuali Anda memang hendak menerbitkan artefak rilis.

Pemindai memeriksa pola umum seperti alamat email noncontoh, path home absolut, dan token bertanda tangan. Pemeriksaan pola tidak dapat mengenali semua nama, alias, domain, atau ID perangkat privat. Untuk menambah pemeriksaan, simpan satu literal privat per baris di deny-list di luar repository dan berikan melalui `--deny-file`. Eksportir melaporkan file dan nomor baris tanpa menampilkan nilai yang cocok.

## Buat repository publik dengan riwayat baru

Gunakan snapshot source yang sudah ditinjau di direktori baru, lalu inisialisasi repository dan tetapkan identitas publik sebelum commit pertama:

```sh
git init -b main
git config --local user.name 'Project Maintainer'
git config --local user.email 'maintainer@example.invalid'
```

Tinjau konfigurasi author dan committer, kunci signing, host remote, serta akun pemilik repository. Akun hosting atau kunci signing dapat mengaitkan publikasi dengan pemiliknya meskipun email commit disembunyikan. Eksportir tidak membuat commit, menulis ulang riwayat, atau mengunggah file.
