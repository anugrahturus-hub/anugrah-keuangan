import json, os, sys, tempfile, subprocess, hashlib, base64, secrets, threading, webbrowser, http.server
import re, textwrap
import urllib.request, urllib.error, urllib.parse
from datetime import datetime, timedelta, timezone
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog

NAMA_TOKO = "ANUGRAH FOTOCOPY"
VERSI = "1.4.3"
BASE = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
CFG_PATH = os.path.join(BASE, "config.json")
CFG = json.load(open(CFG_PATH, encoding="utf-8"))
URL = CFG["supabase_url"].rstrip("/") + "/rest/v1/"
H = {"apikey": CFG["supabase_key"], "Authorization": "Bearer " + CFG["supabase_key"],
     "Content-Type": "application/json", "Prefer": "return=minimal"}
NOWIN = 0x08000000 if os.name == "nt" else 0

BANTUAN = """PANDUAN SHORTCUT - ANUGRAH KEUANGAN

UMUM
  Ctrl+1 / Ctrl+2 / Ctrl+3 / Ctrl+4   Pindah ke tab Kasir / Transaksi / Barang / Bantuan
  F1          Buka tab Bantuan ini
  Ctrl+R      Muat ulang data dari Supabase
  F9          Ganti printer struk (jadi default)

KASIR
  F2          Pindah ke Kasir dan fokus ke kolom cari barang
  (ketik)     Daftar barang otomatis tersaring sesuai huruf yang diketik
  Panah Atas/Bawah   Pilih barang di daftar saran
  Enter       Tambahkan barang yang dipilih ke belanjaan (jumlah sesuai kolom Qty)
  Tab         Ketik nama barang, Tab ke kolom Qty (angka langsung terpilih), ketik jumlah, lalu Enter untuk menambah.
              Bisa juga Tab sekali lagi ke tombol "+ Tambah" lalu Enter. Enter berlaku untuk semua tombol yang terfokus.
  Kalkulator di kolom Qty: ketik hitungan, mis. 3*20+5, 100/4, 2x15, (4+6)*3. Tanda x = kali, : = bagi,
              koma/titik = desimal. Hasilnya tampil di sebelah kolom (mis. "= 65"); hasil pecahan dibulatkan.
              Tanda "=" di ujung hitungan boleh dipakai. Enter (juga Enter di tombol angka/numpad) langsung
              menambahkan barang yang tersorot ke transaksi.
  Esc         Kosongkan kolom cari
  F3          Barang bebas (nama & harga diketik manual)
  F4          Edit harga item terpilih (bisa juga Enter / klik 2x pada item)
  F5          Qty +1 (bisa ditekan berkali-kali; juga tombol "+" pada daftar belanja)
  F6          Qty -1 (juga tombol "-"; qty 0 = item terhapus)
  F7          Hapus item terpilih (juga tombol Delete pada daftar belanja)
  F8          Kosongkan semua belanjaan
  F11         Ganti metode pembayaran (Cash / QRIS / Transfer)
  Ctrl+T      Transaksi baru (tab di atas daftar belanja, seperti tab browser)
  Ctrl+W      Tutup transaksi yang sedang aktif
  Alt+1..9    Pindah ke transaksi ke-1 sampai ke-9
  F10         Fokus ke kolom "Uang diterima" (kembalian dihitung otomatis)
  F12         Bayar: tampil preview struk dulu, Enter untuk cetak & simpan, Esc untuk batal

TRANSAKSI & BARANG
  Ctrl+S      Catat transaksi (tab Transaksi) / Simpan barang (tab Barang)
  Ctrl+P      Ekspor riwayat transaksi ke PDF (pilih Hari/Minggu/Bulan/Tahun + tanggal acuan; PDF memuat rekap per hari)
  Alt+R       Ganti tampilan Riwayat / Rekap per hari (tab Transaksi)
  Alt+Kiri / Alt+Kanan   Riwayat hari sebelumnya / berikutnya (atau ketik tanggal lalu Enter)
  F7          Hapus data terpilih

PRINTER STRUK
  Saat pertama kali cetak, pilih printer lalu centang "Jadikan printer default".
  Setelah itu struk langsung dicetak ke printer tersebut.
  Untuk mengganti printer, tekan F9 atau klik tombol "Ganti Printer".
  Di jendela preview, pilih posisi cetak di kertas (kiri atas, tengah, kanan bawah, dst.) seperti di Corel,
  lalu atur jarak dari tepi dan ukuran huruf. Pilihan terakhir diingat.

TIPS
  Jika item yang sama dengan harga yang sama ditambahkan lagi, qty-nya otomatis bertambah.
  Isi kolom Modal di tab Barang agar laba tiap transaksi terhitung (laba = harga jual - modal).
  QRIS/Transfer: uang diterima otomatis sama dengan total, kembalian Rp 0.
"""


AUTH = CFG["supabase_url"].rstrip("/") + "/auth/v1/"
PORT = 54321
SES_PATH = os.path.join(os.environ.get("APPDATA", BASE), "AnugrahKeuangan", "session.json")
SES = {}
GUEST = False
_DEMO = None


def hdr():
    h = dict(H)
    h["Authorization"] = "Bearer " + (SES.get("access_token") or CFG["supabase_key"])
    return h


