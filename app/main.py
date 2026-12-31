import os
import asyncio
from fastapi import FastAPI, Header, HTTPException, Request
from app.webhook import router
from app.db import connect
from app.config import settings
from app.scanner import scan_universe
from app.telemetry import capture_event, configure_posthog

app=FastAPI(title="RNASAKS Advanced Scanner",version="1.2.0")
configure_posthog(app)
app.include_router(router)

telegram_registration_status="not_configured"
telegram_menu_status="not_configured"

# Coalesce overlapping Telegram /scan requests in this process. A later
# request after completion starts a fresh scan; callers share the same result.
_scan_task: asyncio.Task | None = None
_scan_task_lock = asyncio.Lock()
_processed_telegram_updates: set[int] = set()


async def _get_shared_scan_report():
    global _scan_task
    async with _scan_task_lock:
        if _scan_task is None or _scan_task.done():
            _scan_task = asyncio.create_task(
                asyncio.to_thread(_scan_report, settings.scan_top_n)
            )
        task = _scan_task
    return await asyncio.shield(task)


@app.on_event("startup")
def register_render_telegram_webhook():
    global telegram_registration_status, telegram_menu_status
    if not settings.telegram_bot_token or not settings.telegram_webhook_secret or not settings.telegram_target_chat_id:
        telegram_registration_status="missing_environment_variables"
        return
    host=os.getenv("RENDER_EXTERNAL_URL") or os.getenv("VERCEL_PROJECT_PRODUCTION_URL") or os.getenv("VERCEL_URL")
    if not host:
        telegram_registration_status="deployment_url_unavailable"
        return
    if not host.startswith("http"):
        host="https://"+host
    url=host.rstrip("/")+"/telegram/webhook"
    try:
        import httpx
        me=httpx.get(f"https://api.telegram.org/bot{settings.telegram_bot_token}/getMe",timeout=15)
        me.raise_for_status()
        bot=me.json()
        if not bot.get("ok"):
            telegram_registration_status="bot_token_invalid"
            return
        response=httpx.post(f"https://api.telegram.org/bot{settings.telegram_bot_token}/setWebhook",
            json={"url":url,"secret_token":settings.telegram_webhook_secret,
                  "allowed_updates":["message"]},timeout=15)
        response.raise_for_status()
        telegram_registration_status="registered" if response.json().get("ok") else "registration_failed"
        try:
            commands = [
                {"command":"start","description":"Start the Advanced Scanner"},
                {"command":"help","description":"Show available commands"},
                {"command":"status","description":"Service and scanner status"},
                {"command":"signals","description":"Recent analysis events"},
                {"command":"perf","description":"Paper-trading performance"},
                {"command":"scan","description":"Scan top 50 USDT Spot pairs"},
                {"command":"pause","description":"Pause scanner event intake"},
                {"command":"resume","description":"Resume scanner event intake"},
                {"command":"tune","description":"Show runtime configuration policy"},
            ]
            menu_response=httpx.post(
                f"https://api.telegram.org/bot{settings.telegram_bot_token}/setMyCommands",
                json={"commands":commands},timeout=15,
            )
            menu_response.raise_for_status()
            button_response=httpx.post(
                f"https://api.telegram.org/bot{settings.telegram_bot_token}/setChatMenuButton",
                json={"menu_button":{"type":"commands"}},timeout=15,
            )
            button_response.raise_for_status()
            telegram_menu_status="registered" if menu_response.json().get("ok") and button_response.json().get("ok") else "registration_failed"
        except Exception as menu_exc:
            telegram_menu_status=f"registration_failed:{type(menu_exc).__name__}"
        print(f"Telegram webhook {telegram_registration_status}; command menu {telegram_menu_status}; bot=@{bot.get('result',{}).get('username','unknown')}")
    except Exception as exc:
        telegram_registration_status=f"registration_failed:{type(exc).__name__}"
        print(f"Telegram webhook registration failed: {type(exc).__name__}")




