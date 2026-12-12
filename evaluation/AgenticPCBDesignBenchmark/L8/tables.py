from pathlib import Path
import csv,math
def rows(name,head,values):
 with (folder/(name+'.csv')).open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.writer(f); w.writerow(head.split());w.writerows(values)
for band,fmax in [('Ku',14.5),('Ka',31)]:
 folder=Path(__file__).resolve().parent/('SATCOM-'+band)
 folder.mkdir(exist_ok=True,parents=True)
 pitch=299.792458/fmax/2
 pos=[]
 for row in range(22):
  for col in (range(24) if row%2==0 else reversed(range(24))):
   if (row in (0,1,20,21)) and (col in (0,1,22,23)):continue
   pos.append((row,col))
 assert len(set(pos))==512
 rows('Elements','Element Row Column X_mm Y_mm Subarray BF P_feed Q_feed',((e,r,c,round((c-11.5)*pitch,4),round((10.5-r)*pitch,4),e//64,e//4,f'E{e}_P',f'E{e}_Q') for e,(r,c) in enumerate(pos)))
 plan={'Ku':[(10.7,12.7),(10.75,12.75),(13.75,14.5)],'Ka':[(17.7,19.7),(19.2,21.2),(27.5,29.5),(29,31)]}[band]
 tunes=[];spurs=[]
 for j,(l,h) in enumerate(plan):
  mode='RX' if j<2 else 'TX';lo=(l+h)/2-2;u=l-lo;v=h-lo
  tunes.append([mode,j%2]+[round(x,4) for x in (l,h,h-l,lo,u,v,lo-v,lo-u,l+lo,h+lo,2*lo,3*lo)])
  for m in range(1,4):
   for n in range(-3,4):
    a,b=sorted([m*lo+n*x for x in ((l,h) if mode=='RX' else (u,v))]);low=0 if a<=0<=b else min(abs(a),abs(b));high=max(abs(a),abs(b))
    t1,t2=(u,v) if mode=='RX' else (l,h)
    spurs.append([mode,j%2,m,n,round(low,5),round(high,5),'desired' if m==1 and n==(-1 if mode=='RX' else 1) else ('check' if high>=t1 and low<=t2 else 'outside')])
 rows('Frequency-GHz','Path Window RF_low RF_high BW LO IF_low IF_high Image_low Image_high RF_plus_LO_low RF_plus_LO_high LO2 LO3',tunes)
 rows('Spurs-GHz','Path Window m_LO n_input Low_abs High_abs Overlap',spurs)
 rows('Converters','Channel Group Basis Card Mixer IF_node RF_node LO_branch IF_GHz BW_GHz Fs_target_GSPS Zone Digital_mode Link_status',((f'{conv}{i}',i//2,'PQ'[i%2],path,f'U{(b+1)*100+i+1}',f'IF{i:02}',f'RF{i:02}',f'LO{i:02}',2,0.75 if band=='Ku' and path=='TX' else 2,fs,1,dsp,'HOLD ADC/DAC balun + BPF + converter pin') for conv,path,b,fs,dsp in [('ADC','RX',2 if band=='Ku' else 8,8,'real DDC /3 TBD'),('DAC','TX',3 if band=='Ku' else 9,16,'real DUC x6 TBD')] for i in range(16)))
 rows('Control','Direction BF MPN Elements Group Block Local_CS A6_to_A0 Active_low_net Domain',((path,i,part,f'{4*i}..{4*i+3}',i//16,i//8,i%8,format(i,'07b'),(f'C{i//8:02}{i%8}' if path=='RX' else f'TX{i//8:02}{i%8}'),path) for path,part in [('RX','AWMF-0240' if band=='Ku' else 'AWMF-0238'),('TX','AWMF-0241' if band=='Ku' else 'AWMF-0239')] for i in range(128)))
 rows('Power-study','W_per_element PA_paths W_per_path RF_W PAE_assumed DC_W_approx Heat_W_approx Coherent_dBW_before_G_L Net_gain_needed_50dBW Net_gain_needed_60dBW',((p,count,512*p/count,512*p,0.2,2560*p,2048*p,round(10*math.log10(512**2*p),3),round(50-10*math.log10(512**2*p),3),round(60-10*math.log10(512**2*p),3)) for p in (0.25,0.5,1) for count in (512,1024)))
