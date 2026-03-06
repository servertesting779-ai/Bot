#!/usr/bin/env python3
"""
DIABLO WINGO BOT — Start/Stop + 10 Predictions then 30-min Break
"""

import time, json, asyncio, urllib.request, random
from telegram import ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# ══════════════════════════════════════════════════════
#  CONFIG
# ══════════════════════════════════════════════════════
BOT_TOKEN  = "8418860994:AAEdwdr_2igBNyTGncKrG5qnQ8RDR1WZ7YU"
WINGO_API  = "https://draw.ar-lottery01.com/WinGo/WinGo_1M/GetHistoryIssuePage.json"
POLL_SECS  = 8

MAX_PREDICTIONS = 10       # predictions per session
BREAK_SECONDS   = 30 * 60  # 30 minutes break

# ══════════════════════════════════════════════════════
#  MENU KEYBOARD  (START / STOP added at top)
# ══════════════════════════════════════════════════════
MENU_KEYBOARD = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton("▶️ START"),
            KeyboardButton("⏹️ STOP"),
        ],
        [
            KeyboardButton("🎯 PREDICTION"),
            KeyboardButton("📊 ANALYSIS"),
        ],
        [
            KeyboardButton("📋 HISTORY"),
            KeyboardButton("🏆 STATS"),
        ],
    ],
    resize_keyboard=True,
)

# ══════════════════════════════════════════════════════
#  ALL 25 TASHAN PATTERN RULES  (A=SMALL  B=BIG)
# ══════════════════════════════════════════════════════
TASHAN_RULES = [
    {"id":  1, "pat": "ABABABABAB",         "name": "AB×5 Perfect Alternating",       "weight": 10},
    {"id":  2, "pat": "AABBAABB",           "name": "AABB×2 Double Repeat",            "weight": 9},
    {"id":  3, "pat": "AAABBBAAABBB",       "name": "AAABBB×2 Triple Repeat",          "weight": 9},
    {"id":  4, "pat": "AAAABBBBAAAABBBB",   "name": "AAAABBBB×2 Quad Repeat",          "weight": 10},
    {"id":  5, "pat": "AABAABAAB",          "name": "AAB×3 Two-Small-One-Big",         "weight": 8},
    {"id":  6, "pat": "AAAAAAABBBBBBBB",    "name": "7S-7B Mega Block",                "weight": 10},
    {"id":  7, "pat": "ABBABBABB",          "name": "ABB×3 One-Small-Two-Big",         "weight": 8},
    {"id":  8, "pat": "AAABAAABAAAB",       "name": "AAAB×3 Three-Small-One-Big",      "weight": 9},
    {"id":  9, "pat": "AAABBAAABB",         "name": "AAABB×2 Three-Two Repeat",        "weight": 9},
    {"id": 10, "pat": "AAAABBABBBAAA",      "name": "4-2-1-3-3 Mixed Block",           "weight": 7},
    {"id": 11, "pat": "ABBBABBBABBB",       "name": "ABBB×3 One-Three Repeat",         "weight": 9},
    {"id": 12, "pat": "ABABBABBB",          "name": "AB-ABB-ABBB Progressive Big",     "weight": 8},
    {"id": 13, "pat": "AABBAAABBBAAAABBBB", "name": "2-3-4 Escalating Blocks",         "weight": 10},
    {"id": 14, "pat": "ABBAAABBBBB",        "name": "1-2-3-4 Staircase",               "weight": 8},
    {"id": 15, "pat": "AAAABBBAAAB",        "name": "4-3-2-1 Descending",              "weight": 8},
    {"id": 16, "pat": "ABAABBAAABBB",       "name": "1-2-3 Block Progression",         "weight": 8},
    {"id": 17, "pat": "AABBBABBBAA",        "name": "2-3-1-3-2 Symmetric",             "weight": 7},
    {"id": 18, "pat": "ABBAAABBBBBBBBB",    "name": "1-2-3-8 Explosive Big",           "weight": 7},
    {"id": 19, "pat": "ABBBABBB",           "name": "ABBB×2 Short Repeat",             "weight": 8},
    {"id": 20, "pat": "AABBBAAABBB",        "name": "AABBB×2 Two-Three Repeat",        "weight": 8},
    {"id": 21, "pat": "ABAABAAAB",          "name": "AB-AAB-AAAB Progressive Small",   "weight": 8},
    {"id": 22, "pat": "AABAABBAABBB",       "name": "AAB-AABB-AABBB Triple Prog",      "weight": 8},
    {"id": 23, "pat": "AAABAAAB",           "name": "AAAB×2 Short Three-One",          "weight": 7},
    {"id": 24, "pat": "AAABBBAAAABBB",      "name": "AAABBB then AAAABBB",             "weight": 8},
    {"id": 25, "pat": "AAAABBBAAAABBB",     "name": "AAAABBB×2 Four-Three Repeat",     "weight": 9},
]

