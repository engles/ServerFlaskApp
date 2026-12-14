import os
import io
import sqlite3
import uuid
import pandas as pd
from datetime import datetime, timezone, timedelta
from functools import wraps
from flask import (
    Flask, render_template, request, redirect, url_for,
    jsonify, g, session, flash, send_file
)
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.environ.get("SAWITNIAGA_DB_PATH") or os.path.join(BASE_DIR, "sawitniaga.db")
os.makedirs(os.path.dirname(DB_PATH) or BASE_DIR, exist_ok=True)

app = Flask(__name__, template_folder=os.path.join(BASE_DIR, "templates"))
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY") or "sawitniaga-secret-2026"
CORS(app, resources={r"/api/*": {"origins": os.environ.get("CORS_ORIGINS") or "*"}})

INTERNAL_API_KEY = os.environ.get("SALES_APP_API_KEY") or "RAHASIA_INTEGRASI_SAWITNIAGA_2026"
SALES_API_KEY = os.environ.get("SALES_APP_API_KEY") or "RAHASIA_INTEGRASI_SAWITNIAGA_2026"
_db_initialized = False

NAMA_HARI = {
    'Monday': 'Senin',
    'Tuesday': 'Selasa',
    'Wednesday': 'Rabu',
    'Thursday': 'Kamis',
    'Friday': 'Jumat',
    'Saturday': 'Sabtu',
    'Sunday': 'Minggu'
}



@app.route("/app", methods=["GET"])
def app_check():
    user_agent = request.headers.get('User-Agent')
    user_ip = request.headers.getlist("X-Forwarded-For")
    ip_address = user_ip[0] if user_ip else request.remote_addr
    return jsonify({"status": "ok",
    "user_at": "x-api-app",
    "ip": ip_address,
    "user_agent": user_agent})

def log_app():
    conn=get_db()
    user_agent = request.headers.get('User-Agent')
    user_ip = request.headers.getlist("X-Forwarded-For")
    ip_address = user_ip[0] if user_ip else request.remote_addr
    user="x-api-app"
    conn.execute('''
    INSERT INTO login_history (username, user_agent, ip_address)
    VALUES (?, ?, ?)
    ''', (user, user_agent, ip_address))
    conn.commit()


# ==================== DATABASE CONNECTION ====================

def _connect_sqlite():
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def get_db():
    if "db" not in g:
        g.db = _connect_sqlite()
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


# ==================== DATABASE INITIALIZATION ====================

def init_db():
    global _db_initialized
    db = _connect_sqlite()
    db.execute("PRAGMA journal_mode = WAL")
    cur = db.cursor()

    # 1. Tabel-tabel Aplikasi Web Order (SawitNiaga)
    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            variant TEXT NOT NULL,
            liters REAL NOT NULL,
            buy_price INTEGER NOT NULL DEFAULT 0,
            price INTEGER NOT NULL,
            stock INTEGER NOT NULL DEFAULT 100,
            category TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_code TEXT UNIQUE NOT NULL,
            customer_name TEXT NOT NULL,
            store_name TEXT DEFAULT '',
            phone TEXT NOT NULL,
            address TEXT NOT NULL,
            payment_method TEXT NOT NULL,
            notes TEXT DEFAULT '',
            total_liters REAL NOT NULL,
            total_amount INTEGER NOT NULL,
            total_buy_amount INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'baru',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            product_name TEXT NOT NULL,
            qty INTEGER NOT NULL,
            unit_price INTEGER NOT NULL,
            unit_buy_price INTEGER NOT NULL DEFAULT 0,
            liters_per_unit REAL NOT NULL,
            subtotal INTEGER NOT NULL,
            buy_subtotal INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (order_id) REFERENCES orders(id)
        );

        CREATE TABLE IF NOT EXISTS setoran (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            deposit_code TEXT UNIQUE NOT NULL,
            deposit_date TEXT NOT NULL,
            amount INTEGER NOT NULL,
            method TEXT NOT NULL,
            depositor_name TEXT NOT NULL,
            reference_no TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'menunggu',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            notif_type TEXT NOT NULL DEFAULT 'order_baru',
            ref_code TEXT DEFAULT '',
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        """
    )

    # 2. Tabel-tabel Aplikasi Penjualan & Stok (Dipertahankan)
    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username VARCHAR(50) UNIQUE NOT NULL,
            password VARCHAR(255) NOT NULL,
            role VARCHAR(20) NOT NULL DEFAULT 'user'
        );

        CREATE TABLE IF NOT EXISTS login_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username VARCHAR(50) NOT NULL,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            user_agent TEXT,
            ip_address VARCHAR(45)
        );

        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kode_barang VARCHAR(50) UNIQUE NOT NULL,
            nama_barang VARCHAR(100) NOT NULL,
            harga_jual_standard INTEGER NOT NULL DEFAULT 0,
            fee_per_unit INTEGER NOT NULL DEFAULT 0,
            stok INTEGER NOT NULL DEFAULT 0,
            min_stok INTEGER NOT NULL DEFAULT 5
        );

        CREATE TABLE IF NOT EXISTS settings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            harga_jual_standard INTEGER NOT NULL,
            fee_per_unit INTEGER NOT NULL,
            show_harga_lap INTEGER DEFAULT 1,
            show_total_lap INTEGER DEFAULT 1,
            show_selisih INTEGER DEFAULT 1,
            show_fee_net INTEGER DEFAULT 1,
            rep_show_harga_lap INTEGER DEFAULT 1,
            rep_show_total_lap INTEGER DEFAULT 1,
            rep_show_selisih INTEGER DEFAULT 1,
            rep_show_fee_net INTEGER DEFAULT 1,
            rep_show_grand_lap INTEGER DEFAULT 1,
            rep_show_grand_fee_net INTEGER DEFAULT 1,
            rep_show_grand_fee_base INTEGER DEFAULT 1,
            show_weekly_detail INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS sales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            no_trx VARCHAR(50),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            hari VARCHAR(20) NOT NULL,
            tanggal DATE NOT NULL,
            nama_toko VARCHAR(100) NOT NULL,
            item_id INTEGER,
            kode_barang VARCHAR(50),
            nama_barang VARCHAR(100),
            harga_jual_standard INTEGER NOT NULL,
            harga_jual_lapangan INTEGER NOT NULL,
            qty INTEGER NOT NULL,
            harga_lapangan INTEGER NOT NULL,
            harga_jual_total INTEGER NOT NULL,
            selisih INTEGER NOT NULL,
            fee_base INTEGER NOT NULL,
            fee_net INTEGER NOT NULL,
            user_at VARCHAR(50)
        );

        CREATE TABLE IF NOT EXISTS stock_in_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id INTEGER NOT NULL,
            kode_barang VARCHAR(50),
            nama_barang VARCHAR(100),
            jumlah_masuk INTEGER NOT NULL,
            tanggal_masuk TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            user_at VARCHAR(50),
            keterangan TEXT,
            FOREIGN KEY (item_id) REFERENCES items (id)
        );
        """
    )

    # Safe Column Migrations
    migrations = [
        "ALTER TABLE products ADD COLUMN buy_price INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE orders ADD COLUMN total_buy_amount INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE order_items ADD COLUMN unit_buy_price INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE order_items ADD COLUMN buy_subtotal INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE items ADD COLUMN stok INTEGER DEFAULT 0",
        "ALTER TABLE items ADD COLUMN min_stok INTEGER DEFAULT 5",
        "ALTER TABLE sales ADD COLUMN item_id INTEGER",
        "ALTER TABLE sales ADD COLUMN kode_barang VARCHAR(50)",
        "ALTER TABLE sales ADD COLUMN nama_barang VARCHAR(100)",
        "ALTER TABLE sales ADD COLUMN user_at VARCHAR(50)",
        "ALTER TABLE sales ADD COLUMN no_trx VARCHAR(50)",
    ]
    for alter_sql in migrations:
        try:
            cur.execute(alter_sql)
        except sqlite3.OperationalError:
            pass

    # Seed Default Users
    if cur.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 0:
        cur.execute('INSERT INTO users (username, password, role) VALUES (?, ?, ?)',
                    ('admin', generate_password_hash('admin123'), 'admin'))
        cur.execute('INSERT INTO users (username, password, role) VALUES (?, ?, ?)',
                    ('user', generate_password_hash('user123'), 'user'))

    # Seed Default Settings
    if cur.execute('SELECT COUNT(*) FROM settings').fetchone()[0] == 0:
        cur.execute('''
            INSERT INTO settings (
                harga_jual_standard, fee_per_unit,
                show_harga_lap, show_total_lap, show_selisih, show_fee_net,
                rep_show_harga_lap, rep_show_total_lap, rep_show_selisih, rep_show_fee_net,
                rep_show_grand_lap, rep_show_grand_fee_net, rep_show_grand_fee_base, show_weekly_detail
            ) VALUES (228000, 25000, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1)
        ''')

    # Seed Default Products & Sinkronkan langsung ke Master Barang (items)
    if cur.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
        seed_products = [
            ("MG-1L-PCH", "Minyak Goreng Sawit Refill", "Pouch 1 Liter", 1.0, 14500, 16500, 320, "Eceran"),
            ("MG-2L-BTL", "Minyak Goreng Keluarga", "Botol 2 Liter", 2.0, 28500, 32500, 240, "Eceran"),
            ("MG-5L-JRG", "Minyak Goreng Usaha", "Jerigen 5 Liter", 5.0, 71000, 79000, 150, "UMKM"),
            ("MG-18L-JRG", "Minyak Goreng Industri", "Jerigen 18 Liter", 18.0, 248000, 275000, 85, "Grosir"),
            ("MG-12L-KTN", "Karton Hemat Warung (12 x 1L)", "1 Karton (12 Liter)", 12.0, 172000, 192000, 90, "Grosir"),
            ("MG-12B-KTN", "Karton Keluarga (6 x 2L)", "1 Karton (12 Liter)", 12.0, 169000, 189000, 75, "Grosir"),
        ]
        cur.executemany(
            "INSERT INTO products (sku, name, variant, liters, buy_price, price, stock, category) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            seed_products,
        )

    # Pastikan semua data products dan items saling tersinkron sejak awal
    sync_all_products_and_items(db)

    db.commit()
    db.close()
    _db_initialized = True


@app.before_request
def ensure_db_ready():
    if not _db_initialized:
        init_db()


def format_rupiah(value):
    return f"Rp {value:,.0f}".replace(",", ".")


app.jinja_env.filters["rupiah"] = format_rupiah


# ==================== FUNGSI SINKRONISASI INTERNAL ====================

