#!/usr/bin/env bash
# setup.sh - penyiapan pertama: pastikan Python 3.8+, lalu serahkan ke scripts/first_run.py.
# Aman dijalankan dari direktori mana saja. Tidak memasang apa pun tanpa persetujuan.
set -euo pipefail

SHOW_HELP=0
CHECK=0
YES=0
for arg in "$@"; do
  case "$arg" in
    --help|-h) SHOW_HELP=1 ;;
    --check) CHECK=1 ;;
    --yes) YES=1 ;;
  esac
done

if [ "$SHOW_HELP" = 1 ]; then
  while IFS= read -r line; do printf '%s\n' "$line"; done <<'TXT'
Penggunaan: bash setup.sh [opsi]

Skrip ini hanya memastikan runtime (Python 3.8+, Node 18+), lalu memanggil konektor.
Skrip ini TIDAK memasang atau menjalankan 9Router.

  --mode direct      (default) mulai API lokal; tidak menghubungi 9Router
  --mode router      daftarkan ke 9Router yang SUDAH berjalan; gagal jika tidak ada
  --check            hanya memeriksa dan menampilkan rencana; tidak mengunduh atau menulis apa pun
  --yes              setuju memasang runtime yang tercantum; BUKAN persetujuan login akun
  --no-open          jangan buka browser; cetak AUTH_URL (untuk SSH, pakai bersama --callback-port)
  --callback-port N  port callback tetap (untuk tunnel SSH)
  --router-url URL   alamat dashboard 9Router (hanya mode router)
  --opencode         tulis provider ke konfigurasi global OpenCode
  --t3code           siapkan provider OpenCode untuk T3 Code
  --help             tampilkan bantuan ini

Opsi konektor lain (--prefix, --port, --state-dir, --login, --reuse-auth, ...) diteruskan apa adanya.
Windows: jalankan setup-windows.bat. Jangan jalankan sebagai root.
TXT
  exit 0
fi

