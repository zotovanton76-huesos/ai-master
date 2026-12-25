import os, sqlite3, secrets, hashlib, hmac, urllib.parse, urllib.request, re
from datetime import datetime, timezone
from typing import Optional
from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

DB=os.getenv("DATABASE_PATH","ai_master.db")
KEY=os.getenv("GEMINI_API_KEY","")
MODEL=os.getenv("GEMINI_MODEL","gemini-3.5-flash-lite")
SECRET=os.getenv("APP_SECRET","")
STEAM_API_KEY=os.getenv("STEAM_API_KEY","")
app=FastAPI(title="DOTA MASTER API")
allowed_origins=[x.strip() for x in os.getenv("CORS_ORIGINS","http://localhost:8080").split(",") if x.strip()]
allowed_origins.append("https://zotovanton76-huesos.github.io")
app.add_middleware(CORSMiddleware,allow_origins=allowed_origins,allow_methods=["*"],allow_headers=["*"])
PLANS={"free":{"monthly_credits":150,"price_kzt":0},"pro":{"monthly_credits":500,"price_kzt":1990},"business":{"monthly_credits":1800,"price_kzt":4990}}
PACKS={"small":{"credits":300,"price_kzt":499},"medium":{"credits":800,"price_kzt":999},"large":{"credits":2000,"price_kzt":1990}}

def conn():
 c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
with conn() as c:
 c.execute("CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE NOT NULL,pw TEXT NOT NULL,plan TEXT NOT NULL,credits INTEGER NOT NULL,created TEXT NOT NULL)")
 c.execute("CREATE TABLE IF NOT EXISTS usage(id INTEGER PRIMARY KEY,user_id TEXT,tool TEXT,credits INTEGER,created TEXT)")
def pw_hash(p,s=None):
 s=s or secrets.token_hex(16); return s+"$"+hashlib.pbkdf2_hmac("sha256",p.encode(),s.encode(),200000).hex()
def token(uid):
 if not SECRET: raise HTTPException(503,"APP_SECRET не настроен")
 return uid+"."+hmac.new(SECRET.encode(),uid.encode(),hashlib.sha256).hexdigest()
def user(auth):
 if not auth or not auth.startswith("Bearer ") or not SECRET: raise HTTPException(401,"Нужна авторизация")
 try: uid,sig=auth[7:].rsplit(".",1)
 except ValueError: raise HTTPException(401,"Недействительный токен")
 good=hmac.new(SECRET.encode(),uid.encode(),hashlib.sha256).hexdigest()
 if not hmac.compare_digest(sig,good): raise HTTPException(401,"Недействительный токен")
 with conn() as c: u=c.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
 if not u: raise HTTPException(401,"Пользователь не найден")
 return u
class Prompt(BaseModel):
 prompt:str=Field(min_length=2,max_length=10000)
 tool:str=Field(default="assistant",max_length=40)

STEAM_RETURN_URL=os.getenv("STEAM_RETURN_URL","https://ai-master-production-428e3f1d.up.railway.app/api/auth/steam/callback")
FRONTEND_URL=os.getenv("FRONTEND_URL","https://zotovanton76-huesos.github.io/ai-master/")
STEAM_OPENID="https://steamcommunity.com/openid/login"

@app.get("/api/auth/steam")
def steam_login():
 params={
  "openid.ns":"http://specs.openid.net/auth/2.0",
  "openid.mode":"checkid_setup",
  "openid.return_to":STEAM_RETURN_URL,
  "openid.realm":STEAM_RETURN_URL.rsplit("/api/",1)[0]+"/",
  "openid.identity":"http://specs.openid.net/auth/2.0/identifier_select",
  "openid.claimed_id":"http://specs.openid.net/auth/2.0/identifier_select"
 }
 return RedirectResponse(STEAM_OPENID+"?"+urllib.parse.urlencode(params),status_code=302)

