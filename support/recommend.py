"""STEP 5: local candidate matching. No risk-score inference, no network calls."""
from pathlib import Path
import argparse, json
import pandas as pd
ROOT=Path(__file__).resolve().parent
DOM=[f'N{i:02}' for i in range(1,10)]
DEPT={f'PGR-{i:03}' for i in range(37,42)}
SERV={'PGR-035','PGR-036'}
def read(path):
    return (pd.read_excel(path,dtype=str) if str(path).lower().endswith('.xlsx') else pd.read_csv(path,dtype=str)).fillna('')
def split(s): return {x.strip() for x in str(s).split('|') if x.strip()}
def flag(s):
    if str(s).strip() not in ('','0','1'): raise ValueError('Boolean 입력은 0/1 또는 빈칸')
    return str(s).strip()=='1'
def keys(df):
    if not {'student_key','grade'}.issubset(df): raise ValueError('student_key, grade 필수')
    if df.student_key.str.strip().eq('').any() or df.student_key.duplicated().any(): raise ValueError('빈 학생키 또는 중복 학생키')
    if not df.grade.isin(['1','2']).all(): raise ValueError('grade는 1/2')
    return set(df.student_key)
def load():
    m=read(ROOT/'catalog/Program_Master_DB.csv').set_index('program_id')
    w=read(ROOT/'catalog/Program_Matching_Matrix.csv').set_index('program_id')
    pr=read(ROOT/'catalog/prompt_index.csv'); pe=read(ROOT/'catalog/personas.csv').set_index('program_id')
    names=read(ROOT/'catalog/Domain_Weights.csv').set_index('domain_id').domain_name.to_dict()
    return m,w,pr,pe,names

