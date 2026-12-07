"""Reproduce the DC-003 evidence figure from the pinned English source projection."""
from pathlib import Path
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

root=Path(__file__).resolve().parents[1]/'public/discovery-research'
d=json.loads((root/'sources/dc003-evidence.json').read_text())
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'axes.labelcolor':'#222222','text.color':'#222222','svg.hashsalt':'discovery-dc003-38768c5'})
fig,(a,b)=plt.subplots(1,2,figsize=(11,4.4),layout='constrained',gridspec_kw={'width_ratios':[1.15,1]})
raw=d['stage3']['matdyn_24x24x8']; direct=d['direct_dfpt']
# Different sampling protocols are explicit categories, not a connected dispersion.
values=[direct["Gamma_asr_min_opt_cm1"],direct["M_point"]["min_freq_cm1"],direct["K_point"]["min_freq_cm1"],direct["ZA_point"]["min_freq_cm1"],raw['min_non_gamma_inplane_24x24x1_cm1'],raw['min_non_gamma_3d_raw_cm1']]
labels=['Γ optical','M','K','ZA','In-plane\ninterpolation','3D raw\ninterpolation']
a.axhline(0,color='#999999',lw=.9)
for i,v in enumerate(values):
 color='#D9291C' if v<0 else ('#1F4E79' if i>=4 else '#2C9CA0')
 a.plot(i,v,'v' if v<0 else 'o',color=color,ms=7)
 a.annotate(f'{v:+.2f}',(i,v),xytext=(0,10 if v>=0 else -17),textcoords='offset points',ha='center',fontsize=8)
a.set(xticks=range(6),xticklabels=labels,ylabel='Minimum frequency (cm⁻¹)',ylim=(-110,305),title='A  Phonon checks retain a 3D limitation')
a.tick_params(axis='x',labelsize=8);a.set_xlim(-.55,5.6)
s=d['stage3']['bz_elph']['full_modes_by_sigma']; xs=[float(x) for x in s]
b.plot(xs,[s[x]['Tc_AD_010_K'] for x in s],color='#1F4E79',marker='o',label='μ* = 0.10',lw=1.8)
b.plot(xs,[s[x]['Tc_AD_013_K'] for x in s],color='#D77A7E',marker='s',linestyle='--',label='μ* = 0.13',lw=1.8)
b.axvline(.015,color='#999999',lw=.8,ls=':')
b.set(xlabel='Electronic broadening (Ry)',ylabel='Isotropic Allen-Dynes T$_c$ (K)',title='B  Pairing estimates depend on broadening',ylim=(0,95),xticks=xs)
b.tick_params(axis='x',labelsize=8);b.legend(frameon=False,loc='upper right',fontsize=9)
fig.savefig(root/'figures/DC003_evidence.svg',metadata={'Date':None,'Creator':'SCLib Discovery; data: al-o-superconductivity 38768c5'})
fig.savefig(root/'figures/DC003_evidence.png',dpi=180)
