import os
import re
import time
import asyncio
from collections import defaultdict, deque

from rubpy.bot import BotClient, filters
from botix_library import BotixDB

TOKEN=os.getenv('RUBIKA_TOKEN','').strip()
OWNER_ID=os.getenv('OWNER_ID','').strip()
if not TOKEN: raise RuntimeError('Secret با نام RUBIKA_TOKEN تنظیم نشده است.')
if not OWNER_ID: raise RuntimeError('Secret با نام OWNER_ID تنظیم نشده است.')

bot=BotClient(token=TOKEN,rate_limit=1.0,timeout=20)
db=BotixDB()
states={}
message_times=defaultdict(deque)
speaker_last_reply={}
URL_RE=re.compile(r'(https?://|www\.|rubika\.ir/|t\.me/|telegram\.me/)',re.I)

OWNER_MENU='''🛡 پنل مالک BOTIX GARD

{toggle}
آمار
فهرست مدیران
افزودن مدیر
حذف مدیر
ارسال همگانی
ضدلینک روشن | ضدلینک خاموش
ضداسپم روشن | ضداسپم خاموش
سخنگو خاموش | سخنگو کم‌حرف | سخنگو پرحرف
افزودن عضویت اجباری
حذف عضویت اجباری
فهرست عضویت اجباری
بن کاربر از ربات
رفع بن کاربر از ربات
راهنمای دستورات

برای اجرا، متن گزینه را ارسال کن.'''
USER_MENU='🌟 به BOTIX GARD خوش آمدی.\n\n/help راهنما\n/id شناسه شما'
GROUP_HELP='''دستورات پایه گروه:
قفل لینک | بازکردن لینک
قفل اسپم | بازکردن اسپم
سکوت با ریپلای: سکوت
رفع سکوت با ریپلای: رفع سکوت
بن با ریپلای: بن
آزاد با ریپلای: آزاد
آمار | قوانین | راهنما'''

def owner(uid):return str(uid)==OWNER_ID
def manager(uid):return owner(uid) or db.is_admin(str(uid))

def val(obj,name,default=None):
    try:return getattr(obj,name,default)
    except Exception:return default

async def reply(update,text):
    try:await update.reply(str(text))
    except Exception as e:print('REPLY_ERROR',repr(e))

async def owner_panel(update):
    users,groups=db.counts()
    status=db.get('bot_status','on')
    toggle='خاموش کردن ربات 🔴' if status=='on' else 'روشن کردن ربات 🟢'
    await reply(update,OWNER_MENU.format(toggle=toggle)+f'\n\nوضعیت: {"روشن 🟢" if status=="on" else "خاموش 🔴"}\nکاربران: {users}\nگروه‌ها: {groups}')

async def broadcast(update,text):
    targets=[]
    seen=set()
    for row in db.users():
        x=str(row['user_id'])
        if x and x not in seen:targets.append(('کاربر',x));seen.add(x)
    for row in db.groups():
        x=str(row['chat_id'])
        if x and x not in seen:targets.append(('گروه',x));seen.add(x)
    await reply(update,f'ارسال همگانی به {len(targets)} مقصد شروع شد؛ فقط کسانی دریافت می‌کنند که قبلاً به ربات پیام داده‌اند یا گروه ثبت شده است.')
    ok=failed=0
    for kind,cid in targets:
        try:await bot.send_message(cid,text);ok+=1
        except Exception as e:failed+=1;print('BROADCAST_ERROR',kind,cid,repr(e))
        await asyncio.sleep(1.1)
    try:
        with db.conn:db.conn.execute('INSERT INTO broadcast_logs(target,ok,failed,created) VALUES(?,?,?,?)',('all',ok,failed,int(time.time())))
    except Exception:pass
    await reply(update,f'ارسال تمام شد.\nموفق: {ok}\nناموفق: {failed}')