# ══════════════════════════════════════════════════════
#  STATE
# ══════════════════════════════════════════════════════
history          = []
last_results     = []
stats            = {"total": 0, "wins": 0}
last_sent_period = None
sent_results     = set()
subscribers      = set()
_next_predict    = None
_next_period     = None
_next_conf       = 0
_active_rule     = None

# Per-chat session state
# chat_id -> {"active": bool, "pred_count": int, "on_break": bool, "break_until": float}
chat_state = {}

def get_state(cid):
    if cid not in chat_state:
        chat_state[cid] = {
            "active":      False,
            "pred_count":  0,
            "on_break":    False,
            "break_until": 0.0,
        }
    return chat_state[cid]

# ══════════════════════════════════════════════════════
#  CORE ENGINE
# ══════════════════════════════════════════════════════
def sz(n):
    return "BIG" if int(n) >= 5 else "SMALL"

def to_ab(res, n=30):
    return "".join("A" if r["size"] == "SMALL" else "B" for r in res[:n])

def analyze_all_patterns(res):
    if len(res) < 5:
        return []
    ab = to_ab(res, 30)
    matches = []
    for rule in TASHAN_RULES:
        rp = rule["pat"]
        score = 0; match_type = None; matched_pat = ""
        if rp in ab:
            score = min(99, 75 + len(rp) * 1.5) * rule["weight"] / 10
            match_type = "FULL"; matched_pat = rp
        if not matched_pat:
            for slen in range(min(len(rp), len(ab)), 3, -1):
                if ab[:slen] == rp[:slen]:
                    score = (55 + slen * 4) * rule["weight"] / 10
                    match_type = "LIVE"; matched_pat = rp; break
        if not matched_pat:
            for ln in range(min(8, len(rp)), 3, -1):
                for i in range(len(rp) - ln + 1):
                    sub = rp[i:i+ln]
                    if sub in ab:
                        sc = (50 + ln * 5) * rule["weight"] / 10
                        if sc > score:
                            score = sc; match_type = "PARTIAL"; matched_pat = sub
                        break
                if matched_pat: break
        if matched_pat and score > 0:
            idx = ab.rfind(matched_pat)
            if idx >= 0:
                npos = (len(ab) - idx) % len(rp)
                next_char = rp[npos % len(rp)]
                next_pred = "SMALL" if next_char == "A" else "BIG"
            else:
                next_pred = None
            matches.append({
                "rule_id": rule["id"], "name": rule["name"],
                "score": round(score, 1), "match_type": match_type,
                "pattern": matched_pat, "next": next_pred,
            })
    matches.sort(key=lambda x: x["score"], reverse=True)
    return matches

def weighted_vote(matches):
    votes = {"BIG": 0.0, "SMALL": 0.0}
    for m in matches[:10]:
        if m["next"]: votes[m["next"]] += m["score"]
    total = votes["BIG"] + votes["SMALL"]
    if total == 0: return None, 0, None
    winner = "BIG" if votes["BIG"] >= votes["SMALL"] else "SMALL"
    conf   = round((votes[winner] / total) * 100, 1)
    return winner, conf, matches[0] if matches else None

def stat_fallback(res):
    sizes = [r["size"] for r in res[:10]]
    if len(sizes) < 3: return random.choice(["BIG","SMALL"]), 60
    l3 = sizes[:3]
    if l3[0]==l3[1]==l3[2]: return ("SMALL" if l3[0]=="BIG" else "BIG"), 78
    if l3[0]!=l3[1] and l3[1]!=l3[2]: return ("SMALL" if l3[2]=="BIG" else "BIG"), 74
    big = sizes[:8].count("BIG"); sm = sizes[:8].count("SMALL")
    if big >= 6: return "SMALL", 70
    if sm  >= 6: return "BIG", 70
    return sizes[0], 62