def _scan_report(limit=None):
    scan = scan_universe(limit or settings.scan_top_n, include_report=True)
    rows = scan["results"]
    rejection_counts = {"htf_bias": 0, "htf_strict_slope": 0, "execution_trend_1h": 0, "execution_pattern": 0, "volatility": 0, "confluence_score": 0, "risk_reward": 0, "context_unverified": 0}
    candidates = []
    reason_counts = {}
    rejection_details = []
    for row in rows:
        reasons = row.get("rejection_reasons", [])
        for reason in reasons:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
        if reasons:
            rejection_details.append({"symbol": row.get("symbol"), "reasons": reasons,
                                      "score": row.get("confluence_score"),
                                      "score_max_available": row.get("score_max_available", 100),
                                      "gates": row.get("diagnostic_gates", {}),
                                      "execution_pattern_diagnostics": row.get("execution_pattern_diagnostics", {}),
                                      "score_components": row.get("score_component_points", {}),
                                      "warnings": row.get("diagnostic_warnings", [])})
        if not row["htf_bias"]:
            rejection_counts["htf_bias"] += 1
        if not row.get("htf_strict_slope_alignment", False):
            rejection_counts["htf_strict_slope"] += 1
        if not row.get("execution_trend_1h", row.get("trend_1h", False)):
            rejection_counts["execution_trend_1h"] += 1
        if not row.get("volatility_ok", False):
            rejection_counts["volatility"] += 1
        execution_pattern = bool(row.get("range_breakout") or row.get("sweep_reclaim") or row.get("retest_proxy"))
        if not execution_pattern:
            rejection_counts["execution_pattern"] += 1
        if row["confluence_score"] < settings.min_confluence_score:
            rejection_counts["confluence_score"] += 1
        if not row.get("risk_reward_verified", False) or row.get("risk_reward_tp1", 0) < 1.5:
            rejection_counts["risk_reward"] += 1
        if any(reason.startswith("CONTEXT_UNVERIFIED") for reason in reasons):
            rejection_counts["context_unverified"] += 1
        if (row.get("entry_eligible", False) is True
                and row.get("risk_reward_verified", False) is True
                and row.get("risk_reward_tp1", 0) >= 1.5
                and row["htf_bias"] and row.get("htf_strict_slope_alignment", False)
                and row.get("execution_trend_1h", row.get("trend_1h", False))
                and execution_pattern and row.get("volatility_ok", False)
                and row["confluence_score"] >= settings.min_confluence_score):
            candidates.append(row)
    pattern_condition_counts = {}
    for row in rows:
        conditions = row.get("execution_pattern_diagnostics", {}).get("conditions", {})
        for name, passed in conditions.items():
            item = pattern_condition_counts.setdefault(name, {"passed": 0, "failed": 0})
            item["passed" if passed else "failed"] += 1
    return {
        "status": "completed",
        "symbols_requested": scan["requested_symbols"],
        "symbols_scanned": scan["successful_symbols"],
        "symbols_attempted": scan["attempted_symbols"],
        "candidate_pool_size": scan["candidate_pool_size"],
        "symbols_failed": scan["failed_symbols"],
        "symbols_unscanned": scan["unscanned_symbols"],
        "universe_exhausted": scan["universe_exhausted"],
        "failure_reasons": scan["failure_reasons"],
        "failure_details": scan.get("failure_details", []),
        "failure_timeframes": scan.get("failure_timeframes", {}),
        "provider_summary": scan.get("provider_summary", {}),
        "market_context": rows[0].get("market_context", {}) if rows else {},
        "rejection_counts": rejection_counts,
        "rejection_reason_counts": dict(sorted(reason_counts.items(), key=lambda item: (-item[1], item[0]))),
        "rejection_details": rejection_details[:50],
        "execution_pattern_condition_counts": pattern_condition_counts,
        "duration_seconds": scan["duration_seconds"],
        "workers": scan["workers"],
        "candidate_count": len(candidates),
        "candidates": candidates[:20],
        "diagnostics": rows[:10],
    }


 
