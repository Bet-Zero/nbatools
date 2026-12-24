import {useEffect,useState} from "react"
import {battleStats,type GameRequest,type GameResult,type Matchup} from "../../api/search"
import {newRequest,describeScope} from "../../lib/search"
import {useIdentities,identify} from "../builder/inputs"
import IdentityInput from "../builder/IdentityInput"
import ResultActions from "../ResultActions"
import {runSearch} from "../../api/client"
import {Box} from "./Games"
import {useCallback} from "react"

const defaults:Matchup={kind:"frequency",stat:"fg3m",margin:1,direction:"more",denominator:"eligible",cuts:[]}
export function PairEditor({initial,run,busy}:{initial?:GameRequest;run:(q:GameRequest)=>void;busy:boolean}){
 const [q,change]=useState<GameRequest>(initial??{...newRequest(),subject:"team",group_by:"all",calculation:"record",metric:"win_pct",rank:null,matchup:defaults})
 const [teams,choose]=useState(q.team_ids?.join(", ")??"")
 const [edges,setEdges]=useState(q.matchup?.kind==="frequency"?q.matchup.cuts.join(", "):"")
 const {names}=useIdentities(q)
 const [error,fail]=useState("")
 const m=q.matchup!
 function update(patch:Partial<Matchup>){change({...q,matchup:{...m,...patch} as Matchup})}
 const stats=battleStats.map(k=><option key={k} value={k}>{k.toUpperCase()}</option>)
 return <div className="explore"><form className="subpanel" onSubmit={e=>{
 e.preventDefault()
 const ids=identify(teams,names?.teams)
 if(m.kind==="matrix"){
 if(!ids||ids.includes(0)||new Set(ids).size!==ids.length||ids.length<2||ids.length>16)return fail("Choose 2–16 different teams by name or ID.")
 run({...q,group_by:"team",team_ids:ids})
 }else{
 const cuts=m.band?edges.split(",").map(s=>s.trim()?Number(s):NaN):[]
 if(cuts.length>12||cuts.some((v,i)=>!Number.isFinite(v)||(i>0&&v<=cuts[i-1])))return fail("Use up to 12 increasing numbers separated by commas.")
 run({...q,group_by:"all",team_ids:undefined,matchup:{...m,cuts}})
 }
 }}>
 <h3>Team matchups</h3><label>Question<select value={m.kind} onChange={e=>change({...q,matchup:e.target.value==="matrix"?{kind:"matrix"}:defaults})}><option value="frequency">How often does a side win?</option><option value="matrix">Records against one another</option></select></label>
 <label>Season<input required pattern="[0-9]{4}-[0-9]{2}" value={q.season} onChange={e=>change({...q,season:e.target.value})}/></label>
 <label>Competition<select value={q.season_type} onChange={e=>change({...q,season_type:e.target.value as GameRequest["season_type"]})}><option>Regular Season</option><option>Playoffs</option></select></label>
 {m.kind==="matrix"?<IdentityInput label="Teams, separated by commas" text={teams} setText={choose} names={names?.teams}/>:<>
 <label>Measure<select value={m.stat} onChange={e=>update({stat:e.target.value})}>{stats}</select></label>
 <label>Side<select value={m.direction} onChange={e=>update({direction:e.target.value as "more"|"fewer"})}><option>more</option><option>fewer</option></select></label>
 <label>Minimum difference<input type="number" required min={1} max={1000} value={m.margin} onChange={e=>update({margin:Number(e.target.value)})}/></label>
 <label>Same side also had fewer<select value={m.lose||""} onChange={e=>update({lose:e.target.value||undefined})}><option value="">No additional condition</option>{stats}</select></label>
 <label>Denominator<select value={m.denominator} onChange={e=>update({denominator:e.target.value as "eligible"|"all",band:undefined,cuts:[]})}><option value="eligible">Qualifying games</option><option value="all">All finals</option></select></label>
 {m.denominator==="eligible"&&<label>Group by signed margin<select value={m.band||""} onChange={e=>update({band:e.target.value||undefined})}><option value="">No bands</option>{stats}</select></label>}
 {m.band&&<label>Lower edges<input required placeholder="-5, 0, 1, 5" value={edges} onChange={e=>setEdges(e.target.value)}/></label>}
 </>}
 {error&&<p role="alert">{error}</p>}<button disabled={busy}>Search matchups</button>
 </form></div>
}

