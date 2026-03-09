# Gemini Chat Transkript Çıkarıcı

Chrome'daki aktif Google Gemini oturumunuzu kullanarak sohbet transkriptlerini otomatik olarak çeken ve PDF/TXT olarak kaydeden masaüstü uygulaması.

## Özellikler

- Chrome'u kapatmaya veya tekrar giriş yapmaya gerek yok — mevcut oturum cookie'leri otomatik okunur
- Gemini sohbet sayfasından mesajları Playwright ile çeker
- Transkripti **PDF** veya **TXT** formatında kaydeder
- Türkçe karakter destekli PDF çıktısı (DejaVu font)
- Tüm bağımlılıkları ilk çalıştırmada otomatik kurar

## Gereksinimler

- Windows 10/11
- Python 3.8+
- Google Chrome (oturum açık olmalı)

## Kurulum & Kullanım

### Kolay Yol (Önerilen)
`BAŞLAT.bat` dosyasına çift tıklayın. Uygulama gerekli tüm paketleri otomatik kurar.

### Manuel Kurulum

```bash
pip install -r requirements.txt
python transkript_cikarici.py
```

## Bağımlılıklar

| Paket | Versiyon |
|-------|---------|
| playwright | ≥ 1.44.0 |
| fpdf2 | ≥ 2.7.9 |
| pywin32 | ≥ 306 |
| pycryptodome | ≥ 3.20.0 |

## Nasıl Çalışır?

1. Chrome'un yerel profil klasöründeki şifreli cookie veritabanını okur
2. Windows DPAPI + AES-GCM ile cookie'lerin şifresini çözer
3. Playwright (headless Chrome) ile Gemini'ye oturum açar
4. Sohbet mesajlarını DOM'dan çekerek transkript oluşturur
5. Tkinter tabanlı GUI üzerinden kullanıcıya sunar

## Notlar

- Yalnızca **Windows** üzerinde çalışır (DPAPI bağımlılığı nedeniyle)
- Chrome açıkken de çalışır (geçici kopya kullanılır)
- Chrome, Brave ve Opera tarayıcıları desteklenir

## Lisans

MIT
