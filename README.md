# SawitNiaga — Aplikasi Order Minyak Goreng dan Sales (Python Flask + HTML)

Aplikasi web pemesanan minyak goreng dan penjualan berbasis **Python Flask**, **HTML (Jinja2 + Tailwind)**, dan **SQLite**, lengkap dengan REST API untuk terhubung langsung ke aplikasi **Flutter Android**.

## Cara Menjalankan

1. Masuk ke folder `python_flask_app`:
   ```bash
   cd python_flask_app
   ```
2. Buat virtual environment dan install dependensi:
   ```bash
   python -m venv venv
   source venv/bin/activate  # Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. Jalankan server Flask:
   ```bash
   python app.py
   ```
4. Buka browser di `http://localhost:5000`.

## Deploy ke PythonAnywhere

Proyek ini sudah dikonfigurasi untuk berjalan langsung di **PythonAnywhere** melalui `wsgi.py` dan inisialisasi database otomatis.

1. **Upload Proyek**
   - Unduh ZIP Flask dari menu **Kode Sumber**, lalu unggah & ekstrak ke `/home/<username>/python_flask_app` melalui tab **Files** atau Bash console PythonAnywhere:
     ```bash
     unzip python_flask_app.zip -d ~
     cd ~/python_flask_app
     ```
   - Tidak perlu file `.env` — database SQLite (`sawitniaga.db`), CORS, dan konfigurasi default langsung aktif otomatis.
buka bash console jika cors belum terinstall ketikkan perintah:
     ```bash
      pip install flask-cors
      ```
2. **Buat Virtual Environment & Install Dependensi**
   Di Bash console PythonAnywhere:
   ```bash
   mkvirtualenv --python=/usr/bin/python3.10 sawitniaga-env
   pip install -r ~/python_flask_app/requirements.txt
   ```
3. **Konfigurasi Web App & WSGI di PythonAnywhere**
   - Buka tab **Web** → **Add a new web app** → **Manual configuration** → pilih **Python 3.10**.
   - Pada bagian **Virtualenv**, isi: `/home/<username>/.virtualenvs/sawitniaga-env`.
   - Pada bagian **Code → Source code**, isi: `/home/<username>/python_flask_app`.
   - Klik **WSGI configuration file** (`/var/www/<username>_pythonanywhere_com_wsgi.py`) dan isi dengan:
     ```python
     import sys
     project_home = '/home/<username>/python_flask_app'
     if project_home not in sys.path:
         sys.path.insert(0, project_home)

     from wsgi import application
     ```
   - Klik **Reload `<username>.pythonanywhere.com`**.
4. **Verifikasi & Hubungkan ke Flutter Android**
   - Buka `https://<username>.pythonanywhere.com/health` untuk memastikan status `{"status": "ok"}`.
   - Di aplikasi **Flutter Android**, buka menu **Pengaturan Server** (ikon gear) dan ubah URL server menjadi `https://<username>.pythonanywhere.com`.

## Endpoint REST API untuk Flutter Android

- `GET /health` — Cek status server & koneksi database SQLite
- `GET /api/products`, `POST /api/products`, `PATCH /api/products/<id>`, `DELETE /api/products/<id>`, & `DELETE /api/products` — Kelola, edit, hapus satu, atau hapus semua produk (mendukung `buy_price` harga beli & `price` harga jual)
- `GET /api/orders?status=baru`, `POST /api/orders`, & `DELETE /api/orders` — Pantau, buat (menggunakan harga jual), & hapus semua orderan
- `PATCH /api/orders/<id>/status` — Update status (`baru`, `diproses`, `dikirim`, `selesai`, `dibatalkan`)
- `GET /api/notifications` & `PATCH /api/notifications/read-all` — Feed notifikasi order masuk & produk baru
- `GET /api/reports?period=hari_ini|minggu_ini|bulan_ini|semua` — Laporan orderan (total omzet dari harga jual; kewajiban setoran `belum_disetor` dari harga beli; laba dari harga jual dikurangi harga beli order selesai)
- `GET /api/setoran`, `POST /api/setoran`, `DELETE /api/setoran/<id>`, & `DELETE /api/setoran` — Daftar, catat, hapus, & bersihkan setoran kas/transfer
- `PATCH /api/setoran/<id>/verify` — Verifikasi setoran masuk
