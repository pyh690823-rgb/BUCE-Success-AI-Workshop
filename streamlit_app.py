import streamlit as st
import pandas as pd
from pathlib import Path
import hashlib,json,uuid
from datetime import date
from support import recommend
ROOT=Path(__file__).resolve().parent
FILES=sorted((ROOT/'samples').glob('*.xlsx'))
st.set_page_config(page_title='BUCE Success AI | Workshop',layout='wide')
st.title('BUCE Success AI | 교수 워크숍 체험판')
st.caption('부천대학교 토목공학과 · V0.10.1 기반 · 2026.12.16')
st.warning('가상 실습 전용입니다. 실제 학생정보나 상담내용을 입력·업로드하지 마세요. 클라우드 서버로 전송됩니다. 파일 업로드는 제공된 원본 가상 Excel 3종만 허용합니다. AI 결과는 기존 엔진의 사전 계산값이며 새 데이터의 실시간 예측은 지원하지 않습니다.')
for k,v in {'loaded':False,'survey':False,'behavior':False,'events':{},'session':uuid.uuid4().hex}.items():
 if k not in st.session_state:st.session_state[k]=v
s=st.session_state
with st.sidebar:
 st.header('실습 파일')
 for i,(f,label,key) in enumerate(zip(FILES,['통합 학생명단','신입생 기초조사','OT·입학식·교수확인'],['loaded','survey','behavior'])):
  st.download_button(label+' 다운로드',f.read_bytes(),f.name,key='dl'+key)
  u=st.file_uploader(label,type=['xlsx'],key='upload'+key,disabled=i>0 and not s.loaded)
  if st.button(label+' 반영',key='apply'+key,disabled=u is None or (i>0 and not s.loaded)):
   if hashlib.sha256(u.getvalue()).digest()!=hashlib.sha256(f.read_bytes()).digest():st.error('제공된 원본 가상 파일만 허용합니다.')
   else:s[key]=True;st.success('반영 완료')
 st.caption('판정 기준일 2027-03-01 · 2027학년도')
 if st.button('가상 실습 초기화'):
  s.loaded=s.survey=s.behavior=False;s.events={};st.rerun()
