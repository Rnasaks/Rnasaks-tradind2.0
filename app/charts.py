from pathlib import Path
import mplfinance as mpf
from app.market import fetch_ohlcv

def render_setup_chart(symbol,timeframe,entry,stop,tp1,tp2,tp3,score,output="charts"):
    Path(output).mkdir(parents=True,exist_ok=True)
    df=fetch_ohlcv(symbol,timeframe,240)
    df["EMA50"]=df.Close.ewm(span=50,adjust=False).mean()
    df["EMA200"]=df.Close.ewm(span=200,adjust=False).mean()
    df["RVOL"]=df.Volume/df.Volume.rolling(20).mean()
    ap=[mpf.make_addplot(df.EMA50,color="#f5a623"),
        mpf.make_addplot(df.EMA200,color="#4aa3df"),
        mpf.make_addplot(df.RVOL,panel=2,type="line",ylabel="RVOL",color="#b58cff")]
    path=f"{output}/{symbol.replace('/','_')}_{timeframe}.png"
    fig,axes=mpf.plot(df,type="candle",style="nightclouds",volume=True,addplot=ap,
        panel_ratios=(6,2,1),returnfig=True,figsize=(15,9),
        title=f"{symbol} | {timeframe} | Confluence {score}/100")
    ax=axes[0]
    demand_low=float(df.Low.tail(40).min()); demand_high=demand_low+float(df.Close.iloc[-1]-demand_low)*.18
    supply_high=float(df.High.tail(40).max()); supply_low=supply_high-(supply_high-float(df.Close.iloc[-1]))*.18
    ax.axhspan(demand_low,demand_high,color="green",alpha=.12)
    if supply_high>float(df.Close.iloc[-1]): ax.axhspan(supply_low,supply_high,color="red",alpha=.10)
    levels=[(entry,"ENTRY","#ffffff"),(stop,"INVALIDATION","#ff5252"),
            (tp1,"TP1","#00c853"),(tp2,"TP2","#00c853"),(tp3,"TP3","#00c853")]
    for y,label,color in levels:
        ax.axhline(y,color=color,linestyle="--",linewidth=.9)
        ax.annotate(f"{label} {y:.6g}",xy=(1,y),xycoords=("axes fraction","data"),
                    xytext=(5,0),textcoords="offset points",color=color,fontsize=8,
                    va="center",clip_on=True)
    ax.text(.015,.97,f"CONFLUENCE {score}/100",transform=ax.transAxes,va="top",
            color="white",bbox={"facecolor":"#263238","alpha":.9,"pad":6})
    fig.savefig(path,dpi=160,bbox_inches="tight")
    import matplotlib.pyplot as plt
    plt.close(fig)
    return path
