from collections import defaultdict
import numpy as np
from sklearn.linear_model import Ridge
from scipy.special import logit
from ..config import shift,et_day,TEAMS

# Approximate arena coordinates (degrees, elevation in km), in TEAMS order.
ARENAS=dict(zip(TEAMS,[(33.76,-84.4,.32),(42.37,-71.06,.01),(40.68,-73.98,.01),(35.23,-80.84,.23),(41.88,-87.67,.18),(41.5,-81.69,.2),(32.79,-96.81,.13),(39.75,-105,1.61),(42.34,-83.05,.18),(37.77,-122.39,.01),(29.75,-95.36,.01),(39.76,-86.16,.22),(33.94,-118.34,.04),(34.04,-118.27,.08),(35.14,-90.05,.08),(25.78,-80.19,.01),(43.05,-87.92,.19),(44.98,-93.28,.25),(29.95,-90.08,.0),(40.75,-73.99,.01),(35.46,-97.52,.37),(28.54,-81.38,.03),(39.9,-75.17,.01),(33.45,-112.07,.33),(45.53,-122.67,.02),(38.58,-121.5,.01),(29.43,-98.44,.2),(43.64,-79.38,.08),(40.77,-111.9,1.29),(38.9,-77.02,.01)]))
def conditions(last,day,venue,tm,as_of):
    prev,city=last.get(tm,("",tm))
    lat,lon,alt=ARENAS[venue]
    y,x,z=ARENAS[city]
    distance=np.hypot(lat-y,(lon-x)*np.cos(np.deg2rad((lat+y)/2)))*.111
    return [int(day==shift(prev,1)) if prev else 0,float(distance),max(0,alt-z)]
def team_styles(h,league,as_of):
    sums=defaultdict(lambda:np.zeros(7))
    attempts=defaultdict(lambda:np.zeros((5,2)))
    allowed=defaultdict(lambda:np.zeros((5,2)))
    game_stats=[]
    last={}
    X,Y=[],[]
    for gid,g in h.games.items():
        a,b=g["home"],g["away"]
        h1,h2=g["stats"][a],g["stats"][b]
        pace=240*(h1["poss"]+h2["poss"])/max(h1["minutes"]+h2["minutes"],1)
        game_stats.append([pace,g["hp"],g["ap"],h1["pts"]/max(h1["poss"],1),h2["pts"]/max(h2["poss"],1)])
        for tm,opp,r,other in ((a,b,h1,h2),(b,a,h2,h1)):
            sums[tm]+=np.array([1,pace,other["tov"]/max(1,other["poss"]),r["pf"]/max(1,r["poss"]),0,0,r["orb"]/max(1,r["orb"]+other["drb"])])
            X.append([int(tm==a)]+conditions(last,g["day"],a,tm,as_of))
            Y.append(logit((r["fg"]+.5)/(r["fga"]+1)))
            last[tm]=g["day"],a
    for s in h.shots:
        g=h.games[s["game_id"]]
        tm=s["team"]
        opp=g["away"] if tm==g["home"] else g["home"]
        v=[1,s["made"]]
        attempts[tm][s["zone"]]+=v
        allowed[opp][s["zone"]]+=v
        sums[tm][4]+=s["transition_play"]
        sums[tm][5]+=1
    if not game_stats:return {},{}
    a=np.array(game_stats)
    coef=Ridge(alpha=np.sqrt(len(X))).fit(X,Y).coef_
    # Use the residual variation left after the possession-level draws.
    spread=(a[:,1]-a[:,2]).std()
    pace=float(a[:,0].mean())
    residual=a[:,3:]-a[:,3:].mean(axis=0)
    common=np.cov(residual.T)[0,1] if len(a)>1 else 0
    pooled=np.sum(list(sums.values()),axis=0)
    center=pooled/pooled[0]
    n=np.sqrt(pooled[0]/len(sums))
    out={}
    for tm,v in sums.items():
        z=(v+n*center)/(v[0]+n)
        att,opp=attempts[tm],allowed[tm]
        k=league["k"]
        out[tm]=dict(games=int(v[0]),pace=z[1],forced=z[2],pf=z[3],orb=z[6],transition=z[4]/max(z[5],1),
            freq=((att[:,0]+k*np.array(league["freq"]))/(att[:,0].sum()+k)).tolist(),
            allowed_freq=((opp[:,0]+k*np.array(league["freq"]))/(opp[:,0].sum()+k)).tolist(),
            allowed=((opp[:,1]+k*np.array(league["zone"]))/(opp[:,0]+k)).tolist(),last=last[tm])
    event=events(h,as_of)
    league.update(event=event,pace=pace,pf=center[3],turnover=center[2],orb=center[6],home=float(coef[0]),travel=coef[1:].tolist(),
        pace_sd=float(a[:,0].std()),margin_sd=float(spread),corr=float(np.corrcoef(a[:,1:3].T)[0,1]) if len(a)>2 else 0.,
        shared=float(np.sqrt(max(0,common))),independent=float(np.sqrt(max(0,spread**2/2-pace*1.45))/pace))
    return out,league

def events(h,as_of):
    values=np.zeros((3,2,2))
    for s in h.shots:
        t=s["elapsed"]
        for j,key in enumerate((s["transition_play"],t>2160,t%720>=712)):
            values[j,int(key),0]+=1
            values[j,int(key),1]+=s["made"]
    diff=logit((values[:,:,1]+.5)/(values[:,:,0]+1))
    coef=(diff[:,1]-diff[:,0])
    stats=[s for g in h.games.values() for s in g["stats"].values()]
    def total(k):return sum(x[k] for x in stats)
    shots=sum("shooting" in f["kind"] for f in h.fouls)
    pf=total("pf")
    fta=total("fta")
    return dict(nonshoot=(pf-shots)/max(1,total("poss")),shoot=2*shots/max(1,fta),
        steal=total("stl")/max(1,total("tov")),block=total("blk")/max(1,total("fga")-total("fg")),
        assist=total("ast")/max(1,total("fg")),fast=coef[0],fatigue=coef[1],heave=coef[2],
        center=coef[0]*values[0,1,0]/max(1,len(h.shots))+coef[2]*2/max(1,total("poss")/len(stats)))

