import asyncio
import os
import secrets
import logging
from datetime import datetime
from pathlib import Path
from html import escape
from dotenv import load_dotenv
from aiogram import Bot,Dispatcher,F
from aiogram.types import InlineKeyboardButton as B, InlineKeyboardMarkup, FSInputFile, BotCommand
from aiogram.exceptions import TelegramBadRequest

ROOT=Path(__file__).resolve().parent
load_dotenv(ROOT/'.env')
import store as db

ADMIN=int(os.getenv('ADMIN_ID') or 0)
SUPPORT='https://t.me/NormaI0'
PRIVACY='https://telegra.ph/Politika-konfidencialnosti-12-06-87'
TERMS='https://telegra.ph/Polzovatelskoe-soglashenie-12-06-61'
dp=Dispatcher()
pending={}
BLUE='primary'
GREEN='success'
RED='danger'

def btn(text,action,color=None):
    kwargs={'url':action} if action.startswith('https://') else {'callback_data':action}
    return B(text=text,style=color,**kwargs)

home=btn('‹ Главное меню','home')
support=btn('Написать в поддержку ↗',SUPPORT,BLUE)
back=btn('‹ Назад','region')
wallet=btn('Пополнить баланс','balance',GREEN)
panel=btn('‹ Панель администратора','admin')
docs=[btn('Политика конфиденциальности ↗',PRIVACY),btn('Пользовательское соглашение ↗',TERMS)]

def amount(n):return f'{n:,} ₽'.replace(',',' ')

def status(end):
    if not end:return 'Бессрочно'
    t=datetime.fromisoformat(end)
    return ('До ' if t>db.now() else 'Истёк ')+t.strftime('%d.%m.%Y %H:%M UTC')

async def show(m,img,title,body,*rows):
    kb=InlineKeyboardMarkup(inline_keyboard=[r if isinstance(r,list) else [r] for r in rows if r])
    await m.answer_photo(FSInputFile(ROOT/'media'/f'{img}.png'),caption=f'<b>{title}</b>\n\n{body}',
                         parse_mode='HTML',reply_markup=kb)

async def send_key(m,u,ident):
    row=db.get(u,ident)
    if not row:return await m.answer('Ключ не найден.')
    end=row['until_date']
    await show(m,9,f'Ключ №{ident} · Амстердам',f"{db.PLANS[row['plan']][0]} · {status(end)}\nСрок отсчитывается от выдачи.",
               btn('Как подключиться','guide',BLUE),btn('Мои ключи','keys'),home)
    if not end or datetime.fromisoformat(end)>db.now():
        await m.answer('Скопируйте ссылку в VPN-клиент. Не передавайте её другим людям.\n\n<code>'+escape(row['link'])+'</code>',
                       parse_mode='HTML',protect_content=True,disable_web_page_preview=True)

async def admin(m,u,cmd,previous):
    if not ADMIN or u!=ADMIN:return await m.answer('Нет доступа.')
    stock=db.stock()
    if cmd=='admin':
        text=db.stats()+'\n\nСвободные ключи · Амстердам\n'+'\n'.join(f'{title} — {stock.get(p,0)} шт.' for p,(title,_) in db.PLANS.items())
        return await show(m,11,'Панель администратора',text,btn('Загрузить ключи','admin:load',GREEN),
                          [btn('Баланс ±','admin:money',BLUE),btn('Журнал','admin:log:0',BLUE)],
                          btn('Обновить','admin'),home)
    if cmd=='admin:load':
        return await show(m,11,'Загрузка ключей','Выберите срок доступа. Указывайте ссылки только для Амстердама.',
                          *[btn(title,f'admin:add:{p}',BLUE) for p,(title,_) in db.PLANS.items()],panel)
    if cmd.startswith('admin:add:'):
        p=int(cmd.split(':')[2])
        if p not in db.PLANS:return
        pending[u]=('add',p)
        return await show(m,11,db.PLANS[p][0],'Пришлите готовые ссылки одним сообщением, по одной в строке. Бот попробует удалить сообщение после загрузки. Срок должен обеспечивать сервер VPN.',panel)
    if cmd=='admin:money':
        pending[u]=('money',)
        return await show(m,11,'Корректировка баланса','Укажите ID и целую сумму через пробел. Пример <code>123456789 390</code> или <code>123456789 -390</code>. До 10 000 ₽. Только для тех, кто уже запустил бот.',panel)
    if cmd.startswith('admin:ok:'):
        if not previous or previous[:2]!=('confirm',cmd):return await m.answer('Подтверждение устарело.')
        uid,value=previous[2:]
        try:text=f'ID {uid} · новый баланс {amount(db.adjust(u,uid,value))}'
        except ValueError as e:text=str(e)
        return await show(m,11,'Результат',text,panel)
    if cmd.startswith('admin:log:'):
        page=int(cmd.split(':')[2])
        rows=db.history(page)
        nav=[]
        if page:nav.append(btn('‹',f'admin:log:{page-1}'))
        if len(rows)>10:nav.append(btn('›',f'admin:log:{page+1}'))
        return await show(m,11,'Журнал · UTC','\n\n'.join(rows[:10]) or 'Нет записей.',nav,panel)