def auth_post(path, body):
    req = urllib.request.Request(AUTH + path, method="POST", data=json.dumps(body).encode(),
                                 headers={"apikey": CFG["supabase_key"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def simpan_sesi(d):
    SES.update(access_token=d["access_token"], refresh_token=d["refresh_token"],
               email=(d.get("user") or {}).get("email", SES.get("email", "")))
    os.makedirs(os.path.dirname(SES_PATH), exist_ok=True)
    json.dump(SES, open(SES_PATH, "w"))


def refresh():
    try:
        simpan_sesi(auth_post("token?grant_type=refresh_token", {"refresh_token": SES["refresh_token"]}))
        return True
    except Exception:
        return False


def sesi_tersimpan():
    try:
        SES.update(json.load(open(SES_PATH)))
    except Exception:
        return False
    return refresh()


def pesan_auth(e):
    if isinstance(e, urllib.error.HTTPError):
        try:
            j = json.loads(e.read().decode())
            t = str(j.get("error_description") or j.get("msg") or j.get("message") or "")
        except Exception:
            t = ""
        tl = t.lower()
        if "invalid login" in tl:
            return "Email atau kata sandi salah."
        if "not confirmed" in tl:
            return "Email belum dikonfirmasi. Cek kotak masuk emailmu."
        if "already registered" in tl or "already been registered" in tl:
            return "Email sudah terdaftar. Tekan Masuk."
        if "password" in tl and ("least" in tl or "weak" in tl or "short" in tl):
            return "Kata sandi terlalu pendek atau lemah."
        if e.code == 429 or "rate limit" in tl:
            return "Terlalu banyak percobaan. Tunggu beberapa menit."
        if "disabled" in tl:
            return "Pendaftaran email dinonaktifkan di Supabase."
        return "Gagal (%d): %s" % (e.code, t or e.reason)
    return "Gagal: %s" % e


def login_google():
    ver = secrets.token_urlsafe(64)
    cha = base64.urlsafe_b64encode(hashlib.sha256(ver.encode()).digest()).decode().rstrip("=")
    hasil = {}

    class Hd(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            hasil["code"] = (q.get("code") or [None])[0]
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write("<h2>Login berhasil. Kembali ke aplikasi Anugrah Keuangan.</h2>".encode())

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", PORT), Hd); srv.timeout = 180
    webbrowser.open(AUTH + "authorize?" + urllib.parse.urlencode({
        "provider": "google", "redirect_to": "http://127.0.0.1:%d/callback" % PORT,
        "code_challenge": cha, "code_challenge_method": "s256"}))
    srv.handle_request(); srv.server_close()
    if not hasil.get("code"):
        raise RuntimeError("Login dibatalkan atau waktu habis")
    simpan_sesi(auth_post("token?grant_type=pkce", {"auth_code": hasil["code"], "code_verifier": ver}))


def demo_db():
    global _DEMO
    if _DEMO is None:
        def w(jam):
            return (datetime.now(timezone.utc) - timedelta(hours=jam)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        brg = [("Fotocopy A4", 250, 100), ("Print Hitam Putih", 1000, 300), ("Print Warna", 2000, 800), ("Jilid Spiral", 5000, 2500),
               ("Laminating A4", 5000, 2000), ("Amplop Coklat", 2000, 1200), ("Stopmap Kertas", 1000, 600)]
        trx = [(1, "income", "Kasir", "Cash", "Fotocopy A4 x65 @250", 16250, 9750),
               (2, "income", "Kasir", "QRIS", "Print Warna x7 @2000", 14000, 8400),
               (4, "expense", "Tinta", None, "Beli tinta printer", 25000, None),
               (26, "income", "Kasir", "Transfer", "Jilid Spiral x2 @5000", 10000, 5000),
               (28, "income", "Kasir", "Cash", "Laminating A4 x3 @5000", 15000, 9000),
               (52, "income", "Kasir", "Cash", "Amplop Coklat x10 @2000", 20000, 8000)]
        _DEMO = {"items": [{"id": i + 1, "name": n, "price": p, "cost": c} for i, (n, p, c) in enumerate(brg)],
                 "transactions": [{"id": 100 + i, "created_at": w(j), "type": t, "category": k, "payment_method": m,
                                   "description": d, "amount": a, "profit": b} for i, (j, t, k, m, d, a, b) in enumerate(trx)]}
    return _DEMO


def api_demo(method, table, params, body):
    """Pengganti Supabase untuk mode tamu: semua data hanya di memori."""
    rows = demo_db()[table]
    q = urllib.parse.parse_qs(params.lstrip("?"))
    idf = (q.get("id") or [""])[0]
    rid = int(idf[3:]) if idf.startswith("eq.") else None
    if method == "GET":
        out = list(rows)
        for f in q.get("created_at", []):
            op, val = f.split(".", 1)
            t = lokal(val)
            out = [r for r in out if (lokal(r["created_at"]) >= t if op == "gte" else lokal(r["created_at"]) < t)]
        o = (q.get("order") or [""])[0]
        if o:
            k, _, d = o.partition(".")
            out.sort(key=lambda r: r.get(k) or "", reverse=(d == "desc"))
        lim = int((q.get("limit") or ["0"])[0] or 0)
        return [dict(r) for r in (out[:lim] if lim else out)]
    if method == "POST":
        r = dict(body); r["id"] = max([x["id"] for x in rows] + [0]) + 1
        if table == "transactions":
            r["created_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        rows.append(r)
    elif method == "PATCH":
        for r in rows:
            if r["id"] == rid:
                r.update(body)
    elif method == "DELETE":
        rows[:] = [r for r in rows if r["id"] != rid]
    return None


def api(method, table, params="", body=None):
    if GUEST:
        return api_demo(method, table, params, body)
    for n in (0, 1):
        req = urllib.request.Request(URL + table + params, method=method, headers=hdr(),
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                t = r.read().decode()
                return json.loads(t) if t else None
        except urllib.error.HTTPError as e:
            if e.code == 401 and n == 0 and refresh():
                continue
            raise


def rp(n):
    return "Rp {:,.0f}".format(n).replace(",", ".")


def lokal(s):
    return datetime.fromisoformat(re.sub(r"\.\d+", "", s).replace("Z", "+00:00")).astimezone()


def tulis_pdf(path, judul, info, ringkas, kepala, baris):
    def esc(s):
        s = s.encode("cp1252", "replace").decode("cp1252")
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    L = [("F2", 13, judul), ("F1", 9, info), ("F1", 9, "")] + [("F1", 9, r) for r in ringkas]
    L += [("F1", 9, ""), ("F2", 8, kepala), ("F1", 8, "-" * len(kepala))] + [("F1", 8, r) for r in baris]
    pages = [L[i:i + 64] for i in range(0, len(L), 64)]

    def isi(pg):
        y, o = 805, ["BT"]
        for f, sz, t in pg:
            o.append("/%s %d Tf 1 0 0 1 40 %d Tm (%s) Tj" % (f, sz, y, esc(t)))
            y -= sz + 3
        return "\n".join(o + ["ET"])

    n = len(pages)
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % (5 + 2 * i) for i in range(n)), n),
            "<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold /Encoding /WinAnsiEncoding >>"]
    for i, pg in enumerate(pages):
        objs.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                    "/Contents %d 0 R >>" % (6 + 2 * i))
        c = isi(pg)
        objs.append("<< /Length %d >>\nstream\n%s\nendstream" % (len(c.encode("cp1252", "replace")), c))
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for k, o in enumerate(objs, 1):
        offs.append(len(out))
        out += ("%d 0 obj\n%s\nendobj\n" % (k, o)).encode("cp1252", "replace")
    x = len(out)
    out += ("xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)).encode()
    for o in offs:
        out += ("%010d 00000 n \n" % o).encode()
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, x)).encode()
    open(path, "wb").write(out)


def hitung_ekspresi(teks):
    """Hitung ekspresi sederhana untuk kolom Qty: + - * / ( ), 'x' atau '×' = kali, ':' atau '÷' = bagi,
    koma/titik = desimal. Mengembalikan angka, atau None jika tidak valid. Aman: tidak memakai eval()."""
    import ast, operator
    s = str(teks).strip().lower().replace("×", "*").replace("x", "*").replace("÷", "/").replace(":", "/")
    s = s.replace(",", ".").replace(" ", "").strip("=")
    if not s or len(s) > 60:
        return None
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            v = ev(n.operand)
            return v if isinstance(n.op, ast.UAdd) else -v
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.left), ev(n.right))
        raise ValueError("tidak diizinkan")
    try:
        return ev(ast.parse(s, mode="eval"))
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, RecursionError, TypeError, MemoryError):
        return None


NAMA_HARI = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")


def hari_ini():
    return datetime.now().strftime("%Y-%m-%d")


def hitung_posisi(ax, ay, dx, dy, bw, bh, W=210.0, H=297.0):
    """Posisi (mm) kiri-atas blok struk di kertas. ax/ay: 0 = kiri/atas, 0.5 = tengah, 1 = kanan/bawah.
    dx/dy = jarak dari tepi (ke arah dalam untuk tepi kanan/bawah)."""
    x = (W - bw) * ax + (dx if ax < 1 else -dx)
    y = (H - bh) * ay + (dy if ay < 1 else -dy)
    return x, y


PS_CETAK = r'''$ErrorActionPreference = "Stop"
try {
  Add-Type -AssemblyName System.Drawing
  $teks = [IO.File]::ReadAllText($env:STRUK_FILE, [Text.Encoding]::UTF8)
  $lines = @($teks -split "\r?\n")
  $ax = [double]$env:STRUK_AX; $ay = [double]$env:STRUK_AY
  $dx = [double]$env:STRUK_DX; $dy = [double]$env:STRUK_DY
  $font = New-Object System.Drawing.Font("Courier New", [single]([double]$env:STRUK_FONT))
  $doc = New-Object System.Drawing.Printing.PrintDocument
  $doc.PrinterSettings.PrinterName = $env:STRUK_PRINTER
  if (-not $doc.PrinterSettings.IsValid) { throw "Printer tidak ditemukan: $($env:STRUK_PRINTER)" }
  $doc.DocumentName = "Struk"
  $doc.add_PrintPage({
    param($s, $e)
    $g = $e.Graphics
    $fmt = [System.Drawing.StringFormat]::GenericTypographic
    $lh = $font.GetHeight($g)
    $cw = $g.MeasureString("MMMMMMMMMM", $font, 100000, $fmt).Width / 10
    $maxlen = 0
    foreach ($l in $lines) { $n = $l.TrimEnd().Length; if ($n -gt $maxlen) { $maxlen = $n } }
    $w = $cw * $maxlen
    $h = $lh * $lines.Count
    $pa = $e.PageSettings.PrintableArea
    $aw = $pa.Width; $ah = $pa.Height
    if ($aw -le 0) { $aw = $e.PageBounds.Width; $ah = $e.PageBounds.Height }
    $x = ($aw - $w) * $ax + $dx * 3.937
    $y = ($ah - $h) * $ay + $dy * 3.937
    $i = 0
    foreach ($l in $lines) {
      $g.DrawString($l, $font, [System.Drawing.Brushes]::Black, [single]$x, [single]($y + $i * $lh), $fmt)
      $i++
    }
    $e.HasMorePages = $false
  })
  $doc.Print()
} catch {
  [Console]::Error.WriteLine($_.Exception.Message)
  exit 1
}
'''


def cetak_teks(teks, printer, pos=None):
    """Cetak struk. Dengan pos: gambar di posisi pilihan (PrintDocument); jika gagal, jatuh ke Out-Printer biasa."""
    path = os.path.join(tempfile.gettempdir(), "struk.txt")
    open(path, "w", encoding="utf-8").write(teks)
    env = dict(os.environ, STRUK_FILE=path, STRUK_PRINTER=printer)
    catatan = ""
    if pos:
        ps = os.path.join(tempfile.gettempdir(), "struk_cetak.ps1")
        open(ps, "w", encoding="utf-8-sig").write(PS_CETAK)
        e2 = dict(env, STRUK_AX="%.3f" % pos["ax"], STRUK_AY="%.3f" % pos["ay"], STRUK_DX="%.2f" % pos["dx"],
                  STRUK_DY="%.2f" % pos["dy"], STRUK_FONT="%.1f" % pos["font"])
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", ps],
                               env=e2, capture_output=True, text=True, timeout=90, creationflags=NOWIN)
            if r.returncode == 0:
                return True, ""
            catatan = (r.stderr or r.stdout or "").strip()[:200]
        except Exception as ex:
            catatan = str(ex)
    cmd = "Get-Content -Raw -Encoding UTF8 -LiteralPath $env:STRUK_FILE | Out-Printer -Name $env:STRUK_PRINTER"
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], env=env,
                           capture_output=True, text=True, timeout=90, creationflags=NOWIN)
    except Exception as ex:
        return False, str(ex)
    if r.returncode != 0:
        return False, (r.stderr or r.stdout or "kode %d" % r.returncode).strip()[:300]
    if catatan:
        return True, "Posisi khusus tidak bisa diterapkan (%s). Struk dicetak dengan pengaturan standar printer." % catatan
    return True, ""


def daftar_printer():
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Printer | Select-Object -ExpandProperty Name"],
            text=True, timeout=20, creationflags=NOWIN)
        return [x.strip() for x in out.splitlines() if x.strip()]
    except Exception:
        return []