async def _send_scan_result(chat_id):
    import httpx
    try:
        report = await asyncio.wait_for(_get_shared_scan_report(), timeout=150)
        candidates = report["candidates"]
        lines = [f"{r['symbol']} | {r['confluence_score']}/100 | RVOL {r['rvol_15m']:.2f}"
                 for r in candidates[:10]]
        rejects = report["rejection_counts"]
        reason_summary = ", ".join(
            f"{reason}={count}" for reason,count in list(report.get("rejection_reason_counts", {}).items())[:5]
        ) or "none"
        failure_text = ", ".join(
            f"{reason} ({count})"
            for reason,count in sorted(report["failure_reasons"].items(), key=lambda item: item[1], reverse=True)[:3]
        ) or "none"
        failed_symbol_lines = [
            f"{item.get('symbol', 'UNKNOWN')}: {item.get('error_type', 'Error')} - {item.get('reason', 'unknown')}"
            for item in report.get("failure_details", [])[:5]
        ]
        failed_symbol_text = "\n".join(failed_symbol_lines) or "none"
        timeframe_failures = ", ".join(
            f"{timeframe}={count}" for timeframe, count in report.get("failure_timeframes", {}).items()
        ) or "unclassified"
        provider_mix = ", ".join(
            f"{name}={count}" for name,count in report.get("provider_summary", {}).get("symbol_sources", {}).items()
        ) or "unavailable"
        context = report.get("market_context", {})
        dominance_provider = context.get("dominance_provider") or "no provider"
        dominance_attribution = " (Powered by CoinPaprika)" if dominance_provider == "COINPAPRIKA_GLOBAL" else ""
        usdt_dominance_status = context.get("usdt_dominance_status", "UNKNOWN")
        context_summary = (
            f"BTC Dominance {context.get('dominance_context_status', 'UNKNOWN')} "
            f"({dominance_provider}{dominance_attribution}); "
            f"USDT Dominance {usdt_dominance_status}; "
            f"Funding/OI {context.get('funding_oi_context_status', 'UNKNOWN')} "
            f"({context.get('funding_oi_provider') or 'no provider'})"
        )
        context_warnings = "; ".join(
            str(context.get(key)) for key in ("dominance_warning", "funding_oi_warning")
            if context.get(key)
        ) or "none"
        pattern_counts = report.get("execution_pattern_condition_counts", {})
        pattern_lines = [
            f"{name}: pass {counts.get('passed', 0)} / fail {counts.get('failed', 0)}"
            for name, counts in pattern_counts.items()
        ]
        pattern_summary = "; ".join(pattern_lines[:8]) or "unavailable"
        timeframe_sources = report.get("provider_summary", {}).get("timeframe_sources", {})
        timeframe_summary = "; ".join(
            f"{timeframe} " + ",".join(f"{provider}:{count}" for provider, count in sources.items())
            for timeframe, sources in timeframe_sources.items()
        ) or "unavailable"
        rejection_lines = []
        for item in report.get("rejection_details", [])[:5]:
            reasons = ",".join(item.get("reasons", [])[:3]) or "no rejection reason"
            components = item.get("score_components", {})
            component_text = ",".join(f"{key}:{value}" for key, value in list(components.items())[:5]) or "score breakdown unavailable"
            rejection_lines.append(
                f"{item.get('symbol', 'UNKNOWN')} score {item.get('score', '?')}/"
                f"{item.get('score_max_available', 100)} | {reasons} | {component_text}"
            )
        rejection_detail_text = "\n".join(rejection_lines) or "none"
        answer = (
            "RNASAKS ADVANCED SCANNER\n"
            f"Data-complete pairs: {report['symbols_scanned']}/{report['symbols_requested']}\n"
            f"Pairs attempted: {report['symbols_attempted']} | Failed: {report['symbols_failed']}\n"
            f"Scan duration: {report['duration_seconds']:.1f}s\n"
            f"Qualified diagnostics: {len(candidates)}\n"
            f"Filter rejects (overlapping): HTF {rejects['htf_bias']}, strict slope {rejects['htf_strict_slope']}, 1H trend {rejects['execution_trend_1h']}, pattern {rejects['execution_pattern']}, volatility {rejects['volatility']}, score {rejects['confluence_score']}, R:R {rejects['risk_reward']}, context {rejects['context_unverified']}\n"
            f"Top rejection reasons: {reason_summary}\n"
            f"Execution pattern conditions: {pattern_summary}\n"
            f"Provider by timeframe: {timeframe_summary}\n"
            f"Top rejected pairs (score | reasons | component points):\n{rejection_detail_text}\n"
            f"Data providers: {provider_mix}\n"
            f"Market context: {context_summary}\n"
            f"Context warnings: {context_warnings}\n"
            f"Data errors: {failure_text}\n"
            f"Failure timeframe counts: {timeframe_failures}\n"
            f"Failed symbols (first 5):\n{failed_symbol_text}\n"
            + ("\n".join(lines) if lines else "No candidates passed filters.")
            + "\nDiagnostics only; no buy/sell signal or order."
        )
    except Exception as exc:
        import logging
        logging.exception("Telegram background /scan failed")
        detail = str(exc).splitlines()[0][:180]
        answer = (
            "SCAN TEMPORARILY UNAVAILABLE\n"
            "Market data provider returned an error. No scan results were generated.\n"
            f"Technical detail: {type(exc).__name__}: {detail}\n"
            "Please wait and retry /scan. No orders were placed."
        )
    # Telegram sendMessage text is limited to 4096 characters. Keep a safety
    # margin so verbose provider errors cannot make the entire scan report fail.
    if len(answer) > 3900:
        answer = answer[:3860].rsplit("\n", 1)[0] + "\n[Report truncated to fit Telegram message limit.]"
    async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0)) as client:
        response = await client.post(
            f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": answer},
        )
        response.raise_for_status()