async def screen(m,u,cmd):
    previous=pending.pop(u,None)
    if cmd.startswith('admin'):return await admin(m,u,cmd,previous)
    bal=db.register(u)
    if cmd=='home':
        await show(m,0,'GLOBAL BUST VPN','🇳🇱 Амстердам · от 390 ₽\nВыберите срок подключения или откройте уже выданные ключи.',
                   btn('Подключить VPN','region',GREEN),[btn('Мои ключи','keys',BLUE),btn('Профиль','profile',BLUE)],
                   wallet,[btn('Инструкция','guide'),btn('Поддержка','help')],btn('Документы','docs'))
    elif cmd=='region':
        await show(m,1,'Выберите регион','Доступная локация — Нидерланды.',btn('🇳🇱 Амстердам','plans',BLUE),home)
    elif cmd=='plans':
        await show(m,2,'Амстердам · Тарифы','Цена за весь срок для одного ключа. Без автопродления.',
                   *[btn(f'{title} — {amount(cost)}',f'plan:{p}',BLUE if p==0 else None) for p,(title,cost) in db.PLANS.items()],back)
    elif cmd.startswith('plan:'):
        p=int(cmd.split(':')[1])
        title,cost=db.PLANS[p]
        text=f'🇳🇱 Амстердам · {title}\nЦена • {amount(cost)}\nБаланс • {amount(bal)}\n\n'
        rows=[]
        if not db.stock().get(p):
            text+='Свободных ключей пока нет. Списания не будет.'
            rows.append(support)
        elif bal<cost:
            text+=f'Не хватает {amount(cost-bal)}. СБП пока не подключена.'
            rows.append(wallet)
        else:
            text+='Срок начинается при выдаче. Подтверждая покупку, вы принимаете пользовательское соглашение.'
            action=f'buy:{p}:{cost}:{secrets.token_hex(10)}'
            pending[u]=('buy',action)
            rows=[btn('Подтвердить · '+amount(cost),action,GREEN)]
        await show(m,2,'Ваш выбор',text,*rows,*docs,btn('‹ К тарифам','plans',RED))
    elif cmd.startswith('buy:'):
        if previous!=('buy',cmd):
            return await m.answer('Это подтверждение больше не действует. Проверьте /keys или выберите тариф заново через /plans.')
        _,p,cost,token=cmd.split(':')
        kind,val=db.buy(u,int(p),f'{u}:{token}',int(cost))
        if kind=='ok':return await send_key(m,u,val)
        return await screen(m,u,'plan:'+p)
    elif cmd=='keys' or cmd.startswith('keys:'):
        page=int(cmd.split(':')[1]) if ':' in cmd else 0
        rows=db.keys(u,page*8)
        nav=[]
        if page:nav.append(btn('‹',f'keys:{page-1}'))
        if len(rows)>8:nav.append(btn('›',f'keys:{page+1}'))
        await show(m,3,'Мои ключи','Выберите ключ для просмотра.' if rows else 'У вас пока нет ключей.',
                   *[btn(f"№{r['id']} · {status(r['until_date'])}",f"key:{r['id']}",BLUE) for r in rows[:8]],nav,
                   btn('Подключить VPN','region',GREEN),home)
    elif cmd.startswith('key:'):
        await send_key(m,u,int(cmd.split(':')[1]))
    elif cmd=='profile':
        await show(m,4,'Профиль',f'Ваш ID • <code>{u}</code>\nБаланс • {amount(bal)}',wallet,btn('Мои ключи','keys',BLUE),home)
    elif cmd=='balance':
        await show(m,5,'Пополнение баланса',f'Ваш баланс • {amount(bal)}\nСБП пока недоступна. Платежи не принимаются.',
                   btn('СБП · скоро','sbp',BLUE),home)
    elif cmd=='sbp':
        await show(m,6,'Оплата через СБП','Способ оплаты ещё не подключён. Счёт не создан, деньги не списаны. Не переводите средства вручную.',
                   btn('‹ К балансу','balance'),support,home)
    elif cmd=='docs':
        await show(m,7,'Документы','Выберите документ для просмотра в Telegraph.',*docs,home)
    elif cmd=='help':
        await show(m,8,'Поддержка','Свяжитесь с @NormaI0. Для проверки укажите свой ID и номер ключа. Не пересылайте секретную ссылку.',support,home)
    elif cmd=='guide':
        await show(m,10,'Как подключиться','1. Откройте «Мои ключи» и выберите номер.\n2. Скопируйте ссылку из отдельного сообщения.\n3. В совместимом VPN-клиенте выберите импорт из буфера обмена.\n4. Выберите добавленный профиль и подключитесь.\n\nЕсли не знаете, какой клиент установить, напишите в поддержку.',btn('Мои ключи','keys',BLUE),support,home)

