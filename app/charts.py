from pathlib import Path
import mplfinance as mpf
from app.dual_market import fetch_ohlcv_with_provider

def render_setup_chart(symbol,timeframe,entry,stop,tp1,tp2,tp3,score,output="charts"):
    tf={"15":"15m","60":"1h","240":"4h","D":"1d"}.get(str(timeframe),str(timeframe))
    Path(output).mkdir(parents=True,exist_ok=True)
    df,provider=fetch_ohlcv_with_provider(symbol,tf,240,True)
    df["EMA50"]=df.Close.ewm(span=50,adjust=False).mean()
    df["EMA200"]=df.Close.ewm(span=200,adjust=False).mean()
    df["RVOL"]=df.Volume/df.Volume.rolling(20).mean()
    ap=[mpf.make_addplot(df.EMA50,color="#f5a623"),mpf.make_addplot(df.EMA200,color="#4aa3df"),
        mpf.make_addplot(df.RVOL,panel=2,type="line",ylabel="RVOL",color="#b58cff")]
    path=f"{output}/{symbol.replace('/','_')}_{tf}.png"
    fig,axes=mpf.plot(df,type="candle",style="nightclouds",volume=True,addplot=ap,
        panel_ratios=(6,2,1),returnfig=True,figsize=(15,9),
        title=f"{symbol} | {tf} | Score {score}/100 | Data: {provider}")
    ax=axes[0]
    lo=float(df.Low.tail(40).min()); hi=float(df.High.tail(40).max())
    ax.axhspan(lo,lo+(hi-lo)*.15,color="green",alpha=.12)
    ax.axhspan(hi-(hi-lo)*.15,hi,color="red",alpha=.10)
    for y,label,color in [(entry,"ENTRY","#ffffff"),(stop,"SL","#ff5252"),(tp1,"TP1","#00c853"),(tp2,"TP2","#00c853"),(tp3,"TP3","#00c853")]:
        ax.axhline(y,color=color,linestyle="--",linewidth=.9)
        ax.annotate(f"{label} {y:.6g}",xy=(1,y),xycoords=("axes fraction","data"),
                    xytext=(5,0),textcoords="offset points",color=color,fontsize=8,va="center",clip_on=True)
    ax.text(.015,.97,f"CONFLUENCE {score}/100 | {provider}",transform=ax.transAxes,va="top",
            color="white",bbox={"facecolor":"#263238","alpha":.9,"pad":6})
    fig.savefig(path,dpi=160,bbox_inches="tight")
    import matplotlib.pyplot as plt
    plt.close(fig)
    return path