def recommend(roster, needs=None):
    roster=roster.copy().fillna('').astype(str); known=keys(roster)
    if sum(roster.grade=='2')>70: raise ValueError('2학년 70명 초과')
    needs=pd.DataFrame(columns=['student_key','grade']) if needs is None else needs.copy().fillna('').astype(str)
    if not keys(needs).issubset(known): raise ValueError('판정명단에 없는 지원정보')
    nmap=needs.set_index('student_key').to_dict('index')
    m,w,pr,pe,names=load(); allids=set(m.index); summaries=[]; candidates=[]
    for r in roster.to_dict('records'):
        k=r['student_key']; g=r['grade']; n=nmap.get(k,{})
        if n and n['grade']!=g: raise ValueError('학년 불일치')
        confirmed=flag(n.get('counselor_confirmed','')); optout=flag(n.get('opt_out',''))
        vals={d:int(n.get(d,'') or -1) for d in DOM}
        if any(v not in (-1,0,1,2,3) for v in vals.values()): raise ValueError('필요도는 -1~3')
        if not confirmed and any(v!=-1 for v in vals.values()): raise ValueError('교수 미확인 필요도는 -1만 허용')
        req=split(n.get('requested_domains','')); pref=split(n.get('preferred_program_ids','')); decline=split(n.get('declined_program_ids','')); done=split(n.get('completed_program_ids',''))
        if req-set(DOM) or (pref|decline|done)-allids: raise ValueError('미등록 영역/프로그램 코드')
        blocked=decline|done; ranked=[]
        # SHAP/risk never used as need score. Existing questions retained in input snapshot.
        for pid in m.index:
            if pid in blocked or optout or pid in {'PGR-026','PGR-027'}: continue
            if pid in {'PGR-031','PGR-032'} and pid not in pref: continue
            if g=='1' and pid in {f'PGR-{i:03}' for i in range(12,20)} and pid not in pref: continue
            weights={d:int(w.loc[pid,d]) for d in DOM}
            active={d:v for d,v in vals.items() if v>0 and weights[d]>0}
            wanted={d for d in req if weights[d]>0}
            direct=pid in pref
            if pid in SERV:
                primary='N08' if pid=='PGR-035' else 'N09'
                active={d:v for d,v in active.items() if d==primary}; wanted=wanted & {primary}
            if not (active or wanted or direct): continue
            # weighted matching, not a dropout or validated effectiveness estimate
            sc=sum(weights[d]*v for d,v in active.items())/3+sum(weights[d] for d in wanted)/3+2*int(direct)
            # avoid automatically treating university program grade or schedules as verified
            reason='; '.join(filter(None,['교수 확인: '+', '.join(names[d]+f'({active[d]})' for d in DOM if d in active) if active else '', '학생 희망: '+', '.join(names[d] for d in DOM if d in wanted) if wanted else '', '학생 지정 프로그램' if direct else '']))
            ranked.append((pid,sc,reason,active,wanted))
        ranked.sort(key=lambda t:(-t[1],t[0]))
        chosen=[x for x in ranked if x[0] in DEPT][:2]+[x for x in ranked if x[0] not in DEPT|SERV][:1]+[x for x in ranked if x[0] in SERV]
        # An optional introductory menu when support needs are unknown, not a diagnosis.
        if not chosen and not optout and not any(v>0 for v in vals.values()) and not req and not pref and any(v==-1 for v in vals.values()):
            for pid in ('PGR-038','PGR-040','PGR-041','PGR-037','PGR-039'):
                if pid not in blocked:
                    chosen=[(pid,0,'필요도 미확인: 자율 탐색 선택지(필요성 판정 아님)',{},set())]; break
        for pid,sc,reason,active,wanted in chosen:
            cat='학과 특화' if pid in DEPT else '별도 지원서비스' if pid in SERV else '대학 기존 후보'
            prompts=pr[(pr.program_id==pid)&(pr.grade==g)].copy()
            domains=set(active)|wanted
            if not prompts.empty:
                prompts['overlap']=prompts.domains.map(lambda x:len(split(x)&domains)); prompts=prompts.sort_values(['overlap','prompt_id'],ascending=[False,True]).head(2)
            candidates.append(dict(student_key=k,grade=g,program_id=pid,program_name=m.loc[pid,'program_name'],category=cat,matching_score=round(sc,3),reason=reason,persona=pe.loc[pid,'persona'] if pid in DEPT else '',prompt_ids='|'.join(prompts.prompt_id),prompt_paths='|'.join(prompts.path),status='자율 탐색(미확인)' if sc==0 else '상담 검토 후보',operation_status='운영·참여조건·시간·정원 확인 필요',approval='미승인',student_agreement='미확인'))
        # retain everyone, including opt-out and confirmed no-need students
        state='추천 거절 존중' if optout else '상담 검토 후보' if chosen and any(x[1]>0 for x in chosen) else '자율 탐색 선택지' if chosen else '현재 제안 없음·상담 가능'
        summaries.append(dict(student_key=k,grade=g,as_of=r.get('as_of',''),model=r.get('model',''),support_rank=r.get('support_rank',''),score_status=r.get('score_status',''),needs_status='교수 확인' if confirmed else '미확인',candidate_count=len(chosen),recommendation_status=state,followup='학생 희망·참여조건 확인 후 교수 승인; 거절 존중',**{f'q{i}':r.get(f'q{i}','') for i in range(1,7)}))
    cols=['student_key','grade','program_id','program_name','category','matching_score','reason','persona','prompt_ids','prompt_paths','status','operation_status','approval','student_agreement']
    return pd.DataFrame(summaries),pd.DataFrame(candidates,columns=cols)
def main():
    a=argparse.ArgumentParser(); a.add_argument('--first');a.add_argument('--second');a.add_argument('--needs');a.add_argument('--output',required=True);a.add_argument('--confirm-approved',action='store_true'); v=a.parse_args()
    if not v.confirm_approved: a.error('승인된 로컬 환경에서 --confirm-approved 필요')
    frames=[]
    for grade,path in [('1',v.first),('2',v.second)]:
        if path:
            df=read(path)
            if not df.grade.eq(grade).all(): raise ValueError('학년 파일 불일치')
            frames.append(df)
    if not frames: a.error('판정 결과 파일 최소 한 개 필요')
    s,c=recommend(pd.concat(frames,ignore_index=True),read(v.needs) if v.needs else None)
    o=Path(v.output); o.mkdir(parents=True,exist_ok=False)
    for g in ['1','2']:
        if (s.grade==g).any():
            s[s.grade==g].to_csv(o/f'grade{g}_support.csv',index=False,encoding='utf-8-sig');c[c.grade==g].to_csv(o/f'grade{g}_candidates.csv',index=False,encoding='utf-8-sig')
    (o/'manifest.json').write_text(json.dumps({'stage':'STEP5','students':len(s),'candidates':len(c),'approved':0,'note':'후보 생성만; 2027 운영 미확정, 학생 동의/교수 승인 필요'},ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__': main()
