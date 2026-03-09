"""
Gemini Chat Transkript Cikarici
--------------------------------
Chrome'daki mevcut oturumun cookie'lerini okur.
Chrome'u kapatmaya veya giris yapmaya gerek yoktur.
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import json
import os
import sys
import subprocess
import shutil
import sqlite3
import base64
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path


# ---------------------------------------------------------------------------
# Bagimlilik kurulumu
# ---------------------------------------------------------------------------

def _kurulum_kontrol(log_cb=None):
    def _log(m):
        print(f"[Kurulum] {m}")
        if log_cb:
            log_cb(m)

    gerekli = {
        "playwright":   "playwright",
        "fpdf2":        "fpdf",
        "pywin32":      "win32crypt",
        "pycryptodome": "Cryptodome",
    }
    eksik = []
    for paket, modul in gerekli.items():
        try:
            __import__(modul)
        except ImportError:
            eksik.append(paket)

    if eksik:
        _log(f"Eksik paketler kuruluyor: {', '.join(eksik)}")
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "--quiet"] + eksik,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        _log("Paketler kuruldu.")

    # Playwright Chromium binary
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            b.close()
    except Exception:
        _log("Playwright Chromium binary indiriliyor (~120 MB, bir kez yapilir)...")
        subprocess.check_call(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        _log("Chromium hazir.")


# ---------------------------------------------------------------------------
# Font yonetimi
# ---------------------------------------------------------------------------

_FONT_DIR = Path(__file__).parent / "fonts"
_FONT_URLS = {
    "DejaVuSans.ttf":
        "https://github.com/dejavu-fonts/dejavu-fonts/raw/master/ttf/DejaVuSans.ttf",
    "DejaVuSans-Bold.ttf":
        "https://github.com/dejavu-fonts/dejavu-fonts/raw/master/ttf/DejaVuSans-Bold.ttf",
}

def _fontlari_hazirla(log_cb=None):
    def _log(m):
        if log_cb: log_cb(m)
    _FONT_DIR.mkdir(exist_ok=True)
    for dosya, url in _FONT_URLS.items():
        hedef = _FONT_DIR / dosya
        if not hedef.exists():
            _log(f"Font indiriliyor: {dosya}")
            try:
                urllib.request.urlretrieve(url, hedef)
            except Exception as e:
                _log(f"Font indirilemedi: {e}")
                return False
    return True

def _font_yolu(dosya):
    p = _FONT_DIR / dosya
    return str(p) if p.exists() else None


# ---------------------------------------------------------------------------
# Chrome cookie cekme  (DPAPI + AES-GCM, Chrome v80+)
# ---------------------------------------------------------------------------

def _chrome_localapp_yollari():
    """Chrome ve Edge icin olasiliklari doner."""
    la = os.environ.get("LOCALAPPDATA", "")
    rp = os.environ.get("APPDATA", "")
    return [
        Path(la) / "Google"    / "Chrome"      / "User Data",
        Path(la) / "Google"    / "Chrome Beta"  / "User Data",
        Path(la) / "BraveSoftware" / "Brave-Browser" / "User Data",
        Path(rp) / "Opera Software" / "Opera Stable",
    ]


def chrome_cookie_al(log_cb=None):
    """
    Chrome'un cookie dosyasindan google.com / gemini.google.com
    cookie'lerini ceker ve Playwright'a verilecek formatta doner.
    Chrome acik olsa bile calisir (gecici kopya kullanilir).
    """
    def _log(m):
        print(f"[Cookie] {m}")
        if log_cb: log_cb(m)

    try:
        import win32crypt
        from Cryptodome.Cipher import AES
    except ImportError:
        _log("pywin32 / pycryptodome kurulu degil, cookie okuma atlandi.")
        return []

    for kok in _chrome_localapp_yollari():
        local_state_dosya = kok / "Local State"
        if not local_state_dosya.exists():
            continue

        _log(f"Chrome profili bulundu: {kok}")

        # AES anahtarini al
        try:
            with open(local_state_dosya, "r", encoding="utf-8") as f:
                ls = json.load(f)
            enc_key_b64 = ls.get("os_crypt", {}).get("encrypted_key", "")
            if not enc_key_b64:
                continue
            enc_key = base64.b64decode(enc_key_b64)[5:]  # "DPAPI" onekini at
            aes_key = win32crypt.CryptUnprotectData(enc_key, None, None, None, 0)[1]
        except Exception as e:
            _log(f"AES anahtari alinamadi: {e}")
            continue

        # Cookie dosyasi
        for alt in ["Default/Network/Cookies", "Default/Cookies"]:
            cookie_dosya = kok / alt.replace("/", os.sep)
            if cookie_dosya.exists():
                break
        else:
            _log("Cookie dosyasi bulunamadi.")
            continue

        # Kilitli olabilir — gecici kopyayla calis
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
        tmp.close()
        try:
            shutil.copy2(cookie_dosya, tmp.name)
        except Exception as e:
            _log(f"Cookie dosyasi kopyalanamadi: {e}")
            os.unlink(tmp.name)
            continue

        cookies = []
        try:
            conn = sqlite3.connect(tmp.name)
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            cur.execute("""
                SELECT host_key, name, encrypted_value, path,
                       expires_utc, is_secure, is_httponly
                FROM cookies
                WHERE host_key LIKE '%.google.com'
                   OR host_key LIKE 'gemini.google.com'
            """)
            for row in cur.fetchall():
                enc = bytes(row["encrypted_value"])
                try:
                    if enc[:3] in (b"v10", b"v11", b"v20"):
                        nonce = enc[3:15]
                        cipher_obj = AES.new(aes_key, AES.MODE_GCM, nonce=nonce)
                        value = cipher_obj.decrypt(enc[15:-16]).decode("utf-8")
                    elif enc:
                        value = win32crypt.CryptUnprotectData(
                            enc, None, None, None, 0)[1].decode("utf-8")
                    else:
                        continue
                except Exception:
                    continue

                cookies.append({
                    "name":     row["name"],
                    "value":    value,
                    "domain":   row["host_key"],
                    "path":     row["path"],
                    "secure":   bool(row["is_secure"]),
                    "httpOnly": bool(row["is_httponly"]),
                    "sameSite": "None",
                })
            conn.close()
        except Exception as e:
            _log(f"Cookie okuma hatasi: {e}")
        finally:
            try: os.unlink(tmp.name)
            except Exception: pass

        if cookies:
            _log(f"{len(cookies)} adet Google cookie'si alindi.")
            return cookies

    _log("Hic cookie alinamadi.")
    return []


# ---------------------------------------------------------------------------
# Gemini JS scraper stratejileri
# ---------------------------------------------------------------------------

_SCRAPE_JS = r"""
(() => {
    const msgs = [];
    const seen = new Set();
    function add(rol, metin) {
        metin = (metin || '').trim();
        if (!metin || seen.has(metin)) return;
        seen.add(metin);
        msgs.push({ rol, metin });
    }

    // A: user-query / model-response custom elements
    const all = Array.from(document.querySelectorAll('user-query, model-response'));
    if (all.length > 0) {
        all.forEach(el => {
            add(el.tagName.toLowerCase() === 'user-query' ? 'kullanici' : 'gemini',
                el.innerText);
        });
        if (msgs.length > 0) return msgs;
    }

    // B: data-message-author-role
    const byRole = document.querySelectorAll('[data-message-author-role]');
    if (byRole.length > 0) {
        byRole.forEach(el => {
            add(el.getAttribute('data-message-author-role') === 'user'
                ? 'kullanici' : 'gemini', el.innerText);
        });
        if (msgs.length > 0) return msgs;
    }

    // C: .query-text + .response-content
    const q = Array.from(document.querySelectorAll(
        '.query-text, .user-query-text, .query-content'));
    const r = Array.from(document.querySelectorAll(
        '.response-content, .model-response-text, .markdown-main-panel'));
    const n = Math.max(q.length, r.length);
    for (let i = 0; i < n; i++) {
        if (q[i]) add('kullanici', q[i].innerText);
        if (r[i]) add('gemini',    r[i].innerText);
    }
    if (msgs.length > 0) return msgs;

    // D: chat-history kapsayici
    const kap = document.querySelector(
        'chat-history, .conversation-container, [class*="chat-history"]');
    if (kap) {
        let idx = 0;
        for (const c of kap.children) {
            const t = (c.innerText || '').trim();
            if (!t) continue;
            add(idx % 2 === 0 ? 'kullanici' : 'gemini', t);
            idx++;
        }
    }
    return msgs;
})();
"""

_SCROLL_JS = r"""
(async () => {
    const delay = ms => new Promise(r => setTimeout(r, ms));
    let prev = -1;
    for (let i = 0; i < 30; i++) {
        window.scrollTo(0, document.body.scrollHeight);
        await delay(600);
        if (document.body.scrollHeight === prev) break;
        prev = document.body.scrollHeight;
    }
    window.scrollTo(0, 0);
})();
"""

_TITLE_JS = "document.title || 'Gemini Sohbet'"


def gemini_transkript_cek(url, durum_cb=None):
    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

    def _log(m):
        print(f"[Scraper] {m}")
        if durum_cb: durum_cb(m)

    cookies = chrome_cookie_al(log_cb=_log)

    with sync_playwright() as p:
        _log("Tarayici baslatiliyor...")
        tarayici = p.chromium.launch(headless=False)
        context  = tarayici.new_context(viewport={"width": 1280, "height": 900})

        if cookies:
            _log("Chrome cookie'leri enjekte ediliyor (giris gerekmez)...")
            try:
                context.add_cookies(cookies)
                _log("Cookie'ler yuklendi.")
            except Exception as e:
                _log(f"Cookie enjeksiyonu hatasi: {e}")
        else:
            _log("Cookie alinamadi — lutfen acilan tarayicida Gemini'ye giris yapin.")

        sayfa = context.new_page()

        try:
            _log(f"Sayfa yukleniyor: {url}")
            sayfa.goto(url, wait_until="domcontentloaded", timeout=90_000)

            # Yonlendirme kontrolu: login sayfasina atildiysa bekle
            for _ in range(6):
                mevcut = sayfa.url
                if "accounts.google.com" in mevcut or "signin" in mevcut:
                    _log("Giris sayfasina yonlendirildi, 10 sn bekleniyor...")
                    sayfa.wait_for_timeout(10_000)
                    mevcut2 = sayfa.url
                    if "accounts.google.com" in mevcut2 or "signin" in mevcut2:
                        continue
                break

            if "accounts.google.com" in sayfa.url or "signin" in sayfa.url:
                _log("HATA: Giris sayfasindan cikilamiyor.")
                _log("Lutfen acilan tarayicida Google hesabinizla giris yapin.")
                # 60 saniye bekle -- kullanici giris yapabilir
                for i in range(12):
                    sayfa.wait_for_timeout(5_000)
                    if "gemini.google.com" in sayfa.url:
                        _log("Giris algilandi, devam ediliyor...")
                        break

            _log("Sohbet icerigi bekleniyor...")
            seciciler = [
                "user-query", "model-response",
                "[data-message-author-role]",
                ".query-text", ".response-content", "chat-history",
            ]
            for sec in seciciler:
                try:
                    sayfa.wait_for_selector(sec, timeout=10_000)
                    _log(f"Mesajlar bulundu ({sec})")
                    break
                except PWTimeout:
                    continue

            _log("Tum mesajlar yukleniyor (scroll)...")
            sayfa.evaluate(_SCROLL_JS)
            sayfa.wait_for_timeout(2_000)

            baslik   = sayfa.evaluate(_TITLE_JS) or "Gemini Sohbet"
            mesajlar = sayfa.evaluate(_SCRAPE_JS) or []

            if not mesajlar:
                _log("Bilinen secicilerle mesaj alinamadi, 20 sn daha bekleniyor...")
                sayfa.wait_for_timeout(20_000)
                mesajlar = sayfa.evaluate(_SCRAPE_JS) or []

            _log(f"Toplam {len(mesajlar)} mesaj cekildi.")

        finally:
            context.close()
            try: tarayici.close()
            except Exception: pass

    return mesajlar, baslik


# ---------------------------------------------------------------------------
# Disari aktarma: JSON
# ---------------------------------------------------------------------------

def json_kaydet(mesajlar, baslik, dosya):
    veri = {
        "baslik":       baslik,
        "tarih":        datetime.now().isoformat(timespec="seconds"),
        "toplam_mesaj": len(mesajlar),
        "konusma":      mesajlar,
    }
    with open(dosya, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Disari aktarma: PDF
# ---------------------------------------------------------------------------

def pdf_kaydet(mesajlar, baslik, dosya, log_cb=None):
    from fpdf import FPDF

    def _log(m):
        if log_cb: log_cb(m)

    dejavu = _fontlari_hazirla(log_cb=_log)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(15, 15, 15)
    pdf.add_page()

    if dejavu and _font_yolu("DejaVuSans.ttf"):
        pdf.add_font("DJ",  style="",  fname=_font_yolu("DejaVuSans.ttf"))
        pdf.add_font("DJ",  style="B", fname=_font_yolu("DejaVuSans-Bold.ttf"))
        fn = ("DJ", "", 11); fnb = ("DJ", "B", 10); fnh = ("DJ", "B", 15)
        uni = True
        _log("DejaVu fontu kullaniliyor (tam Turkce).")
    else:
        fn = ("Helvetica", "", 11); fnb = ("Helvetica", "B", 10); fnh = ("Helvetica", "B", 15)
        uni = False
        _log("Helvetica kullaniliyor (bazi karakterler bozuk gorunebilir).")

    def yaz(t):
        return t if uni else t.encode("latin-1", errors="replace").decode("latin-1")

    # Baslik
    pdf.set_font(*fnh)
    pdf.set_fill_color(60, 60, 180); pdf.set_text_color(255, 255, 255)
    bk = (baslik[:75] + "...") if len(baslik) > 75 else baslik
    pdf.cell(0, 13, yaz(bk), new_x="LMARGIN", new_y="NEXT", fill=True, align="C")
    pdf.set_font("Helvetica", "", 9); pdf.set_text_color(110, 110, 110)
    pdf.set_fill_color(245, 245, 255)
    pdf.cell(0, 7, f"Olusturulma: {datetime.now().strftime('%d.%m.%Y %H:%M')}",
             new_x="LMARGIN", new_y="NEXT", fill=True, align="C")
    pdf.ln(6)

    for msg in mesajlar:
        rol   = msg.get("rol", "bilinmeyen")
        metin = msg.get("metin", "").strip()
        if not metin: continue

        kullanici = rol == "kullanici"
        pdf.set_fill_color(*(30, 100, 210) if kullanici else (20, 145, 80))
        pdf.set_font(*fnb); pdf.set_text_color(255, 255, 255)
        pdf.cell(28, 7, yaz("  Sen" if kullanici else "  Gemini"),
                 fill=True, new_x="LMARGIN", new_y="NEXT")

        pdf.set_fill_color(*(228, 238, 255) if kullanici else (224, 248, 234))
        pdf.set_text_color(25, 25, 25); pdf.set_font(*fn)
        pdf.set_x(pdf.l_margin + 5)
        pdf.multi_cell(pdf.epw - 5, 7, yaz(metin),
                       fill=True, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

    pdf.output(dosya)


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

class Uygulama(tk.Tk):
    C = {
        "bg":     "#1e1e2e", "panel":  "#2a2a3e",
        "vurgu":  "#7c6af7", "yazi":   "#cdd6f4",
        "mavi":   "#89b4fa", "giris":  "#313244",
        "log_bg": "#12121e", "log_fg": "#a6e3a1",
    }

    def __init__(self):
        super().__init__()
        self.title("Gemini Transkript Cikarici")
        self.geometry("690x560")
        self.resizable(False, False)
        self.configure(bg=self.C["bg"])
        self._ui()

    def _ui(self):
        C = self.C
        stil = ttk.Style(); stil.theme_use("clam")
        stil.configure("TButton", background=C["vurgu"], foreground="white",
                        font=("Segoe UI", 11, "bold"), padding=9)
        stil.map("TButton", background=[("active", "#6c5ce7"), ("disabled", "#444")])
        stil.configure("TRadiobutton", background=C["bg"], foreground=C["yazi"],
                        font=("Segoe UI", 11))
        stil.map("TRadiobutton", background=[("active", C["bg"])])

        tk.Label(self, text="\U0001f31f  Gemini Transkript \u00c7\u0131kar\u0131c\u0131",
                 font=("Segoe UI", 17, "bold"), bg=C["bg"], fg=C["vurgu"]
                 ).pack(pady=(20, 2))
        tk.Label(self,
                 text="Chrome'daki Google oturumunu otomatik kullan\u0131r \u2014 giris gerekmez",
                 font=("Segoe UI", 9), bg=C["bg"], fg="#69b4ff"
                 ).pack(pady=(0, 12))

        # URL
        c1 = self._pnl()
        tk.Label(c1, text="Sohbet Linki:", font=("Segoe UI", 10, "bold"),
                 bg=C["panel"], fg=C["mavi"]).pack(anchor="w", padx=12, pady=(10, 2))
        self.url_var = tk.StringVar()
        self.url_ent = tk.Entry(c1, textvariable=self.url_var,
                                font=("Segoe UI", 11), bg=C["giris"], fg=C["yazi"],
                                insertbackground=C["yazi"], relief="flat", bd=6)
        self.url_ent.pack(padx=12, pady=(0, 12), fill="x")
        self.url_ent.insert(0, "https://gemini.google.com/app/...")
        self.url_ent.bind("<FocusIn>", lambda e: (
            self.url_ent.delete(0, "end")
            if self.url_var.get().endswith("...") else None
        ))

        # Format
        c2 = self._pnl()
        tk.Label(c2, text="\u00c7\u0131kt\u0131 Format\u0131:", font=("Segoe UI", 10, "bold"),
                 bg=C["panel"], fg=C["mavi"]).pack(anchor="w", padx=12, pady=(10, 4))
        self.fmt_var = tk.StringVar(value="json")
        row = tk.Frame(c2, bg=C["panel"]); row.pack(fill="x", padx=18, pady=(0, 10))
        for v, lbl in [("json", "\U0001f4c4  JSON"), ("pdf", "\U0001f4d1  PDF")]:
            ttk.Radiobutton(row, text=lbl, variable=self.fmt_var, value=v
                            ).pack(side="left", padx=20)

        # Klasor
        c3 = self._pnl()
        tk.Label(c3, text="Kay\u0131t Klas\u00f6r\u00fc:", font=("Segoe UI", 10, "bold"),
                 bg=C["panel"], fg=C["mavi"]).pack(anchor="w", padx=12, pady=(10, 2))
        row2 = tk.Frame(c3, bg=C["panel"]); row2.pack(fill="x", padx=12, pady=(0, 12))
        self.kls_var = tk.StringVar(value=str(Path.home() / "Desktop"))
        tk.Entry(row2, textvariable=self.kls_var, font=("Segoe UI", 10),
                 bg=C["giris"], fg=C["yazi"], insertbackground=C["yazi"],
                 relief="flat", bd=4
                 ).pack(side="left", fill="x", expand=True, padx=(0, 8))
        tk.Button(row2, text="G\u00f6zbat", font=("Segoe UI", 9),
                  bg="#444", fg="white", activebackground="#666", relief="flat",
                  command=self._klasor_sec).pack(side="left")

        # Buton
        self.btn = ttk.Button(self, text="\u2b07  Transkripti \u0130ndir",
                              command=self._baslat)
        self.btn.pack(pady=(6, 0))

        # Log
        lf = tk.Frame(self, bg=C["bg"]); lf.pack(fill="both", expand=True, padx=40, pady=12)
        tk.Label(lf, text="\u0130\u015flem Durumu", font=("Segoe UI", 9, "bold"),
                 bg=C["bg"], fg="#555").pack(anchor="w")
        lic = tk.Frame(lf, bg=C["bg"]); lic.pack(fill="both", expand=True)
        self.logtxt = tk.Text(lic, height=8, font=("Consolas", 9),
                              bg=C["log_bg"], fg=C["log_fg"], insertbackground="white",
                              relief="flat", bd=4, state="disabled", wrap="word")
        self.logtxt.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(lic, orient="vertical", command=self.logtxt.yview)
        sb.pack(side="right", fill="y")
        self.logtxt.configure(yscrollcommand=sb.set)

    def _pnl(self):
        f = tk.Frame(self, bg=self.C["panel"]); f.pack(fill="x", padx=40, pady=(0, 8))
        return f

    def _klasor_sec(self):
        k = filedialog.askdirectory(title="Kay\u0131t klas\u00f6r\u00fc se\u00e7")
        if k: self.kls_var.set(k)

    def _log(self, m):
        def _f():
            self.logtxt.configure(state="normal")
            self.logtxt.insert("end", f"\u25b8 {m}\n")
            self.logtxt.see("end"); self.logtxt.configure(state="disabled")
        self.after(0, _f)

    def _btn(self, aktif):
        self.after(0, lambda: self.btn.configure(
            state="normal" if aktif else "disabled"))

    def _baslat(self):
        url = self.url_var.get().strip()
        if not url or url.endswith("...") or "gemini.google.com" not in url:
            messagebox.showwarning("Uyar\u0131",
                "L\u00fctfen ge\u00e7erli bir Gemini sohbet linki girin.\n"
                "\u00d6rnek: https://gemini.google.com/app/abc123")
            return
        kls = self.kls_var.get()
        if not os.path.isdir(kls):
            messagebox.showwarning("Uyar\u0131", "Ge\u00e7ersiz kay\u0131t klas\u00f6r\u00fc.")
            return
        self._btn(False)
        self.logtxt.configure(state="normal"); self.logtxt.delete("1.0", "end")
        self.logtxt.configure(state="disabled")
        threading.Thread(target=self._bg, args=(url, self.fmt_var.get(), kls),
                         daemon=True).start()

    def _bg(self, url, fmt, kls):
        try:
            self._log("Paket kontrolu yapiliyor...")
            _kurulum_kontrol(log_cb=self._log)

            self._log("Gemini sohbeti cekiliyor...")
            mesajlar, baslik = gemini_transkript_cek(url, durum_cb=self._log)

            if not mesajlar:
                self.after(0, lambda: messagebox.showerror(
                    "Mesaj Alinamadi",
                    "Sohbetten hic mesaj cekilemedi.\n\n"
                    "Olasiliklar:\n"
                    "- Cookie okuma basarisiz (Chrome surum farki)\n"
                    "- Link yanlis ya da erisimlemez\n\n"
                    "Cozum: Acilan tarayicida Gemini'ye giris yapip tekrar deneyin."
                ))
                return

            zaman = datetime.now().strftime("%Y%m%d_%H%M%S")
            guvenli = "".join(
                c for c in baslik[:40] if c.isalnum() or c in " -_"
            ).strip().replace(" ", "_") or "sohbet"
            dosya = os.path.join(kls, f"gemini_{guvenli}_{zaman}.{fmt}")
            self._log(f"Dosya olusturuluyor: {os.path.basename(dosya)}")

            if fmt == "json":
                json_kaydet(mesajlar, baslik, dosya)
            else:
                pdf_kaydet(mesajlar, baslik, dosya, log_cb=self._log)

            self._log(f"\u2713 Tamamlandi! {len(mesajlar)} mesaj kaydedildi.")
            self._log(f"\U0001f4c1 {dosya}")
            self.after(0, lambda: messagebox.showinfo(
                "Basarili",
                f"Transkript kaydedildi!\n\n"
                f"Dosya: {os.path.basename(dosya)}\n"
                f"Mesaj: {len(mesajlar)}\n"
                f"Konum: {kls}"
            ))
            os.startfile(kls)

        except Exception as hata:
            msg = str(hata)
            self._log(f"\u2717 Hata: {msg}")
            self.after(0, lambda m=msg: messagebox.showerror(
                "Hata", f"Beklenmeyen hata:\n\n{m}"))
        finally:
            self._btn(True)


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    Uygulama().mainloop()
