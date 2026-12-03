# Distribusi source-only

Jangan mempublikasikan direktori kerja atau mendorong riwayat lama jika identitas pemilik harus tetap privat. Nama dan email author/committer melekat pada commit, termasuk commit kosong. `.gitignore` tidak menghapus apa yang sudah masuk riwayat.

```sh
python3 scripts/export-public.py --out dist/mlai2api-bridge.zip
unzip -l dist/mlai2api-bridge.zip
```

Eksportir mengemas daftar file eksplisit, bukan seluruh folder. ZIP tidak membawa `.git`, extended attributes, UID/GID, timestamp kerja, token, `.env`, atau database runtime. File contoh `systemd/env.example` memang publik; jangan mengisinya dengan rahasia. Eksportir menolak menimpa ZIP yang ada. Hapus ZIP lama yang sudah tidak dipakai atau gunakan `--out` dengan nama baru; jangan menyimpan beberapa ZIP "calon publik" sekaligus di `dist/`, karena mudah salah unggah. Sebelum publikasi, ekstrak ZIP ke folder kosong dan jalankan tes dari hasil ekstraksi.

Pemindai menolak pola seperti alamat email noncontoh, path home absolut, dan token bertanda tangan. Pola tidak dapat mengenali setiap identitas. Untuk menambahkan nama, alias, domain privat, atau ID perangkat milikmu ke pengecekan, tulis satu literal per baris di file privat **di luar repo**, lalu jalankan `python3 scripts/export-public.py --deny-file /path/to/private-list --out dist/reviewed.zip`. Hasil gagal menyebut file dan baris, bukan isi yang sensitif.

Untuk memulai repo publik, ekstrak ZIP ke **direktori kosong di luar checkout ini**, periksa isinya, lalu jalankan perintah berikut di dalam folder `mlai2api` hasil ekstraksi:

```sh
git init -b main
git config --local user.name 'Project Maintainer'
git config --local user.email 'maintainer@example.invalid'
```

Pilih identitas publikmu sendiri sebelum membuat commit pertama. Periksa pengaturan signing, identitas author dan committer, host remote, serta akun hosting yang akan dipakai. Akun hosting pribadi atau kunci tanda tangan lama masih bisa menghubungkan publikasi dengan pemiliknya. Eksportir tidak membuat commit, mengubah riwayat, atau mengunggah apa pun.