def sync_item_to_product(db, item_row):
    """Sinkronisasi 1 baris dari Master Barang (items) -> tabel products."""
    sku = str(item_row["kode_barang"]).strip().upper()
    name = str(item_row["nama_barang"]).strip()
    price = int(item_row["harga_jual_standard"])
    fee = int(item_row["fee_per_unit"])
    buy_price = max(1, price - fee) if (price - fee) > 0 else max(1, price)
    stock = max(0, int(item_row["stok"]))

    existing = db.execute("SELECT id FROM products WHERE sku = ?", (sku,)).fetchone()
    if existing:
        db.execute(
            "UPDATE products SET name = ?, buy_price = ?, price = ?, stock = ? WHERE sku = ?",
            (name, buy_price, price, stock, sku),
        )
    else:
        db.execute(
            """
            INSERT INTO products (sku, name, variant, liters, buy_price, price, stock, category)
            VALUES (?, ?, 'Standar', 1.0, ?, ?, ?, 'Umum')
            """,
            (sku, name, buy_price, price, stock),
        )


def sync_product_to_item(db, prod_row):
    """Sinkronisasi 1 baris dari tabel products -> Master Barang (items)."""
    sku = str(prod_row["sku"]).strip().upper()
    name = str(prod_row["name"]).strip()
    price = int(prod_row["price"])
    buy_price = int(prod_row["buy_price"] or 0)
    fee = max(0, price - buy_price) if buy_price > 0 else 0
    stock = max(0, int(prod_row["stock"]))

    existing = db.execute("SELECT id FROM items WHERE kode_barang = ?", (sku,)).fetchone()
    if existing:
        db.execute(
            """
            UPDATE items
            SET nama_barang = ?, harga_jual_standard = ?, fee_per_unit = ?, stok = ?
            WHERE kode_barang = ?
            """,
            (name, price, fee, stock, sku),
        )
    else:
        db.execute(
            """
            INSERT INTO items (kode_barang, nama_barang, harga_jual_standard, fee_per_unit, stok, min_stok)
            VALUES (?, ?, ?, ?, ?, 5)
            """,
            (sku, name, price, fee, stock),
        )


def sync_all_products_and_items(db):
    """Sinkronisasi dua arah antara tabel products dan items."""
    products = db.execute("SELECT * FROM products").fetchall()
    for p in products:
        sync_product_to_item(db, p)

    items = db.execute("SELECT * FROM items").fetchall()
    for it in items:
        sync_item_to_product(db, it)


def record_sale_from_completed_order(db, order_id):
    """
    Otomatis mencatat ke tabel `sales` ketika status order menjadi 'selesai'.
    Kode barang di transaksi mengambil dari SKU pada order (via tabel products).
    """
    order = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if not order or str(order["status"]).lower() != "selesai":
        return False

    order_code = order["order_code"]
    # Cek idempotensi agar order yang sama tidak tercatat 2 kali
    already_recorded = db.execute("SELECT id FROM sales WHERE no_trx = ?", (order_code,)).fetchone()
    if already_recorded:
        return False

    items_rows = db.execute(
        """
        SELECT oi.*, COALESCE(p.sku, '') AS sku
        FROM order_items oi
        LEFT JOIN products p ON oi.product_id = p.id
        WHERE oi.order_id = ?
        """,
        (order_id,),
    ).fetchall()

    if not items_rows:
        return False

    try:
        dt = datetime.fromisoformat(order["created_at"])
    except ValueError:
        dt = datetime.now()

    tanggal = dt.strftime('%Y-%m-%d')
    hari = NAMA_HARI[dt.strftime('%A')]
    store_name = (order["store_name"] or order["customer_name"] or "Pelanggan Web Order").strip()
    setting = db.execute("SELECT * FROM settings ORDER BY id DESC LIMIT 1").fetchone()

    for item in items_rows:
        sku = str(item["sku"]).strip().upper()
        product_name = str(item["product_name"]).strip()
        qty = int(item["qty"])
        harga_jual_lapangan = int(item["unit_price"])
        unit_buy_price = int(item["unit_buy_price"] or 0)

        if qty <= 0:
            continue

        # Cari di Master Barang berdasarkan kode_barang (SKU)
        master_item = None
        if sku:
            master_item = db.execute("SELECT * FROM items WHERE kode_barang = ?", (sku,)).fetchone()
        if not master_item:
            master_item = db.execute("SELECT * FROM items WHERE nama_barang = ?", (product_name,)).fetchone()

        if master_item:
            item_id = master_item["id"]
            kode_barang = master_item["kode_barang"]
            nama_barang = master_item["nama_barang"]
            harga_jual_standard = master_item["harga_jual_standard"]
            fee_per_unit = master_item["fee_per_unit"]

            # Sinkronkan stok master barang dengan stok produk saat ini
            prod_now = db.execute("SELECT stock FROM products WHERE sku = ?", (kode_barang,)).fetchone()
            if prod_now:
                db.execute("UPDATE items SET stok = ? WHERE id = ?", (prod_now["stock"], item_id))
            else:
                db.execute("UPDATE items SET stok = MAX(0, stok - ?) WHERE id = ?", (qty, item_id))
        else:
            item_id = None
            kode_barang = sku
            nama_barang = product_name
            harga_jual_standard = unit_buy_price if unit_buy_price > 0 else setting["harga_jual_standard"]
            fee_per_unit = setting["fee_per_unit"]

        harga_lapangan = harga_jual_lapangan * qty
        harga_jual_total = harga_jual_standard * qty
        selisih = harga_lapangan - harga_jual_total
        fee_base = fee_per_unit * qty
        fee_net = fee_base + selisih

        db.execute(
            """
            INSERT INTO sales (
                no_trx, hari, tanggal, nama_toko, item_id, kode_barang, nama_barang,
                harga_jual_standard, harga_jual_lapangan, qty,
                harga_lapangan, harga_jual_total, selisih, fee_base, fee_net, user_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order_code, hari, tanggal, store_name, item_id, kode_barang, nama_barang,
                harga_jual_standard, harga_jual_lapangan, qty,
                harga_lapangan, harga_jual_total, selisih, fee_base, fee_net, "sales-0"
            ),
        )

    return True


def serialize_order(db, row):
    items = db.execute(
        """
        SELECT oi.id, oi.product_id, COALESCE(p.sku, '') as sku, oi.product_name,
               oi.qty, oi.unit_price, oi.unit_buy_price, oi.liters_per_unit,
               oi.subtotal, oi.buy_subtotal
        FROM order_items oi
        LEFT JOIN products p ON oi.product_id = p.id
        WHERE oi.order_id = ?
        """,
        (row["id"],),
    ).fetchall()
    return {
        "id": row["id"],
        "order_code": row["order_code"],
        "customer_name": row["customer_name"],
        "store_name": row["store_name"],
        "phone": row["phone"],
        "address": row["address"],
        "payment_method": row["payment_method"],
        "notes": row["notes"],
        "total_liters": row["total_liters"],
        "total_amount": row["total_amount"],
        "total_buy_amount": row["total_buy_amount"],
        "status": row["status"],
        "created_at": row["created_at"],
        "items": [dict(i) for i in items],
    }


# ==================== DECORATOR PROTEKSI (APLIKASI PENJUALAN) ====================

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'logged_in' not in session:
            flash('Silakan login terlebih dahulu!', 'warning')
            return redirect(url_for('sales_login'))
        return f(*args, **kwargs)
    return decorated_function


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('role') != 'admin':
            flash('Akses ditolak! Halaman ini hanya untuk Admin.', 'danger')
            return redirect(url_for('sales_index'))
        return f(*args, **kwargs)
    return decorated_function


# ==============================================================================
# BAGIAN 1: DASHBOARD UTAMA -> WEB ORDER MINYAK GORENG (ROOT '/')
# ==============================================================================

@app.route("/", methods=["GET"])
def index():
    db = get_db()
    products = db.execute("SELECT * FROM products where stock>0 ORDER BY liters ASC").fetchall()
    return render_template("index.html", products=products, error=None)


@app.route("/order", methods=["POST"])
def submit_order_html():
    db = get_db()
    customer_name = request.form.get("customer_name", "").strip()
    store_name = request.form.get("store_name", "").strip()
    phone = request.form.get("phone", "").strip()
    address = request.form.get("address", "").strip()
    payment_method = request.form.get("payment_method", "COD").strip()
    notes = request.form.get("notes", "").strip()

    products = db.execute("SELECT * FROM products ORDER BY liters ASC").fetchall()
    selected_items = []
    total_amount = 0
    total_buy_amount = 0
    total_liters = 0.0

    for p in products:
        qty_raw = request.form.get(f"qty_{p['id']}", "0").strip()
        try:
            qty = int(qty_raw) if qty_raw else 0
        except ValueError:
            qty = 0
        if qty > 0:
            subtotal = qty * p["price"]
            buy_price = p["buy_price"] if p["buy_price"] > 0 else p["price"]
            buy_subtotal = qty * buy_price
            total_amount += subtotal
            total_buy_amount += buy_subtotal
            total_liters += qty * p["liters"]
            selected_items.append((p, qty, subtotal, buy_price, buy_subtotal))

    if not customer_name or not phone or not address or len(selected_items) == 0:
        return render_template(
            "index.html",
            products=products,
            error="Lengkapi nama, nomor HP, alamat pengiriman, dan pilih minimal 1 produk minyak goreng.",
        ), 400

    order_code = f"ORD-{datetime.now().strftime('%y%m%d')}-{uuid.uuid4().hex[:4].upper()}"
    created_at = datetime.now().isoformat()

    cur = db.cursor()
    cur.execute(
        """
        INSERT INTO orders (order_code, customer_name, store_name, phone, address, payment_method, notes, total_liters, total_amount, total_buy_amount, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'baru', ?)
        """,
        (order_code, customer_name, store_name, phone, address, payment_method, notes, total_liters, total_amount, total_buy_amount, created_at),
    )
    order_id = cur.lastrowid

    for p, qty, subtotal, buy_price, buy_subtotal in selected_items:
        cur.execute(
            """
            INSERT INTO order_items (order_id, product_id, product_name, qty, unit_price, unit_buy_price, liters_per_unit, subtotal, buy_subtotal)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (order_id, p["id"], f"{p['name']} ({p['variant']})", qty, p["price"], buy_price, p["liters"], subtotal, buy_subtotal),
        )
        cur.execute("UPDATE products SET stock = MAX(0, stock - ?) WHERE id = ?", (qty, p["id"]))
        # Sinkronkan pengurangan stok ke Master Barang (items)
        cur.execute("UPDATE items SET stok = MAX(0, stok - ?) WHERE kode_barang = ?", (qty, p["sku"]))

    cur.execute(
        """
        INSERT INTO notifications (title, message, notif_type, ref_code, is_read, created_at)
        VALUES (?, ?, 'order_baru', ?, 0, ?)
        """,
        (
            f"Order Baru {order_code}",
            f"{customer_name} memesan {total_liters} Liter ({format_rupiah(total_amount)})",
            order_code,
            created_at,
        ),
    )

    db.commit()
    return redirect(url_for("order_success", order_code=order_code))


