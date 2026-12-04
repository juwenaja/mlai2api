# Layanan systemd user di Ubuntu

[English](ubuntu-service.md) | [Bahasa Indonesia](ubuntu-service.id.md)

Unit opsional ini menjaga bridge tetap berjalan setelah sesi SSH ditutup. Unit ini merupakan templat untuk instalasi yang sudah ada. Unit tidak menjalankan `setup.sh` atau memasang, memulai, menghentikan, maupun merestart 9Router.

## Persyaratan

- Letakkan source project di `~/.local/share/mlai2api`, atau ubah `WorkingDirectory` dan `ExecStart` melalui drop-in systemd.
- Pasang Python 3.8 atau lebih baru dan Node.js 18 atau lebih baru. Unit memanggil `connect.py` secara langsung, sehingga Node.js harus tersedia pada `PATH` layanan systemd user. `PATH` shell interaktif tidak otomatis diwariskan.
- Selesaikan login pertama melalui terminal dengan `python3 scripts/connect.py`, lalu setujui permintaan di browser. Tekan `Ctrl+C` setelah bridge melaporkan siap, kemudian aktifkan layanan. Unit menggunakan `--reuse-auth` dan tidak dapat membuka alur login.
- Unit yang disediakan secara eksplisit menggunakan mode router. Dashboard 9Router milik Anda harus sudah berjalan. Untuk Direct, gunakan drop-in di bawah.

## Pasang unit

Dari root project:

```sh
install -d -m 700 "$HOME/.config/systemd/user" "$HOME/.config/mlai2api"
install -m 644 systemd/mlai-gateway-bridge.service "$HOME/.config/systemd/user/"
```

Jika dashboard 9Router mewajibkan password dan file environment belum tersedia, buat file dengan izin privat:

```sh
test -e "$HOME/.config/mlai2api/router.env" || install -m 600 systemd/env.example "$HOME/.config/mlai2api/router.env"
```

Isi `NINEROUTER_PASSWORD` secara lokal. Jangan kirim melalui chat atau commit file tersebut. Setelah itu, aktifkan layanan user:

```sh
systemctl --user daemon-reload
systemctl --user enable --now mlai-gateway-bridge.service
systemctl --user status mlai-gateway-bridge.service
```

## Gunakan mode Direct

Buat drop-in dengan `systemctl --user edit mlai-gateway-bridge.service`:

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/python3 %h/.local/share/mlai2api/scripts/connect.py --mode direct --reuse-auth
```

Mode ini tidak menghubungi 9Router. Hapus pengaturan environment khusus router dari layanan jika sudah tidak diperlukan.

## Akses container pada mode router

Gunakan contoh ini hanya jika alamat yang dicantumkan milik host dan dapat dijangkau dari container 9Router. Bridge tetap harus dibatasi ke antarmuka privat yang Anda kendalikan.

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/python3 %h/.local/share/mlai2api/scripts/connect.py --mode router --reuse-auth --bind-host 172.17.0.1 --bridge-url http://172.17.0.1:18021/v1
```

Jangan bind ke `0.0.0.0` atau mengekspos bridge ke internet publik.

## Operasional

- User manager systemd harus tetap aktif setelah logout SSH. Administrator berwenang dapat mengaktifkan lingering sesuai kebijakan setempat; project ini tidak memakai `sudo` untuk mengubahnya.
- Jika sesi tersimpan kedaluwarsa atau dicabut, unit berhenti dengan error. Hentikan layanan, lakukan login baru di terminal, lalu mulai layanan kembali.
- Untuk mengganti akun, hentikan layanan, otorisasi akun tujuan dengan `--login` menggunakan direktori state yang sama, hentikan bridge foreground setelah siap, lalu mulai kembali layanannya.
