# Setup native Windows

[English](windows.md) | [Bahasa Indonesia](windows.id.md)

Launcher berjalan langsung pada Windows 10 atau 11 x64 dan ARM64, tanpa WSL. Perubahan launcher saat ini telah ditinjau secara statis; maintainer belum memverifikasinya pada mesin Windows asli.

## Mulai bridge

Klik dua kali `setup-windows.bat`, atau jalankan dari Command Prompt atau PowerShell di direktori project hasil ekstraksi:

```powershell
.\setup-windows.bat
```

Tanpa argumen, launcher memulai mode Direct. Pada login pertama, launcher membuka browser default sistem dan menunggu Anda menyetujui permintaan ML AI. Run berikutnya menggunakan sesi tersimpan. Tekan `Ctrl+C` untuk menghentikan bridge foreground.

Gunakan `--router` hanya jika instance 9Router milik Anda sudah berjalan:

```powershell
.\setup-windows.bat --router
```

Launcher tidak memasang, memulai, menghentikan, atau merestart 9Router. Jika dashboard tidak tersedia, mode router berhenti dengan error dan tidak berpindah ke Direct.

Jika port `18021` sudah digunakan, hentikan proses milik Anda atau jalankan konektor dengan port lain setelah Python dan Node.js tersedia:

```powershell
py -3 scripts/connect.py --mode direct --port 18022
```

Untuk memeriksa persyaratan tanpa memasang runtime, membuka browser, atau menulis state:

```powershell
.\setup-windows.bat --check
```

`--check --router` juga memeriksa dashboard router lokal. Tambahkan `--opencode` atau `--t3code` untuk menyiapkan config global OpenCode. Contoh: `setup-windows.bat --router --t3code`. Opsi `--check` dapat digabung dengan flag tersebut dan tidak menulis config klien.

## Pemasangan runtime

Project ini tidak memerlukan paket pip atau npm, tetapi memerlukan Python 3.8 atau lebih baru dan Node.js 18 atau lebih baru. Jika runtime belum tersedia, launcher menawarkan pemasangan melalui `winget` dan menunggu persetujuan Anda. `winget` hanya digunakan untuk Python dan Node.js. Jika `winget` tidak tersedia atau runtime belum terdeteksi setelah pemasangan, pasang dari [python.org](https://www.python.org/downloads/windows/) atau [nodejs.org](https://nodejs.org/), buka terminal baru, lalu jalankan ulang launcher. Project tidak menggunakan WSL atau mengubah layanan Windows.

## Verifikasi API lokal

Biarkan bridge tetap berjalan di jendela awal. Di jendela PowerShell kedua, baca key lokal, tampilkan model yang tersedia, lalu pilih salah satu ID sebelum mengirim chat:

```powershell
$env:MLAI_BRIDGE_API_KEY = (Get-Content -Raw (Join-Path $HOME '.mlai\bridge-api-key')).Trim()
$headers = @{ Authorization = "Bearer $env:MLAI_BRIDGE_API_KEY" }
$models = (Invoke-RestMethod 'http://127.0.0.1:18021/v1/models' -Headers $headers).data
$models | Select-Object -ExpandProperty id
$modelId = Read-Host 'Masukkan ID model dari daftar di atas'
$body = @{ model = $modelId; messages = @(@{ role = 'user'; content = 'Balas OK.' }) } | ConvertTo-Json -Depth 8
(Invoke-RestMethod 'http://127.0.0.1:18021/v1/chat/completions' -Method Post -Headers $headers -ContentType 'application/json' -Body $body).choices[0].message.content
```

Request chat dapat memakai kredit atau batas penggunaan akun. Bridge yang berhasil dimulai atau daftar model yang muncul belum membuktikan inference berhasil.

## State dan izin Windows

- State autentikasi dan key bridge disimpan di `%USERPROFILE%\.mlai`. Konektor mewajibkan path state yang sudah di-resolve tetap berada di dalam profil pengguna, serta menolak reparse point atau symlink pada direktori state, file auth, key bridge, dan lock.
- Konektor tidak memeriksa atau mengubah ACL Windows. Pemeriksaan path tersebut bukan jaminan bahwa file terlindungi. Atur izin profil pengguna Windows yang sesuai dan hindari lokasi bersama atau jaringan. Profil yang diarahkan atau disinkronkan tidak terdeteksi.
- Konektor memakai file lock agar dua instance tidak memakai state yang sama secara bersamaan.
- Bridge bind ke `127.0.0.1` secara default. Saat dihentikan dengan `Ctrl+C`, konektor mengirim sinyal agar proses bridge anak keluar.
- Launcher tidak memakai PowerShell secara internal, tidak mengubah execution policy, dan tidak memasang paket npm global.