def _notify_scan(report):
    if not settings.telegram_bot_token or not settings.telegram_target_chat_id:
        return False
    import httpx
    candidates=report["candidates"]
    lines=[f"{r['symbol']} | score {r['confluence_score']}/100 | RVOL {r['rvol_15m']:.2f} | ATR {r['atr_pct_15m']:.2f}%"
           for r in candidates[:8]]
    body=("RNASAKS | TOP USDT SCAN\n"
          f"Scanned: {report['symbols_scanned']}/{report['symbols_requested']} | "
          f"Failed: {report['symbols_failed']} | Time: {report['duration_seconds']:.1f}s\n"
          f"Qualified diagnostics: {len(candidates)}\n"
          + ("\n".join(lines) if lines else "No candidates passed the diagnostic filters.")
          + "\nResearch diagnostics only. Not a buy/sell signal. No order placed.")
    response=httpx.post(f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
        json={"chat_id":settings.telegram_target_chat_id,"text":body,"disable_web_page_preview":True},timeout=15)
    response.raise_for_status()
    return True


@app.get("/")
def root():
    return {"name":"RNASAKS Advanced Scanner","mode":"STRICT_ANALYSIS_ONLY",
            "database":"Neon PostgreSQL required on Vercel","execution":False,
            "scanner":"Top USDT Spot pairs; closed-candle 1D/4H/1H/15m diagnostics"}


@app.get("/health")
def health():
    return {"status":"ok","mode":"STRICT_ANALYSIS_ONLY","execution":False,
            "telegram_webhook":telegram_registration_status,
            "telegram_command_menu":telegram_menu_status,
            "posthog_telemetry":getattr(app.state,"posthog_status","not_started")}


@app.get("/health/db")
def health_db():
    try:
        con=connect()
        con.execute("SELECT 1").fetchone()
        con.close()
        return {"status":"connected","provider":"Neon PostgreSQL" if (os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or os.getenv("NEON_DATABASE_URL")) else "local SQLite"}
    except Exception as exc:
        return {"status":"error","error_type":type(exc).__name__,"detail":str(exc)[:300]}


@app.get("/cron/scan")
async def cron_scan(authorization:str|None=Header(default=None)):
    secret=settings.cron_secret
    if not secret or authorization!=f"Bearer {secret}":
        raise HTTPException(401,"Unauthorized cron request")
    report=await asyncio.to_thread(_scan_report,settings.scan_top_n)
    await capture_event(app,"rnasaks_scan_completed",{
        "symbols_requested":report["symbols_requested"],
        "symbols_scanned":report["symbols_scanned"],
        "symbols_failed":report["symbols_failed"],
        "candidate_count":report["candidate_count"],
        "duration_seconds":report["duration_seconds"],
        "mode":"STRICT_ANALYSIS_ONLY",
    })
    try:
        report["telegram_notified"]=_notify_scan(report)
    except Exception:
        report["telegram_notified"]=False
    return report


