# Windows native

Alur ini berjalan langsung di Windows 10/11 (x64 atau ARM64), **tanpa WSL**. Status: disiapkan dan dicek lewat uji statis dan adapter tiruan; belum diuji pada Windows sungguhan oleh pembuat. Laporkan perbedaan perilaku dengan tenang dan tanpa menempelkan token.

## Langkah

1. Ekstrak ZIP ke folder sendiri (bukan langsung dari dalam ZIP; sebaiknya bukan folder jaringan, karena konektor tidak mendeteksi redirect UNC).
2. Klik dua kali `setup-windows.bat`, atau jalankan dari terminal di folder itu. Menu tanpa argumen: `1` router, `2` direct, `3` check, `X` batal. Opsi tetap: `--direct`, `--router`, `--check [--direct|--router]`, `--help`. Opsi lain ditolak dengan kode 2.
3. `--check` hanya melaporkan; tidak memasang, tidak membuat state, tidak membuka browser.
4. Jika Python 3.8+ atau Node 18+ belum ada, launcher menawarkan satu per satu (kamu memilih untuk masing-masing):
   `winget install --id Python.Python.3.13 --exact --source winget` dan/atau `winget install --id OpenJS.NodeJS.LTS --exact --source winget`.
   Windows dapat meminta UAC sendiri. Tanpa winget, launcher menampilkan https://www.python.org/downloads/windows/ dan https://nodejs.org/. Setelah pemasangan, jika runtime belum terdeteksi di jendela yang sama, buka terminal baru dan jalankan lagi. Tidak ada restart paksa.
5. Browser default Windows membuka halaman persetujuan ML AI; pilih akun dan klik **Approve** sendiri. Jika tidak terbuka, salin `AUTH_URL`.

Mode **direct** paling mudah: tidak butuh 9Router. Mode **router** membutuhkan 9Router milikmu yang **sudah berjalan** di Windows (mis. `http://127.0.0.1:20128`); launcher tidak memasang atau menjalankannya. Port lain: `py -3 scripts\connect.py --mode router --router-url http://127.0.0.1:PORT`. Mode direct dengan flag lain: `py -3 scripts\connect.py --mode direct --port 8091`.

## Mencoba API (PowerShell kedua)

Jalankan di jendela PowerShell lain saat bridge masih hidup:

```powershell
$env:MLAI_BRIDGE_API_KEY = (Get-Content -Raw (Join-Path $HOME '.mlai\bridge-api-key')).Trim()
$headers = @{ Authorization = "Bearer $env:MLAI_BRIDGE_API_KEY" }
$models = (Invoke-RestMethod 'http://127.0.0.1:8091/v1/models' -Headers $headers).data
$models | Select-Object -ExpandProperty id
$body = @{ model = $models[0].id; messages = @(@{role='user';content='Balas OK.'}) } | ConvertTo-Json -Depth 8
(Invoke-RestMethod 'http://127.0.0.1:8091/v1/chat/completions' -Method Post -Headers $headers -ContentType 'application/json' -Body $body).choices[0].message.content
```

Permintaan chat dapat memakai kredit. `$models[0]` hanyalah model pertama yang dilaporkan bridge. Jika `model` dikosongkan, bridge memakai default katalog (`pixis-opus`), yang belum tentu sama dengan id pertama; sebut model secara eksplisit.

## Keamanan dan batas

- State (`bridge-auth.json`, `bridge-api-key`) disimpan di `~/.mlai` dalam profil pengguna. Konektor menolak state di luar profil yang sudah di-resolve dan menolak reparse point/symlink pada direktori state serta berkas auth, key, dan lock. Windows tidak menerapkan mode `chmod` seperti POSIX; konektor tidak membaca atau mengubah ACL. Ia juga tidak mendeteksi profil yang diarahkan atau disinkronkan ke storage jaringan, jadi pastikan ACL efektif profilmu membatasi akses dan jangan gunakan lokasi bersama/jaringan.
- Konektor memakai kunci berkas (`msvcrt`) agar hanya satu instance memakai state yang sama.
- Bridge hanya bind ke `127.0.0.1` secara default. Menghentikan bridge: `Ctrl+C` (konektor mengirim Ctrl+Break ke bridge).
- Launcher tidak memakai PowerShell, tidak mengubah kebijakan eksekusi, tidak memasang paket npm global, dan tidak mengubah layanan Windows.
