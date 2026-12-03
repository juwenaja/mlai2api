# Layanan Ubuntu (systemd --user)

Unit ini menjaga **bridge** tetap hidup setelah sesi SSH ditutup. Ia tidak memasang atau menjalankan 9Router dan tidak menjalankan `setup.sh`. Ia hanya templat: sesuaikan dengan hostmu.

## Prasyarat

- Repo terpasang di `%h/.local/share/mlai2api`, atau ubah `WorkingDirectory` **dan** `ExecStart` bersamaan lewat drop-in.
- `node` (18+) harus ada di `PATH` layanan user. `PATH` shell interaktif tidak otomatis dipakai systemd.
- Jalankan dulu `python3 scripts/connect.py` (atau `--mode direct`) di foreground dan setujui login. Tekan `Ctrl+C`, lalu aktifkan unit.
- Unit bawaan memakai mode router (default): 9Router milikmu harus sudah berjalan lebih dulu. Mode direct memakai drop-in di bawah.

## Pasang

Dari root repo:

```sh
install -d -m 700 "$HOME/.config/systemd/user" "$HOME/.config/mlai2api"
install -m 644 systemd/mlai-gateway-bridge.service "$HOME/.config/systemd/user/"
```

Jika dashboard 9Router mewajibkan password dan file environment belum ada:

```sh
test -e "$HOME/.config/mlai2api/router.env" || install -m 600 systemd/env.example "$HOME/.config/mlai2api/router.env"
```

Isi `NINEROUTER_PASSWORD` secara lokal; jangan lewat chat. Lalu:

```sh
systemctl --user daemon-reload
systemctl --user enable --now mlai-gateway-bridge.service
systemctl --user status mlai-gateway-bridge.service
```

## Mode direct (tanpa 9Router)

Buat drop-in (`systemctl --user edit mlai-gateway-bridge.service`):

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/python3 %h/.local/share/mlai2api/scripts/connect.py --mode direct --reuse-auth
```

## Docker (mode router)

Hanya jika alamat gateway container memang ada di host:

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/python3 %h/.local/share/mlai2api/scripts/connect.py --reuse-auth --bind-host 172.17.0.1 --bridge-url http://172.17.0.1:8091/v1
```

## Catatan

- User manager harus tetap hidup setelah SSH ditutup. Administrator yang berwenang dapat mengaktifkan lingering sesuai kebijakan lokal; skrip ini tidak memakai sudo.
- `--reuse-auth` tidak membuka browser dan tidak meminta input. Jika login kedaluwarsa atau dicabut, unit berhenti dengan galat.
- Ganti akun: hentikan unit milikmu, jalankan konektor dengan `--login` (flag yang sama), tekan `Ctrl+C` setelah siap, lalu jalankan unit lagi.