async def handle_private(update):
    msg=val(update,'new_message')
    if not msg:return
    uid=str(val(msg,'sender_id','') or '')
    text=str(val(msg,'text','') or '').strip()
    if not uid:return
    db.add_user(uid)
    if db.is_blocked(uid) and not owner(uid):
        await reply(update,'دسترسی شما به ربات مسدود شده است.');return
    if text in ('لغو','انصراف'):
        states.pop(uid,None);await reply(update,'عملیات لغو شد.');return
    if text in ('/start','شروع'):
        states.pop(uid,None)
        await reply(update,OWNER_MENU.format(toggle=('خاموش کردن ربات 🔴' if db.get('bot_status','on')=='on' else 'روشن کردن ربات 🟢')) if owner(uid) else USER_MENU);return
    if text in ('/id','شناسه'):
        await reply(update,f'شناسه شما: {uid}');return
    if text in ('/help','راهنما','دستورات ربات'):
        await reply(update,USER_MENU);return
    if text in ('/admin','پنل','منو'):
        if owner(uid):await owner_panel(update)
        else:await reply(update,'⛔ فقط مالک به پنل اصلی دسترسی دارد.')
        return

    state=states.get(uid)
    if state=='add_admin' and owner(uid):
        db.add_admin(text);states.pop(uid,None);await reply(update,'مدیر اضافه شد.');return
    if state=='remove_admin' and owner(uid):
        db.remove_admin(text);states.pop(uid,None);await reply(update,'دسترسی مدیر حذف شد.');return
    if state=='broadcast' and owner(uid):
        states[uid]=('broadcast_confirm',text);await reply(update,'متن آماده شد. برای ارسال «تأیید» و برای لغو «لغو» را بفرست.');return
    if isinstance(state,tuple) and state[0]=='broadcast_confirm' and owner(uid):
        if text=='تأیید':states.pop(uid,None);await broadcast(update,state[1])
        else:await reply(update,'برای ارسال «تأیید» یا برای لغو «لغو» را بفرست.')
        return
    if state in ('add_required','remove_required','block_user','unblock_user') and owner(uid):
        if state=='add_required':db.add_required_chat(text)
        elif state=='remove_required':db.remove_required_chat(text)
        elif state=='block_user':db.block_user(text,'مسدودسازی توسط مالک')
        elif state=='unblock_user':db.unblock_user(text)
        states.pop(uid,None);await reply(update,'درخواست ثبت شد.');return

    if not owner(uid):
        if not db.is_admin(uid):await reply(update,'برای راهنما /help را بفرست.');return
        if text=='ضدلینک روشن':db.set('anti_link','on');await reply(update,'ضدلینک فعال شد.');return
        if text=='ضدلینک خاموش':db.set('anti_link','off');await reply(update,'ضدلینک خاموش شد.');return
        if text=='ضداسپم روشن':db.set('anti_spam','on');await reply(update,'ضداسپم فعال شد.');return
        if text=='ضداسپم خاموش':db.set('anti_spam','off');await reply(update,'ضداسپم خاموش شد.');return
        await reply(update,'این گزینه در سطح دسترسی شما نیست.');return

    if text in ('روشن کردن ربات','روشن کردن','خاموش کردن ربات','خاموش کردن'):
        new='off' if db.get('bot_status','on')=='on' else 'on'
        db.set('bot_status',new);await owner_panel(update);return
    if text=='آمار':
        u,g=db.counts();await reply(update,f'📊 آمار\nکاربران: {u}\nگروه‌ها: {g}');return
    if text=='فهرست مدیران':
        rows=db.admin_list();await reply(update,'مدیران:\n'+'\n'.join(r['user_id'] for r in rows) if rows else 'مدیری ثبت نشده است.');return
    if text=='افزودن مدیر':states[uid]='add_admin';await reply(update,'شناسه مدیر را بفرست.');return
    if text=='حذف مدیر':states[uid]='remove_admin';await reply(update,'شناسه مدیر را بفرست.');return
    if text=='ارسال همگانی':states[uid]='broadcast';await reply(update,'متن پیام همگانی را بفرست.');return
    if text=='بن کاربر از ربات':states[uid]='block_user';await reply(update,'شناسه کاربر را بفرست.');return
    if text=='رفع بن کاربر از ربات':states[uid]='unblock_user';await reply(update,'شناسه کاربر را بفرست.');return
    if text=='افزودن عضویت اجباری':states[uid]='add_required';await reply(update,'شناسه چت/کانال را بفرست. توجه: بررسی عضویت هنوز به پاسخ API روبیکا وابسته است.');return
    if text=='حذف عضویت اجباری':states[uid]='remove_required';await reply(update,'شناسه چت را بفرست.');return
    if text=='فهرست عضویت اجباری':
        rows=db.required_chats();await reply(update,'فهرست:\n'+'\n'.join(r['chat_id'] for r in rows) if rows else 'فهرست خالی است.');return
    if text=='ضدلینک روشن':db.set('anti_link','on');await reply(update,'ضدلینک فعال شد.');return
    if text=='ضدلینک خاموش':db.set('anti_link','off');await reply(update,'ضدلینک خاموش شد.');return
    if text=='ضداسپم روشن':db.set('anti_spam','on');await reply(update,'ضداسپم فعال شد.');return
    if text=='ضداسپم خاموش':db.set('anti_spam','off');await reply(update,'ضداسپم خاموش شد.');return
    if text=='سخنگو خاموش':db.set('speaker','off');await reply(update,'سخنگو خاموش شد.');return
    if text=='سخنگو کم‌حرف':db.set('speaker','low');await reply(update,'سخنگوی کم‌حرف فعال شد.');return
    if text=='سخنگو پرحرف':db.set('speaker','high');await reply(update,'سخنگوی پرحرف فعال شد.');return
    if text in ('راهنمای دستورات','دستورات'):
        await reply(update,OWNER_MENU.format(toggle=('خاموش کردن ربات 🔴' if db.get('bot_status','on')=='on' else 'روشن کردن ربات 🟢')));return
    await owner_panel(update)

