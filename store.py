"""Local storage. Provider issues and enforces lifetime of individual links."""
import os
import sqlite3
from calendar import monthrange
from datetime import datetime, timezone
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

DATA=Path(os.getenv("DATA_DIR") or Path(__file__).parent/"data")
PLANS={1:("1 месяц",390),3:("3 месяца",990),6:("6 месяцев",1490),
       12:("12 месяцев",1990),24:("24 месяца",2790),0:("∞ Навсегда",2990)}
LIMIT=10000

def now():
    return datetime.now(timezone.utc).replace(microsecond=0)

def expiry(start,months):
    if not months:return None
    y,m=divmod(start.month-1+months,12)
    year=start.year+y
    return start.replace(year=year,month=m+1,day=min(start.day,monthrange(year,m+1)[1]))

@contextmanager
def tx():
    db=sqlite3.connect(DATA/'global.sqlite3',timeout=5)
    db.row_factory=sqlite3.Row
    try:
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:db.close()

def init():
    DATA.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tx() as d:
        d.executescript("""
        CREATE TABLE IF NOT EXISTS users(uid INTEGER PRIMARY KEY, balance INTEGER NOT NULL DEFAULT 0 CHECK(balance>=0));
        CREATE TABLE IF NOT EXISTS pool(id INTEGER PRIMARY KEY AUTOINCREMENT, plan INTEGER NOT NULL,
        link TEXT UNIQUE NOT NULL, uid INTEGER, issued TEXT, until_date TEXT, price INTEGER, request TEXT UNIQUE);
        CREATE INDEX IF NOT EXISTS by_user ON pool(uid,plan);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts TEXT DEFAULT CURRENT_TIMESTAMP,uid INTEGER,event TEXT);
        """)
    if os.name=='posix': (DATA/'global.sqlite3').chmod(0o600)

def log(d,uid,event):
    d.execute("INSERT INTO audit(uid,event) VALUES(?,?)",(uid,event))

def register(uid):
    with tx() as d:
        if d.execute('INSERT OR IGNORE INTO users(uid) VALUES(?)',(uid,)).rowcount:
            log(d,uid,'Регистрация')
        return d.execute('SELECT balance FROM users WHERE uid=?',(uid,)).fetchone()[0]

def adjust(admin,uid,value):
    if not 1<=abs(value)<=LIMIT:raise ValueError('Лимит корректировки — 10 000 ₽.')
    with tx() as d:
        if not d.execute('UPDATE users SET balance=balance+? WHERE uid=? AND balance+?>=0',(value,uid,value)).rowcount:
            raise ValueError('Нет пользователя или недостаточно средств.')
        log(d,uid,f'Баланс {value:+} ₽ · администратор {admin}')
        return d.execute('SELECT balance FROM users WHERE uid=?',(uid,)).fetchone()[0]

def add(admin,plan,raw):
    links=[s.strip() for s in raw.splitlines() if s.strip()]
    if plan not in PLANS or not links or len(links)>50:raise ValueError('Нужно от 1 до 50 ссылок.')
    for link in links:
        try:
            url=urlsplit(link)
            valid=url.scheme in ('https','vless','vmess','trojan','ss','hysteria2','hy2','tuic') and url.netloc
        except ValueError:valid=False
        if not valid or len(link)>1800 or any(x.isspace() for x in link):
            raise ValueError('Проверьте формат. Каждая ссылка должна быть на отдельной строке без пробелов.')
    with tx() as d:
        n=sum(d.execute('INSERT OR IGNORE INTO pool(plan,link) VALUES(?,?)',(plan,x)).rowcount for x in links)
        log(d,admin,f'Добавлено {n} · {PLANS[plan][0]}')
        return n,len(links)-n

def stock():
    with tx() as d:
        return dict(d.execute('SELECT plan,count(*) FROM pool WHERE uid IS NULL GROUP BY plan'))

def buy(uid,plan,request,quoted):
    title,price=PLANS[plan]
    with tx() as d:
        old=d.execute('SELECT id FROM pool WHERE request=? AND uid=?',(request,uid)).fetchone()
        if old:return 'ok',old[0]
        if quoted!=price:return 'changed',0
        row=d.execute('SELECT id FROM pool WHERE uid IS NULL AND plan=? ORDER BY id LIMIT 1',(plan,)).fetchone()
        if not row:return 'empty',0
        bal=d.execute('SELECT balance FROM users WHERE uid=?',(uid,)).fetchone()[0]
        if bal<price:return 'short',price-bal
        start=now()
        end=expiry(start,plan)
        d.execute('UPDATE users SET balance=balance-? WHERE uid=?',(price,uid))
        d.execute('UPDATE pool SET uid=?,issued=?,until_date=?,price=?,request=? WHERE id=?',
                  (uid,start.isoformat(),end.isoformat() if end else None,price,request,row[0]))
        log(d,uid,f'Ключ №{row[0]} · {title} · {price} ₽')
        return 'ok',row[0]

def keys(uid,offset=0):
    with tx() as d:
        return d.execute('SELECT id,plan,until_date FROM pool WHERE uid=? ORDER BY issued DESC,id DESC LIMIT 9 OFFSET ?',(uid,offset)).fetchall()

def get(uid,ident):
    with tx() as d:
        return d.execute('SELECT * FROM pool WHERE uid=? AND id=?',(uid,ident)).fetchone()

def stats():
    with tx() as d:
        users=d.execute('SELECT count(*) FROM users').fetchone()[0]
        n,total=d.execute('SELECT count(*),coalesce(sum(price),0) FROM pool WHERE uid IS NOT NULL').fetchone()
        return f'Пользователей • {users}\nВыдано ключей • {n}\nСписано с балансов • {total} ₽'

def history(page):
    with tx() as d:
        return [f'{t}  ·  {uid}\n{event}' for t,uid,event in d.execute('SELECT ts,uid,event FROM audit ORDER BY id DESC LIMIT 11 OFFSET ?',(page*10,))]