def pasang_garis(tv, kanan=()):
    """Gambar garis kolom & baris di atas Treeview supaya tampak seperti tabel."""
    for c in kanan:
        tv.column(c, anchor="e")
    garis = []

    def gambar(_=None):
        for g in garis:
            g.destroy()
        garis.clear()
        w, h = tv.winfo_width(), tv.winfo_height()
        if w < 50 or h < 50:
            return

        def mk(x, y, ww, hh):
            f = tk.Frame(tv, bg="#d3dae8")
            f.place(x=x, y=y, width=ww, height=hh)
            garis.append(f)
        atas = 0
        while atas < 80 and tv.identify_region(5, atas) == "heading":
            atas += 1
        x = 0
        for c in tv["columns"][:-1]:
            x += int(tv.column(c, "width"))
            mk(x, 0, 1, h)
        y = atas + 30
        while y < h:
            mk(0, y, w, 1)
            y += 30

    def tunda(_=None):
        tv.after_idle(gambar)
    tv.bind("<Configure>", tunda, add="+")
    tv.bind("<ButtonRelease-1>", tunda, add="+")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(NAMA_TOKO + " - Keuangan")
        self.geometry("1060x800")
        self.tema()
        self.ok = False
        self.withdraw()
        if not self.masuk():
            return
        self.deiconify()
        hd = tk.Frame(self, bg="#2563eb"); hd.pack(fill="x")
        tk.Label(hd, text=NAMA_TOKO, bg="#2563eb", fg="#ffffff", font=("Segoe UI", 15, "bold")).pack(side="left", padx=16, pady=10)
        tk.Label(hd, text="Kasir & Keuangan  v" + VERSI, bg="#2563eb", fg="#bfdbfe", font=("Segoe UI", 10)).pack(side="left")
        tk.Button(hd, text="Keluar", command=self.keluar, bg="#1d4ed8", fg="#ffffff", relief="flat", bd=0, padx=10).pack(side="right", padx=12)
        tk.Label(hd, text=("Mode Tamu" if GUEST else SES.get("email", "")), bg="#2563eb", fg="#dbeafe", font=("Segoe UI", 10)).pack(side="right")
        if GUEST:
            tk.Label(self, text="MODE TAMU: data contoh, tidak tersimpan dan tidak terhubung ke data toko.", bg="#fef3c7", fg="#92400e",
                     font=("Segoe UI", 10)).pack(fill="x")
        self.items, self.cocok = [], []
        self.pos_cetak = None
        self.nomor = 0
        self.trxs = [self.baru_dict()]
        self.aktif = 0
        self.cart, self.modal = self.trxs[0]["cart"], self.trxs[0]["modal"]
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True)
        self.t_kasir, self.t_trx, self.t_brg, self.t_help = [ttk.Frame(self.nb) for _ in range(4)]
        for f, t in ((self.t_kasir, "Kasir (Ctrl+1)"), (self.t_trx, "Transaksi & Riwayat (Ctrl+2)"),
                     (self.t_brg, "Barang & Harga (Ctrl+3)"), (self.t_help, "Bantuan (F1)")):
            self.nb.add(f, text=t)
        self.build_kasir(); self.build_trx(); self.build_brg(); self.build_help()
        self.bind_keys()
        self.bind_class("TButton", "<Return>", lambda e: (e.widget.invoke(), "break")[1])
        self.bind_all("<KP_Enter>", lambda e: (e.widget.event_generate("<Return>"), "break")[1])
        self.nb.bind("<<NotebookTabChanged>>", self.tab_berubah)
        self.refresh_all()
        self.ok = True
        self.ent.focus_set()

    def masuk(self):
        if sesi_tersimpan():
            return True
        d = tk.Toplevel(self); d.title("Masuk"); d.geometry("440x560"); d.configure(bg="#f3f5f9"); d.grab_set()
        ttk.Label(d, text=NAMA_TOKO, font=("Segoe UI", 18, "bold")).pack(pady=(22, 2))
        ttk.Label(d, text="Masuk atau buat akun baru").pack()
        res, tombol = {}, []
        lbl = ttk.Label(d, text="", wraplength=360)
        em, pw = tk.StringVar(), tk.StringVar()

        def kunci(x):
            for b in tombol:
                b.config(state="disabled" if x else "normal")

        def cek():
            if "r" in res:
                ok, teks = res.pop("r"); kunci(False)
                if ok:
                    d.destroy()
                else:
                    lbl.config(text=teks, foreground="#dc2626" if ok is False else "#2563eb")
            else:
                d.after(300, cek)

        def jalan(fn, info):
            kunci(True); lbl.config(text=info, foreground="#2563eb")

            def kerja():
                try:
                    res["r"] = fn()
                except Exception as x:
                    res["r"] = (False, pesan_auth(x))
            threading.Thread(target=kerja, daemon=True).start(); cek()

        def do_google():
            def fn():
                login_google(); return True, ""
            jalan(fn, "Menunggu login di browser... (maks 3 menit)")

        def do_masuk(_=None):
            e, p = em.get().strip(), pw.get()
            if not e or not p:
                return lbl.config(text="Isi email dan kata sandi.", foreground="#dc2626")

            def fn():
                simpan_sesi(auth_post("token?grant_type=password", {"email": e, "password": p})); return True, ""
            jalan(fn, "Masuk...")

        def do_daftar():
            e, p = em.get().strip(), pw.get()
            if not e or len(p) < 6:
                return lbl.config(text="Isi email dan kata sandi minimal 6 karakter.", foreground="#dc2626")

            def fn():
                r = auth_post("signup", {"email": e, "password": p})
                if r.get("access_token"):
                    simpan_sesi(r); return True, ""
                return None, "Akun dibuat. Cek email untuk konfirmasi, lalu tekan Masuk."
            jalan(fn, "Membuat akun...")

        def do_tamu():
            global GUEST
            GUEST = True; d.destroy()
        b = ttk.Button(d, text="Masuk dengan Google", style="Accent.TButton", command=do_google)
        b.pack(fill="x", padx=40, pady=(16, 4), ipady=4); tombol.append(b)
        ttk.Label(d, text="atau pakai email").pack(pady=4)
        ttk.Label(d, text="Email").pack(anchor="w", padx=40)
        ttk.Entry(d, textvariable=em).pack(fill="x", padx=40)
        ttk.Label(d, text="Kata sandi (minimal 6 karakter)").pack(anchor="w", padx=40, pady=(6, 0))
        e2 = ttk.Entry(d, textvariable=pw, show="*"); e2.pack(fill="x", padx=40)
        e2.bind("<Return>", do_masuk)
        lbl.pack(pady=6)
        for t, c in (("Masuk", do_masuk), ("Buat akun baru", do_daftar)):
            b = ttk.Button(d, text=t, command=c); b.pack(fill="x", padx=40, pady=2); tombol.append(b)
        b = ttk.Button(d, text="Masuk sebagai Tamu (demo)", command=do_tamu); b.pack(fill="x", padx=40, pady=(14, 2))
        ttk.Label(d, text="Mode tamu memakai data contoh dan tidak menyimpan apa pun.", wraplength=360).pack(pady=2)
        self.wait_window(d)
        return bool(SES.get("access_token")) or GUEST

    def keluar(self):
        if messagebox.askyesno("Keluar", "Keluar dari akun %s?" % ("tamu" if GUEST else SES.get("email", ""))):
            try:
                if not GUEST:
                    os.remove(SES_PATH)
            except OSError:
                pass
            self.destroy()

    # ---------- banyak transaksi (tab) ----------
    def baru_dict(self):
        self.nomor += 1
        return {"nama": "Transaksi %d" % self.nomor, "cart": [], "modal": {}, "terima": "", "metode": "Cash"}

    def simpan_tab(self):
        t = self.trxs[self.aktif]
        t["cart"], t["modal"] = self.cart, self.modal
        t["terima"], t["metode"] = self.terima.get(), self.metode.get()

    def muat_tab(self, i):
        self.aktif = i
        t = self.trxs[i]
        self.cart, self.modal = t["cart"], t["modal"]
        self.metode.set(t["metode"]); self.terima.set(t["terima"])
        self.atur_metode(); self.draw()

    def pilih_tab(self, i):
        if i == self.aktif or not (0 <= i < len(self.trxs)):
            return
        self.simpan_tab(); self.muat_tab(i); self.ent.focus_set()

    def tab_baru(self, _=None):
        self.nb.select(0)
        self.simpan_tab()
        self.trxs.append(self.baru_dict())
        self.muat_tab(len(self.trxs) - 1)
        self.ent.focus_set()

    def tutup_tab(self, i=None):
        i = self.aktif if i is None else i
        self.simpan_tab()
        t = self.trxs[i]
        if t["cart"] and not messagebox.askyesno("Tutup transaksi", "%s masih berisi belanjaan.\nTutup dan buang?" % t["nama"]):
            return
        if len(self.trxs) == 1:
            self.trxs[0] = self.baru_dict()
        else:
            del self.trxs[i]
            if i < self.aktif:
                self.aktif -= 1
            elif i == self.aktif:
                self.aktif = min(i, len(self.trxs) - 1)
        self.muat_tab(self.aktif)
        self.ent.focus_set()

    def gambar_tab(self):
        try:
            for w in self.tabbar.winfo_children():
                w.destroy()
            for i, t in enumerate(self.trxs):
                akt = i == self.aktif
                bg = "#ffffff" if akt else "#e1e7f2"
                ke = self.cart if akt else t["cart"]
                tot = sum(h * q for _, h, q in ke)
                f = tk.Frame(self.tabbar, bg=bg, highlightthickness=1, highlightbackground="#c3ccdc", highlightcolor="#c3ccdc")
                f.pack(side="left", padx=(0, 3))
                lb = tk.Label(f, text=t["nama"] + ("  " + rp(tot) if ke else ""), bg=bg, cursor="hand2", padx=10, pady=5,
                              fg="#2563eb" if akt else "#374151", font=("Segoe UI", 10, "bold" if akt else "normal"))
                lb.pack(side="left"); lb.bind("<Button-1>", lambda e, i=i: self.pilih_tab(i))
                x = tk.Label(f, text="×", bg=bg, fg="#6b7280", cursor="hand2", font=("Segoe UI", 12), padx=6)
                x.pack(side="left"); x.bind("<Button-1>", lambda e, i=i: self.tutup_tab(i))
            p = tk.Label(self.tabbar, text="+ Baru (Ctrl+T)", bg="#f3f5f9", fg="#2563eb", cursor="hand2",
                         font=("Segoe UI", 10, "bold"), padx=8, pady=5)
            p.pack(side="left"); p.bind("<Button-1>", self.tab_baru)
        except tk.TclError:
            pass

    def tema(self):
        s = ttk.Style(self); s.theme_use("clam")
        BG, AC = "#f3f5f9", "#2563eb"
        self.configure(bg=BG)
        s.configure(".", background=BG, font=("Segoe UI", 10))
        s.configure("TFrame", background=BG); s.configure("TLabel", background=BG)
        s.configure("TEntry", padding=6, fieldbackground="#ffffff")
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", padding=(16, 8), font=("Segoe UI", 10, "bold"), background="#e5e9f2")
        s.map("TNotebook.Tab", background=[("selected", "#ffffff")], foreground=[("selected", AC)])
        s.configure("Treeview", rowheight=30, background="#ffffff", fieldbackground="#ffffff", borderwidth=1,
                    bordercolor="#c3ccdc", lightcolor="#c3ccdc", darkcolor="#c3ccdc")
        s.configure("Treeview.Heading", background="#e9edf5", font=("Segoe UI", 10, "bold"), padding=6, relief="flat")
        s.map("Treeview", background=[("selected", AC)], foreground=[("selected", "#ffffff")])
        s.configure("TButton", padding=(12, 7), background="#e5e9f2", borderwidth=0)
        s.map("TButton", background=[("active", "#d5dbe9"), ("focus", "#c7d2fe")])
        s.configure("Accent.TButton", background=AC, foreground="#ffffff", font=("Segoe UI", 11, "bold"))
        s.map("Accent.TButton", background=[("active", "#1d4ed8"), ("focus", "#1e3a8a")])
        s.configure("Card.TFrame", background="#ffffff")
        s.configure("Card.TLabel", background="#ffffff", font=("Segoe UI", 11))
        s.configure("Total.TLabel", background="#ffffff", font=("Segoe UI", 24, "bold"), foreground=AC)
        s.configure("Kembali.TLabel", background="#ffffff", font=("Segoe UI", 15, "bold"), foreground="#16a34a")

    # ---------- umum ----------
    def safe(self, fn):
        try:
            return fn()
        except Exception as e:
            messagebox.showerror("Gagal", "Koneksi/Supabase bermasalah:\n%s" % e)

    def refresh_all(self, _=None):
        self.load_items(); self.load_trx()

    def tab(self):
        return self.nb.index(self.nb.select())

    def k(self, fn):
        def h(e=None):
            if self.tab() == 0:
                fn()
            return "break"
        return h

    def pindah(self, i, fokus=None):
        def h(e=None):
            self.nb.select(i)
            if fokus:
                fokus.focus_set()
            return "break"
        return h

    def bind_keys(self):
        b = self.bind_all
        for n, f in enumerate((self.ent, None, None, None)):
            b("<Control-Key-%d>" % (n + 1), self.pindah(n, f))
        b("<F1>", self.pindah(3))
        b("<F2>", self.pindah(0, self.ent))
        b("<Control-r>", self.refresh_all)
        b("<F3>", self.k(self.tambah_bebas)); b("<F4>", self.k(self.edit_harga))
        b("<F5>", self.k(lambda: self.ubah_qty(1))); b("<F6>", self.k(lambda: self.ubah_qty(-1)))
        b("<F8>", self.k(self.kosong)); b("<F12>", self.k(self.bayar))
        b("<F10>", self.k(lambda: self.ent_terima.focus_set()))
        b("<F11>", self.k(self.ganti_metode)); b("<Control-p>", lambda e: (self.ekspor_pdf(), "break")[1])
        b("<Alt-r>", lambda e: (self.toggle_view(), "break")[1])
        b("<Control-t>", lambda e: (self.tab_baru(), "break")[1])
        b("<Control-w>", lambda e: (self.tutup_tab() if self.tab() == 0 else None, "break")[1])
        for n_ in range(1, 10):
            b("<Alt-Key-%d>" % n_, lambda e, n_=n_: (self.pilih_tab(n_ - 1) if self.tab() == 0 else None, "break")[1])
        b("<Alt-Left>", lambda e: (self.geser_hari(-1) if self.tab() == 1 else None, "break")[1])
        b("<Alt-Right>", lambda e: (self.geser_hari(1) if self.tab() == 1 else None, "break")[1])
        b("<F9>", lambda e: (self.ganti_printer(), "break")[1])
        b("<F7>", self.a_hapus); b("<Control-s>", self.a_simpan)

    def a_hapus(self, e=None):
        {0: self.hapus_item, 1: self.hapus_trx, 2: self.hapus_barang}.get(self.tab(), lambda: None)()
        return "break"

    def a_simpan(self, e=None):
        {1: self.catat, 2: self.simpan_barang}.get(self.tab(), lambda: None)()
        return "break"

    def build_help(self):
        t = tk.Text(self.t_help, wrap="word", font=("Consolas", 11), padx=15, pady=10)
        t.insert("1.0", BANTUAN); t.config(state="disabled")
        t.pack(fill="both", expand=True)

    # ---------- BARANG ----------
    def build_brg(self):
        f = self.t_brg
        top = ttk.Frame(f); top.pack(fill="x", padx=10, pady=8)
        self.b_nama, self.b_harga, self.b_modal = tk.StringVar(), tk.StringVar(), tk.StringVar()
        ttk.Label(top, text="Nama barang/jasa").pack(side="left")
        ttk.Entry(top, textvariable=self.b_nama, width=28).pack(side="left", padx=5)
        ttk.Label(top, text="Harga jual").pack(side="left")
        ttk.Entry(top, textvariable=self.b_harga, width=10).pack(side="left", padx=5)
        ttk.Label(top, text="Modal").pack(side="left")
        ttk.Entry(top, textvariable=self.b_modal, width=10).pack(side="left", padx=5)
        ttk.Button(top, text="Simpan/Tambah (Ctrl+S)", command=self.simpan_barang).pack(side="left", padx=3)
        ttk.Button(top, text="Hapus terpilih (F7)", command=self.hapus_barang).pack(side="left", padx=3)
        self.tv_brg = ttk.Treeview(f, columns=("nama", "harga", "modal", "laba"), show="headings", height=20)
        for c, t in (("nama", "Nama"), ("harga", "Harga jual"), ("modal", "Modal"), ("laba", "Laba/unit")):
            self.tv_brg.heading(c, text=t)
        self.tv_brg.pack(fill="both", expand=True, padx=10, pady=5)
        pasang_garis(self.tv_brg, ("harga", "modal", "laba"))
        self.tv_brg.bind("<<TreeviewSelect>>", self.pilih_barang)

    def load_items(self):
        r = self.safe(lambda: api("GET", "items", "?select=*&order=name"))
        self.items = r or []
        self.tv_brg.delete(*self.tv_brg.get_children())
        for i in self.items:
            self.tv_brg.insert("", "end", iid=str(i["id"]), values=(i["name"], rp(i["price"]), rp(i.get("cost") or 0), rp(float(i["price"]) - float(i.get("cost") or 0))))
        self.filter()

    def pilih_barang(self, _):
        s = self.tv_brg.selection()
        if s:
            i = next(x for x in self.items if str(x["id"]) == s[0])
            self.b_nama.set(i["name"]); self.b_harga.set(int(i["price"])); self.b_modal.set(int(i.get("cost") or 0))

    def simpan_barang(self):
        try:
            nama, harga = self.b_nama.get().strip(), float(self.b_harga.get())
            modal = float(self.b_modal.get() or 0)
        except ValueError:
            return messagebox.showwarning("Cek", "Harga harus angka")
        if not nama:
            return
        ada = next((x for x in self.items if x["name"].lower() == nama.lower()), None)
        if ada:
            self.safe(lambda: api("PATCH", "items", "?id=eq.%s" % ada["id"], {"name": nama, "price": harga, "cost": modal}))
        else:
            self.safe(lambda: api("POST", "items", "", {"name": nama, "price": harga, "cost": modal}))
        self.load_items()

    def hapus_barang(self):
        s = self.tv_brg.selection()
        if s and messagebox.askyesno("Hapus", "Hapus barang terpilih?"):
            self.safe(lambda: api("DELETE", "items", "?id=eq." + s[0]))
            self.load_items()

    # ---------- KASIR ----------
    def build_kasir(self):
        f = self.t_kasir
        self.tabbar = tk.Frame(f, bg="#f3f5f9"); self.tabbar.pack(fill="x", padx=10, pady=(8, 0))
        top = ttk.Frame(f); top.pack(fill="x", padx=10, pady=(8, 2))
        ttk.Label(top, text="Cari barang (F2)").pack(side="left")
        self.q = tk.StringVar()
        self.ent = ttk.Entry(top, textvariable=self.q, width=34)
        self.ent.pack(side="left", padx=5)
        ttk.Label(top, text="Qty").pack(side="left")
        self.qty = tk.StringVar(value="1")
        self.sp_qty = ttk.Spinbox(top, from_=1, to=9999, textvariable=self.qty, width=6)
        self.sp_qty.pack(side="left", padx=5)
        self.lbl_hasil = ttk.Label(top, text="", width=17, foreground="#2563eb")
        self.lbl_hasil.pack(side="left")
        self.qty.trace_add("write", lambda *a: self.hasil_qty())
        ttk.Button(top, text="+ Tambah (Enter)", command=self.tambah).pack(side="left", padx=3)
        ttk.Button(top, text="Barang bebas (F3)", command=self.tambah_bebas).pack(side="left", padx=3)
        self.lb = tk.Listbox(f, height=4, exportselection=False, font=("Segoe UI", 11), relief="flat", highlightthickness=1,
                             highlightbackground="#d5dbe9", selectbackground="#2563eb", selectforeground="#ffffff")
        self.lb.pack(fill="x", padx=10, pady=(0, 6))
        self.sp_qty.bind("<Return>", lambda e: self.enter_qty())
        self.sp_qty.bind("<FocusIn>", lambda e: self.after_idle(lambda: self.sp_qty.selection_range(0, "end")))
        self.ent.bind("<KeyRelease>", self.on_key)
        self.ent.bind("<Return>", lambda e: self.tambah())
        self.ent.bind("<Down>", lambda e: self.geser(1)); self.ent.bind("<Up>", lambda e: self.geser(-1))
        self.ent.bind("<Escape>", lambda e: (self.q.set(""), self.filter()))
        self.lb.bind("<Double-1>", lambda e: self.tambah())

        self.tv = ttk.Treeview(f, columns=("n", "h", "q", "s"), show="headings", height=6)
        for c, t, w in (("n", "Barang", 380), ("h", "Harga", 130), ("q", "Qty", 60), ("s", "Subtotal", 140)):
            self.tv.heading(c, text=t); self.tv.column(c, width=w)
        self.tv.pack(fill="both", expand=True, padx=10)
        pasang_garis(self.tv, ("h", "s")); self.tv.column("q", anchor="center")
        self.tv.bind("<Return>", lambda e: self.edit_harga()); self.tv.bind("<Double-1>", lambda e: self.edit_harga())
        self.tv.bind("<Delete>", lambda e: self.hapus_item())
        for ks in ("<plus>", "<KP_Add>"):
            self.tv.bind(ks, lambda e: self.ubah_qty(1))
        for ks in ("<minus>", "<KP_Subtract>"):
            self.tv.bind(ks, lambda e: self.ubah_qty(-1))

        bt = ttk.Frame(f); bt.pack(fill="x", padx=10, pady=8)
        kiri = ttk.Frame(bt); kiri.pack(side="left", anchor="n")
        for n, (txt, fn) in enumerate((("Qty +1 (F5)", lambda: self.ubah_qty(1)), ("Qty -1 (F6)", lambda: self.ubah_qty(-1)),
                                       ("Edit Harga (F4)", self.edit_harga), ("Hapus Item (F7)", self.hapus_item),
                                       ("Kosongkan (F8)", self.kosong), ("Ganti Printer (F9)", self.ganti_printer))):
            ttk.Button(kiri, text=txt, command=fn).grid(row=n // 3, column=n % 3, padx=3, pady=3, sticky="ew")
        self.lbl_prn = ttk.Label(kiri, text="")
        self.lbl_prn.grid(row=2, column=0, columnspan=3, sticky="w", padx=3, pady=(6, 0))
        self.info_printer()
        card = ttk.Frame(bt, style="Card.TFrame", padding=14); card.pack(side="right")
        ttk.Label(card, text="TOTAL", style="Card.TLabel").grid(row=0, column=0, sticky="w")
        self.lbl_total = ttk.Label(card, text="Rp 0", style="Total.TLabel")
        self.lbl_total.grid(row=0, column=1, sticky="e", padx=(30, 0))
        ttk.Label(card, text="Metode (F11)", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=4)
        self.metode = tk.StringVar(value="Cash")
        cb = ttk.Combobox(card, textvariable=self.metode, values=["Cash", "QRIS", "Transfer"], state="readonly", width=14,
                          font=("Segoe UI", 12))
        cb.grid(row=1, column=1, sticky="e", pady=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.atur_metode())
        ttk.Label(card, text="Uang diterima (F10)", style="Card.TLabel").grid(row=2, column=0, sticky="w", pady=4)
        self.terima = tk.StringVar()
        self.ent_terima = ttk.Entry(card, textvariable=self.terima, width=16, justify="right", font=("Segoe UI", 13))
        self.ent_terima.grid(row=2, column=1, sticky="e", pady=4)
        ttk.Label(card, text="Kembalian", style="Card.TLabel").grid(row=3, column=0, sticky="w")
        self.lbl_kembali = ttk.Label(card, text="Rp 0", style="Kembali.TLabel")
        self.lbl_kembali.grid(row=3, column=1, sticky="e")
        ttk.Label(card, text="Laba transaksi", style="Card.TLabel").grid(row=4, column=0, sticky="w", pady=(4, 0))
        self.lbl_laba = ttk.Label(card, text="Rp 0", style="Card.TLabel", foreground="#7c3aed", font=("Segoe UI", 11, "bold"))
        self.lbl_laba.grid(row=4, column=1, sticky="e", pady=(4, 0))
        ttk.Button(card, text="Uang Pas", command=self.uang_pas).grid(row=5, column=0, pady=(10, 0), sticky="ew")
        ttk.Button(card, text="BAYAR (F12)", style="Accent.TButton", command=self.bayar).grid(
            row=5, column=1, pady=(10, 0), sticky="ew", padx=(30, 0))
        self.ent_terima.bind("<KeyRelease>", lambda e: self.hitung())
        self.ent_terima.bind("<Return>", lambda e: self.bayar())
        for w_ in (self.ent, self.ent_terima):
            w_.bind("<Control-t>", lambda e: (self.tab_baru(), "break")[1])
        self.gambar_tab()

    def enter_qty(self):
        """Enter di kolom Qty = tambahkan barang yang tersorot di daftar (sama seperti Enter di kolom cari)."""
        self.tambah()
        return "break"

    def on_key(self, e):
        if e.keysym not in ("Up", "Down", "Return", "Escape", "Tab"):
            self.filter()

    def filter(self):
        self.pilih_manual = False
        q = self.q.get().strip().lower()
        m = [i for i in self.items if q in i["name"].lower()]
        m.sort(key=lambda i: (not i["name"].lower().startswith(q), i["name"].lower()))
        self.cocok = m
        self.lb.delete(0, "end")
        for i in m:
            self.lb.insert("end", "%s   -   %s" % (i["name"], rp(i["price"])))
        if m:
            self.lb.selection_set(0)

    def geser(self, d):
        if self.cocok:
            c = self.lb.curselection()
            i = max(0, min((c[0] if c else -1) + d, len(self.cocok) - 1))
            self.lb.selection_clear(0, "end"); self.lb.selection_set(i); self.lb.see(i)
            self.pilih_manual = True
        return "break"

    def hasil_qty(self):
        """Tampilkan hasil hitungan di sebelah kolom Qty saat yang diketik berupa ekspresi."""
        t = self.qty.get().strip()
        if not t or re.fullmatch(r"\d+", t):
            return self.lbl_hasil.config(text="")
        v = hitung_ekspresi(t)
        if v is None:
            self.lbl_hasil.config(text="= ?", foreground="#dc2626")
        elif v > 99999:
            self.lbl_hasil.config(text="= terlalu besar", foreground="#dc2626")
        elif float(v).is_integer():
            self.lbl_hasil.config(text="= %d" % v, foreground="#2563eb")
        else:
            self.lbl_hasil.config(text="= %d (dibulatkan)" % int(v + 0.5), foreground="#2563eb")

    def jumlah(self):
        """Nilai kolom Qty (boleh hitungan, mis. 3*20+5). None jika tidak valid."""
        teks = self.qty.get()
        v = hitung_ekspresi(teks)
        if v is None or v < 0.5 or v > 99999:
            messagebox.showwarning("Qty tidak valid", "Isi kolom Qty dengan angka atau hitungan, mis. 12 atau 3*20+5 "
                                   "(hasil 1 - 99999).\nYang terbaca: '%s'" % teks)
            self.sp_qty.focus_set()
            return None
        return int(v + 0.5)

    def masukkan(self, nama, harga, q, modal=0):
        self.modal[nama] = modal
        for k, it in enumerate(self.cart):
            if it[0] == nama and it[1] == harga:
                it[2] += q
                return self.draw(k)
        self.cart.append([nama, harga, q])
        self.draw(len(self.cart) - 1)

    def tambah(self):
        if not self.cocok:
            return messagebox.showinfo("Info", "Tidak ada barang yang cocok.\nGunakan 'Barang bebas' (F3).")
        c = self.lb.curselection()
        i = self.cocok[c[0] if c else 0]
        q = self.jumlah()
        if q is None:
            return
        self.masukkan(i["name"], float(i["price"]), q, float(i.get("cost") or 0))
        self.q.set(""); self.qty.set("1"); self.filter(); self.ent.focus_set()

    def tambah_bebas(self):
        q = self.jumlah()
        if q is None:
            return
        n = simpledialog.askstring("Barang bebas", "Nama barang/jasa:")
        h = simpledialog.askfloat("Barang bebas", "Harga satuan:") if n else None
        m = simpledialog.askfloat("Barang bebas", "Modal/harga beli satuan (0 jika tidak ada):", initialvalue=0) if (n and h is not None) else None
        if n and h is not None:
            self.masukkan(n, h, q, m or 0)

    def sel(self, ketat=False):
        s = self.tv.selection()
        if s:
            return int(s[0])
        return None if ketat or not self.cart else len(self.cart) - 1

    def ubah_qty(self, d):
        i = self.sel()
        if i is not None:
            self.cart[i][2] += d
            if self.cart[i][2] <= 0:
                del self.cart[i]
            self.draw(i)

    def edit_harga(self):
        i = self.sel()
        if i is not None:
            h = simpledialog.askfloat("Edit Harga", "Harga baru untuk %s:" % self.cart[i][0], initialvalue=self.cart[i][1])
            if h is not None:
                self.cart[i][1] = h
            self.draw(i)

    def hapus_item(self):
        i = self.sel(True)
        if i is not None:
            del self.cart[i]; self.draw(i)

    def kosong(self):
        self.cart = []; self.draw()

    def total(self):
        return sum(h * q for _, h, q in self.cart)

    def draw(self, pilih=None):
        self.tv.delete(*self.tv.get_children())
        for k, (n, h, q) in enumerate(self.cart):
            self.tv.insert("", "end", iid=str(k), values=(n, rp(h), q, rp(h * q)))
        if pilih is not None and self.cart:
            p = str(min(pilih, len(self.cart) - 1))
            self.tv.selection_set(p); self.tv.focus(p); self.tv.see(p)
        self.lbl_total.config(text=rp(self.total())); self.hitung()
        if hasattr(self, "tabbar"):
            self.after_idle(self.gambar_tab)

    def angka(self, s):
        s = s.replace("Rp", "").replace(".", "").replace(",", "").strip()
        return float(s) if s else None

    def laba(self):
        return sum((h - self.modal.get(n, 0)) * q for n, h, q in self.cart)

    def atur_metode(self):
        self.ent_terima.config(state="normal" if self.metode.get() == "Cash" else "disabled")
        self.hitung()

    def ganti_metode(self):
        v = ["Cash", "QRIS", "Transfer"]
        self.metode.set(v[(v.index(self.metode.get()) + 1) % 3]); self.atur_metode()

    def hitung(self):
        self.lbl_laba.config(text=rp(self.laba()))
        if self.metode.get() != "Cash":
            self.terima.set(str(int(self.total())))
            self.lbl_kembali.config(text="Rp 0", foreground="#16a34a")
            return
        try:
            d = self.angka(self.terima.get())
        except ValueError:
            d = None
        if d is None:
            self.lbl_kembali.config(text="Rp 0", foreground="#16a34a")
        else:
            x = d - self.total()
            self.lbl_kembali.config(text=rp(x) if x >= 0 else "Kurang " + rp(-x),
                                    foreground="#16a34a" if x >= 0 else "#dc2626")

    def uang_pas(self):
        self.terima.set(str(int(self.total()))); self.hitung(); self.ent_terima.focus_set()

    # ---------- PRINTER ----------
    def info_printer(self):
        self.lbl_prn.config(text="Printer struk: " + (CFG.get("printer") or "belum dipilih"))

    def pilih_printer(self):
        names = daftar_printer()
        if not names:
            messagebox.showwarning("Printer", "Tidak ada printer terdeteksi di komputer ini.")
            return None
        d = tk.Toplevel(self); d.title("Pilih Printer Struk"); d.transient(self); d.grab_set()
        ttk.Label(d, text="Struk dicetak ke printer mana?").pack(padx=15, pady=(12, 4), anchor="w")
        v = tk.StringVar(value=CFG.get("printer") if CFG.get("printer") in names else names[0])
        ttk.Combobox(d, textvariable=v, values=names, state="readonly", width=46).pack(padx=15)
        jd = tk.BooleanVar(value=True)
        ttk.Checkbutton(d, text="Jadikan printer default struk", variable=jd).pack(anchor="w", padx=15, pady=6)
        hasil = {}

        def ok(_=None):
            hasil["p"], hasil["d"] = v.get(), jd.get(); d.destroy()
        ttk.Button(d, text="OK (Enter)", command=ok).pack(pady=(0, 12))
        d.bind("<Return>", ok); d.bind("<Escape>", lambda e: d.destroy())
        self.wait_window(d)
        if "p" not in hasil:
            return None
        if hasil["d"]:
            CFG["printer"] = hasil["p"]
            json.dump(CFG, open(CFG_PATH, "w", encoding="utf-8"), indent=2)
            self.info_printer()
        return hasil["p"]

    def ganti_printer(self):
        self.pilih_printer()

    # ---------- BAYAR ----------
    def struk_teks(self, now, tot, dibayar):
        b = [NAMA_TOKO.center(32), now.strftime("%d-%m-%Y %H:%M").center(32), "-" * 32]
        for n, h, q in self.cart:
            b += [n[:32], "  %d x %s = %s" % (q, rp(h), rp(h * q))]
        b += ["-" * 32, "TOTAL   : " + rp(tot), "METODE  : " + self.metode.get(), "BAYAR   : " + rp(dibayar),
              "KEMBALI : " + rp(dibayar - tot), "", "Terima kasih".center(32)]
        return "\n".join(b)

    def preview(self, teks):
        d = tk.Toplevel(self); d.title("Preview & Posisi Cetak"); d.transient(self); d.grab_set(); d.configure(bg="#f3f5f9")
        ttk.Label(d, text="Preview struk dan posisi cetak di kertas", font=("Segoe UI", 11, "bold")).grid(
            row=0, column=0, columnspan=2, padx=16, pady=(12, 6), sticky="w")
        t = tk.Text(d, width=34, height=min(26, teks.count("\n") + 2), font=("Consolas", 11), relief="flat", padx=12, pady=10)
        t.insert("1.0", teks); t.config(state="disabled"); t.grid(row=1, column=0, padx=(16, 8), sticky="n")
        kn = ttk.Frame(d); kn.grid(row=1, column=1, padx=(8, 16), sticky="n")
        c = CFG.get("cetak", {})
        pos = tk.StringVar(value=c.get("pos", "0,0"))
        dxv, dyv, fv = tk.StringVar(value=str(c.get("dx", 5))), tk.StringVar(value=str(c.get("dy", 5))), tk.StringVar(value=str(c.get("font", 9)))
        nama_pos = {"0,0": "Kiri atas (Top Left)", "0.5,0": "Tengah atas (Top Center)", "1,0": "Kanan atas (Top Right)",
                    "0,0.5": "Kiri tengah (Middle Left)", "0.5,0.5": "Tengah (Center)", "1,0.5": "Kanan tengah (Middle Right)",
                    "0,1": "Kiri bawah (Bottom Left)", "0.5,1": "Tengah bawah (Bottom Center)", "1,1": "Kanan bawah (Bottom Right)"}
        ttk.Label(kn, text="Posisi di kertas (seperti Corel):").pack(anchor="w")
        nm = ttk.Label(kn, text="", foreground="#2563eb")
        cv = tk.Canvas(kn, width=130, height=184, bg="#e5e9f2", highlightthickness=0)

        def angka(v, dflt):
            try:
                return float(v.get().replace(",", "."))
            except ValueError:
                return dflt

        def gambar(_=None):
            cv.delete("all")
            ax, ay = [float(z) for z in pos.get().split(",")]
            baris = teks.split("\n"); lw = max(len(z.rstrip()) for z in baris); fs = angka(fv, 9)
            bw, bh = lw * fs * 0.6 * 0.3528, len(baris) * fs * 1.2 * 0.3528
            x, y = hitung_posisi(ax, ay, angka(dxv, 0), angka(dyv, 0), bw, bh)
            s = 128 / 210.0
            cv.create_rectangle(1, 1, 129, 183, fill="#ffffff", outline="#9aa5b8")
            cv.create_rectangle(1 + x * s, 1 + y * s, 1 + (x + bw) * s, 1 + (y + bh) * s, fill="#93c5fd", outline="#2563eb")
            nm.config(text=nama_pos.get(pos.get(), ""))
        gr = ttk.Frame(kn); gr.pack(anchor="w", pady=4)
        simbol = ("↖", "↑", "↗", "←", "●", "→", "↙", "↓", "↘")
        n = 0
        for ri, rv in enumerate((0, 0.5, 1)):
            for ci, cvv in enumerate((0, 0.5, 1)):
                tk.Radiobutton(gr, text=simbol[n], variable=pos, value="%s,%s" % (cvv, rv), indicatoron=0, width=4,
                               font=("Segoe UI", 12), selectcolor="#93c5fd", command=gambar).grid(row=ri, column=ci, padx=1, pady=1)
                n += 1
        nm.pack(anchor="w")
        of = ttk.Frame(kn); of.pack(anchor="w", pady=6)
        for r_, (lbl, var) in enumerate((("Jarak tepi mendatar (mm)", dxv), ("Jarak tepi vertikal (mm)", dyv), ("Ukuran huruf (pt)", fv))):
            ttk.Label(of, text=lbl).grid(row=r_, column=0, sticky="w", pady=2)
            e = ttk.Entry(of, textvariable=var, width=6); e.grid(row=r_, column=1, padx=6)
            e.bind("<KeyRelease>", gambar); e.bind("<Return>", lambda ev: (gambar(), "break")[1])
        cv.pack(anchor="w", pady=(4, 0))
        ttk.Label(kn, text="Gambaran skematis kertas A4", foreground="#6b7280").pack(anchor="w")
        ttk.Label(d, text="Printer: " + (CFG.get("printer") or "(belum dipilih)")).grid(row=2, column=0, columnspan=2, pady=6)
        hasil = {}

        def pilih(v):
            if v == "cetak":
                ax, ay = [float(z) for z in pos.get().split(",")]
                dx, dy, fs = angka(dxv, 5), angka(dyv, 5), min(max(angka(fv, 9), 5), 20)
                CFG["cetak"] = {"pos": pos.get(), "dx": dx, "dy": dy, "font": fs}
                try:
                    json.dump(CFG, open(CFG_PATH, "w", encoding="utf-8"), indent=2)
                except OSError:
                    pass
                self.pos_cetak = {"ax": ax, "ay": ay, "dx": dx if ax < 1 else -dx, "dy": dy if ay < 1 else -dy, "font": fs}
            hasil["v"] = v; d.destroy()
        bt = ttk.Frame(d); bt.grid(row=3, column=0, columnspan=2, pady=(0, 12))
        ttk.Button(bt, text="Cetak & Simpan (Enter)", style="Accent.TButton", command=lambda: pilih("cetak")).pack(side="left", padx=4)
        ttk.Button(bt, text="Simpan tanpa cetak", command=lambda: pilih("simpan")).pack(side="left", padx=4)
        ttk.Button(bt, text="Batal (Esc)", command=d.destroy).pack(side="left", padx=4)
        d.bind("<Return>", lambda e: pilih("cetak")); d.bind("<Escape>", lambda e: d.destroy())
        gambar(); d.focus_set(); self.wait_window(d)
        return hasil.get("v")

    def bayar(self):
        if not self.cart:
            return
        tot = self.total()
        try:
            dibayar = self.angka(self.terima.get())
        except ValueError:
            return messagebox.showwarning("Cek", "Uang diterima harus angka")
        if dibayar is None or self.metode.get() != "Cash":
            dibayar = tot
        if dibayar < tot:
            return messagebox.showwarning("Kurang", "Uang diterima kurang %s" % rp(tot - dibayar))
        teks = self.struk_teks(datetime.now(), tot, dibayar)
        aksi = self.preview(teks)
        if not aksi:
            return
        printer = None
        if aksi == "cetak":
            printer = CFG.get("printer") or self.pilih_printer()
            if not printer and not messagebox.askyesno("Tanpa struk", "Printer belum dipilih.\nSimpan transaksi tanpa cetak struk?"):
                return
        ket = "; ".join("%s x%d @%d" % (n, q, h) for n, h, q in self.cart)
        ok = self.safe(lambda: api("POST", "transactions", "", {
            "type": "income", "category": "Kasir", "description": ket, "amount": tot,
            "payment_method": self.metode.get(), "profit": self.laba()}) or True)
        if ok is None:
            return
        if printer:
            ok_cetak, pesan = cetak_teks(teks, printer, self.pos_cetak)
            if not ok_cetak:
                messagebox.showwarning("Cetak gagal", "Transaksi sudah tersimpan, tetapi struk tidak tercetak:\n%s\n\nCek pilihan printer (F9)." % pesan)
            elif pesan:
                messagebox.showinfo("Cetak", pesan)
        messagebox.showinfo("Selesai", "Kembalian: " + rp(dibayar - tot))
        self.cart = []; self.modal = {}; self.metode.set("Cash"); self.atur_metode(); self.terima.set("")
        self.draw(); self.ke_hari_ini(); self.tutup_tab()

    # ---------- TRANSAKSI ----------
    def build_trx(self):
        f = self.t_trx
        top = ttk.Frame(f); top.pack(fill="x", padx=10, pady=8)
        self.x_tipe = tk.StringVar(value="income")
        self.x_kat, self.x_ket, self.x_jml = tk.StringVar(), tk.StringVar(), tk.StringVar()
        ttk.Combobox(top, textvariable=self.x_tipe, values=["income", "expense"], width=9, state="readonly").pack(side="left")
        for lbl, var, w in (("Kategori", self.x_kat, 14), ("Keterangan", self.x_ket, 26), ("Jumlah", self.x_jml, 12)):
            ttk.Label(top, text=lbl).pack(side="left", padx=(8, 2))
            ttk.Entry(top, textvariable=var, width=w).pack(side="left")
        ttk.Button(top, text="Catat (Ctrl+S)", command=self.catat).pack(side="left", padx=8)
        ttk.Button(top, text="Hapus terpilih (F7)", command=self.hapus_trx).pack(side="left")
        ex = ttk.Frame(f); ex.pack(fill="x", padx=10, pady=(0, 6))
        ttk.Label(ex, text="Ekspor PDF per").pack(side="left")
        self.x_per = tk.StringVar(value="Bulan")
        ttk.Combobox(ex, textvariable=self.x_per, values=["Hari", "Minggu", "Bulan", "Tahun"], width=8, state="readonly").pack(side="left", padx=5)
        ttk.Label(ex, text="tanggal acuan (YYYY-MM-DD)").pack(side="left", padx=(8, 2))
        self.x_acu = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))
        ttk.Entry(ex, textvariable=self.x_acu, width=12).pack(side="left")
        ttk.Button(ex, text="Ekspor PDF (Ctrl+P)", style="Accent.TButton", command=self.ekspor_pdf).pack(side="left", padx=8)
        self.x_view = tk.StringVar(value="riwayat")
        ttk.Radiobutton(ex, text="Rekap per hari", variable=self.x_view, value="rekap", command=self.ganti_view).pack(side="right", padx=4)
        ttk.Radiobutton(ex, text="Riwayat", variable=self.x_view, value="riwayat", command=self.ganti_view).pack(side="right", padx=4)
        self.lbl_sum = ttk.Label(f, text="", font=("Arial", 11, "bold")); self.lbl_sum.pack(anchor="w", padx=10)
        nav = ttk.Frame(f); nav.pack(fill="x", padx=10, pady=(2, 4))
        self.tgl_riwayat = tk.StringVar(value=hari_ini()); self._hari = hari_ini()
        ttk.Button(nav, text="◀", width=3, command=lambda: self.geser_hari(-1)).pack(side="left")
        ttk.Label(nav, text="Tanggal (YYYY-MM-DD):").pack(side="left", padx=(8, 2))
        te = ttk.Entry(nav, textvariable=self.tgl_riwayat, width=12, justify="center"); te.pack(side="left")
        te.bind("<Return>", lambda e: self.load_trx())
        ttk.Button(nav, text="▶", width=3, command=lambda: self.geser_hari(1)).pack(side="left", padx=(2, 4))
        ttk.Button(nav, text="Tampilkan", command=self.load_trx).pack(side="left", padx=2)
        ttk.Button(nav, text="Hari ini", command=self.ke_hari_ini).pack(side="left", padx=2)
        self.lbl_tgl = ttk.Label(nav, text="", font=("Segoe UI", 10, "bold")); self.lbl_tgl.pack(side="left", padx=10)
        self.lbl_hari = ttk.Label(f, text="", font=("Segoe UI", 12, "bold"), foreground="#16a34a")
        self.lbl_hari.pack(side="bottom", anchor="e", padx=14, pady=6)
        self.tv_trx = ttk.Treeview(f, columns=("w", "t", "k", "m", "d", "j", "l"), show="headings", height=20)
        for c, t, w in (("w", "Waktu", 120), ("t", "Tipe", 60), ("k", "Kategori", 80), ("m", "Bayar", 80),
                        ("d", "Keterangan", 330), ("j", "Jumlah", 100), ("l", "Laba", 100)):
            self.tv_trx.heading(c, text=t); self.tv_trx.column(c, width=w)
        self.tv_trx.pack(fill="both", expand=True, padx=10, pady=5)
        pasang_garis(self.tv_trx, ("j", "l"))
        self.tv_rek = ttk.Treeview(f, columns=("t", "n", "m", "k", "l"), show="headings", height=20)
        for c, t, w in (("t", "Tanggal", 140), ("n", "Transaksi", 90), ("m", "Pemasukan", 160),
                        ("k", "Pengeluaran", 160), ("l", "Laba penjualan", 160)):
            self.tv_rek.heading(c, text=t); self.tv_rek.column(c, width=w)
        pasang_garis(self.tv_rek, ("n", "m", "k", "l"))

    def catat(self):
        try:
            j = float(self.x_jml.get())
        except ValueError:
            return messagebox.showwarning("Cek", "Jumlah harus angka")
        self.safe(lambda: api("POST", "transactions", "", {"type": self.x_tipe.get(), "category": self.x_kat.get(),
                                                             "description": self.x_ket.get(), "amount": j}))
        self.x_jml.set(""); self.x_ket.set(""); self.ke_hari_ini()

    def ekspor_pdf(self):
        try:
            acu = datetime.strptime(self.x_acu.get().strip(), "%Y-%m-%d")
        except ValueError:
            return messagebox.showwarning("Cek", "Tanggal acuan harus berbentuk YYYY-MM-DD, contoh 2026-11-09")
        jenis = self.x_per.get()
        if jenis == "Hari":
            a = acu; b = a + timedelta(days=1)
            nama = "Hari %s" % a.strftime("%d-%m-%Y")
        elif jenis == "Minggu":
            a = acu - timedelta(days=acu.weekday()); b = a + timedelta(days=7)
            nama = "Minggu %s s/d %s" % (a.strftime("%d-%m-%Y"), (b - timedelta(days=1)).strftime("%d-%m-%Y"))
        elif jenis == "Bulan":
            a = acu.replace(day=1); b = (a + timedelta(days=32)).replace(day=1)
            nama = "Bulan %s" % a.strftime("%m-%Y")
        else:
            a = acu.replace(month=1, day=1); b = a.replace(year=a.year + 1)
            nama = "Tahun %d" % a.year
        q = "?select=*&order=created_at.asc&limit=10000&created_at=gte.%s&created_at=lt.%s" % (
            urllib.parse.quote(a.astimezone().isoformat()), urllib.parse.quote(b.astimezone().isoformat()))
        r = self.safe(lambda: api("GET", "transactions", q))
        if r is None:
            return
        if not r:
            return messagebox.showinfo("Kosong", "Tidak ada transaksi pada periode ini")
        m = k = lb = 0; pm = {}; baris = []; hr = {}
        fmt = "%-14s %-6s %-8s %-40s %13s %11s"
        rb = lambda n: "{:,.0f}".format(float(n)).replace(",", ".")
        for t in r:
            v = float(t["amount"]); inc = t["type"] == "income"
            if inc:
                m += v; p = t.get("payment_method") or "-"; pm[p] = pm.get(p, 0) + v
            else:
                k += v
            lab = t.get("profit"); lb += float(lab or 0)
            d = lokal(t["created_at"]).date(); z = hr.setdefault(d, [0, 0.0, 0.0, 0.0]); z[0] += 1
            if inc:
                z[1] += v
            else:
                z[2] += v
            z[3] += float(lab or 0)
            ket = textwrap.wrap(t.get("description") or t.get("category") or "-", 40) or [""]
            baris.append(fmt % (lokal(t["created_at"]).strftime("%d-%m-%y %H:%M"), "Masuk" if inc else "Keluar",
                                (t.get("payment_method") or "-")[:8], ket[0], rb(v), "-" if lab is None else rb(lab)))
            baris += [" " * 31 + x for x in ket[1:]]
        ringkas = ["Jumlah transaksi : %d" % len(r), "Pemasukan        : " + rp(m), "Pengeluaran      : " + rp(k),
                   "Saldo            : " + rp(m - k), "Laba penjualan   : " + rp(lb)]
        ringkas += ["Pemasukan %-8s : %s" % (p, rp(v)) for p, v in sorted(pm.items())]
        if jenis != "Hari":
            ringkas += ["", "REKAP PER HARI", "%-12s %5s %15s %15s %15s" % ("Tanggal", "Trx", "Pemasukan", "Pengeluaran", "Laba")]
            ringkas += ["%-12s %5d %15s %15s %15s" % (d.strftime("%d-%m-%Y"), z[0], rb(z[1]), rb(z[2]), rb(z[3]))
                        for d, z in sorted(hr.items())]
        path = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf")],
                                            initialfile=("Riwayat %s.pdf" % nama).replace("/", "-"))
        if not path:
            return
        tulis_pdf(path, NAMA_TOKO + " - Riwayat Transaksi",
                  "Periode: %s   |   Dicetak: %s" % (nama, datetime.now().strftime("%d-%m-%Y %H:%M")),
                  ringkas, fmt % ("Waktu", "Tipe", "Bayar", "Keterangan", "Jumlah", "Laba"), baris)
        try:
            os.startfile(path)
        except Exception:
            messagebox.showinfo("PDF", "Tersimpan: " + path)

    def ganti_view(self):
        self.tv_trx.pack_forget(); self.tv_rek.pack_forget()
        w = self.tv_rek if self.x_view.get() == "rekap" else self.tv_trx
        w.pack(fill="both", expand=True, padx=10, pady=5)

    def toggle_view(self):
        self.nb.select(1)
        self.x_view.set("riwayat" if self.x_view.get() == "rekap" else "rekap"); self.ganti_view()

    def load_rekap(self):
        awal = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=30)
        q = "?select=*&order=created_at.desc&limit=5000&created_at=gte." + urllib.parse.quote(awal.astimezone().isoformat())
        r = self.safe(lambda: api("GET", "transactions", q)) or []
        hr = {}
        for t in r:
            d = lokal(t["created_at"]).date(); z = hr.setdefault(d, [0, 0, 0, 0])
            z[0] += 1
            if t["type"] == "income":
                z[1] += t["amount"]
            else:
                z[2] += t["amount"]
            z[3] += t.get("profit") or 0
        self.tv_rek.delete(*self.tv_rek.get_children())
        for d, z in sorted(hr.items(), reverse=True):
            self.tv_rek.insert("", "end", values=(d.strftime("%d-%m-%Y"), z[0], rp(z[1]), rp(z[2]), rp(z[3])))
        h = hr.get(datetime.now().date(), [0, 0, 0, 0])
        self.lbl_hari.config(text="Total pemasukan hari ini: " + rp(h[1]))

    def hapus_trx(self):
        s = self.tv_trx.selection()
        if s and messagebox.askyesno("Hapus", "Hapus transaksi terpilih?"):
            self.safe(lambda: api("DELETE", "transactions", "?id=eq." + s[0]))
            self.load_trx()

    def tgl_pilih(self):
        try:
            return datetime.strptime(self.tgl_riwayat.get().strip(), "%Y-%m-%d")
        except ValueError:
            return None

    def geser_hari(self, d):
        t = (self.tgl_pilih() or datetime.now()) + timedelta(days=d)
        if t.date() > datetime.now().date():
            t = datetime.now()
        self.tgl_riwayat.set(t.strftime("%Y-%m-%d")); self.load_trx()

    def ke_hari_ini(self):
        self.tgl_riwayat.set(hari_ini()); self._hari = hari_ini(); self.load_trx()

    def tab_berubah(self, _=None):
        if self.tab() == 1 and hari_ini() != self._hari:
            if self.tgl_riwayat.get() == self._hari:
                self.tgl_riwayat.set(hari_ini())
            self._hari = hari_ini(); self.load_trx()

    def load_trx(self):
        t = self.tgl_pilih()
        if t is None:
            messagebox.showwarning("Cek", "Tanggal harus berbentuk YYYY-MM-DD, contoh %s" % hari_ini())
            t = datetime.now(); self.tgl_riwayat.set(hari_ini())
        a = t.replace(hour=0, minute=0, second=0, microsecond=0); b = a + timedelta(days=1)
        q = "?select=*&order=created_at.desc&limit=5000&created_at=gte.%s&created_at=lt.%s" % (
            urllib.parse.quote(a.astimezone().isoformat()), urllib.parse.quote(b.astimezone().isoformat()))
        r = self.safe(lambda: api("GET", "transactions", q)) or []
        self.tv_trx.delete(*self.tv_trx.get_children())
        m = k = lb = 0
        for t in r:
            lab = t.get("profit")
            self.tv_trx.insert("", "end", iid=str(t["id"]), values=(
                lokal(t["created_at"]).strftime("%d-%m-%y %H:%M"), "Masuk" if t["type"] == "income" else "Keluar",
                t.get("category") or "", t.get("payment_method") or "-", t.get("description") or "", rp(t["amount"]),
                "-" if lab is None else rp(lab)))
            if t["type"] == "income": m += t["amount"]
            else: k += t["amount"]
            lb += lab or 0
        self.lbl_tgl.config(text="%s, %s%s%s" % (NAMA_HARI[a.weekday()], a.strftime("%d-%m-%Y"),
                                                 "  (hari ini)" if a.date() == datetime.now().date() else "",
                                                 "" if r else "  -  belum ada transaksi"))
        self.lbl_sum.config(text="Pemasukan %s  |  Pengeluaran %s  |  Saldo %s  |  Laba penjualan %s"
                            % (rp(m), rp(k), rp(m - k), rp(lb)))
        self.load_rekap()


if __name__ == "__main__":
    a = App()
    if a.ok:
        a.mainloop()
    else:
        a.destroy()
