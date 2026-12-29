"""Cluster resampling conditional on the fitted hierarchical features (local matrices only)."""
import numpy as np
import pandas as pd
from walk_forward import ALPHA, OUT

def resample(z,y,labels,m,seed):
    # Add an unpenalized intercept. Accumulate cluster-specific sufficient statistics.
    # Blocks of PAs bound peak memory independently of season length.
    rng=np.random.default_rng(seed)
    n=labels.max()+1
    x=np.column_stack([np.ones(len(y)),z,y])
    p=x.shape[1]
    ix=np.triu_indices(p)
    order=np.argsort(labels,kind="stable")
    x=x[order]
    edges=np.r_[0,np.cumsum(np.bincount(labels))]
    summed=np.zeros((m,len(ix[0])))
    if n<2000:
        gram=np.array([(x[s:e].T@x[s:e])[ix] for s,e in zip(edges,edges[1:])])
        freq=np.array([np.bincount(rng.integers(n,size=n),minlength=n) for _ in range(m)])
        summed=freq@gram
    else:
        # Exact multinomial, independent samples of n complete PAs with replacement.
        freq=np.array([np.bincount(rng.integers(n,size=n),minlength=n) for _ in range(m)],dtype=np.int32)
        for a in range(0,n,1200):
            b=min(n,a+1200)
            part=x[edges[a]:edges[b]]
            gram=np.add.reduceat(part[:,None,:]*part[:,:,None],edges[a:b]-edges[a],axis=0)
            summed+=freq[:,a:b]@gram[:,ix[0],ix[1]]
    grams=np.zeros((m,p,p))
    grams[:,ix[0],ix[1]]=summed
    grams[:,ix[1],ix[0]]=summed
    penalty=np.diag(np.r_[0.,np.full(p-2,ALPHA)])
    return np.linalg.solve(grams[:,:-1,:-1]+penalty,grams[:,:-1,-1:])[:,:,0]

def top_idx(pred, starts):
    # Index of first minimum per pitch, in the original v3 repertoire order.
    idx=np.minimum.reduceat(np.where(pred==np.repeat(np.minimum.reduceat(pred,starts),
                                np.diff(np.r_[starts,len(pred)])),np.arange(len(pred)),len(pred)),starts)
    return idx

def evaluate(c,cz,members):
    # Work in chunks of complete repertoires. Preserve the winning probability for every candidate.
    starts=np.flatnonzero(np.r_[True,np.diff(c.parent)!=0])
    full=[]
    for j in range(0,len(starts),2000):
        left=starts[j]
        right=starts[j+2000] if j+2000<len(starts) else len(c)
        s=starts[j:j+2000]-left
        rows=c.iloc[left:right]
        ix=np.repeat(np.arange(len(s)),np.diff(np.r_[s,len(rows)]))
        winner=np.flatnonzero(rows["rank"].eq(1))
        draws=rows.prior.to_numpy()[:,None]+cz[left:right]@members[:,1:].T+members[:,0]
        mean=draws.mean(axis=1)
        first=draws[:,:len(members)//2].mean(axis=1)
        second=draws[:,len(members)//2:].mean(axis=1)
        leftbest=top_idx(first,s)
        rightbest=top_idx(second,s)
        optimistic=((second[leftbest]-first[leftbest])+(first[rightbest]-second[rightbest]))/2
        best=top_idx(mean,s)
        # Count winners within each draw, including very rare ties.
        tied=draws==np.minimum.reduceat(draws,s,axis=0)[ix]
        shares=tied
        if tied.sum()!=len(s)*len(members):
            shares=tied/np.add.reduceat(tied.astype(float),s,axis=0)[ix]
        se2=draws.var(axis=1)+.5*rows.prior_se.to_numpy()**2
        se=np.sqrt((draws-draws[winner[ix]]).var(axis=1,ddof=1)+np.maximum(1e-8,.25*(se2+se2[winner[ix]])))
        se[winner]=0.
        full.append(pd.DataFrame(dict(p_top=shares.mean(axis=1),se=se,mean=mean,
                                      top=(best[ix]==np.arange(len(rows))),optimism=optimistic[ix])))
    return pd.concat(full,ignore_index=True)

def cluster_fold(fold):
    path=OUT/fold
    c=pd.read_parquet(path/"candidates.parquet")
    with np.load(path/"ridge.npz") as data:
        z,y,cz,beta=data["z"],data["y"],data["cz"],data["beta"]
        assert np.allclose(c.prior+cz@beta[:,1:].mean(axis=0)+beta[:,0].mean(),c.rv)
        # Validate the ridge implementation against full-sample sklearn Ridge.
        x=np.column_stack([np.ones(len(y)),z])
        ref=np.linalg.solve(x.T@x+np.diag(np.r_[0.,np.full(z.shape[1],ALPHA)]),x.T@y)
        assert np.allclose(ref,beta[0],atol=1e-9)
        del x
        for field,m in [("games",200),("pas",100)]:
            print("resampling",fold,field,m,flush=True)
            members=resample(z,y,data[field],m,20261229+int(len(z)))
            b=evaluate(c,cz,members)
            assert np.allclose(b.groupby(c.parent,sort=False).p_top.sum(),1.)
            for col in b: c[field+"_"+col]=b[col]
    c.to_parquet(path/"resampled.parquet",index=False)
    return c