case "$0" in
  */*) HERE=${0%/*} ;;
  *) HERE=. ;;
esac
ROOT=$(CDPATH= cd -- "$HERE" && pwd -P)

FALLBACKS=${MLAI_SETUP_PYTHON_FALLBACKS-"/Library/Frameworks/Python.framework/Versions/3.13/bin/python3:/opt/homebrew/bin/python3:/usr/local/bin/python3"}
OS_RELEASE=${MLAI_SETUP_OS_RELEASE:-/etc/os-release}
CA_BUNDLE=${MLAI_SETUP_CA_BUNDLE:-/etc/ssl/certs/ca-certificates.crt}
PKG_URL="https://www.python.org/ftp/python/3.13.17/python-3.13.17-macos11.pkg"
PKG_SHA256="3053592af66128269efab37fe7851a4894920b27c442aeec99ce4d34d17c07e3"
MAC_PY="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
TMPD=""

cleanup() {
  if [ -n "$TMPD" ]; then rm -rf "$TMPD"; fi
}
trap cleanup EXIT

die() { echo "Galat: $*" >&2; exit 1; }

python_ok() {
  [ -n "$1" ] && [ -x "$1" ] && "$1" -I -B -c 'import sys; sys.exit(sys.version_info < (3, 8))' >/dev/null 2>&1
}

find_python() {
  local cand="" found="" old_ifs="$IFS"
  found=$(command -v python3 2>/dev/null || true)
  IFS=:
  for cand in "$found" $FALLBACKS; do
    [ -n "$cand" ] || continue
    if [ "$cand" = "/usr/bin/python3" ] && [ "$(uname -s)" = "Darwin" ] && ! xcode-select -p >/dev/null 2>&1; then
      continue
    fi
    if python_ok "$cand"; then IFS="$old_ifs"; echo "$cand"; return 0; fi
  done
  IFS="$old_ifs"
  return 1
}

PY=$(find_python || true)

if [ -z "$PY" ] || { [ "$(uname -s)" = "Linux" ] && [ ! -e "$CA_BUNDLE" ]; }; then
  OS=$(uname -s)
  case "$OS" in
    Linux)
      ID=""
      if [ -r "$OS_RELEASE" ]; then
        while IFS= read -r line; do
          case "$line" in ID=*) ID=${line#ID=}; ID=${ID//\"/}; ID=${ID//\'/}; break ;; esac
        done < "$OS_RELEASE"
      fi
      PLAN="sudo apt-get update; sudo apt-get --no-remove install -y --no-install-recommends python3 ca-certificates"
      ;;
    Darwin)
      ID=macos
      PLAN="unduh $PKG_URL, verifikasi SHA-256 dan tanda tangan, lalu sudo /usr/sbin/installer -pkg ... -target /"
      ;;
    *) die "sistem $OS tidak didukung. Di Windows, pakai setup-windows.bat (native), bukan setup.sh." ;;
  esac
  echo "Python 3.8+ atau sertifikat CA sistem belum lengkap."
  if [ "$CHECK" = 1 ]; then
    echo "Rencana (tidak dijalankan pada --check): $PLAN"
    echo "Setelah itu jalankan lagi: bash setup.sh"
    exit 0
  fi
  if [ "$ID" != "ubuntu" ] && [ "$ID" != "macos" ]; then die "distribusi Linux selain Ubuntu belum didukung otomatis; pasang python3 sendiri."; fi
  if [ "$(id -u)" = 0 ]; then die "jangan jalankan sebagai root; jalankan sebagai pengguna biasa."; fi
  echo "Rencana: $PLAN"
  if [ "$YES" != 1 ]; then
    if [ ! -t 0 ]; then die "mode noninteraktif; tambahkan --yes untuk menyetujui rencana."; fi
    printf 'Lanjutkan? [y/N] '
    read -r ans || die "tidak ada jawaban; dibatalkan."
    case "$ans" in
      [yY]|[yY][aA]|[yY][eE][sS]) ;;
      *) die "dibatalkan." ;;
    esac
  fi
  if [ "$OS" = "Linux" ]; then
    command -v sudo >/dev/null 2>&1 || die "sudo tidak tersedia."
    sudo apt-get update
    sudo apt-get --no-remove install -y --no-install-recommends python3 ca-certificates
    [ -e "$CA_BUNDLE" ] || die "sertifikat CA sistem masih belum ada setelah pemasangan."
  else
    TMPD=$(mktemp -d)
    /usr/bin/curl -q --fail --location --proto '=https' --proto-redir '=https' --show-error --silent -o "$TMPD/python.pkg" "$PKG_URL"
    GOT=$(/usr/bin/shasum -a 256 "$TMPD/python.pkg")
    GOT=${GOT%% *}
    [ "$GOT" = "$PKG_SHA256" ] || die "SHA-256 installer Python tidak cocok; dibatalkan."
    /usr/sbin/pkgutil --check-signature "$TMPD/python.pkg" >/dev/null || die "tanda tangan installer Python tidak valid."
    sudo /usr/sbin/installer -pkg "$TMPD/python.pkg" -target /
    cleanup
    TMPD=""
    FALLBACKS="$MAC_PY:$FALLBACKS"
  fi
  PY=$(find_python || true)
  [ -n "$PY" ] || die "Python 3.8+ masih belum ditemukan setelah pemasangan."
fi

if [ "$CHECK" != 1 ] && [ "$(id -u)" = 0 ]; then die "jangan jalankan sebagai root; jalankan sebagai pengguna biasa."; fi
command -v tar >/dev/null 2>&1 || [ "$CHECK" = 1 ] || die "perintah tar tidak ditemukan; pasang tar lalu ulangi."

cleanup
TMPD=""
exec "$PY" -B "$ROOT/scripts/first_run.py" "$@"