@app.api_route("/api/auth/steam/callback",methods=["GET","POST"])
async def steam_callback(request:Request):
 if request.method=="GET":
  params=dict(request.query_params)
 else:
  params=dict(urllib.parse.parse_qsl((await request.body()).decode("utf-8","replace")))
 claimed=params.get("openid.claimed_id","")
 match=re.fullmatch(r"https?://steamcommunity\.com/openid/id/(\d+)",claimed)
 if params.get("openid.mode")!="id_res" or not match:
  raise HTTPException(400,"Авторизация Steam отменена или вернула неверный Steam ID")
 if params.get("openid.return_to")!=STEAM_RETURN_URL:
  raise HTTPException(400,"Неверный адрес возврата Steam")
 verify=dict(params);verify["openid.mode"]="check_authentication"
 req=urllib.request.Request(STEAM_OPENID,data=urllib.parse.urlencode(verify).encode(),headers={"Content-Type":"application/x-www-form-urlencoded"})
 try:
  with urllib.request.urlopen(req,timeout=12) as response:
   verified=response.read(4096).decode("utf-8","replace")
 except Exception:
  raise HTTPException(502,"Не удалось проверить ответ Steam")
 if "is_valid:true" not in verified.replace("\r","").replace("\n",""):
  raise HTTPException(401,"Steam не подтвердил авторизацию")
 steam_id=match.group(1); email=f"steam_{steam_id}@steam.tohadota2.local"
 with conn() as c:
  u=c.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
  if not u:
   uid=secrets.token_urlsafe(18)
   c.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",(uid,email,pw_hash(secrets.token_urlsafe(40)),"free",PLANS["free"]["monthly_credits"],datetime.now(timezone.utc).isoformat()))
   u=c.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
  access=token(u["id"])
 target=FRONTEND_URL+("?" if "?" not in FRONTEND_URL else "&")+urllib.parse.urlencode({"steam_token":access,"steam_id":steam_id})
 return RedirectResponse(target,status_code=303)

def fetch_json(url):
 req=urllib.request.Request(url,headers={"User-Agent":"TohaDota2/1.0"})
 with urllib.request.urlopen(req,timeout=12) as response:
  return __import__("json").loads(response.read().decode("utf-8"))