def full_predict(res):
    matches = analyze_all_patterns(res)
    pred, conf, best_rule = weighted_vote(matches)
    if pred is None or conf < 55:
        fp, fc = stat_fallback(res)
        if pred is None or fc > conf:
            pred, conf = fp, fc; best_rule = None
    return pred, conf, best_rule, matches

def upd_stats():
    done = [h for h in history if h["result"] in ("WIN","LOSS")]
    stats["total"] = len(done)
    stats["wins"]  = sum(1 for h in done if h["result"] == "WIN")

def wr():
    if not stats["total"]: return "0%"
    return f"{stats['wins']/stats['total']*100:.1f}%"

def streak():
    s = 0
    for h in history:
        if h["result"] == "WIN": s += 1
        elif h["result"] == "LOSS": break
    return s

# ══════════════════════════════════════════════════════
#  MESSAGE BUILDERS
# ══════════════════════════════════════════════════════
def pred_msg(period, pred, conf, matches, count=None):
    dot = "🔴" if pred == "BIG" else "🔵"
    p   = period[-6:]
    count_line = f"📍 *Prediction* : `{count}/{MAX_PREDICTIONS}`\n" if count else ""
    lines = [
        f"╔══════════════════════════╗",
        f"║   🎯 *WINGO PREDICTION*   ║",
        f"╚══════════════════════════╝",
        f"",
        count_line + f"📌 *Period*   : `{p}`",
        f"{dot} *Predict*  : *{pred}*",
        f"📊 *Confidence*: `{conf:.0f}%`",
        f"",
    ]
    if matches:
        lines.append(f"🔍 *Top Pattern Matches:*")
        for m in matches[:3]:
            mt = {"FULL":"✅","LIVE":"🔆","PARTIAL":"🔸"}.get(m["match_type"],"•")
            ar = "🔴" if m["next"]=="BIG" else "🔵"
            lines.append(f"  {mt} Rule #{m['rule_id']} → {ar} {m['next']} `{m['score']:.0f}pts`")
    lines += [
        f"",
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"🏆 Rate: *{wr()}*  🔥 Streak: *{streak()}*",
        f"W:{stats['wins']}  L:{stats['total']-stats['wins']}  T:{stats['total']}",
    ]
    return "\n".join(lines)

def res_msg(period, pred, actual, result, conf):
    icon = "✅ WIN" if result=="WIN" else "❌ LOSS"
    pd = "🔴" if pred=="BIG" else "🔵"
    ad = "🔴" if actual=="BIG" else "🔵"
    p  = period[-6:]
    return "\n".join([
        f"{'✅' if result=='WIN' else '❌'} *RESULT* — Period `{p}`",
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"{pd} Predicted : *{pred}*  `({conf:.0f}%)`",
        f"{ad} Actual    : *{actual}*",
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"{'🎉' if result=='WIN' else '😔'} *{icon}*",
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"🏆 Rate: *{wr()}*  🔥 Streak: *{streak()}*",
        f"W:{stats['wins']}  L:{stats['total']-stats['wins']}  T:{stats['total']}",
    ])

def hist_msg():
    done = [h for h in history if h["result"] in ("WIN","LOSS")][:12]
    if not done: return "⏳ No history yet. Wait for first prediction..."
    lines = ["📋 *RECENT RESULTS*\n", "`Period   Pred    Act`"]
    for h in done:
        ic = "✅" if h["result"]=="WIN" else "❌"
        lines.append(f"`{h['period'][-6:]}  {h['predict']:<7} {h['actual']:<5}`{ic}")
    lines.append(f"\n🏆 *Win Rate: {wr()}*  W:{stats['wins']} L:{stats['total']-stats['wins']}")
    return "\n".join(lines)

