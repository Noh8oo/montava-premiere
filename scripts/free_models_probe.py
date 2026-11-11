"""Small, zero-price-capped OpenRouter experiment. Key is read from stdin only.

This standalone experiment does not change the editing engine's saved settings.
Prompts are synthetic; no project, transcript or customer media is uploaded.
"""
import argparse
import datetime
import getpass
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path


def request(url,payload=None,key=None):
    headers={'Accept':'application/json'}
    if key:headers['Authorization']='Bearer '+key
    body=json.dumps(payload,ensure_ascii=False).encode('utf-8') if payload else None
    if body:headers['Content-Type']='application/json'
    req=urllib.request.Request(url,data=body,headers=headers)
    with urllib.request.urlopen(req,timeout=55) as response:
        raw=response.read(5_000_001)
    if len(raw)>5_000_000:raise ValueError('Response too large')
    return json.loads(raw)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',required=True)
    parser.add_argument('--models',nargs='+',default=['nvidia/nemotron-3-super-120b-a12b:free','google/gemma-4-31b-it:free'])
    args=parser.parse_args()
    if len(args.models)>2 or any(not m.endswith(':free') or m.count('/')!=1 for m in args.models):
        raise ValueError('Select at most two explicit :free text models')
    print('Ready for temporary key on stdin; it will not be printed or saved.',flush=True)
    key=(getpass.getpass('Temporary key (hidden): ') if sys.stdin.isatty() else sys.stdin.readline()).strip()
    if not key:raise ValueError('No temporary key supplied')
    models={m['id']:m for m in request('https://openrouter.ai/api/v1/models')['data']}
    report=dict(checked_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                synthetic_input_only=True,settings_changed=False,tests=[])
    output=Path(args.out).resolve();output.parent.mkdir(parents=True,exist_ok=True)
    def save():output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    for model in args.models:
        row=models.get(model);pricing=row.get('pricing',{}) if row else {}
        if not row or any(float(pricing.get(p,'-1'))!=0 for p in ['prompt','completion']):
            report['tests'].append(dict(model=model,status='not_sent',reason='No zero-price model in the live catalog'));save();continue
        body=dict(model=model,max_tokens=768,temperature=.2,reasoning=dict(enabled=False),
                  provider=dict(allow_fallbacks=False,max_price=dict(prompt=0,completion=0,request=0)),
                  messages=[dict(role='system',content='You propose video edits. Return one JSON object only with hook (sentence index), remove (sentence indices), reason (short Arabic text). Do not invent commands.'),
                            dict(role='user',content='هذه جمل من فيديو تجريبي. اختر بداية جذابة واحذف التردد والتكرار مع إبقاء جملة مفيدة واحدة على الأقل.\n0: اليوم سوف نتكلم عن تحسين الصوت.\n1: اممم، آه، لحظة.\n2: ثلاث خطوات تجعل صوت تسجيلك أوضح دون شراء ميكروفون جديد.\n3: ثلاث خطوات تجعل صوت تسجيلك أوضح دون شراء ميكروفون جديد.')])
        try:
            result=request('https://openrouter.ai/api/v1/chat/completions',body,key)
            actual=result.get('model','')
            if actual.removesuffix(':free')!=model.removesuffix(':free'):raise ValueError('Unexpected response model')
            content=result['choices'][0]['message'].get('content','').strip()
            if content.startswith('```'):content=content.split('\n',1)[1].rsplit('```',1)[0].strip()
            plan=json.loads(content)
            if not isinstance(plan,dict) or set(plan)!={'hook','remove','reason'}:raise ValueError('Invalid edit plan shape')
            hook=plan['hook'];removed=plan['remove']
            if type(hook) is not int or not 0<=hook<4 or not isinstance(removed,list) or any(type(i) is not int or not 0<=i<4 for i in removed):raise ValueError('Invalid sentence indices')
            if len(set(removed))!=len(removed) or hook in removed or len(removed)>=4:raise ValueError('Plan removes its hook or all sentences')
            if not isinstance(plan['reason'],str) or not 1<=len(plan['reason'])<=1000:raise ValueError('Invalid reason')
            usage=result.get('usage',{});cost=usage.get('cost')
            if cost is not None and float(cost)!=0:raise ValueError('Provider reported a non-zero cost despite zero-price caps')
            report['tests'].append(dict(model=model,response_model=actual,status='passed',plan=plan,
                total_tokens=usage.get('total_tokens'),reported_cost_usd=cost,zero_price_caps_enforced=True))
            print('PASS '+model,flush=True)
        except urllib.error.HTTPError as error:
            # Do not log provider bodies, credentials, account details or headers.
            report['tests'].append(dict(model=model,status='failed',http_status=error.code))
            print('HTTP '+str(error.code)+' '+model,flush=True)
            save()
            if error.code in [401,402,403]:break
        except Exception as error:
            report['tests'].append(dict(model=model,status='failed',error_type=type(error).__name__))
            print('FAIL '+model+' '+type(error).__name__,flush=True)
        save()
    key=''


if __name__=='__main__':main()