@app.route("/sukses/<order_code>", methods=["GET"])
def order_success(order_code):
    db = get_db()
    row = db.execute("SELECT * FROM orders WHERE order_code = ?", (order_code,)).fetchone()
    if not row:
        return redirect(url_for("index"))
    order = serialize_order(db, row)
    return render_template("order_success.html", order=order)


@app.route("/lacak", methods=["GET"])
def track_order():
    code = request.args.get("kode", "").strip().upper()
    order = None
    if code:
        db = get_db()
        row = db.execute("SELECT * FROM orders WHERE order_code = ?", (code,)).fetchone()
        if row:
            order = serialize_order(db, row)
    return render_template("track.html", code=code, order=order)


# ==================== REST API (FLUTTER & WEB ORDER) ====================

@app.route("/api/products", methods=["GET", "POST"])
def api_products():
    db = get_db()
    if request.method == "GET":
        rows = db.execute("SELECT * FROM products where stock > 0 ORDER BY liters ASC, id DESC").fetchall()
        return jsonify([dict(r) for r in rows])

    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    variant = str(data.get("variant", "")).strip()
    category = str(data.get("category", "Eceran")).strip() or "Eceran"
    try:
        liters = float(data.get("liters", 0))
        price = int(data.get("price", 0))
        raw_buy = data.get("buy_price")
        buy_price = int(raw_buy) if raw_buy is not None and str(raw_buy).strip() != "" else price
        stock = int(data.get("stock", 50))
    except (ValueError, TypeError):
        return jsonify({"error": "Format liter, harga beli, harga jual, atau stok tidak valid"}), 400

    sku = str(data.get("sku", "")).strip().upper() or f"MG-{uuid.uuid4().hex[:6].upper()}"
    if not name or not variant or liters <= 0 or price <= 0 or buy_price <= 0:
        return jsonify({"error": "Nama produk, varian, liter (>0), harga beli (>0), dan harga jual (>0) wajib diisi"}), 400

    cur = db.cursor()
    cur.execute(
        """
        INSERT INTO products (sku, name, variant, liters, buy_price, price, stock, category)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (sku, name, variant, liters, buy_price, price, max(0, stock), category),
    )
    new_prod = db.execute("SELECT * FROM products WHERE id = ?", (cur.lastrowid,)).fetchone()
    # Auto-sinkron ke Master Barang (items)
    sync_product_to_item(db, new_prod)

    cur.execute(
        """
        INSERT INTO notifications (title, message, notif_type, ref_code, is_read, created_at)
        VALUES (?, ?, 'produk_baru', ?, 0, ?)
        """,
        (
            f"Produk Ditambahkan: {name}",
            f"{variant} ({liters}L) tersedia di form order dengan harga jual {format_rupiah(price)}",
            sku,
            datetime.now().isoformat(),
        ),
    )
    db.commit()
    return jsonify(dict(new_prod)), 201


@app.route("/api/products", methods=["DELETE"])
def api_delete_all_products():
    db = get_db()
    db.execute("DELETE FROM products")
    db.commit()
    return jsonify({"ok": True, "message": "Semua produk berhasil dihapus"})


@app.route("/api/products/<int:product_id>", methods=["PATCH", "PUT", "DELETE"])
def api_product_detail(product_id):
    db = get_db()
    row = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if not row:
        return jsonify({"error": "Produk tidak ditemukan"}), 404

    if request.method == "DELETE":
        db.execute("DELETE FROM products WHERE id = ?", (product_id,))
        db.commit()
        return jsonify({"ok": True})

    data = request.get_json(silent=True) or {}
    name = str(data.get("name", row["name"])).strip()
    variant = str(data.get("variant", row["variant"])).strip()
    category = str(data.get("category", row["category"])).strip() or row["category"]
    sku = str(data.get("sku", row["sku"])).strip().upper() or row["sku"]
    try:
        liters = float(data.get("liters", row["liters"]))
        price = int(data.get("price", row["price"]))
        buy_price = int(data.get("buy_price", row["buy_price"] or row["price"]))
        stock = int(data.get("stock", row["stock"]))
    except (ValueError, TypeError):
        return jsonify({"error": "Format liter, harga beli, harga jual, atau stok tidak valid"}), 400

    if not name or not variant or liters <= 0 or price <= 0 or buy_price <= 0:
        return jsonify({"error": "Nama produk, varian, liter (>0), harga beli (>0), dan harga jual (>0) wajib diisi"}), 400

    db.execute(
        """
        UPDATE products
        SET sku = ?, name = ?, variant = ?, liters = ?, buy_price = ?, price = ?, stock = ?, category = ?
        WHERE id = ?
        """,
        (sku, name, variant, liters, buy_price, price, max(0, stock), category, product_id),
    )
    updated = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    # Auto-sinkron ke Master Barang (items)
    sync_product_to_item(db, updated)
    db.commit()
    return jsonify(dict(updated))


@app.route("/api/orders", methods=["GET", "POST", "DELETE"])
def api_orders():
    db = get_db()
    if request.method == "GET":
        status = request.args.get("status", "semua").lower()
        if status and status != "semua":
            rows = db.execute("SELECT * FROM orders WHERE status = ? ORDER BY id DESC", (status,)).fetchall()
        else:
            rows = db.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
        return jsonify([serialize_order(db, r) for r in rows])

    if request.method == "DELETE":
        db.execute("DELETE FROM order_items")
        db.execute("DELETE FROM orders")
        db.execute("DELETE FROM notifications WHERE notif_type = 'order_baru'")
        db.commit()
        return jsonify({"ok": True, "message": "Semua order berhasil dihapus"})

    data = request.get_json(silent=True) or {}
    customer_name = str(data.get("customer_name", "")).strip()
    store_name = str(data.get("store_name", "")).strip()
    phone = str(data.get("phone", "")).strip()
    address = str(data.get("address", "")).strip()
    payment_method = str(data.get("payment_method", "COD")).strip()
    notes = str(data.get("notes", "")).strip()
    items_input = data.get("items", [])

    if not customer_name or not phone or not address or not items_input:
        return jsonify({"error": "Data pemesan dan item order wajib diisi"}), 400

    total_amount = 0
    total_buy_amount = 0
    total_liters = 0.0
    resolved_items = []

    for item in items_input:
        pid = item.get("product_id")
        qty = int(item.get("qty", 0))
        if qty <= 0:
            continue
        p = db.execute("SELECT * FROM products WHERE id = ?", (pid,)).fetchone()
        if not p:
            continue
        subtotal = qty * p["price"]
        buy_price = p["buy_price"] if p["buy_price"] > 0 else p["price"]
        buy_subtotal = qty * buy_price
        total_amount += subtotal
        total_buy_amount += buy_subtotal
        total_liters += qty * p["liters"]
        resolved_items.append((p, qty, subtotal, buy_price, buy_subtotal))

    if not resolved_items:
        return jsonify({"error": "Minimal pilih 1 produk dengan jumlah > 0"}), 400

    order_code = f"ORD-{datetime.now().strftime('%y%m%d')}-{uuid.uuid4().hex[:4].upper()}"
    created_at = datetime.now().isoformat()

    cur = db.cursor()
    cur.execute(
        """
        INSERT INTO orders (order_code, customer_name, store_name, phone, address, payment_method, notes, total_liters, total_amount, total_buy_amount, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'baru', ?)
        """,
        (order_code, customer_name, store_name, phone, address, payment_method, notes, total_liters, total_amount, total_buy_amount, created_at),
    )
    order_id = cur.lastrowid

    for p, qty, subtotal, buy_price, buy_subtotal in resolved_items:
        cur.execute(
            """
            INSERT INTO order_items (order_id, product_id, product_name, qty, unit_price, unit_buy_price, liters_per_unit, subtotal, buy_subtotal)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (order_id, p["id"], f"{p['name']} ({p['variant']})", qty, p["price"], buy_price, p["liters"], subtotal, buy_subtotal),
        )
        cur.execute("UPDATE products SET stock = MAX(0, stock - ?) WHERE id = ?", (qty, p["id"]))
        cur.execute("UPDATE items SET stok = MAX(0, stok - ?) WHERE kode_barang = ?", (qty, p["sku"]))

    cur.execute(
        """
        INSERT INTO notifications (title, message, notif_type, ref_code, is_read, created_at)
        VALUES (?, ?, 'order_baru', ?, 0, ?)
        """,
        (
            f"Order Baru {order_code}",
            f"{customer_name} memesan {total_liters} Liter ({format_rupiah(total_amount)})",
            order_code,
            created_at,
        ),
    )

    db.commit()
    row = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    return jsonify(serialize_order(db, row)), 201


@app.route("/api/orders/<int:order_id>", methods=["DELETE"])
def api_delete_order(order_id):
    db = get_db()
    row = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if not row:
        return jsonify({"error": "Order tidak ditemukan"}), 404

    restore_stock = request.args.get("restore_stock", "false").lower() in ("1", "true", "yes")
    if restore_stock and row["status"] != "dibatalkan":
        items = db.execute(
            """
            SELECT oi.product_id, oi.qty, COALESCE(p.sku, '') as sku
            FROM order_items oi
            LEFT JOIN products p ON oi.product_id = p.id
            WHERE oi.order_id = ?
            """,
            (order_id,),
        ).fetchall()
        for item in items:
            db.execute("UPDATE products SET stock = stock + ? WHERE id = ?", (item["qty"], item["product_id"]))
            if item["sku"]:
                db.execute("UPDATE items SET stok = stok + ? WHERE kode_barang = ?", (item["qty"], item["sku"]))

    db.execute("DELETE FROM order_items WHERE order_id = ?", (order_id,))
    db.execute("DELETE FROM notifications WHERE notif_type = 'order_baru' AND ref_code = ?", (row["order_code"],))
    db.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    db.commit()

    return jsonify({
        "ok": True,
        "message": f"Order {row['order_code']} berhasil dihapus",
        "deleted_id": order_id,
        "stock_restored": restore_stock and row["status"] != "dibatalkan",
    }), 200