def analysis_msg(res):
    matches = analyze_all_patterns(res)
    if not matches: return "⏳ Not enough data yet. Please wait..."
    big_v = sum(m["score"] for m in matches if m["next"]=="BIG")
    sm_v  = sum(m["score"] for m in matches if m["next"]=="SMALL")
    tot   = big_v + sm_v
    lines = [
        "🔬 *PATTERN ANALYSIS*\n",
        f"📊 Analyzed last {min(30,len(res))} results",
        f"🎯 {len(matches)} patterns matched\n",
    ]
    if tot > 0:
        lines += [
            f"🔴 BIG   : `{big_v:.0f}pts` ({big_v/tot*100:.0f}%)",
            f"🔵 SMALL : `{sm_v:.0f}pts` ({sm_v/tot*100:.0f}%)",
            f"",
        ]
    lines.append(f"*Top 5 Rules:*")
    for m in matches[:5]:
        mt = {"FULL":"✅ FULL","LIVE":"🔆 LIVE","PARTIAL":"🔸 PART"}.get(m["match_type"],"•")
        ar = "🔴" if m["next"]=="BIG" else "🔵"
        lines.append(f"  Rule #{m['rule_id']} {mt} → {ar} *{m['next']}* `{m['score']:.0f}pts`")
        lines.append(f"  _{m['name']}_")
    return "\n".join(lines)

def stats_msg():
    return "\n".join([
        f"📊 *STATS*",
        f"━━━━━━━━━━━━━━━━━━━━",
        f"🏆 Win Rate : *{wr()}*",
        f"✅ Wins     : {stats['wins']}",
        f"❌ Losses   : {stats['total']-stats['wins']}",
        f"🎲 Total    : {stats['total']}",
        f"🔥 Streak   : {streak()}",
        f"📡 Engine   : 25 Tashan Rules",
    ])

# ══════════════════════════════════════════════════════
#  HANDLERS
# ══════════════════════════════════════════════════════
async def cmd_start(update, ctx: ContextTypes.DEFAULT_TYPE):
    cid = update.effective_chat.id
    subscribers.add(cid)
    st = get_state(cid)
    st["active"]      = True
    st["pred_count"]  = 0
    st["on_break"]    = False
    st["break_until"] = 0.0
    await update.message.reply_text(
        "🤖 *DIABLO WINGO BOT v3*\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "✅ *Subscribed!*\n\n"
        f"📌 Bot sends *{MAX_PREDICTIONS} predictions*, then\n"
        f"⏸️ Takes *{BREAK_SECONDS//60} min break*, then repeats.\n\n"
        "▶️ Press *START* to begin predictions\n"
        "⏹️ Press *STOP* to pause anytime\n"
        "👇 Use menu buttons below:",
        parse_mode="Markdown",
        reply_markup=MENU_KEYBOARD,
    )

async def cmd_stop_cmd(update, ctx: ContextTypes.DEFAULT_TYPE):
    cid = update.effective_chat.id
    subscribers.discard(cid)
    st = get_state(cid)
    st["active"] = False
    await update.message.reply_text(
        "🛑 *Stopped!* Predictions paused.\nSend /start or press ▶️ START to resume.",
        parse_mode="Markdown",
        reply_markup=MENU_KEYBOARD,
    )

