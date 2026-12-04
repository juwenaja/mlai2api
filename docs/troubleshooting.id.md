# Pemecahan masalah

[English](troubleshooting.md) | [Bahasa Indonesia](troubleshooting.id.md)

## Setup dan runtime

- **Python atau Node.js belum tersedia.** Di macOS dan Ubuntu, `setup.sh` memeriksa Python dan menawarkan langkah pemasangan yang didukung bila diperlukan; `first_run.py` dapat mengunduh Node.js dengan versi dan checksum yang dipatok setelah Anda menyetujui rencana. Di Windows, `setup-windows.bat` dapat menawarkan pemasangan Python atau Node.js melalui `winget`. Jika `winget` tidak tersedia, pasang runtime dari situs resminya lalu jalankan ulang launcher. 9Router tidak dipasang.
- **Runtime belum terdeteksi setelah pemasangan.** Buka terminal baru agar `PATH` terbaru dimuat, lalu jalankan kembali launcher platform. Di Windows, launcher memberi tahu bila runtime tidak terdeteksi oleh proses saat ini.
- **`--check` melaporkan runtime yang belum tersedia.** Opsi ini hanya memeriksa. Ia tidak memasang runtime, membuat state, atau membuka browser. Jalankan launcher tanpa `--check` untuk melanjutkan setup.
- **Launcher melarang eksekusi sebagai root.** Jalankan sebagai akun yang akan memiliki state bridge. Jangan memakai `sudo` untuk konektor.

## Login dan callback

- **Browser tidak terbuka atau callback timeout.** Konektor memakai browser default sistem. Buka `AUTH_URL` yang dicetak terminal yang sedang menunggu. Masuk ke akun yang dimaksud dan setujui permintaan sendiri.
- **Login dari host Ubuntu tanpa desktop.** Pertahankan tunnel loopback SSH antara laptop dan host. Port forward harus sama dengan nilai `--callback-port`; lihat [Ubuntu tanpa desktop](../README.id.md#ubuntu-tanpa-desktop).
- **Login dibatalkan atau kode callback kedaluwarsa.** Mulai alur otorisasi baru. Jangan menggunakan ulang URL callback atau kode lama.
- **Issuer menolak token perangkat.** Respons `401` atau `403` saat memulai sesi akan memblokir request chat selanjutnya untuk token tersebut. Pulihkan akses melalui alur resmi penyedia, lalu otorisasi sesi yang valid. Jangan berpindah akun untuk mengakali pembatasan.

## Mode Direct dan 9Router

- **Mode Direct harusnya tidak menghubungi 9Router.** Jalankan launcher tanpa opsi mode atau gunakan `--mode direct`. Klien Direct memakai `http://127.0.0.1:18021/v1`, key bridge di `~/.mlai/bridge-api-key`, dan ID model dari `GET /v1/models`.
- **Konektor mengatakan 9Router tidak berjalan.** Mode router memerlukan dashboard 9Router milik Anda yang sudah aktif di `--router-url`. Jalankan dan kelola instance 9Router Anda sendiri. Konektor tidak memasang, memulai, menghentikan, atau merestart-nya dan tidak berpindah otomatis ke Direct.
- **Alamat digunakan proses lain.** Hentikan proses milik Anda atau pilih URL router lain. Konektor tidak menghentikan proses yang tidak dikenal.
- **Dashboard menolak autentikasi.** Pastikan `--router-url` mengarah ke dashboard, bukan endpoint inference. Gunakan kredensial dashboard melalui prompt lokal atau pengaturan environment yang didukung. Jangan gunakan password dashboard sebagai key inference.
- **Provider atau koneksi bentrok dengan entri yang ada.** Pilih `--prefix` yang berbeda. Konektor tidak mengaktifkan kembali koneksi yang dinonaktifkan operator. Jika setup terputus, jalankan ulang dengan URL router, prefix, dan direktori state yang sama.
- **Port bridge sudah digunakan.** Port default adalah `18021`; startup memeriksa alamat bind yang diminta lalu berhenti jika port terpakai. Hentikan hanya proses milik Anda, atau pilih port lain dengan `python3 scripts/connect.py --mode direct --port 18022`. Di Windows, gunakan `py -3 scripts/connect.py --mode direct --port 18022`. Pada mode router, berikan `--port` yang sama; konektor menyusun URL bridge default berdasarkan port tersebut.
- **Model terlihat, tetapi chat gagal pada mode router.** Pastikan 9Router dapat menjangkau `--bridge-url`. Alamat `127.0.0.1` di container merujuk ke container, bukan host. Setelah itu, periksa akses model dan status akun melalui penyedia. Daftar model saja tidak membuktikan inference berhasil.

## API, batas request, dan state

- **Bridge mengembalikan `401`.** Gunakan key bridge pada mode Direct atau key klien 9Router pada mode router. Token perangkat dan password dashboard bukan key API klien.
- **Bridge mengembalikan `429 rate_limited`, `503 bridge_busy`, atau `503 upstream_cooldown`.** Patuhi `Retry-After`. Batas lokal dikendalikan oleh `MLAI_RPM_LIMIT`, `MLAI_MAX_INFLIGHT`, `MLAI_BREAKER_THRESHOLD`, dan `MLAI_BREAKER_COOLDOWN_MS`; lihat [Keamanan](security.id.md). Batas tersebut tidak menetapkan kuota akun penyedia.
- **`--state-dir` ditolak.** Gunakan direktori khusus yang privat di luar repository dan jangan mengarahkannya langsung ke direktori home. Di POSIX, gunakan kepemilikan dan izin yang ketat. Di Windows, state harus berada di dalam profil pengguna yang sudah di-resolve; konektor tidak memeriksa atau mengatur ACL Windows.
- **Sertifikat TLS tidak dikenali di macOS.** Gunakan CA bundle sistem jika tersedia, misalnya `SSL_CERT_FILE=/etc/ssl/cert.pem python3 scripts/connect.py`. Jangan menonaktifkan verifikasi TLS.
- **Windows tidak mendeteksi Python atau Node setelah `winget`.** Tutup terminal, buka terminal baru, lalu jalankan ulang `setup-windows.bat`. Lihat [Setup Windows](windows.id.md).