@app.route("/api/orders/<int:order_id>/status", methods=["PATCH", "PUT"])
def api_update_order_status(order_id):
    db = get_db()
    data = request.get_json(silent=True) or {}
    new_status = str(data.get("status", "")).lower().strip()
    allowed = {"baru", "diproses", "dikirim", "selesai", "dibatalkan"}
    if new_status not in allowed:
        return jsonify({"error": "Status tidak valid"}), 400

    row = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if not row:
        return jsonify({"error": "Order tidak ditemukan"}), 404

    db.execute("UPDATE orders SET status = ? WHERE id = ?", (new_status, order_id))

    # Otomatis masuk ke tabel transaksi (sales) jika status order menjadi 'selesai'
    if new_status == "selesai":
        record_sale_from_completed_order(db, order_id)

    db.commit()
    updated = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    return jsonify(serialize_order(db, updated))


@app.route("/api/reports", methods=["GET"])
def api_reports():
    db = get_db()
    period = request.args.get("period", "semua").lower()
    now = datetime.now()

    all_orders = db.execute("SELECT * FROM orders WHERE status != 'dibatalkan' ORDER BY created_at DESC").fetchall()
    filtered = []
    for o in all_orders:
        dt = datetime.fromisoformat(o["created_at"])
        if period == "hari_ini" and dt.date() != now.date():
            continue
        elif period == "minggu_ini" and (now - dt).days > 7:
            continue
        elif period == "bulan_ini" and (dt.year != now.year or dt.month != now.month):
            continue
        filtered.append(o)

    total_orders = len(filtered)
    total_revenue = sum(o["total_amount"] for o in filtered)
    total_buy_amount = sum(o["total_buy_amount"] for o in filtered)
    total_liters = sum(o["total_liters"] for o in filtered)
    completed_revenue = sum(o["total_amount"] for o in filtered if o["status"] == "selesai")
    completed_buy_amount = sum(o["total_buy_amount"] for o in filtered if o["status"] == "selesai")
    completed_profit = completed_revenue - completed_buy_amount

    by_payment = {}
    for o in filtered:
        pm = o["payment_method"]
        by_payment[pm] = by_payment.get(pm, 0) + o["total_amount"]

    setoran_rows = db.execute("SELECT * FROM setoran").fetchall()
    total_setoran_verified = sum(s["amount"] for s in setoran_rows if s["status"] == "terverifikasi")
    total_setoran_pending = sum(s["amount"] for s in setoran_rows if s["status"] == "menunggu")

    all_completed_buy = sum(o["total_buy_amount"] for o in all_orders if o["status"] == "selesai")
    belum_disetor = max(0, all_completed_buy - (total_setoran_verified + total_setoran_pending))

    return jsonify(
        {
            "period": period,
            "total_orders": total_orders,
            "total_revenue": total_revenue,
            "total_buy_amount": total_buy_amount,
            "total_liters": round(total_liters, 2),
            "completed_revenue": completed_revenue,
            "completed_buy_amount": completed_buy_amount,
            "completed_profit": completed_profit,
            "belum_disetor": belum_disetor,
            "total_setoran_verified": total_setoran_verified,
            "total_setoran_pending": total_setoran_pending,
            "payment_breakdown": [{"method": k, "amount": v} for k, v in by_payment.items()],
        }
    )