def dota_rank(rank_tier):
 if not rank_tier: return "Не откалиброван"
 medal={1:"Рекрут",2:"Страж",3:"Рыцарь",4:"Герой",5:"Легенда",6:"Властелин",7:"Божество",8:"Титан"}.get(int(rank_tier)//10)
 if not medal: return "Неизвестно"
 stars=int(rank_tier)%10
 return medal if medal=="Титан" else medal+" "+str(max(1,stars))

@app.get("/api/steam/profile")
def steam_profile(authorization:Optional[str]=Header(None)):
 u=user(authorization)
 steam_id=u["email"].removeprefix("steam_").removesuffix("@steam.tohadota2.local")
 # OpenDota принимает 32-битный account_id, а Steam OpenID возвращает 64-битный SteamID.
 try:
  account_id=str(int(steam_id)-76561197960265728)
 except (TypeError,ValueError):
  raise HTTPException(400,"Некорректный Steam ID")
 profile={}
 wins=losses=0
 rank_tier=None
 opendota_profile_error=None
 opendota_wl_error=None
 opendota_request_error=None
 try:
  od=fetch_json("https://api.opendota.com/api/players/"+account_id)
  profile=od.get("profile") or {}
  rank_tier=od.get("rank_tier")
 except Exception as e:
  opendota_profile_error=type(e).__name__+": "+str(e)[:220]
 stats_pending=False
 try:
  wl=fetch_json("https://api.opendota.com/api/players/"+account_id+"/wl")
  wins=int(wl.get("win") or 0); losses=int(wl.get("lose") or 0)
 except Exception as e:
  opendota_wl_error=type(e).__name__+": "+str(e)[:220]
 recent_matches=[]
 recent_matches_error=None
 average_kda=None
 estimated_mmr=None
 try:
  estimate=od.get("mmr_estimate") or {}
  estimated_mmr=estimate.get("estimate") or profile.get("solo_competitive_rank") or profile.get("competitive_rank")
  raw_matches=fetch_json("https://api.opendota.com/api/players/"+account_id+"/recentMatches")
  hero_rows=fetch_json("https://api.opendota.com/api/heroStats")
  hero_map={int(h.get("id")):h for h in hero_rows if h.get("id") is not None}
  total_kills=total_deaths=total_assists=0
  for m in raw_matches[:10]:
   hero=hero_map.get(int(m.get("hero_id") or 0),{})
   won=(bool(m.get("radiant_win")) and int(m.get("player_slot",0))<128) or (not bool(m.get("radiant_win")) and int(m.get("player_slot",0))>=128)
   recent_matches.append({
    "match_id":m.get("match_id"),
    "hero_id":m.get("hero_id"),
    "hero_name":hero.get("localized_name") or "Неизвестный герой",
    "hero_icon":"https://cdn.cloudflare.steamstatic.com"+(hero.get("img") or ""),
    "win":won,
    "duration":m.get("duration"),
    "start_time":m.get("start_time"),
    "kills":int(m.get("kills") or 0),
    "deaths":int(m.get("deaths") or 0),
    "assists":int(m.get("assists") or 0),
    "last_hits":int(m.get("last_hits") or 0),
    "gold_per_min":int(m.get("gold_per_min") or 0),
    "xp_per_min":int(m.get("xp_per_min") or 0),
    "hero_damage":int(m.get("hero_damage") or 0),
    "tower_damage":int(m.get("tower_damage") or 0),
    "game_mode":m.get("game_mode")
   })
   total_kills+=int(m.get("kills") or 0)
   total_deaths+=int(m.get("deaths") or 0)
   total_assists+=int(m.get("assists") or 0)
  if recent_matches:
   average_kda=round((total_kills+total_assists)/max(1,total_deaths),2)
 except Exception as e:
  recent_matches_error=type(e).__name__+": "+str(e)[:220]
 # Если OpenDota ещё не обработала профиль, просим её поставить обновление в очередь.
 if wins+losses==0:
  try:
   req=urllib.request.Request("https://api.opendota.com/api/request/"+account_id,data=b"",headers={"User-Agent":"TohaDota2/1.0"},method="POST")
   with urllib.request.urlopen(req,timeout=8) as response:
    stats_pending=response.status in (200,201,202)
  except Exception as e:
   opendota_request_error=type(e).__name__+": "+str(e)[:220]
   stats_pending=False
 steam_level=None
 if STEAM_API_KEY:
  try:
   summary=fetch_json("https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/?key="+urllib.parse.quote(STEAM_API_KEY)+"&steamids="+steam_id)
   players=summary.get("response",{}).get("players",[])
   if players:
    p=players[0]
    profile["personaname"]=p.get("personaname") or profile.get("personaname")
    profile["avatarfull"]=p.get("avatarfull") or profile.get("avatarfull")
    profile["profileurl"]=p.get("profileurl") or profile.get("profileurl")
   level=fetch_json("https://api.steampowered.com/IPlayerService/GetSteamLevel/v1/?key="+urllib.parse.quote(STEAM_API_KEY)+"&steamid="+steam_id)
   steam_level=level.get("response",{}).get("player_level")
  except Exception:
   steam_level=None
 total=wins+losses
 return {
  "steam_id":steam_id,
  "name":profile.get("personaname") or "Игрок Steam",
  "avatar":profile.get("avatarfull") or profile.get("avatarmedium") or "",
  "profile_url":profile.get("profileurl") or "https://steamcommunity.com/profiles/"+steam_id,
  "steam_level":steam_level,
  "rank":dota_rank(rank_tier),
  "rank_tier":rank_tier,
  "wins":wins,
  "losses":losses,
  "matches":total,
  "winrate":round(wins*100/total,1) if total else None,
  "stats_available":bool(total or rank_tier),
  "estimated_mmr":estimated_mmr,
  "average_kda":average_kda,
  "recent_matches":recent_matches,
  "recent_matches_error":recent_matches_error,
  "stats_pending":stats_pending,
  "opendota_profile_error":opendota_profile_error,
  "opendota_wl_error":opendota_wl_error,
  "opendota_request_error":opendota_request_error,
  "steam_api_key_configured":bool(STEAM_API_KEY)
 }


@app.get("/api/steam/match/{match_id}")
def steam_match_detail(match_id:str,authorization:Optional[str]=Header(None)):
 u=user(authorization)
 steam_id=u["email"].removeprefix("steam_").removesuffix("@steam.tohadota2.local")
 try:
  account_id=int(steam_id)-76561197960265728
  mid=int(match_id)
  if mid<=0: raise ValueError()
 except (TypeError,ValueError):
  raise HTTPException(400,"Некорректный ID матча")
 try:
  data=fetch_json("https://api.opendota.com/api/matches/"+str(mid))
 except Exception as e:
  raise HTTPException(502,"Не удалось загрузить матч OpenDota: "+str(e)[:180])
 players=data.get("players") or []
 mine=next((p for p in players if p.get("account_id")==account_id),None)
 if not mine:
  raise HTTPException(404,"Матч не найден в истории этого Steam-аккаунта")
 radiant_win=bool(data.get("radiant_win"))
 won=(radiant_win and int(mine.get("player_slot",0))<128) or (not radiant_win and int(mine.get("player_slot",0))>=128)
 hero_id=mine.get("hero_id")
 try:
  hero_rows=fetch_json("https://api.opendota.com/api/heroStats")
  hero=next((h for h in hero_rows if h.get("id")==hero_id),{})
 except Exception:
  hero={}
 return {
  "match_id":mid,"win":won,"radiant_win":radiant_win,
  "duration":data.get("duration"),"start_time":data.get("start_time"),
  "game_mode":data.get("game_mode"),"lobby_type":data.get("lobby_type"),
  "hero_id":hero_id,"hero_name":hero.get("localized_name") or "Герой",
  "hero_icon":"https://cdn.cloudflare.steamstatic.com"+(hero.get("img") or ""),
  "kills":mine.get("kills",0),"deaths":mine.get("deaths",0),"assists":mine.get("assists",0),
  "last_hits":mine.get("last_hits",0),"denies":mine.get("denies",0),
  "gold_per_min":mine.get("gold_per_min",0),"xp_per_min":mine.get("xp_per_min",0),
  "hero_damage":mine.get("hero_damage",0),"tower_damage":mine.get("tower_damage",0),
  "hero_healing":mine.get("hero_healing",0),"level":mine.get("level",0),
  "item_0":mine.get("item_0",0),"item_1":mine.get("item_1",0),"item_2":mine.get("item_2",0),
  "item_3":mine.get("item_3",0),"item_4":mine.get("item_4",0),"item_5":mine.get("item_5",0),
  "player_name":mine.get("personaname") or "Ты"
 }


@app.get("/api/health")
def health(): return {"status":"ok","gemini_configured":bool(KEY),"model":MODEL}
@app.get("/api/plans")
def plans(): return {"plans":PLANS,"credit_packs":PACKS,"payments_enabled":False}
@app.get("/api/me")
def me(authorization:Optional[str]=Header(None)):
 u=user(authorization)
 steam_id=u["email"].removeprefix("steam_").removesuffix("@steam.tohadota2.local")
 return {"steam_id":steam_id,"plan":u["plan"],"credits":u["credits"]}
@app.post("/api/generate")
def generate(x:Prompt,authorization:Optional[str]=Header(None)):
 u=user(authorization)
 if u["credits"]<1: raise HTTPException(402,"Кредиты закончились")
 if not KEY: raise HTTPException(503,"Добавьте GEMINI_API_KEY в переменные сервера")
 try:
  from google import genai
  client=genai.Client(api_key=KEY)
  try:
   tool_guides={
    "counterpick":"Подбери контр-пики. Уточни роль и стадию драфта, если их не хватает. Объясни сильные стороны и риски каждого выбора.",
    "items":"Подбери ситуационную сборку предметов. Объясни порядок покупки, обязательные и ситуативные предметы, учитывая вражеский состав.",
    "draft":"Помоги с драфтом: синергия союзников, контр-пики врагов, роли и план игры.",
    "skills":"Объясни прокачку способностей и талантов по уровням, варианты и причины выбора.",
    "coach":"Дай тренерский совет по линии, макро-игре, таймингам, позиционированию и ошибкам.",
    "general":"Отвечай на любые вопросы по Dota 2.",
    "assistant":"Отвечай как универсальный помощник: помогай с Dota 2 и обычными вопросами, если пользователь их задаёт."
   }
   system_prompt="""Ты DOTA MASTER — опытный аналитик и тренер по Dota 2. Отвечай на русском, если пользователь не просит другой язык. Будь конкретным, структурируй советы и объясняй почему.
ВАЖНО: не выдумывай патч, винрейты, статистику, изменения героев, предметов или точные значения способностей. У тебя может не быть доступа к данным игры в реальном времени. Если ответ зависит от текущего патча или неизвестной детали, честно скажи об этом и попроси уточнить патч/роль/состав. Разделяй проверенные факты и стратегические рекомендации. Не обещай гарантированную победу. Для контр-пика и предметов учитывай роли, стадию игры и составы обеих команд.
"""
   guide=tool_guides.get(x.tool,tool_guides["general"])
   response=client.models.generate_content(model=MODEL,contents=f"{system_prompt}\\nРежим: {guide}\\nВопрос игрока: {x.prompt}")
   answer=response.text or "Пустой ответ модели"
  finally:
   client.close()
 except Exception as e:
  raise HTTPException(502,"Ошибка Gemini API: "+str(e)[:200])
 with conn() as c:
  cur=c.execute("UPDATE users SET credits=credits-1 WHERE id=? AND credits>0",(u["id"],))
  if cur.rowcount!=1: raise HTTPException(402,"Недостаточно кредитов")
  c.execute("INSERT INTO usage(user_id,tool,credits,created) VALUES(?,?,1,?)",(u["id"],x.tool,datetime.now(timezone.utc).isoformat()))
  left=c.execute("SELECT credits FROM users WHERE id=?",(u["id"],)).fetchone()["credits"]
 return {"answer":answer,"credits":left}