@bot.on_update(filters.private)
async def private_handler(client,update):
    try:await handle_private(update)
    except Exception as e:print('PRIVATE_HANDLER_ERROR',repr(e));await reply(update,'خطای داخلی رخ داد؛ جزئیات در گزارش اجرای GitHub ثبت شد.')

@bot.on_update(filters.group)
async def group_handler(client,update):
    try:
        msg=val(update,'new_message')
        if not msg:return
        cid=str(val(update,'chat_id','') or '')
        uid=str(val(msg,'sender_id','') or '')
        text=str(val(msg,'text','') or '').strip()
        if not cid:return
        db.add_group(cid)
        if db.get('bot_status','on')!='on':return
        privileged=bool(uid and manager(uid))
        if uid and db.is_muted(cid,uid) and not privileged:
            try:await update.delete()
            except Exception:pass
            return
        if not privileged and text and db.group_get(cid,'anti_link',db.get('anti_link','off'))=='on' and URL_RE.search(text):
            try:await update.delete()
            except Exception as e:print('DELETE_LINK_ERROR',repr(e))
            return
        if not privileged and text and db.group_get(cid,'anti_spam',db.get('anti_spam','off'))=='on':
            now=time.time();bucket=message_times[(cid,uid)]
            while bucket and now-bucket[0]>8:bucket.popleft()
            bucket.append(now)
            if len(bucket)>=6 or len(text)>2500:
                try:await update.delete()
                except Exception as e:print('DELETE_SPAM_ERROR',repr(e))
                return
        if text in ('راهنما','دستورات','/help'):
            await reply(update,GROUP_HELP);return
        if text=='قفل لینک':db.group_set(cid,'anti_link','on');await reply(update,'قفل لینک فعال شد.');return
        if text=='بازکردن لینک':db.group_set(cid,'anti_link','off');await reply(update,'قفل لینک باز شد.');return
        if text=='قفل اسپم':db.group_set(cid,'anti_spam','on');await reply(update,'قفل اسپم فعال شد.');return
        if text=='بازکردن اسپم':db.group_set(cid,'anti_spam','off');await reply(update,'قفل اسپم باز شد.');return
        mode=db.get('speaker','off')
        if mode!='off' and text and not privileged:
            answer='سلام! خوش اومدی 🌹' if 'سلام' in text else ('من BOTIX GARD هستم 🤖' if 'اسم' in text and 'ربات' in text else None)
            now=time.time();cooldown=30 if mode=='low' else 8
            if answer and now-speaker_last_reply.get(cid,0)>=cooldown:
                await reply(update,answer);speaker_last_reply[cid]=now
    except Exception as e:print('GROUP_HANDLER_ERROR',repr(e))

@bot.on_start()
async def started(client):print('BOTIX GARD started; database:',db.path)

if __name__=='__main__':bot.run()