async def handle_menu(update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    cid  = update.effective_chat.id

    # ── ▶️ START button ──
    if "START" in text:
        subscribers.add(cid)
        st = get_state(cid)
        st["active"]      = True
        st["pred_count"]  = 0
        st["on_break"]    = False
        st["break_until"] = 0.0
        await update.message.reply_text(
            "▶️ *STARTED!*\n"
            f"📌 Sending next *{MAX_PREDICTIONS} predictions* automatically.\n"
            f"⏸️ After that: *{BREAK_SECONDS//60} min break*, then auto-resumes.",
            parse_mode="Markdown",
            reply_markup=MENU_KEYBOARD,
        )
        return

    # ── ⏹️ STOP button ──
    if "STOP" in text:
        subscribers.discard(cid)
        st = get_state(cid)
        st["active"] = False
        await update.message.reply_text(
            "⏹️ *STOPPED!* Predictions paused.\nPress ▶️ *START* to resume anytime.",
            parse_mode="Markdown",
            reply_markup=MENU_KEYBOARD,
        )
        return

    # Other buttons
    subscribers.add(cid)

    if "PREDICTION" in text:
        st = get_state(cid)
        if st.get("on_break"):
            remaining = int(st["break_until"] - time.time())
            mins = max(0, remaining // 60)
            secs = max(0, remaining % 60)
            await update.message.reply_text(
                f"⏸️ *On Break!*\nNext predictions resume in: `{mins}m {secs}s`",
                parse_mode="Markdown", reply_markup=MENU_KEYBOARD,
            )
        elif _next_predict and _next_period:
            matches = analyze_all_patterns(last_results)
            await update.message.reply_text(
                pred_msg(_next_period, _next_predict, _next_conf, matches),
                parse_mode="Markdown", reply_markup=MENU_KEYBOARD,
            )
        else:
            await update.message.reply_text(
                "⏳ Collecting live data, please wait...",
                reply_markup=MENU_KEYBOARD,
            )

    elif "ANALYSIS" in text:
        await update.message.reply_text(
            analysis_msg(last_results),
            parse_mode="Markdown", reply_markup=MENU_KEYBOARD,
        )

    elif "HISTORY" in text:
        await update.message.reply_text(
            hist_msg(),
            parse_mode="Markdown", reply_markup=MENU_KEYBOARD,
        )

    elif "STATS" in text:
        await update.message.reply_text(
            stats_msg(),
            parse_mode="Markdown", reply_markup=MENU_KEYBOARD,
        )

# ══════════════════════════════════════════════════════
#  BROADCAST  (respects per-chat session state)
# ══════════════════════════════════════════════════════
async def broadcast(bot, text, pred_update=False):
    now = time.time()
    for cid in list(subscribers):
        st = get_state(cid)

        if not st["active"]:
            continue

        # Check if break ended → auto-resume
        if st["on_break"] and now >= st["break_until"]:
            st["on_break"]   = False
            st["pred_count"] = 0
            try:
                await bot.send_message(
                    chat_id=cid,
                    text="✅ *Break over! Resuming predictions now...*\n📌 Next 10 predictions starting!",
                    parse_mode="Markdown",
                    reply_markup=MENU_KEYBOARD,
                )
            except Exception:
                pass

        if st["on_break"]:
            continue  # still on break

        if pred_update:
            st["pred_count"] += 1
            count = st["pred_count"]

            # Inject count into message
            msg_with_count = pred_msg(
                _next_period, _next_predict, _next_conf,
                analyze_all_patterns(last_results),
                count=count,
            ) if _next_period else text

            try:
                await bot.send_message(
                    chat_id=cid, text=msg_with_count,
                    parse_mode="Markdown",
                    reply_markup=MENU_KEYBOARD,
                )
            except Exception:
                pass

            # After MAX_PREDICTIONS → start break
            if count >= MAX_PREDICTIONS:
                st["on_break"]    = True
                st["break_until"] = now + BREAK_SECONDS
                st["pred_count"]  = 0
                resume_time = time.strftime("%H:%M", time.localtime(st["break_until"]))
                try:
                    await bot.send_message(
                        chat_id=cid,
                        text=(
                            f"⏸️ *{MAX_PREDICTIONS} Predictions Completed!*\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"😴 Taking *{BREAK_SECONDS//60} minute break...*\n"
                            f"🕐 Auto-resume at: `{resume_time}`\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"💤 Relax! Bot will restart automatically."
                        ),
                        parse_mode="Markdown",
                        reply_markup=MENU_KEYBOARD,
                    )
                except Exception:
                    pass
        else:
            # Result messages — always send, not counted
            try:
                await bot.send_message(
                    chat_id=cid, text=text,
                    parse_mode="Markdown",
                    reply_markup=MENU_KEYBOARD,
                )
            except Exception:
                pass

# ══════════════════════════════════════════════════════
#  POLL LOOP
# ══════════════════════════════════════════════════════
async def poll_loop(bot):
    global last_sent_period, _next_predict, _next_period, _next_conf, _active_rule
    print(f"🚀 DIABLO WINGO BOT — 25 Tashan rules | {MAX_PREDICTIONS} preds → {BREAK_SECONDS//60}min break")

    while True:
        try:
            url = f"{WINGO_API}?t={int(time.time()*1000)}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                items = json.loads(r.read().decode()).get("data",{}).get("list",[])

            if not items:
                await asyncio.sleep(POLL_SECS); continue

            new_res = [{"number": int(i["number"]), "size": sz(i["number"])} for i in items[:15]]
            last_results[:] = (new_res + last_results)[:40]

            for item in items:
                issue  = item["issueNumber"]
                actual = sz(item["number"])
                for entry in history:
                    if entry["period"]==issue and entr