@app.route("/api/setoran", methods=["GET", "POST", "DELETE"])
def api_setoran():
    db = get_db()
    if request.method == "GET":
        rows = db.execute("SELECT * FROM setoran ORDER BY id DESC").fetchall()
        return jsonify([dict(r) for r in rows])

    if request.method == "DELETE":
        db.execute("DELETE FROM setoran")
        db.commit()
        return jsonify({"ok": True, "message": "Semua data setoran berhasil dibersihkan"})

    data = request.get_json(silent=True) or {}
    amount = int(data.get("amount", 0))
    method = str(data.get("method", "Tunai")).strip()
    depositor_name = str(data.get("depositor_name", "")).strip()
    deposit_date = str(data.get("deposit_date", datetime.now().strftime("%Y-%m-%d"))).strip()
    reference_no = str(data.get("reference_no", "")).strip()
    notes = str(data.get("notes", "")).strip()

    if amount <= 0 or not depositor_name:
        return jsonify({"error": "Nominal setoran dan nama penyetor wajib diisi"}), 400

    deposit_code = f"STR-{datetime.now().strftime('%y%m%d')}-{uuid.uuid4().hex[:4].upper()}"
    created_at = datetime.now().isoformat()

    cur = db.cursor()
    cur.execute(
        """
        INSERT INTO setoran (deposit_code, deposit_date, amount, method, depositor_name, reference_no, notes, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'menunggu', ?)
        """,
        (deposit_code, deposit_date, amount, method, depositor_name, reference_no, notes, created_at),
    )
    db.commit()
    row = db.execute("SELECT * FROM setoran WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify(dict(row)), 201


@app.route("/api/setoran/<int:setoran_id>", methods=["DELETE"])
def api_delete_setoran(setoran_id):
    db = get_db()
    row = db.execute("SELECT * FROM setoran WHERE id = ?", (setoran_id,)).fetchone()
    if not row:
        return jsonify({"error": "Setoran tidak ditemukan"}), 404
    db.execute("DELETE FROM setoran WHERE id = ?", (setoran_id,))
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/setoran/<int:setoran_id>/verify", methods=["PATCH"])
def api_verify_setoran(setoran_id):
    db = get_db()
    row = db.execute("SELECT * FROM setoran WHERE id = ?", (setoran_id,)).fetchone()
    if not row:
        return jsonify({"error": "Setoran tidak ditemukan"}), 404
    db.execute("UPDATE setoran SET status = 'terverifikasi' WHERE id = ?", (setoran_id,))
    db.commit()
    updated = db.execute("SELECT * FROM setoran WHERE id = ?", (setoran_id,)).fetchone()
    return jsonify(dict(updated))


@app.route("/api/notifications", methods=["GET"])
def api_notifications():
    db = get_db()
    rows = db.execute("SELECT * FROM notifications ORDER BY id DESC LIMIT 50").fetchall()
    return jsonify([
        {
            "id": r["id"],
            "title": r["title"],
            "message": r["message"],
            "type": r["notif_type"],
            "ref_code": r["ref_code"],
            "is_read": bool(r["is_read"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ])


@app.route("/api/notifications/read-all", methods=["PATCH"])
def api_notifications_read_all():
    db = get_db()
    db.execute("UPDATE notifications SET is_read = 1 WHERE is_read = 0")
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/notifications/<int:notif_id>/read", methods=["PATCH"])
def api_notifications_read_one(notif_id):
    db = get_db()
    db.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (notif_id,))
    db.commit()
    return jsonify({"ok": True})


@app.route("/health", methods=["GET"])
def health_check():
    return jsonify({"status": "ok", "service": "sawitniaga-unified-flask", "db": os.path.basename(DB_PATH)})


@app.route("/api/products/sync", methods=["POST"])
def api_sync_products():
    api_key = request.headers.get("X-API-KEY")
    if api_key != INTERNAL_API_KEY:
        return jsonify({"error": "Unauthorized: API Key tidak valid"}), 401

    db = get_db()
    sync_all_products_and_items(db)
    db.commit()
    return jsonify({"status": "success", "message": "Sinkronisasi products & master barang berhasil."}), 200

# ==================== API ADD SALE (TANPA LOGIN) ====================

@app.route('/api/sales/add', methods=['POST'])
def api_add_sale():
    """
    Endpoint API tambah transaksi penjualan tanpa login.
    Mendukung harga lapangan per item:
      - `harga_jual_lapangan` (harga satuan lapangan per item) ATAU
      - `harga_lapangan_total` (total lapangan per item -> dibagi qty)
    """
    # Opsional: aktifkan validasi API key hanya jika env SALES_API_KEY diisi
    required_key = (os.environ.get("SALES_API_KEY") or "").strip()
    if required_key:
        provided_key = (request.headers.get("X-API-KEY") or "").strip()
        if provided_key != required_key:
            return jsonify({"status": "error", "message": "Unauthorized: API Key tidak valid"}), 401

    data = request.get_json(silent=True) or {}
    nama_toko = str(
        data.get("nama_toko") or data.get("store_name") or data.get("customer_name") or ""
    ).strip()
    tanggal_input = str(data.get("tanggal") or "").strip()
    user_at = str(data.get("user_at") or "Sales-0").strip() or "Sales-0"
    raw_items = data.get("items") or []

    if not nama_toko:
        return jsonify({"status": "error", "message": "nama_toko wajib diisi"}), 400
    if not isinstance(raw_items, list) or len(raw_items) == 0:
        return jsonify({"status": "error", "message": "items wajib diisi berupa list dan minimal 1 item"}), 400

    conn = get_db()
    cursor = conn.cursor()

    utc_plus_7 = timezone(timedelta(hours=7))
    #now_dt = datetime.now(utc_plus_7)
    now_dt = datetime.now()

    if tanggal_input:
        try:
            dt = datetime.fromisoformat(tanggal_input[:10])
        except ValueError:
            return jsonify({"status": "error", "message": "Format tanggal harus YYYY-MM-DD"}), 400
    else:
        dt = now_dt

    tanggal = dt.strftime('%Y-%m-%d')
    hari = NAMA_HARI[dt.strftime('%A')]
    tgl_format = dt.strftime('%Y%m%d')
    created_at_iso = f"{tanggal}T{now_dt.strftime('%H:%M:%S')}"

    setting = conn.execute('SELECT * FROM settings ORDER BY id DESC LIMIT 1').fetchone()
    default_std = int(setting['harga_jual_standard']) if setting else 0
    default_fee = int(setting['fee_per_unit']) if setting else 0

    parsed_items = []
    qty_per_item_id = {}

    for idx, raw in enumerate(raw_items, start=1):
        if not isinstance(raw, dict):
            return jsonify({"status": "error", "message": f"Item ke-{idx} tidak valid"}), 400

        try:
            q = int(raw.get("qty", 0))
        except (ValueError, TypeError):
            return jsonify({"status": "error", "message": f"Qty pada item ke-{idx} harus berupa angka"}), 400

        if q <= 0:
            continue

        item_id_raw = raw.get("item_id")
        kode_sku = str(raw.get("kode_barang") or raw.get("sku") or "").strip().upper()
        nama_brg_req = str(raw.get("nama_barang") or raw.get("product_name") or "").strip()

        master_item = None
        if item_id_raw not in (None, "", 0, "0"):
            try:
                master_item = conn.execute('SELECT * FROM items WHERE id = ?', (int(item_id_raw),)).fetchone()
            except (ValueError, TypeError):
                master_item = None
        if not master_item and kode_sku:
            master_item = conn.execute('SELECT * FROM items WHERE kode_barang = ?', (kode_sku,)).fetchone()
        if not master_item and nama_brg_req:
            master_item = conn.execute('SELECT * FROM items WHERE nama_barang = ?', (nama_brg_req,)).fetchone()

        if master_item:
            i_id = master_item['id']
            kode_barang = master_item['kode_barang']
            nama_barang = master_item['nama_barang']
            harga_jual_standard = int(raw.get("harga_jual_standard") or master_item['harga_jual_standard'])
            fee_per_unit = int(raw.get("fee_per_unit") if raw.get("fee_per_unit") is not None else master_item['fee_per_unit'])
            qty_per_item_id[i_id] = qty_per_item_id.get(i_id, 0) + q
        else:
            i_id = None
            kode_barang = kode_sku
            nama_barang = nama_brg_req or "Umum"
            harga_jual_standard = int(raw.get("harga_jual_standard") or default_std)
            fee_per_unit = int(raw.get("fee_per_unit") if raw.get("fee_per_unit") is not None else default_fee)

        # Harga lapangan per item: bisa kirim harga_jual_lapangan (satuan) atau harga_lapangan_total (total item)
        raw_h_lap = raw.get("harga_jual_lapangan")
        raw_tot_lap = raw.get("harga_lapangan_total")

        try:
            if raw_h_lap is not None and str(raw_h_lap).strip() != "":
                h_lap = int(raw_h_lap)
            elif raw_tot_lap is not None and str(raw_tot_lap).strip() != "":
                h_lap = round(int(raw_tot_lap) / q)
            else:
                h_lap = harga_jual_standard
        except (ValueError, TypeError):
            return jsonify({"status": "error", "message": f"Harga lapangan pada item ke-{idx} tidak valid"}), 400

        if h_lap < 0:
            return jsonify({"status": "error", "message": f"Harga lapangan pada item ke-{idx} tidak boleh negatif"}), 400

        parsed_items.append({
            "item_id": i_id,
            "kode_barang": kode_barang,
            "nama_barang": nama_barang,
            "harga_jual_standard": harga_jual_standard,
            "harga_jual_lapangan": h_lap,
            "qty": q,
            "fee_per_unit": fee_per_unit,
        })

    if not parsed_items:
        return jsonify({"status": "error", "message": "Minimal 1 item harus memiliki qty > 0"}), 400

    # Validasi stok master barang
    for i_id, total_q in qty_per_item_id.items():
        item_db = conn.execute('SELECT nama_barang, stok FROM items WHERE id = ?', (i_id,)).fetchone()
        if item_db and int(item_db['stok']) < total_q:
            return jsonify({
                "status": "error",
                "message": f'Stok "{item_db["nama_barang"]}" tidak mencukupi (Diminta: {total_q}, Tersedia: {item_db["stok"]})'
            }), 400

    # Generate No Transaksi unik
    cursor.execute('SELECT MAX(id) FROM sales')
    max_id_row = cursor.fetchone()
    next_id = (max_id_row[0] or 0) + 1
    no_trx = str(data.get("no_trx") or "").strip() or f"TRX-{tgl_format}-{next_id:04d}"

    # Cegah duplikasi no_trx jika dikirim manual oleh klien
    if conn.execute('SELECT id FROM sales WHERE no_trx = ?', (no_trx,)).fetchone():
        no_trx = f"TRX-{tgl_format}-{next_id:04d}-{uuid.uuid4().hex[:3].upper()}"

    order_total_amount = 0
    order_total_buy_amount = 0
    order_total_liters = 0.0
    resolved_order_items = []
    inserted_sales = []

    for entry in parsed_items:
        i_id = entry["item_id"]
        kode_barang = entry["kode_barang"]
        nama_barang = entry["nama_barang"]
        harga_jual_standard = entry["harga_jual_standard"]
        h_lap = entry["harga_jual_lapangan"]
        q = entry["qty"]
        fee_per_unit = entry["fee_per_unit"]

        if i_id:
            conn.execute('UPDATE items SET stok = stok - ? WHERE id = ?', (q, i_id))
            if kode_barang:
                conn.execute('UPDATE products SET stock = MAX(0, stock - ?) WHERE sku = ?', (q, kode_barang))

        prod = conn.execute('SELECT * FROM products WHERE sku = ?', (kode_barang,)).fetchone() if kode_barang else None
        if not prod and i_id:
            m_row = conn.execute('SELECT * FROM items WHERE id = ?', (i_id,)).fetchone()
            if m_row:
                sync_item_to_product(conn, m_row)
                prod = conn.execute('SELECT * FROM products WHERE sku = ?', (kode_barang,)).fetchone()

        harga_lapangan = h_lap * q
        harga_jual_total = harga_jual_standard * q
        selisih = harga_lapangan - harga_jual_total
        fee_base = fee_per_unit * q
        fee_net = fee_base + selisih

        cursor.execute('''
            INSERT INTO sales (
                no_trx, hari, tanggal, nama_toko, item_id, kode_barang, nama_barang,
                harga_jual_standard, harga_jual_lapangan, qty,
                harga_lapangan, harga_jual_total, selisih, fee_base, fee_net, user_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            no_trx, hari, tanggal, nama_toko, i_id, kode_barang, nama_barang,
            harga_jual_standard, h_lap, q, harga_lapangan, harga_jual_total,
            selisih, fee_base, fee_net, user_at
        ))

        inserted_sales.append({
            "sale_id": cursor.lastrowid,
            "kode_barang": kode_barang,
            "nama_barang": nama_barang,
            "qty": q,
            "harga_jual_standard": harga_jual_standard,
            "harga_jual_lapangan": h_lap,
            "harga_lapangan": harga_lapangan,
            "harga_jual_total": harga_jual_total,
            "selisih": selisih,
            "fee_base": fee_base,
            "fee_net": fee_net,
        })

        prod_id = prod['id'] if prod else 0
        prod_display_name = f"{prod['name']} ({prod['variant']})" if prod else nama_barang
        liters_unit = float(prod['liters']) if prod else 1.0
        buy_price_unit = int(prod['buy_price']) if (prod and prod['buy_price'] > 0) else harga_jual_standard
        buy_sub = buy_price_unit * q

        order_total_amount += harga_lapangan
        order_total_buy_amount += buy_sub
        order_total_liters += liters_unit * q

        resolved_order_items.append((
            prod_id, prod_display_name, q, h_lap, buy_price_unit, liters_unit, harga_lapangan, buy_sub
        ))

    # Otomatis catat ke orders & order_items dengan status 'selesai'
    cursor.execute('''
        INSERT INTO orders (
            order_code, customer_name, store_name, phone, address,
            payment_method, notes, total_liters, total_amount, total_buy_amount,
            status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'selesai', ?)
    ''', (
        no_trx,
        nama_toko,
        nama_toko,
        str(data.get("phone") or "-").strip() or "-",
        str(data.get("address") or "-").strip() or "-",
        str(data.get("payment_method") or "Tunai").strip() or "Tunai",
        str(data.get("notes") or f"{user_at}").strip(),
        round(order_total_liters, 2),
        order_total_amount,
        order_total_buy_amount,
        created_at_iso
    ))
    new_order_id = cursor.lastrowid

    for prod_id, prod_name, q, u_price, u_buy, liters_u, sub, buy_sub in resolved_order_items:
        cursor.execute('''
            INSERT INTO order_items (
                order_id, product_id, product_name, qty, unit_price,
                unit_buy_price, liters_per_unit, subtotal, buy_subtotal
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (new_order_id, prod_id, prod_name, q, u_price, u_buy, liters_u, sub, buy_sub))

    conn.commit()

    return jsonify({
        "status": "success",
        "message": f"Transaksi {no_trx} berhasil disimpan dan tercatat sebagai order selesai",
        "no_trx": no_trx,
        "order_id": new_order_id,
        "order_status": "selesai",
        "total_harga_lapangan": order_total_amount,
        "items": inserted_sales
    }), 201

# ==============================================================================
# BAGIAN 2: APLIKASI PENJUALAN & STOK (TEMPLATE DI FOLDER 'templates/penjualan/')
# ==============================================================================

@app.route('/penjualan/login', methods=['GET', 'POST'])
def sales_login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        conn = get_db()
        user = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()

        if user and check_password_hash(user['password'], password):
            session['logged_in'] = True
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']

            user_agent = request.headers.get('User-Agent')
            user_ip = request.headers.getlist("X-Forwarded-For")
            ip_address = user_ip[0] if user_ip else request.remote_addr

            conn.execute('''
                INSERT INTO login_history (username, user_agent, ip_address)
                VALUES (?, ?, ?)
            ''', (user['username'], user_agent, ip_address))
            conn.commit()

            flash(f'Selamat datang, {user["username"]}!', 'success')
            return redirect(url_for('sales_index'))
        else:
            flash('Username atau password salah!', 'danger')

    return render_template('penjualan/login.html')


@app.route('/penjualan/logout')
def sales_logout():
    session.clear()
    flash('Anda telah keluar dari sistem.', 'info')
    return redirect(url_for('sales_login'))


# --- MASTER BARANG (SINKRON DENGAN PRODUCTS) ---
@app.route('/penjualan/items', methods=['GET', 'POST'])
@login_required
@admin_required
def manage_items():
    conn = get_db()
    if request.method == 'POST':
        kode_barang = request.form['kode_barang'].strip().upper()
        nama_barang = request.form['nama_barang'].strip()
        harga_std = int(request.form['harga_jual_standard'])
        fee_unit = int(request.form['fee_per_unit'])
        stok = int(request.form['stok'])
        min_stok = int(request.form['min_stok'])

        existing_item = conn.execute('SELECT id FROM items WHERE kode_barang = ?', (kode_barang,)).fetchone()
        if existing_item:
            flash('Kode barang sudah terdaftar!', 'danger')
        else:
            cursor = conn.cursor()
            cursor.execute(
                'INSERT INTO items (kode_barang, nama_barang, harga_jual_standard, fee_per_unit, stok, min_stok) VALUES (?, ?, ?, ?, ?, ?)',
                (kode_barang, nama_barang, harga_std, fee_unit, stok, min_stok)
            )
            new_item = conn.execute('SELECT * FROM items WHERE id = ?', (cursor.lastrowid,)).fetchone()
            # Langsung sinkronkan ke tabel products
            sync_item_to_product(conn, new_item)
            conn.commit()

            flash(f'Barang "{nama_barang}" berhasil ditambahkan dan disinkronkan ke Produk Order!', 'success')
            return redirect(url_for('manage_items'))

    items = conn.execute('SELECT * FROM items ORDER BY id DESC').fetchall()
    return render_template('penjualan/items.html', items=items)


@app.route('/penjualan/items/edit/<int:id>', methods=['POST'])
@login_required
@admin_required
def edit_item(id):
    kode_barang = request.form['kode_barang'].strip().upper()
    nama_barang = request.form['nama_barang'].strip()
    harga_std = int(request.form['harga_jual_standard'])
    fee_unit = int(request.form['fee_per_unit'])
    stok = int(request.form['stok'])
    min_stok = int(request.form['min_stok'])

    conn = get_db()
    conn.execute(
        'UPDATE items SET kode_barang = ?, nama_barang = ?, harga_jual_standard = ?, fee_per_unit = ?, stok = ?, min_stok = ? WHERE id = ?',
        (kode_barang, nama_barang, harga_std, fee_unit, stok, min_stok, id)
    )
    updated_item = conn.execute('SELECT * FROM items WHERE id = ?', (id,)).fetchone()
    if updated_item:
        sync_item_to_product(conn, updated_item)
    conn.commit()

    flash('Data master barang berhasil diperbarui dan disinkronkan!', 'success')
    return redirect(url_for('manage_items'))


@app.route('/penjualan/items/delete/<int:id>', methods=['POST'])
@login_required
@admin_required
def delete_item(id):
    conn = get_db()
    item = conn.execute('SELECT kode_barang FROM items WHERE id = ?', (id,)).fetchone()
    if item:
        conn.execute('DELETE FROM products WHERE sku = ?', (item['kode_barang'],))
    conn.execute('DELETE FROM items WHERE id = ?', (id,))
    conn.commit()
    flash('Master barang dan produk terkait berhasil dihapus.', 'info')
    return redirect(url_for('manage_items'))


@app.route('/penjualan/items/sync_sawitniaga', methods=['POST'])
@login_required
@admin_required
def sync_all_items_route():
    conn = get_db()
    sync_all_products_and_items(conn)
    conn.commit()
    flash('Sinkronisasi dua arah antara Master Barang & Produk Order berhasil!', 'success')
    return redirect(url_for('manage_items'))


# --- DASHBOARD PENJUALAN ---
@app.route('/penjualan')
@app.route('/penjualan/')
@login_required
def sales_index():
    conn = get_db()
    setting = conn.execute('SELECT * FROM settings ORDER BY id DESC LIMIT 1').fetchone()
    sales = conn.execute('SELECT * FROM sales ORDER BY id DESC LIMIT 10').fetchall()
    items = conn.execute('SELECT * FROM items ORDER BY nama_barang ASC').fetchall()
    low_stock_items = conn.execute('SELECT * FROM items WHERE stok <= min_stok ORDER BY stok ASC').fetchall()

    cursor = conn.cursor()
    cursor.execute('SELECT MAX(id) FROM sales')
    max_id_row = cursor.fetchone()
    next_id = (max_id_row[0] or 0) + 1

    utc_plus_7 = timezone(timedelta(hours=7))
    now = datetime.now(utc_plus_7)
    tgl_format = now.strftime('%Y%m%d')
    no_trxDisplay = f"TRX-{tgl_format}-{next_id:04d}"
    today_date = now.strftime('%Y-%m-%d')
    today_day = NAMA_HARI[now.strftime('%A')]

    return render_template(
        'penjualan/index.html',
        setting=setting,
        sales=sales,
        items=items,
        low_stock_items=low_stock_items,
        today_date=today_date,
        today_day=today_day,
        no_trxDisplay=no_trxDisplay
    )


# --- TRANSAKSI PENJUALAN MANUAL ---
# --- TRANSAKSI PENJUALAN MANUAL (OTOMATIS BUAT ORDER STATUS 'SELESAI') ---
@app.route('/penjualan/add_sale', methods=['POST'])
@login_required
def add_sale():
    nama_toko = request.form['nama_toko'].strip()
    tanggal_input = request.form.get('tanggal')
    user_at = session.get('username')

    item_ids = request.form.getlist('item_id[]')
    harga_laps = request.form.getlist('harga_jual_lapangan[]')
    qtys = request.form.getlist('qty[]')

    if not item_ids:
        flash('Minimal masukkan 1 item barang!', 'danger')
        return redirect(url_for('sales_index'))

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT MAX(id) FROM sales')
    max_id_row = cursor.fetchone()
    next_id = (max_id_row[0] or 0) + 1

    utc_plus_7 = timezone(timedelta(hours=7))
    now_dt = datetime.now(utc_plus_7)
    now_iso = datetime.now()
    dt = datetime.strptime(tanggal_input, '%Y-%m-%d') if tanggal_input else now_dt
    tanggal = dt.strftime('%Y-%m-%d')
    hari = NAMA_HARI[dt.strftime('%A')]
    tgl_format = dt.strftime('%Y%m%d')
    no_trx = f"TRX-{tgl_format}-{next_id:04d}"
    #created_at_iso = f"{tanggal}T{now_dt.strftime('%H:%M:%S')}"
    created_at_iso = f"{tanggal}T{now_iso.strftime('%H:%M:%S')}"

    setting = conn.execute('SELECT * FROM settings ORDER BY id DESC LIMIT 1').fetchone()

    items_to_process = []
    qty_per_item = {}

    for i in range(len(item_ids)):
        i_id = item_ids[i]
        h_lap = int(harga_laps[i])
        q = int(qtys[i])
        if q <= 0:
            continue
        if i_id:
            qty_per_item[i_id] = qty_per_item.get(i_id, 0) + q
        items_to_process.append({'item_id': i_id if i_id else None, 'harga_jual_lapangan': h_lap, 'qty': q})

    if not items_to_process:
        flash('Jumlah (Qty) minimal 1!', 'danger')
        return redirect(url_for('sales_index'))

    # Validasi ketersediaan stok
    for i_id, total_q in qty_per_item.items():
        item_db = conn.execute('SELECT nama_barang, stok FROM items WHERE id = ?', (i_id,)).fetchone()
        if item_db and item_db['stok'] < total_q:
            flash(f'Gagal! Stok "{item_db["nama_barang"]}" tidak mencukupi (Diminta: {total_q}, Tersedia: {item_db["stok"]}).', 'danger')
            return redirect(url_for('sales_index'))

    # Variabel agregasi untuk otomatis membuat Order berstatus 'selesai'
    order_total_amount = 0
    order_total_buy_amount = 0
    order_total_liters = 0.0
    resolved_order_items = []

    for entry in items_to_process:
        i_id = entry['item_id']
        h_lap = entry['harga_jual_lapangan']
        q = entry['qty']

        if i_id:
            item = conn.execute('SELECT * FROM items WHERE id = ?', (i_id,)).fetchone()
            kode_barang = item['kode_barang']
            nama_barang = item['nama_barang']
            harga_jual_standard = item['harga_jual_standard']
            fee_per_unit = item['fee_per_unit']

            # Kurangi stok di Master Barang & Products
            conn.execute('UPDATE items SET stok = stok - ? WHERE id = ?', (q, i_id))
            conn.execute('UPDATE products SET stock = MAX(0, stock - ?) WHERE sku = ?', (q, kode_barang))

            # Ambil data produk yang sinkron untuk dicatat ke order_items
            prod = conn.execute('SELECT * FROM products WHERE sku = ?', (kode_barang,)).fetchone()
            if not prod:
                # Pastikan produk tersedia di tabel products jika belum ada
                sync_item_to_product(conn, item)
                prod = conn.execute('SELECT * FROM products WHERE sku = ?', (kode_barang,)).fetchone()
        else:
            kode_barang = ''
            nama_barang = 'Umum'
            harga_jual_standard = setting['harga_jual_standard']
            fee_per_unit = setting['fee_per_unit']
            prod = None

        harga_lapangan = h_lap * q
        harga_jual_total = harga_jual_standard * q
        selisih = harga_lapangan - harga_jual_total
        fee_base = fee_per_unit * q
        fee_net = fee_base + selisih

        # 1. Simpan ke tabel sales
        conn.execute('''
            INSERT INTO sales (
                no_trx, hari, tanggal, nama_toko, item_id, kode_barang, nama_barang,
                harga_jual_standard, harga_jual_lapangan, qty,
                harga_lapangan, harga_jual_total, selisih, fee_base, fee_net, user_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (no_trx, hari, tanggal, nama_toko, i_id, kode_barang, nama_barang,
              harga_jual_standard, h_lap, q, harga_lapangan, harga_jual_total, selisih, fee_base, fee_net, user_at))

        # Siapkan detail item untuk tabel order_items
        prod_id = prod['id'] if prod else 0
        prod_display_name = f"{prod['name']} ({prod['variant']})" if prod else nama_barang
        liters_unit = float(prod['liters']) if prod else 1.0
        buy_price_unit = int(prod['buy_price']) if (prod and prod['buy_price'] > 0) else harga_jual_standard
        buy_sub = buy_price_unit * q

        order_total_amount += harga_lapangan
        order_total_buy_amount += buy_sub
        order_total_liters += liters_unit * q

        resolved_order_items.append((
            prod_id, prod_display_name, q, h_lap, buy_price_unit, liters_unit, harga_lapangan, buy_sub
        ))

    # 2. Otomatis buat Order di tabel orders dengan status 'selesai'
    cursor.execute('''
        INSERT INTO orders (
            order_code, customer_name, store_name, phone, address,
            payment_method, notes, total_liters, total_amount, total_buy_amount,
            status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'selesai', ?)
    ''', (
        no_trx,
        nama_toko,
        nama_toko,
        '-',
        #'Transaksi Manual / Langsung',
        '-',
        'Tunai',
        #f'Input manual oleh {user_at}',
        f'-',
        round(order_total_liters, 2),
        order_total_amount,
        order_total_buy_amount,
        created_at_iso
    ))
    new_order_id = cursor.lastrowid

    # 3. Simpan rincian item ke tabel order_items
    for prod_id, prod_name, q, u_price, u_buy, liters_u, sub, buy_sub in resolved_order_items:
        cursor.execute('''
            INSERT INTO order_items (
                order_id, product_id, product_name, qty, unit_price,
                unit_buy_price, liters_per_unit, subtotal, buy_subtotal
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (new_order_id, prod_id, prod_name, q, u_price, u_buy, liters_u, sub, buy_sub))

    conn.commit()
    flash(f'Transaksi {no_trx} ({len(items_to_process)} item) berhasil disimpan & otomatis tercatat sebagai Order Selesai!', 'success')
    return redirect(url_for('sales_index'))


@app.route('/penjualan/edit_sale/<int:id>', methods=['POST'])
@login_required
@admin_required
def edit_sale(id):
    nama_toko = request.form['nama_toko']
    qty_baru = int(request.form['qty'])
    harga_jual_lapangan = int(request.form['harga_jual_lapangan'])
    item_id_baru = request.form.get('item_id')
    tanggal_input = request.form.get('tanggal')

    conn = get_db()
    sale_lama = conn.execute('SELECT * FROM sales WHERE id = ?', (id,)).fetchone()
    setting = conn.execute('SELECT * FROM settings ORDER BY id DESC LIMIT 1').fetchone()

    if sale_lama['item_id']:
        old_item = conn.execute('SELECT kode_barang FROM items WHERE id = ?', (sale_lama['item_id'],)).fetchone()
        conn.execute('UPDATE items SET stok = stok + ? WHERE id = ?', (sale_lama['qty'], sale_lama['item_id']))
        if old_item:
            conn.execute('UPDATE products SET stock = stock + ? WHERE sku = ?', (sale_lama['qty'], old_item['kode_barang']))

    if item_id_baru:
        item = conn.execute('SELECT * FROM items WHERE id = ?', (item_id_baru,)).fetchone()
        if item:
            if item['stok'] < qty_baru:
                if sale_lama['item_id']:
                    conn.execute('UPDATE items SET stok = stok - ? WHERE id = ?', (sale_lama['qty'], sale_lama['item_id']))
                flash(f'Stok barang "{item["nama_barang"]}" tidak mencukupi! Sisa stok: {item["stok"]}', 'danger')
                return redirect(request.referrer or url_for('sales_index'))

            conn.execute('UPDATE items SET stok = stok - ? WHERE id = ?', (qty_baru, item_id_baru))
            conn.execute('UPDATE products SET stock = MAX(0, stock - ?) WHERE sku = ?', (qty_baru, item['kode_barang']))
            kode_barang = item['kode_barang']
            nama_barang = item['nama_barang']
            harga_jual_standard = item['harga_jual_standard']
            fee_per_unit = item['fee_per_unit']
        else:
            kode_barang = ''
            nama_barang = 'Umum'
            harga_jual_standard = setting['harga_jual_standard']
            fee_per_unit = setting['fee_per_unit']
    else:
        kode_barang = ''
        nama_barang = 'Umum'
        harga_jual_standard = setting['harga_jual_standard']
        fee_per_unit = setting['fee_per_unit']

    dt = datetime.strptime(tanggal_input, '%Y-%m-%d')
    tanggal = dt.strftime('%Y-%m-%d')
    hari = NAMA_HARI[dt.strftime('%A')]

    harga_lapangan = harga_jual_lapangan * qty_baru
    harga_jual_total = harga_jual_standard * qty_baru
    selisih = harga_lapangan - harga_jual_total
    fee_base = fee_per_unit * qty_baru
    fee_net = fee_base + selisih

    conn.execute('''
        UPDATE sales SET
            hari = ?, tanggal = ?, nama_toko = ?, item_id = ?, kode_barang = ?, nama_barang = ?,
            harga_jual_standard = ?, harga_jual_lapangan = ?, qty = ?,
            harga_lapangan = ?, harga_jual_total = ?, selisih = ?, fee_base = ?, fee_net = ?
        WHERE id = ?
    ''', (hari, tanggal, nama_toko, item_id_baru, kode_barang, nama_barang,
          harga_jual_standard, harga_jual_lapangan, qty_baru,
          harga_lapangan, harga_jual_total, selisih, fee_base, fee_net, id))

    conn.commit()
    flash('Transaksi berhasil diperbarui dan stok disesuaikan!', 'success')
    return redirect(request.referrer or url_for('sales_index'))


@app.route('/penjualan/delete_sale/<int:id>', methods=['POST'])
@login_required
@admin_required
def delete_sale(id):
    conn = get_db()
    sale = conn.execute('SELECT * FROM sales WHERE id = ?', (id,)).fetchone()
    if sale:
        no_trx = sale['no_trx']
        if sale['item_id']:
            item = conn.execute('SELECT kode_barang FROM items WHERE id = ?', (sale['item_id'],)).fetchone()
            conn.execute('UPDATE items SET stok = stok + ? WHERE id = ?', (sale['qty'], sale['item_id']))
            if item:
                conn.execute('UPDATE products SET stock = stock + ? WHERE sku = ?', (sale['qty'], item['kode_barang']))

        conn.execute('DELETE FROM sales WHERE id = ?', (id,))

        # Sinkronkan penghapusan ke tabel orders jika semua item dengan no_trx tersebut sudah dihapus
        if no_trx:
            remaining_sales = conn.execute('SELECT COUNT(*) FROM sales WHERE no_trx = ?', (no_trx,)).fetchone()[0]
            if remaining_sales == 0:
                order_row = conn.execute('SELECT id FROM orders WHERE order_code = ?', (no_trx,)).fetchone()
                if order_row:
                    conn.execute('DELETE FROM order_items WHERE order_id = ?', (order_row['id'],))
                    conn.execute('DELETE FROM orders WHERE id = ?', (order_row['id'],))

    conn.commit()
    flash('Transaksi dihapus dan stok barang telah dikembalikan.', 'info')
    return redirect(request.referrer or url_for('sales_index'))


# --- SETTINGS, USERS, REPORTS, STOK ---
@app.route('/penjualan/settings', methods=['GET', 'POST'])
@login_required
@admin_required
def settings():
    conn = get_db()
    if request.method == 'POST':
        harga_std = int(request.form['harga_jual_standard'])
        fee_unit = int(request.form['fee_per_unit'])

        flags = [
            1 if k in request.form else 0
            for k in [
                'show_harga_lap', 'show_total_lap', 'show_selisih', 'show_fee_net',
                'rep_show_harga_lap', 'rep_show_total_lap', 'rep_show_selisih', 'rep_show_fee_net',
                'rep_show_grand_lap', 'rep_show_grand_fee_net', 'rep_show_grand_fee_base', 'show_weekly_detail'
            ]
        ]

        conn.execute('''
            UPDATE settings
            SET harga_jual_standard = ?, fee_per_unit = ?,
                show_harga_lap = ?, show_total_lap = ?, show_selisih = ?, show_fee_net = ?,
                rep_show_harga_lap = ?, rep_show_total_lap = ?, rep_show_selisih = ?, rep_show_fee_net = ?,
                rep_show_grand_lap = ?, rep_show_grand_fee_net = ?, rep_show_grand_fee_base = ?, show_weekly_detail = ?
            WHERE id = 1
        ''', (harga_std, fee_unit, *flags))

        conn.commit()
        flash('Pengaturan berhasil diperbarui!', 'success')
        return redirect(url_for('settings'))

    setting = conn.execute('SELECT * FROM settings ORDER BY id DESC LIMIT 1').fetchone()
    return render_template('penjualan/settings.html', setting=setting)


@app.route('/penjualan/users', methods=['GET', 'POST'])
@login_required
@admin_required
def manage_users():
    conn = get_db()
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        role = request.form['role']

        if conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone():
            flash('Username sudah digunakan!', 'danger')
        else:
            conn.execute('INSERT INTO users (username, password, role) VALUES (?, ?, ?)',
                         (username, generate_password_hash(password), role))
            conn.commit()
            flash(f'User "{username}" berhasil ditambahkan!', 'success')
            return redirect(url_for('manage_users'))

    users = conn.execute('SELECT id, username, role FROM users ORDER BY id ASC').fetchall()
    return render_template('penjualan/users.html', users=users)


@app.route('/penjualan/users/edit/<int:id>', methods=['POST'])
@login_required
@admin_required
def edit_user(id):
    new_username = request.form['username']
    new_password = request.form['password']
    new_role = request.form['role']

    conn = get_db()
    if new_password.strip():
        conn.execute('UPDATE users SET username = ?, password = ?, role = ? WHERE id = ?',
                     (new_username, generate_password_hash(new_password), new_role, id))
    else:
        conn.execute('UPDATE users SET username = ?, role = ? WHERE id = ?',
                     (new_username, new_role, id))
    conn.commit()
    flash('Data user berhasil diperbarui!', 'success')
    return redirect(url_for('manage_users'))


@app.route('/penjualan/users/delete/<int:id>', methods=['POST'])
@login_required
@admin_required
def delete_user(id):
    if id == session.get('user_id'):
        flash('Anda tidak dapat menghapus akun sendiri!', 'danger')
        return redirect(url_for('manage_users'))

    conn = get_db()
    conn.execute('DELETE FROM users WHERE id = ?', (id,))
    conn.commit()
    flash('User berhasil dihapus.', 'info')
    return redirect(url_for('manage_users'))


@app.route('/penjualan/report')
@login_required
def report():
    conn = get_db()
    weekly_reports = conn.execute('''
        SELECT
            strftime('%Y-%W', tanggal) as minggu_ke,
            MIN(tanggal) as tanggal_mulai,
            MAX(tanggal) as tanggal_selesai,
            COUNT(id) as total_transaksi,
            SUM(qty) as total_qty,
            SUM(harga_lapangan) as total_omset_lapangan,
            SUM(harga_jual_total) as total_omset_standard,
            SUM(selisih) as total_selisih,
            SUM(fee_base) as total_fee_base,
            SUM(fee_net) as total_fee_net
        FROM sales
        GROUP BY minggu_ke
        ORDER BY minggu_ke DESC
    ''').fetchall()
    setting = conn.execute('SELECT * FROM settings ORDER BY id DESC LIMIT 1').fetchone()
    return render_template('penjualan/report.html', reports=weekly_reports, setting=setting)


def _query_report_transaksi(conn):
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    item_id = request.args.get('item_id')

    query = 'SELECT * FROM sales WHERE 1=1'
    params = []

    if start_date and end_date:
        query += ' AND tanggal BETWEEN ? AND ?'
        params.extend([start_date, end_date])
    elif start_date:
        query += ' AND tanggal >= ?'
        params.append(start_date)
    elif end_date:
        query += ' AND tanggal <= ?'
        params.append(end_date)

    if item_id:
        if item_id == 'umum':
            query += ' AND (item_id IS NULL OR item_id = 0)'
        else:
            query += ' AND item_id = ?'
            params.append(item_id)

    query += ' ORDER BY tanggal DESC, id DESC'
    sales = conn.execute(query, params).fetchall()
    items = conn.execute('SELECT * FROM items ORDER BY nama_barang ASC').fetchall()
    summary = conn.execute(f'''
        SELECT
            SUM(qty) as grand_qty,
            SUM(harga_lapangan) as grand_omset_lapangan,
            SUM(harga_jual_total) as grand_omset_standard,
            SUM(fee_base) as grand_fee_base,
            SUM(fee_net) as grand_fee_net
        FROM ({query})
    ''', params).fetchone()
    setting = conn.execute('SELECT * FROM settings ORDER BY id DESC LIMIT 1').fetchone()

    return sales, summary, setting, items, start_date, end_date, item_id


@app.route('/penjualan/report_transaksi')
@login_required
def report_transaksi():
    conn = get_db()
    sales, summary, setting, items, start_date, end_date, item_id = _query_report_transaksi(conn)
    return render_template(
        'penjualan/report_transaksi.html',
        sales=sales, summary=summary, setting=setting, items=items,
        start_date=start_date, end_date=end_date, selected_item_id=item_id
    )


@app.route('/penjualan/report_transaksi_adm')
@login_required
def report_transaksi_adm():
    conn = get_db()
    sales, summary, setting, items, start_date, end_date, item_id = _query_report_transaksi(conn)
    return render_template(
        'penjualan/report_transaksi_adm.html',
        sales=sales, summary=summary, setting=setting, items=items,
        start_date=start_date, end_date=end_date, selected_item_id=item_id
    )


@app.route('/penjualan/export_excel')
@login_required
def export_excel():
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    item_id = request.args.get('item_id')

    conn = get_db()
    query = 'SELECT * FROM sales WHERE 1=1'
    params = []

    if start_date and end_date:
        query += ' AND tanggal BETWEEN ? AND ?'
        params.extend([start_date, end_date])
    elif start_date:
        query += ' AND tanggal >= ?'
        params.append(start_date)
    elif end_date:
        query += ' AND tanggal <= ?'
        params.append(end_date)

    if item_id:
        if item_id == 'umum':
            query += ' AND (item_id IS NULL OR item_id = 0)'
        else:
            query += ' AND item_id = ?'
            params.append(item_id)

    query += ' ORDER BY tanggal ASC, id ASC'
    sales = conn.execute(query, params).fetchall()

    data = []
    for idx, row in enumerate(sales, 1):
        data.append({
            'No': idx,
            'No Transaksi': row['no_trx'] or '-',
            'Hari': row['hari'],
            'Tanggal': row['tanggal'],
            'Nama Toko': row['nama_toko'],
            'Kode Barang': row['kode_barang'] or '-',
            'Nama Barang': row['nama_barang'] or 'Umum',
            'Harga Std (Rp)': row['harga_jual_standard'],
            'Harga Lap (Rp)': row['harga_jual_lapangan'],
            'Qty': row['qty'],
            'Total Std (Rp)': row['harga_jual_total'],
            'Total Lap (Rp)': row['harga_lapangan'],
            'Selisih (Rp)': row['selisih'],
            'Fee Base (Rp)': row['fee_base'],
            'Fee Net (Rp)': row['fee_net'],
            'User Input': row['user_at'] or '-'
        })

    df = pd.DataFrame(data)
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Laporan Penjualan')
    output.seek(0)

    utc_plus_7 = timezone(timedelta(hours=7))
    filename = f"Laporan_Penjualan_{datetime.now(utc_plus_7).strftime('%Y%m%d_%H%M%S')}.xlsx"
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=filename
    )


@app.route('/penjualan/cetak_struk/<no_trx>')
@login_required
def cetak_struk(no_trx):
    conn = get_db()
    sales_items = conn.execute('SELECT * FROM sales WHERE no_trx = ? ORDER BY id ASC', (no_trx,)).fetchall()
    setting = conn.execute('SELECT * FROM settings ORDER BY id DESC LIMIT 1').fetchone()

    if not sales_items:
        flash('Data transaksi tidak ditemukan!', 'danger')
        return redirect(url_for('sales_index'))

    grand_total = sum(row['harga_lapangan'] for row in sales_items)
    header_info = sales_items[0]
    return render_template(
        'penjualan/struk_thermal.html',
        sales_items=sales_items, header=header_info, grand_total=grand_total, setting=setting
    )


@app.route('/penjualan/login_history')
@login_required
@admin_required
def login_history():
    conn = get_db()
    history = conn.execute('SELECT * FROM login_history ORDER BY id DESC LIMIT 20').fetchall()
    history2 = conn.execute('SELECT * FROM login_history ORDER BY id DESC').fetchall()
    return render_template('penjualan/login_history.html', history=history, history2=history2)


@app.route('/penjualan/add_stock_in', methods=['POST'])
@login_required
def add_stock_in():
    item_id = request.form['item_id']
    jumlah_masuk = int(request.form['jumlah_masuk'])
    keterangan = request.form.get('keterangan', 'Penambahan Stok Master')
    user_at = session.get('username')

    conn = get_db()
    item = conn.execute('SELECT * FROM items WHERE id = ?', (item_id,)).fetchone()

    if item:
        conn.execute('UPDATE items SET stok = stok + ? WHERE id = ?', (jumlah_masuk, item_id))
        conn.execute('''
            INSERT INTO stock_in_history (item_id, kode_barang, nama_barang, jumlah_masuk, user_at, keterangan)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (item_id, item['kode_barang'], item['nama_barang'], jumlah_masuk, user_at, keterangan))

        updated_item = conn.execute('SELECT * FROM items WHERE id = ?', (item_id,)).fetchone()
        sync_item_to_product(conn, updated_item)
        conn.commit()
        flash(f'Stok "{item["nama_barang"]}" berhasil ditambah {jumlah_masuk} unit & disinkronkan.', 'success')
    else:
        flash('Barang tidak ditemukan!', 'danger')

    return redirect(url_for('report_stok'))


@app.route('/penjualan/edit_stock_in/<int:id>', methods=['POST'])
@login_required
@admin_required
def edit_stock_in(id):
    jumlah_masuk_baru = int(request.form['jumlah_masuk'])
    keterangan = request.form.get('keterangan', '')

    conn = get_db()
    log_lama = conn.execute('SELECT * FROM stock_in_history WHERE id = ?', (id,)).fetchone()
    if not log_lama:
        flash('Data stok masuk tidak ditemukan!', 'danger')
        return redirect(url_for('report_stok'))

    item_id = log_lama['item_id']
    selisih_stok = jumlah_masuk_baru - log_lama['jumlah_masuk']
    item = conn.execute('SELECT * FROM items WHERE id = ?', (item_id,)).fetchone()

    if item:
        if item['stok'] + selisih_stok < 0:
            flash(f'Gagal! Stok master "{item["nama_barang"]}" tidak mencukupi untuk pengurangan ini.', 'danger')
            return redirect(url_for('report_stok'))

        conn.execute('UPDATE items SET stok = stok + ? WHERE id = ?', (selisih_stok, item_id))
        conn.execute('UPDATE stock_in_history SET jumlah_masuk = ?, keterangan = ? WHERE id = ?',
                     (jumlah_masuk_baru, keterangan, id))

        updated_item = conn.execute('SELECT * FROM items WHERE id = ?', (item_id,)).fetchone()
        sync_item_to_product(conn, updated_item)
        conn.commit()
        flash('Riwayat stok masuk berhasil diperbarui.', 'success')
    else:
        flash('Master barang terkait tidak ditemukan.', 'danger')

    return redirect(url_for('report_stok'))


@app.route('/penjualan/delete_stock_in/<int:id>', methods=['POST'])
@login_required
@admin_required
def delete_stock_in(id):
    conn = get_db()
    log = conn.execute('SELECT * FROM stock_in_history WHERE id = ?', (id,)).fetchone()
    if not log:
        flash('Data stok masuk tidak ditemukan!', 'danger')
        return redirect(url_for('report_stok'))

    item_id = log['item_id']
    jumlah_masuk = log['jumlah_masuk']
    item = conn.execute('SELECT * FROM items WHERE id = ?', (item_id,)).fetchone()

    if item:
        if item['stok'] - jumlah_masuk < 0:
            flash(f'Gagal menghapus! Stok saat ini ({item["stok"]}) lebih kecil dari stok yang dihapus ({jumlah_masuk}).', 'danger')
            return redirect(url_for('report_stok'))

        conn.execute('UPDATE items SET stok = stok - ? WHERE id = ?', (jumlah_masuk, item_id))
        conn.execute('DELETE FROM stock_in_history WHERE id = ?', (id,))

        updated_item = conn.execute('SELECT * FROM items WHERE id = ?', (item_id,)).fetchone()
        sync_item_to_product(conn, updated_item)
        conn.commit()
        flash('Riwayat stok masuk berhasil dihapus dan stok telah disesuaikan.', 'success')
    else:
        flash('Master barang terkait tidak ditemukan.', 'danger')

    return redirect(url_for('report_stok'))


@app.route('/penjualan/report_stok')
@login_required
def report_stok():
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    item_id = request.args.get('item_id')

    conn = get_db()
    items = conn.execute('SELECT * FROM items ORDER BY nama_barang ASC').fetchall()

    query_in = 'SELECT * FROM stock_in_history WHERE 1=1'
    params_in = []
    if start_date and end_date:
        query_in += ' AND DATE(tanggal_masuk) BETWEEN ? AND ?'
        params_in.extend([start_date, end_date])
    if item_id:
        query_in += ' AND item_id = ?'
        params_in.append(item_id)
    query_in += ' ORDER BY id DESC'
    stock_in_list = conn.execute(query_in, params_in).fetchall()

    query_out = 'SELECT * FROM sales WHERE 1=1'
    params_out = []
    if start_date and end_date:
        query_out += ' AND tanggal BETWEEN ? AND ?'
        params_out.extend([start_date, end_date])
    if item_id:
        query_out += ' AND item_id = ?'
        params_out.append(item_id)
    query_out += ' ORDER BY id DESC'
    stock_out_list = conn.execute(query_out, params_out).fetchall()

    total_stok_masuk = sum(row['jumlah_masuk'] for row in stock_in_list)
    total_stok_keluar = sum(row['qty'] for row in stock_out_list)

    return render_template(
        'penjualan/report_stok.html',
        items=items, stock_in_list=stock_in_list, stock_out_list=stock_out_list,
        total_stok_masuk=total_stok_masuk, total_stok_keluar=total_stok_keluar,
        start_date=start_date, end_date=end_date, selected_item_id=item_id
    )


if __name__ == "__main__":
    init_db()
    debug_mode = os.environ.get("FLASK_DEBUG", "1") == "1"
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
