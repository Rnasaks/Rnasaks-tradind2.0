from pathlib import Path
import mplfinance as mpf
from app.market import fetch_ohlcv

def render_setup_chart(symbol, timeframe, entry, stop, tp1, tp2, tp3, score, output="charts"):
    Path(output).mkdir(parents=True,exist_ok=True)
    df = fetch_ohlcv(symbol,timeframe,220)
    df["EMA50"] = df["Close"].ewm(span=50,adjust=False).mean()
    df["EMA200"] = df["Close"].ewm(span=200,adjust=False).mean()
    vol_ma = df["Volume"].rolling(20).mean()
    df["RVOL"] = df["Volume"]/vol_ma
    ap = [mpf.make_addplot(df["EMA50"]),mpf.make_addplot(df["EMA200"]),
          mpf.make_addplot(df["RVOL"],panel=1,type="bar",ylabel="RVOL")]
    path=f"{output}/{symbol.replace('/','_')}_{timeframe}.png"
    title=f"{symbol} | {timeframe} | Confluence {score}/100"
    mpf.plot(df,type="candle",style="nightclouds",volume=True,addplot=ap,
             hlines=dict(hlines=[entry,stop,tp1,tp2,tp3],linestyle="--"),
             title=title,savefig=dict(fname=path,dpi=150,bbox_inches="tight"))
    return path