@dp.callback_query(F.message.chat.type=='private')
async def click(c):
    await c.answer()
    try:await screen(c.message,c.from_user.id,c.data or 'home')
    except (KeyError,ValueError,IndexError,OverflowError):
        await c.message.answer('Кнопка устарела. Откройте /start.')

@dp.message(F.chat.type=='private',F.text)
async def message(m):
    u=m.from_user.id
    text=m.text.strip()
    if text.startswith('/'):
        cmd=text.split()[0].split('@')[0][1:]
        return await screen(m,u,cmd if cmd in ('admin','keys','plans','help','profile','docs','balance','guide') else 'home')
    state=pending.get(u)
    if u==ADMIN and state and state[0]=='add':
        try:
            count,skip=db.add(u,state[1],text)
            pending.pop(u,None)
            result=f'Загружено • {count}\nПропущено дублей • {skip}'
        except ValueError as err:result=str(err)
        try:await m.delete()
        except TelegramBadRequest:result+='\nУдалите исходное сообщение с ключами вручную.'
        return await show(m,11,'Загрузка',result,panel)
    if u==ADMIN and state and state[0]=='money':
        try:
            uid,value=map(int,text.split())
            if not (0<uid<2**52 and 1<=abs(value)<=db.LIMIT):raise ValueError
        except ValueError:return await m.answer('Введите ID и сумму от 1 до 10 000 со знаком плюс или минус.')
        action='admin:ok:'+secrets.token_hex(8)
        pending[u]=('confirm',action,uid,value)
        return await show(m,11,'Подтверждение',f'ID {uid}\nИзменение баланса {value:+} ₽',
                          btn('Подтвердить',action,GREEN),btn('Отмена','admin',RED))
    await screen(m,u,'home')

async def main():
    db.init()
    if not ADMIN:logging.warning('Укажите ADMIN_ID для включения панели.')
    async with Bot(os.environ['BOT_TOKEN']) as bot:
        await bot.delete_webhook(drop_pending_updates=False)
        await bot.set_my_commands([BotCommand(command=k,description=v) for k,v in
            [('start','Главное меню'),('plans','Тарифы'),('keys','Мои ключи'),('profile','Профиль'),('docs','Документы'),('help','Поддержка')]])
        await dp.start_polling(bot,handle_as_tasks=False,close_bot_session=False)

if __name__=='__main__':
    asyncio.run(main())