if not s.loaded:st.info('왼쪽에서 통합 학생명단을 다운로드한 후 그대로 업로드하고 반영을 누르세요.');st.stop()
d=pd.DataFrame(json.loads((ROOT/'fixtures'/f'{int(s.survey)}{int(s.behavior)}.json').read_text(encoding='utf8')))
cols=st.columns(4)
for c,(label,n) in zip(cols,[('1학년',sum(d.grade=='1')),('2학년',sum(d.grade=='2')),('휴학생',sum(d.grade=='3')),('AI 점수 산출',sum(d.score_status=='scored'))]):c.metric(label,int(n))
st.caption('AI 위험지수·모델별 순위는 추가정보 입력 전후 동일합니다. 지원순위와 상담 질문은 달라질 수 있습니다.')
adv=st.selectbox('지도교수',['학과 전체']+sorted(d['지도교수명'].unique().tolist()))
view=d if adv=='학과 전체' else d[d['지도교수명']==adv]
tabs=st.tabs(['학생관리','교육 콘텐츠','학과장 총괄·CSV'])
with tabs[0]:
 g=st.radio('관리 그룹',['1','2','3'],format_func=lambda v:{'1':'1학년','2':'2학년','3':'휴학생'}[v],horizontal=True)
 t=view[view.grade==g].copy();t['AI 위험지수(%)']=pd.to_numeric(t.ai_score,errors='coerce')*100;t['지원순위']=pd.to_numeric(t.support_rank);t=t.sort_values('지원순위');st.dataframe(t[['성명','학번','지도교수명','model','AI 위험지수(%)','ai_rank','지원순위','support_reason','설문상태','휴학 유형']],hide_index=True,use_container_width=True)
 if len(t):
  k=st.selectbox('학생 선택',t.student_key,format_func=lambda k:t.loc[t.student_key==k,'성명'].iloc[0]);r=t[t.student_key==k].iloc[0];st.subheader(r['성명']+' · '+r.model);st.caption(r.get('휴학생_점수해석',''))
  sh={}
  for c in r.index:
   if c == 'shap_status' or not c.startswith(('SHAP_','shap_')): continue
   v=pd.to_numeric(r[c],errors='coerce')
   if pd.notna(v) and -float('inf') < v < float('inf'):
    sh[c.split('_',1)[1]]=float(v)*100
  if sh:st.bar_chart(pd.DataFrame({'SHAP 기여도(%p)':sh}))
  for i in range(1,7):st.write(f'{i}. {r[f"q{i}"]}');st.caption(r[f'q{i}_basis'])
  st.subheader('가상 상담 및 비교과 기록')
  m,w,pr,pe,names=recommend.load()
  with st.form('record'):
   need=st.multiselect('지원 필요영역',list(names),format_func=lambda x:names[x]); outcome=st.selectbox('상담 결과',['상담 완료','추가 상담 예정','학습지원 희망','진로지원 희망']); submitted=st.form_submit_button('상담 기록 저장')
  if submitted:
   eid=uuid.uuid4().hex;s.events[eid]={'record_id':eid,'student_key':k,'advisor':r['지도교수명'],'grade':g,'kind':'상담','status':outcome,'program':'','domains':'|'.join(need)};st.success('세션에 저장했습니다.')
  needs=[e for e in s.events.values() if e['student_key']==k and e['kind']=='상담']; selected=needs[-1]['domains'].split('|') if needs else []
  row=r.to_dict();row['grade']=r['현재 학년'] if g=='3' else g
  n={'student_key':k,'grade':row['grade'],'counselor_confirmed':'1' if needs else '0',**{x:('2' if x in selected else '0') if needs else '-1' for x in recommend.DOM},'requested_domains':'','preferred_program_ids':'','declined_program_ids':'','completed_program_ids':'','opt_out':'0'}
  try:
   _,cand=recommend.recommend(pd.DataFrame([row]),pd.DataFrame([n]));st.dataframe(cand,hide_index=True,use_container_width=True)
   if len(cand):
    pid=st.selectbox('추천 후보',cand.program_id.tolist(),format_func=lambda x:m.loc[x,'program_name']);status=st.selectbox('가상 활동 상태',['승인','참여','이수','거절']);
    if st.button('비교과 기록 저장'):
     eid=uuid.uuid4().hex;s.events[eid]={'record_id':eid,'student_key':k,'advisor':r['지도교수명'],'grade':g,'kind':'비교과','status':status,'program':pid,'domains':''};st.success('실습 기록 저장')
  except Exception as exc:st.warning('추천 후보 산출 조건을 확인하세요. '+str(exc))
  st.dataframe([e for e in s.events.values() if e['student_key']==k],hide_index=True)
with tabs[1]:
 m,w,pr,pe,names=recommend.load();pid=st.selectbox('학과 5대 프로그램',list(pe.index),format_func=lambda x:m.loc[x,'program_name']);st.write(pe.loc[pid,'persona']);st.write(pe.loc[pid,'instruction']);q=pr[pr.program_id==pid];chosen=st.selectbox('학습 프롬프트',q.prompt_id.tolist(),format_func=lambda x:x+' '+q.loc[q.prompt_id==x,'title'].iloc[0]);st.code((ROOT/'support'/q.loc[q.prompt_id==chosen,'path'].iloc[0]).read_text(encoding='utf-8-sig'),language=None)
with tabs[2]:
 st.subheader('교수별 실습 기록');e=pd.DataFrame(list(s.events.values()),columns=['record_id','student_key','advisor','grade','kind','status','program','domains']);st.dataframe(e,hide_index=True);st.download_button('전체 관리기록 CSV (체험판 전용)',e.to_csv(index=False).encode('utf-8-sig'),'BUCE_WORKSHOP_EVENTS.csv');st.caption('이 CSV는 실제 로컬 V0.10.1 제출 형식과 호환되지 않습니다. 세션 종료 시 기록은 사라질 수 있습니다. 다른 교수 CSV 업로드 통합은 이 공개판에서 지원하지 않습니다.')
 if len(e):st.dataframe(e.groupby(['advisor','kind']).size().rename('기록 수').reset_index(),hide_index=True)
