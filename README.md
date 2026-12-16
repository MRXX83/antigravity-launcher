# Antigravity Gateway & Launcher

A lightweight, 100% offline-UI Windows desktop launcher and network gateway for **Antigravity IDE** and **OpenBot**, powered by **Xray** and **Sing-box (Wintun L4 TUN)**.

---

## Key Features
- **100% Offline Desktop UI:** Zero external network/CDN dependencies; runs locally via PyWebView (Edge WebView2) with a Split-Pane Developer Console.
- **Multi-Protocol Support:** VLESS (Reality / WS), Trojan (TLS / WS), VMess, and Shadowsocks with full IPv4 & IPv6 support.
- **Detached Process Lifecycle:** Closing the launcher window keeps Xray/TUN and launched apps (`Antigravity.exe` / `OpenBot.exe`) running in the background.
- **Dual Routing Modes:** Standard HTTP/SOCKS5 (`127.0.0.1:10850` / `10851`) + optional Windows System Proxy or isolated L4 TUN mode (`nekobox_core`).
- **Built-in Diagnostics:** Per-node TCP latency ping and live Google `204` + OAuth route check.

## Quick Start (Source)
```powershell
python launcher.py
```

---

# لانچر و دروازه شبکه Antigravity

یک لانچر سبک و دروازه شبکه اختصاصی با رابط کاربری **۱۰۰٪ آفلاین** برای اجرای پایدار **Antigravity IDE** و **OpenBot** روی ویندوز، مبتنی بر هسته‌های **Xray** و **Sing-box (TUN)**.

## ویژگی‌های کلیدی
- **رابط کاربری تماماً آفلاین:** بدون هیچ وابستگی به اینترنت یا CDN خارجی؛ طراحی افقی دوپنلی مخصوص توسعه‌دهندگان.
- **پشتیبانی از پروتکل‌ها:** VLESS (Reality / WS)، Trojan (TLS / WS)، VMess و Shadowsocks همراه با پشتیبانی کامل از IPv4 و IPv6.
- **اجرای مستقل در پس‌زمینه:** با بستن پنجره لانچر، هسته پروکسی و برنامه‌های اجراشده (`Antigravity.exe` و `OpenBot.exe`) به کار خود ادامه می‌دهند.
- **دو حالت مسیریابی:** پروکسی استاندارد HTTP/SOCKS5 (`127.0.0.1:10850` / `10851`) یا تونل ایزوله L4 TUN (نیازمند دسترسی Administrator).
- **تست سلامت مسیر:** پینگ لحظه‌ای هر نود و بررسی مستقیم مسیر Google `204` و OAuth.

## اجرای سریع از سورس
```powershell
python launcher.py
```