@app.post("/telegram/webhook")
async def telegram_webhook(request:Request,x_telegram_bot_api_secret_token:str|None=Header(default=None)):
    if not settings.telegram_webhook_secret or x_telegram_bot_api_secret_token!=settings.telegram_webhook_secret:
        raise HTTPException(401,"Invalid Telegram webhook secret")
    update=await request.json()
    update_id=update.get("update_id")
    if isinstance(update_id, int):
        if update_id in _processed_telegram_updates:
            return {"ok": True, "duplicate": True}
        _processed_telegram_updates.add(update_id)
        if len(_processed_telegram_updates) > 2048:
            _processed_telegram_updates.clear()
            _processed_telegram_updates.add(update_id)
    message=update.get("message") or update.get("edited_message") or {}
    chat=message.get("chat",{})
    incoming=(message.get("text") or "").strip()
    if str(chat.get("id"))!=str(settings.telegram_target_chat_id):
        raise HTTPException(403,"Unauthorized Telegram chat")
    cmd=incoming.split()[0].split("@")[0].lower() if incoming else ""
    await capture_event(app,"rnasaks_telegram_command",{"command":cmd.lstrip("/")})
    con=connect()
    try:
        if cmd in {"/start","/help"}:
            answer=("RNASAKS ADVANCED SCANNER\n"
                    "Analysis-only | Binance Spot public data | No exchange execution\n"
                    "/status /signals /perf /scan /pause /resume /tune")
        elif cmd=="/status":
            total=con.execute("SELECT COUNT(*) AS n FROM rnasaks_events").fetchone()["n"]
            opened=con.execute("SELECT COUNT(*) AS n FROM rnasaks_paper_positions WHERE state='OPEN'").fetchone()["n"]
            answer=f"Mode: STRICT_ANALYSIS_ONLY\nEvents: {total}\nOpen paper positions: {opened}\nLive execution: DISABLED"
        elif cmd=="/signals":
            rows=con.execute("SELECT symbol,event_type,score,status FROM rnasaks_events ORDER BY id DESC LIMIT 10").fetchall()
            answer="Recent events:\n"+("\n".join(f"{r['symbol']} {r['event_type']} score={r['score']}" for r in rows) or "None")
        elif cmd=="/perf":
            rows=con.execute("SELECT realized_pnl FROM rnasaks_paper_positions WHERE state='CLOSED' ORDER BY opened_at").fetchall()
            pnls=[float(r["realized_pnl"] or 0) for r in rows]
            wins=[x for x in pnls if x>0]
            losses=[x for x in pnls if x<0]
            total=sum(pnls)
            curve=float(settings.paper_equity_usdt)
            peak=curve
            maxdd=0.0
            for pnl in pnls:
                curve+=pnl
                peak=max(peak,curve)
                maxdd=min(maxdd,curve/peak-1 if peak else 0)
            pf=(sum(wins)/abs(sum(losses))) if losses else ("infinity" if wins else "n/a")
            wr=len(wins)/len(pnls)*100 if pnls else 0
            exp=total/len(pnls) if pnls else 0
            answer=(f"Closed paper trades: {len(pnls)}\nWin rate: {wr:.1f}%\n"
                    f"Expectancy: {exp:.4f} USDT/trade\nProfit factor: {pf}\n"
                    f"Net PnL: {total:.4f} USDT\nMax drawdown: {abs(maxdd)*100:.2f}%\n"
                    "Paper results only; not independently validated.")
        elif cmd=="/scan":
            con.close()
            asyncio.create_task(_send_scan_result(chat.get("id")))
            return {"ok": True, "scan": "started"}
        elif cmd in {"/pause","/resume"}:
            value="true" if cmd=="/pause" else "false"
            if os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or os.getenv("NEON_DATABASE_URL"):
                con.execute("INSERT INTO rnasaks_kv(key,value) VALUES('paused',%s) ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value",(value,))
            else:
                con.execute("INSERT OR REPLACE INTO rnasaks_kv(key,value) VALUES(?,?)",("paused",value))
            con.commit()
            answer="Scanner paused." if value=="true" else "Scanner resumed. Analysis-only remains enforced."
        elif cmd=="/tune":
            answer="Runtime tuning is locked. Change reviewed Vercel environment variables and redeploy."
        else:
            answer="Unknown command. Use /status /signals /perf /scan /pause /resume /tune"
    finally:
        try:
            con.close()
        except Exception:
            pass
    import httpx
    async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0)) as client:
        response=await client.post(
            f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
            json={"chat_id":settings.telegram_target_chat_id,"text":answer},
        )
        response.raise_for_status()
    return {"ok":True}


@app.post("/telegram/register")
def register_telegram_webhook(x_setup_secret:str|None=Header(default=None)):
    if not settings.cron_secret or x_setup_secret!=settings.cron_secret:
        raise HTTPException(401,"Unauthorized setup request")
    if not settings.telegram_bot_token or not settings.telegram_webhook_secret:
        raise HTTPException(503,"Telegram token and webhook secret must be configured")
    host=os.getenv("RENDER_EXTERNAL_URL") or os.getenv("VERCEL_PROJECT_PRODUCTION_URL") or os.getenv("VERCEL_URL")
    if not host:
        raise HTTPException(503,"Vercel deployment URL unavailable")
    url="https://"+host+"/telegram/webhook"
    import httpx
    response=httpx.post(f"https://api.telegram.org/bot{settings.telegram_bot_token}/setWebhook",
      json={"url":url,"secret_token":settings.telegram_webhook_secret,"allowed_updates":["message"]},timeout=15)
    response.raise_for_status()
    return {"ok":True,"webhook_url":url,"telegram":response.json().get("description","registered")}
