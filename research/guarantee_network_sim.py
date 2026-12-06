"""Reproducible synthetic guarantee-network stress simulation. Requires numpy, scipy.
Run python guarantee_network_sim.py [seed] [organizations] [paths_per_org].
All probabilities, reserves and exposures are hypothetical; not a historical lending backtest.
"""
import sys, time
import numpy as np
from scipy.optimize import linprog

SEED=int(sys.argv[1]) if len(sys.argv)>1 else 123456
N=int(sys.argv[2]) if len(sys.argv)>2 else 240
S=int(sys.argv[3]) if len(sys.argv)>3 else 160
A=10; rng=np.random.default_rng(SEED)
LTV=np.array([.90,.72,.78]); SALE=np.array([.99,.90,.90])
SHOCK=np.array([[1,1,1],[1,.83,.88],[1,2111/3232.74,49025.01/64620.01],[.95,.45,.55]])
fractions=[.25,.5,.75,1.]
I,J=np.indices((A,A)); ix=np.arange(A)
constraints=np.vstack([(I.ravel()[None,:]==ix[:,None]),(J.ravel()[None,:]==ix[:,None])]).astype(float)

def proportional(supply,need):
    amt=min(supply.sum(),need.sum())
    if amt<=1e-8: return np.zeros((A,A))
    return np.outer(supply/supply.sum(),need/need.sum())*amt

def risk_alloc(supply,need,scores,algorithm):
    if algorithm=='greedy':
        x=np.zeros((A,A)); left=supply.copy(); remaining=need.copy()
        for k in np.argsort(scores.ravel()):
            i,j=divmod(k,A); q=min(left[i],remaining[j]); x[i,j]=q; left[i]-=q; remaining[j]-=q
        return x
    # Positive value per allocated credit dollar, penalized by borrower and guarantor risk.
    res=linprog((scores-10).ravel(),A_ub=constraints,b_ub=np.r_[supply,need],bounds=(0,None),method='highs')
    assert res.success
    return res.x.reshape(A,A)

def simulate(G,own,recovery,default0,reserve,dependency):
    debt=own+G.sum(0); assert np.all(G>=-1e-7)
    default=default0.copy(); newly=default.copy(); bal=recovery.copy(); take=np.zeros_like(bal); losses=np.zeros(S); deficit_sum=np.zeros(S); claims_sum=np.zeros(S); critical=np.zeros(S,dtype=int)
    own_recovered=np.zeros(S); depth=np.zeros(S,dtype=int); headroom=np.broadcast_to(reserve,(S,A)).copy()
    for k in range(A):
        if not newly.any(): break
        # Defaulted borrowers' own collateral repays principal; surplus of defaulted agents
        # is unavailable for subsequent guarantees (a conservative insolvency assumption).
        own_pay=np.where(newly,np.minimum(bal,debt),0); own_recovered+=own_pay.sum(1)
        deficit=np.where(newly,np.maximum(debt-own_pay,0),0)
        total=G.sum(0); claim=np.minimum(deficit,total)
        request=G[None,:,:]*np.divide(claim,total[None,:],out=np.zeros_like(claim),where=total[None,:]>1e-9)[:,None,:]
        demand=request.sum(2)
        # Simultaneous claims share available collateral proportionally; no paying same
        # edge twice because a borrower is processed exactly once.
        available=np.where(default,0,np.maximum(bal-debt,0)); pay=np.minimum(demand,available)
        assert np.all(pay<=available+1e-7)
        # Agent service disruptions require other healthy agents to spend replacement
        # working capital; a supplier default can therefore propagate beyond one hop.
        bal-=pay; take+=pay; claims_sum+=pay.sum(1); deficit_sum+=deficit.sum(1)
        replacement=np.where(default,0,np.minimum(bal,newly.astype(float)@dependency.T)); bal-=replacement
        losses+=deficit.sum(1)-pay.sum(1)
        # Ex-ante operating-loss absorption headroom is separate from collateral
        # equity. Lost collateral reduces operating capacity dollar for dollar.
        headroom-=pay+replacement
        nxt=(~default)&(headroom < -1e-8)
        depth=np.where(nxt.any(1),k+1,depth); critical+=nxt.sum(1); default|=nxt; newly=nxt
    assert not newly.any(); assert np.allclose(losses+claims_sum,deficit_sum); assert np.all(take<=G.sum(1)+1e-6)
    assert np.all(losses>=-1e-7); assert np.allclose(own_recovered+deficit_sum,(default*debt).sum(1))
    return np.stack([losses,take.sum(1),critical,(critical>0).astype(float),default.sum(1),np.broadcast_to(debt.sum(),S),depth],1)

