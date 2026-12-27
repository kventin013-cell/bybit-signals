#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Telegram-публикатор сигналов Bybit (v2 — карточки как у трейд-канала).
Публикует ТОЛЬКО сигналы ПОКУПКА (LONG) с графиком, входом, TP/SL, риском
и автоматическим обоснованием.

Настройка: рядом со скриптом config.json:
{
  "bot_token": "123456:ABC-...",
  "chat_id": "@signalbyb",
  "publish": "buy"
}
Запуск (Google Colab / Termux / ПК):
  python telegram_signal_bot.py             (полный прогон по всем 841 фьючерсам)
  python telegram_signal_bot.py --user-only (быстро: только ваш список)
  python telegram_signal_bot.py --dry-run   (показать пост, не отправлять)
"""
import json, time, urllib.request, urllib.parse, datetime, sys, os
from concurrent.futures import ThreadPoolExecutor

BASE = "https://api.bybit.com"
UA = {"User-Agent": "Mozilla/5.0"}

REF_URL = "https://www.bybit.com/invite?ref=XXOEDZW&medium=referral&utm_campaign=evergreen&share_to=link"

# Множители ATR для уровней (config.json: tp1_atr..tp4_atr, sl_atr)
TP_MULTS = [3.0, 4.5, 6.0, 8.0]
SL_MULT = 1.5

USER_LIST = ["SNDKUSDT","NVDAUSDT","CRDOUSDT","KGENUSDT","AEROUSDT","NBISUSDT","TTWOUSDT",
 "DRAMUSDT","BACUSDT","CSCOUSDT","SPCXUSDT","ORCLUSDT","LRCXUSDT","GEUSDT","TSMUSDT",
 "OPENAIUSDT","LITUSDT","APRUSDT","LINKUSDT","XIAOMIUSDT","USARUSDT","SOXXUSDT","HOODUSDT",
 "ONDOUSDT","BEUSDT","MRVLUSDT","TSLAUSDT","SKHYNIXUSDT","MUUSDT","SAMSUNGUSDT","AAVEUSDT",
 "FARTCOINUSDT","HYPEUSDT","XPLUSDT","SPXUSDT","MMTUSDT","RECALLUSDT","BLESSUSDT","NAORISUSDT",
 "JUPUSDT","APEXUSDT","JELLYJELLYUSDT","PENGUUSDT","PUMPFUNUSDT","1000PEPEUSDT","ENAUSDT",
 "BNBUSDT","ASTERUSDT","STRKUSDT","AVAUSDT","KAITOUSDT","PYTHUSDT","XAUTUSDT","DOGEUSDT",
 "LDOUSDT","BABYUSDT","MNTUSDT","TRXUSDT","CAKEUSDT","HBARUSDT","XRPUSDT","SOLUSDT",
 "ETHUSDT","AKEUSDT","RIVERUSDT"]

NAMES = {"SNDKUSDT":"Sandisk","NVDAUSDT":"NVIDIA","CRDOUSDT":"Credo Technology","KGENUSDT":"KGen",
 "AEROUSDT":"AERO","NBISUSDT":"Nebius","TTWOUSDT":"Take-Two","DRAMUSDT":"DRAM index",
 "BACUSDT":"Bank of America","CSCOUSDT":"Cisco","SPCXUSDT":"SpaceX","ORCLUSDT":"Oracle",
 "LRCXUSDT":"Lam Research","GEUSDT":"GE Aerospace","TSMUSDT":"TSMC","OPENAIUSDT":"OpenAI",
 "LITUSDT":"Lighter","APRUSDT":"APR","LINKUSDT":"Chainlink","XIAOMIUSDT":"Xiaomi",
 "USARUSDT":"USA Rare Earth","SOXXUSDT":"iShares Semiconductor","HOODUSDT":"Robinhood",
 "ONDOUSDT":"Ondo Finance","BEUSDT":"Bloom Energy","MRVLUSDT":"Marvell","TSLAUSDT":"Tesla",
 "SKHYNIXUSDT":"SK Hynix","MUUSDT":"Micron","SAMSUNGUSDT":"Samsung","AAVEUSDT":"Aave",
 "FARTCOINUSDT":"Fartcoin","HYPEUSDT":"Hyperliquid","XPLUSDT":"Plasma","SPXUSDT":"SPX6900",
 "MMTUSDT":"Momentum","RECALLUSDT":"Recall","BLESSUSDT":"Bless","NAORISUSDT":"Naoris",
 "JUPUSDT":"Jupiter","APEXUSDT":"ApeX Protocol","JELLYJELLYUSDT":"Jelly Jelly",
 "PENGUUSDT":"Pudgy Penguins","PUMPFUNUSDT":"Pump.fun","1000PEPEUSDT":"Pepe","ENAUSDT":"Ethena",
 "BNBUSDT":"BNB","ASTERUSDT":"Aster","STRKUSDT":"Starknet","AVAUSDT":"AVA (Travala)",
 "KAITOUSDT":"Kaito","PYTHUSDT":"Pyth","XAUTUSDT":"Tether Gold","DOGEUSDT":"Dogecoin",
 "LDOUSDT":"Lido DAO","BABYUSDT":"Babylon","MNTUSDT":"Mantle","TRXUSDT":"TRON",
 "CAKEUSDT":"PancakeSwap","HBARUSDT":"Hedera","XRPUSDT":"XRP","SOLUSDT":"Solana",
 "ETHUSDT":"Ethereum","AKEUSDT":"AKE","RIVERUSDT":"RIVER"}

def get(url, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            if i == retries-1:
                return None
            time.sleep(0.5*(i+1))

def rsi(closes, period=14):
    if len(closes) < period+1: return None
    g = l = 0.0
    for i in range(1, period+1):
        d0 = closes[i]-closes[i-1]; g += max(d0,0); l += max(-d0,0)
    ag, al = g/period, l/period
    for i in range(period+1, len(closes)):
        d0 = closes[i]-closes[i-1]
        ag = (ag*(period-1)+max(d0,0))/period; al = (al*(period-1)+max(-d0,0))/period
    return 100.0 if al == 0 else 100-100/(1+ag/al)

def ema(vals, period):
    if len(vals) < period: return None
    k = 2/(period+1); e = sum(vals[:period])/period
    for v in vals[period:]: e = v*k+e*(1-k)
    return e

def atr1h(h1):
    if len(h1) < 15: return None
    trs = []
    for i in range(1, len(h1)):
        h, l, pc = h1[i][0], h1[i][1], h1[i-1][2]
        trs.append(max(h-l, abs(h-pc), abs(l-pc)))
    a = sum(trs[:14])/14
    for tr in trs[14:]: a = (a*13+tr)/14
    return a

def collect(symbols):
    d = None
    for att in range(6):
        d = get(f"{BASE}/v5/market/tickers?category=linear")
        if d and d.get("retCode") == 0:
            break
        time.sleep(3)
    if not d or d.get("retCode") != 0:
        raise SystemExit("Bybit не ответил на запрос тикеров. Подождите 2–3 минуты и запустите ячейку снова.")
    TK = {}
    for t in d["result"]["list"]:
        TK[t["symbol"]] = {"price": float(t.get("lastPrice") or 0),
                           "ch24": float(t.get("price24hPcnt") or 0)*100,
                           "funding": float(t.get("fundingRate") or 0)*100}
    symbols = [s for s in symbols if s in TK]
    def fetch(sym):
        def one(iv, lim):
            d = get(f"{BASE}/v5/market/kline?category=linear&symbol={sym}&interval={iv}&limit={lim}")
            if not d or d.get("retCode") != 0:
                return None
            lst = (d["result"] or {}).get("list") or []
            lst.reverse()
            return [[float(c[2]), float(c[3]), float(c[4])] for c in lst]
        h1 = one("60", 60)
        if h1 is None:
            time.sleep(1.0); h1 = one("60", 60)
        d1 = one("D", 60)
        return sym, h1, d1
    K1, KD, ok = {}, {}, []
    with ThreadPoolExecutor(max_workers=10) as ex:
        for sym, h1, d1 in ex.map(fetch, symbols):
            if h1 and d1:
                K1[sym], KD[sym] = h1, d1
                ok.append(sym)
    return TK, K1, KD, ok

def compute(sym, tk, h1, d1):
    c1 = [x[2] for x in h1]; cd = [x[2] for x in d1]
    price = tk["price"] or c1[-1]
    r1 = rsi(c1)
    e20h, e50h = ema(c1, 20), ema(c1, 50)
    e20d, e50d = ema(cd, 20), ema(cd, 50)
    a1 = atr1h(h1)
    ch24 = tk["ch24"]; fr = tk["funding"]
    score = 0
    if r1 is not None:
        if r1 < 30: score += 2
        elif r1 < 40: score += 1
        elif r1 > 70: score -= 2
        elif r1 > 60: score -= 1
    d_down = e20d is not None and e50d is not None and e20d < e50d
    if e20h and e50h: score += 1 if e20h > e50h else -1
    if e20d and e50d: score += 1 if e20d > e50d else -1
    if fr is not None:
        if fr > 0.05: score -= 1
        elif fr < -0.05: score += 1
    if ch24 is not None and ch24 <= -5: score += 1
    if ch24 is not None and ch24 >= 8: score -= 1
    overbought = r1 is not None and r1 >= 75
    if (score <= -3 and d_down) or (overbought and r1 >= 75 and score <= -2):
        signal = "ШОРТ"
    elif score >= 3: signal = "ПОКУПКА"
    elif overbought: signal = "ИЗБЕГАТЬ ЛОНГОВ"
    elif score <= -2: signal = "ДАВЛЕНИЕ ПРОДАЖ"
    else: signal = "ЖДАТЬ"
    risk = "низкий"
    if abs(ch24) >= 5 or (r1 is not None and (r1 >= 70 or r1 <= 25)):
        risk = "высокий"
    elif abs(ch24) >= 3:
        risk = "средний"
    return dict(sym=sym, name=NAMES.get(sym, sym.replace("USDT","")), price=price, rsi1=r1,
                ch24=ch24, fr=fr,
                t1h=("вверх" if (e20h or 0) > (e50h or 1e18) else "вниз"),
                td=("вверх" if (e20d or 0) > (e50d or 1e18) else "вниз"),
                signal=signal, score=score, risk=risk, a1=a1, h1=h1)

def fp(x):
    if x is None: return "—"
    a = abs(x)
    nd = 6 if a < 0.01 else (5 if a < 1 else (4 if a < 10 else 2))
    return f"{x:,.{nd}f}".replace(",", " ")

def esc(s):
    return s.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

def rationale(r):
    parts = []
    if r["rsi1"] is not None:
        if r["rsi1"] < 30: parts.append(f"RSI 1ч {r['rsi1']:.0f} — зона перепроданности")
        elif r["rsi1"] < 40: parts.append(f"RSI 1ч {r['rsi1']:.0f} — низкие значения")
        else: parts.append(f"RSI 1ч {r['rsi1']:.0f}")
    if r["t1h"] == "вверх": parts.append("часовой тренд вверх")
    if r["td"] == "вверх": parts.append("дневной тренд вверх")
    if r["fr"] is not None and r["fr"] < 0: parts.append(f"фандинг {r['fr']:.3f}% — перегрев шортов")
    if r["ch24"] is not None and r["ch24"] <= -5: parts.append(f"просадка за сутки {r['ch24']:.1f}% — перепродан")
    s = ", ".join(parts)
    return (s[0].upper() + s[1:] if s else "") + ". Ожидаю движение вверх."

def make_chart(sym, h1, entry_lo, entry_hi, sl, tps):
    try:
        import matplotlib
    except Exception:
        return None
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    data = h1[-60:]
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=110)
    fig.patch.set_facecolor("#101014"); ax.set_facecolor("#101014")
    for i, (h, l, c) in enumerate(data):
        o = data[i-1][2] if i > 0 else c
        col = "#26a69a" if c >= o else "#ef5350"
        ax.vlines(i, l, h, color=col, lw=0.8)
        ax.bar(i, max(abs(c-o), 1e-12), bottom=min(o, c), width=0.62,
               color=col, edgecolor=col)
    if entry_lo is not None:
        ax.axhspan(entry_lo, entry_hi, color="#9be15d", alpha=0.22)
    if sl is not None:
        ax.axhline(sl, color="#ef5350", ls="--", lw=1.2)
    for tp in (tps or []):
        ax.axhline(tp, color="#9be15d", ls="--", lw=1.2)
    ax.tick_params(colors="#c8c8d0", labelsize=8)
    for sp in ax.spines.values():
        sp.set_color("#303038")
    ax.set_title(f"{sym} · 1h", color="#e8e8f0", fontsize=11)
    out = f"chart_{sym}.png"
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)
    return out

def card(r, mode):
    a = r["a1"]; p = r["price"]
    base = r["sym"].replace("USDT", "")
    if mode == "ПОКУПКА":
        lo, hi = (p-0.25*a, p+0.25*a) if a else (None, None)
        sl = p-SL_MULT*a if a else None
        tps = [p+m*a for m in TP_MULTS] if a else []
        arrow = "📈 LONG"
    else:
        lo, hi = (p-0.25*a, p+0.25*a) if a else (None, None)
        sl = p+SL_MULT*a if a else None
        tps = [p-m*a for m in TP_MULTS] if a else []
        arrow = "📉 SHORT"
    word = "LONG" if mode == "ПОКУПКА" else "SHORT"
    lines = [f"🚨 <b>СИГНАЛ</b> 🚨 {word}", "", f"#{esc(base)}/USDT {arrow}", ""]
    if lo is not None:
        lines.append(f"Диапазон входа: {fp(lo)}–{fp(hi)}$")
        lines.append("ЦЕЛИ: " + ", ".join(f"TP{i+1}: {fp(t)}$" for i, t in enumerate(tps)))
        lines.append(f"SL: {fp(sl)}$")
        lines.append("")
    lines.append("Риск: до 2% от депозита")
    lines.append("")
    rat = rationale(r)
    if mode == "ШОРТ":
        rat = rat.replace("Ожидаю движение вверх.", "Ожидаю движение вниз.")
    lines.append(rat)
    lines.append("")
    lines.append("Сигнал — аналитика, не гарантия.")
    ref_attr = REF_URL.replace("&", "&amp;")
    lines.append(f"🚀 <a href='{ref_attr}'>ТОРГУЙ НА BYBIT</a>")
    return "\n".join(lines), lo, hi, sl, tps

def send_photo(token, chat_id, png, caption):
    b = "----tgbot7f3a"
    def fld(name, val):
        return (f'--{b}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{val}\r\n').encode()
    with open(png, "rb") as f:
        img = f.read()
    body = fld("chat_id", chat_id) + fld("parse_mode", "HTML") + fld("caption", caption)
    body += (f'--{b}\r\nContent-Disposition: form-data; name="photo"; filename="{os.path.basename(png)}"\r\n'
             f'Content-Type: image/png\r\n\r\n').encode() + img + b"\r\n"
    body += f'--{b}--\r\n'.encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendPhoto", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        out = json.loads(resp.read().decode())
    if not out.get("ok"):
        print("Ошибка Telegram:", out)
        return False
    return True

def send_text(token, chat_id, text):
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text,
                                   "parse_mode": "HTML"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    with urllib.request.urlopen(req, timeout=20) as r:
        out = json.loads(r.read().decode())
    if not out.get("ok"):
        print("Ошибка Telegram:", out)
        return False
    return True

def main():
    dry = "--dry-run" in sys.argv
    user_only = "--user-only" in sys.argv
    cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    cfg = {}
    if os.path.exists(cfg_path):
        try:
            cfg = json.load(open(cfg_path, encoding="utf-8"))
        except Exception:
            cfg = {}
    env_tok = os.environ.get("BOT_TOKEN")
    if env_tok:
        cfg["bot_token"] = env_tok
    env_chat = os.environ.get("CHAT_ID")
    if env_chat:
        cfg["chat_id"] = env_chat
    global SL_MULT
    for i in range(len(TP_MULTS)):
        TP_MULTS[i] = float(cfg.get(f"tp{i+1}_atr", TP_MULTS[i]))
    SL_MULT = float(cfg.get("sl_atr", SL_MULT))
    if not dry and not (cfg.get("bot_token") and cfg.get("chat_id")):
        print("Нет config.json с bot_token и chat_id — режим dry-run.")
        dry = True
    if user_only:
        symbols = USER_LIST
    else:
        universe, cursor = [], ""
        while True:
            d = get(f"{BASE}/v5/market/instruments-info?category=linear&limit=1000&cursor={cursor}")
            if not d or d.get("retCode") != 0:
                break
            for it in d["result"]["list"]:
                if it.get("status") == "Trading" and it.get("quoteCoin") == "USDT" and it.get("contractType") == "LinearPerpetual":
                    universe.append(it["symbol"])
            cursor = d["result"].get("nextPageCursor") or ""
            if not cursor:
                break
        symbols = universe
    TK, K1, KD, ok = collect(symbols)
    results = []
    for sym in ok:
        try:
            results.append(compute(sym, TK[sym], K1[sym], KD[sym]))
        except Exception:
            pass
    buys = [r for r in results if r["signal"] == "ПОКУПКА"]
    buys.sort(key=lambda r: -r["score"])
    shorts = [r for r in results if r["signal"] == "ШОРТ"]
    shorts.sort(key=lambda r: r["score"])
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=3)))
    print(f"рассчитано: {len(results)} | ПОКУПКА: {len(buys)} | ШОРТ: {len(shorts)}")

    nb = min(3, len(buys))
    ns = min(2, len(shorts))
    free = 5 - nb - ns
    if free > 0:
        add = min(free, len(buys) - nb); nb += add; free -= add
        add = min(free, len(shorts) - ns); ns += add
    sel = buys[:nb] + shorts[:ns]

    if not sel:
        msg = ("🚨 Сигналов сейчас нет.\nАнализ: " + str(len(results)) +
               " фьючерсов · " + now.strftime("%d.%m.%Y %H:%M") + " МСК\n" +
               "Сигнал — аналитика, не гарантия. Риск: 1–2% депозита.")
        print("--- ПОСТ (не отправлен) ---" if dry else "--- ПОСТ ---")
        print(msg)
        if not dry:
            send_text(cfg["bot_token"], cfg["chat_id"], msg)
    else:
        for r in sel:
            caption, lo, hi, sl, tps = card(r, r["signal"])
            png = make_chart(r["sym"], r["h1"], lo, hi, sl, tps)
            print("--- КАРТОЧКА ---")
            print(caption)
            print("график:", png or "нет matplotlib — карточка без графика")
            if not dry and png:
                send_photo(cfg["bot_token"], cfg["chat_id"], png, caption)
            elif not dry:
                send_text(cfg["bot_token"], cfg["chat_id"], caption)
            time.sleep(1.2)
    print("Готово.")

if __name__ == "__main__":
    main()