function Details({result,drill,opponent}:{result:GameResult;drill:number;opponent?:number}){
 const [offset,page]=useState(0),[issue,fail]=useState(""),[batch,set]=useState<GameResult>(),[game,select]=useState<number|null>(null)
 const [attempt,retry]=useState(0)
 const close=useCallback(()=>select(null),[])
 useEffect(()=>{
 const controller=new AbortController()
 runSearch({request:result.request,generation:result.generation,drill,offset,page_size:50},AbortSignal.any([controller.signal,AbortSignal.timeout(20000)])).then(r=>{if(!controller.signal.aborted&&!("view" in r))set(r)}).catch(e=>{if(!controller.signal.aborted)fail(e.message)})
 return ()=>controller.abort()
 },[offset,result,drill,attempt])
 if(issue)return <p role="alert">{issue} <button onClick={()=>{fail("");retry(attempt+1)}}>Retry</button></p>
 if(!batch||batch.offset!==offset)return <p role="status">Loading games…</p>
 const rows=batch.rows[0].value
 if(!Array.isArray(rows))return <p>No game details</p>
 const games=rows.filter(g=>!opponent||g.opponent_team_id===opponent)
 return <div className="subpanel"><h3>Supporting games</h3>
 {games.map((g,i)=><div key={g.game_id}><button onClick={()=>{history.pushState({...history.state,nbaBox:true},"");select(i)}}>{g.game_date} · {g.team_abbr} {g.pts}–{g.stats?.opp_pts} {g.opponent_team_abbr} · {g.wl}
 {g.stats?.matched_test!=null&&(g.stats.matched_test?" · Hit":" · Miss")} {Object.entries(g.stats||{}).filter(([k])=>k.startsWith("diff_")).map(([k,v])=>" · Δ"+k.slice(5).toUpperCase()+" "+v)}</button></div>)}
 {!games.length&&<p>No meetings on this page.</p>}
 {(offset>0||batch.has_more)&&<div><button disabled={!offset} onClick={()=>page(offset-50)}>Previous</button>{offset+1}–{offset+rows.length} of {batch.rows[0].sample.performances}<button disabled={!batch.has_more} onClick={()=>page(offset+50)}>Next</button></div>}
 {game!=null&&<Box games={games} result={result} index={game} setIndex={select} close={close}/>}</div>
}

export default function Matchups({result}:{result:GameResult}){
 const [open,inspect]=useState<{index:number;opponent?:number}>()
 const q=result.request,m=q.matchup!,info=result.matchup!,ids=q.team_ids||[]
 const team=(id:number)=>result.identities?.teams.find(t=>t.id===id)?.abbr||String(id)
 const pct=(n:number|null)=>n==null?"Undefined":(n*100).toFixed(1)+"%"
 const title=m.kind==="matrix"?"Group records":info.eligible?pct(info.successes!/info.eligible):"No qualifying games"
 function show(index:number,opponent?:number){inspect(open?.index===index&&open?.opponent===opponent?undefined:{index,opponent})}
 return <div className="explore"><div className="layout"><article className="answerCard"><div className="hero"><h2>{title}</h2><h4>{m.kind==="frequency"?info.successes+" of "+info.eligible+" games":info.eligible+" distinct finals"}</h4></div>
 <p>{describeScope(q,result.identities)}</p>
 {m.kind==="frequency"&&<p>{info.ties} tied on {m.stat.toUpperCase()} · {info.excluded} excluded · {info.finals} finals. {m.denominator==="all"?"Winner shown first. Ties count as misses.":"Selected side shown first."}</p>}
 {result.notes.map(n=><p key={n}>{n}</p>)}<p>Through {result.cutoff}</p><ResultActions result={result}/></article>
 <section><div className="pan"><table className="matrix"><thead><tr><th>{m.kind==="matrix"?"Team":"Sample"}</th><th>{m.kind==="matrix"?"W–L":"Hits"}</th><th>Rate</th>{ids.map(id=><th key={id}>{team(id)}</th>)}</tr></thead>
 <tbody>{result.rows.map((r,i)=><tr key={r.label}><th><button onClick={()=>show(i+result.offset)}>{r.team_id?team(r.team_id):r.label}</button></th><td>{r.team_id?r.sample.wins+"–"+r.sample.losses:r.sample.numerator+" / "+r.sample.denominator}</td><td>{pct(r.value as number|null)}</td>
 {ids.map(id=>{const c=info.cells?.find(x=>x.team===r.team_id&&x.opponent===id)
 return <td key={id}>{r.team_id===id?"—":!c||c.unknown?"Unknown":!c.wins&&!c.losses?"Unplayed":<button aria-label={team(r.team_id!)+" vs "+team(id)+" "+c.wins+" wins "+c.losses+" losses"} onClick={()=>show(i+result.offset,id)}>{c.wins}–{c.losses}</button>}</td>})}</tr>)}</tbody></table></div>
 <small>Choose a row or record to see its games.</small>
 {open&&<Details key={JSON.stringify(open)} result={result} drill={open.index} opponent={open.opponent}/>}</section></div></div>
}