names=['isolated']+[f'{m}-{f}' for f in fractions for m in ['fixed','matched','reserve','greedy','lp']]
results={n:[] for n in names}; timings={n:[] for n in names}; regimes=[]; needs=[]
for n in range(N):
    assets=rng.lognormal(np.log(4000),.65,(A,1))*rng.dirichlet([1.6,2,1.4],size=A)
    need=rng.lognormal(np.log(3300),.65,A); cap=assets@LTV; own=np.minimum(need,cap); spare=cap-own; unmet=need-own
    sector=rng.integers(0,3,A); pd=rng.uniform(.025,.20,A); reserve=assets.sum(1)*rng.uniform(.08,.22,A)
    # Stress-specific initial probabilities; common sector shock creates correlated defaults.
    reg=rng.choice(4,S,p=[.60,.23,.12,.05]); sector_event=rng.random((S,3))<np.array([.025,.12,.35,.65])[reg,None]
    p=np.minimum(.95,pd[None,:]*np.array([1,1.5,2.3,3.5])[reg,None]+sector_event[:,sector]*.26)
    default=rng.random((S,A))<p; recovery=(assets[None,:,:]*SHOCK[reg,None,:]*SALE).sum(2)
    # Reserve rule uses only an ex-ante moderate price stress, never realized future paths.
    safe=np.minimum(np.maximum(0,assets@ (SHOCK[2]*SALE)-own-reserve),.75*reserve)
    # Borrower PD, donor PD, and sector correlation are known ex-ante synthetic estimates.
    scores=4*pd[None,:]+2*pd[:,None]+.4*(sector[:,None]==sector[None,:])
    dependency=(rng.random((A,A))<.22)*rng.uniform(.03,.08,(A,A))*assets.sum(1)[:,None]; np.fill_diagonal(dependency,0)
    regimes.append(reg); needs.append(need.sum());
    plans={'isolated':np.zeros((A,A))}
    for f in fractions:
        raw=spare*f; guarded=np.minimum(raw,safe)
        plans[f'fixed-{f}']=proportional(raw,unmet)
        plans[f'reserve-{f}']=proportional(guarded,unmet)
        # Same total credit for every organization, but a plain allocation across spare
        # capacity rather than the reserve filter; avoids credit-volume confounding.
        target=plans[f'reserve-{f}'].sum()
        plans[f'matched-{f}']=proportional(raw,unmet)*(target/max(plans[f'fixed-{f}'].sum(),1e-10))
        for alg in ['greedy','lp']:
            t=time.perf_counter(); plans[f'{alg}-{f}']=risk_alloc(guarded,unmet,scores,alg); timings[f'{alg}-{f}'].append(time.perf_counter()-t)
    for name,g in plans.items():
        assert np.all(g.sum(1)<=spare+1e-6); assert np.all(g.sum(0)<=unmet+1e-6); assert np.allclose(np.diag(g),0)
        results[name].append(simulate(g,own,recovery,default,reserve,dependency))

reg=np.array(regimes).ravel(); denom=np.mean(needs)
print('seed',SEED,'organizations',N,'paths per org',S,'demand',round(denom,2))
print('method,credit,demand_pct,loss_pct,claim_dollars,cascade_pct,secondary_defaults,extreme_loss_pct,extreme_cascade_pct,multi_round_pct,max_depth,solve_ms')
for name in names:
    m=np.array(results[name]).reshape(-1,7); e=m[reg==3];
    print(f'{name},{m[:,5].mean():.2f},{100*m[:,5].mean()/denom:.2f},{100*m[:,0].sum()/m[:,5].sum():.3f},{m[:,1].mean():.2f},{100*m[:,3].mean():.3f},{m[:,2].mean():.4f},{100*e[:,0].sum()/e[:,5].sum():.3f},{100*e[:,3].mean():.3f},{100*np.mean(m[:,6]>1):.3f},{int(m[:,6].max())},{1000*np.mean(timings[name]) if timings[name] else 0:.3f}')
print('PASS: no double pledging, credit constraints, default processing, and loss conservation checked.')
