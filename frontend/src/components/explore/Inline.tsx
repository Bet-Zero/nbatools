import {Fragment,useEffect,useState,useRef} from "react"
import type {GameRequest,GameResult,Game,Metric} from "../../api/search"
import {describeScope} from "../../lib/search"
import ResultActions from "../ResultActions"
import {GameLog} from "./Games"
import {loadGames,type SampleRow} from "./logs"
import {display,labels,splitInfo,follow,withOutcome,resultFilter} from "./split"
import "./inline.css"

type Props={result:GameResult;apply:(request:GameRequest)=>void;save:()=>void;edit:()=>void;back? :()=>void}
const families:Record<string,string[]>={Compact:["pts","reb","ast"],Traditional:["pts","reb","ast","minutes","tov","stl","blk"],Shooting:["fgm","fga","fg_pct","fg3m","fg3a","fg3_pct","ftm","fta","ft_pct"],Advanced:["efg_pct","ts_pct","plus_minus"]}
const cards=["Classic","Context","Comparison","Minimal"]
type Log={open:boolean;games?:Game[];error?:string}
function Quick({result,apply,edit,cancel}:Pick<Props,"result"|"apply"|"edit">&{cancel:()=>void}){
 const [q,change]=useState(result.request)
 return <form className="subpanel" onSubmit={e=>{e.preventDefault();apply(q)}}>
 <h3>Quick edit</h3><p>{describeScope(q,result.identities)}</p>
 <label>Measure<select aria-label="Measure" value={q.metric} onChange={e=>change({...q,metric:e.target.value as Metric})}>{Object.keys(labels).filter(k=>!k.endsWith("_pct")).map(k=><option value={k} key={k}>{labels[k]}</option>)}</select></label>
 <label>Outcome<select aria-label="Outcome" value={resultFilter(q)??""} onChange={e=>change(withOutcome(q,e.target.value))}><option value="">All games</option><option value="W">Wins</option><option value="L">Losses</option></select></label>
 <label>Season<input required pattern="[0-9]{4}-[0-9]{2}" value={q.season} onChange={e=>change({...q,season:e.target.value})}/></label>
 <label>Competition<select aria-label="Competition" value={q.season_type} onChange={e=>change({...q,season_type:e.target.value as GameRequest["season_type"]})}><option>Regular Season</option><option>Playoffs</option></select></label>
 <button type="submit">Update answer</button><button type="button" onClick={edit}>Edit question in Guided</button><button type="button" onClick={cancel}>Cancel</button>
 </form>
}
export default function Inline({result,apply,save,edit,back}:Props){
 const q=result.request,{metric}=q
 const {rows,title,name,last,player,selected,outcome}=splitInfo(result)
 const [extra,toggle]=useState(""),[family,setFamily]=useState("Compact"),[card,style]=useState("Classic")
 const [panel,setPanel]=useState(""),[text,type]=useState(""),[issue,setIssue]=useState("")
 const [logs,setLogs]=useState<Record<string,Log>>({})
 const requests=useRef(new Map<string,AbortController>())
 useEffect(()=>{const pending=requests.current;return ()=>pending.forEach(c=>c.abort())},[])
 function expand(item:SampleRow,open=true){
 const key=item.label
 function update(patch:Partial<Log>){setLogs(old=>({...old,[key]:{...old[key],...patch}}))}
 update({open})
 if(!open||logs[key]?.games||requests.current.has(key))return
 const controller=new AbortController()
 requests.current.set(key,controller)
 update({error:undefined})
 loadGames(item,AbortSignal.any([controller.signal,AbortSignal.timeout(25000)])).then(games=>{if(!controller.signal.aborted)update({games})}).catch(e=>{if(!controller.signal.aborted)update({error:e.message})}).finally(()=>requests.current.delete(key))
 }
 function submit(raw:string){
 const next=follow(q,raw)
 if(next)apply(next)
 else setIssue("Choose a result, a measure or a participation side, or edit the full question.")
 }
 const cols=[...new Set([metric,...families[family]])]
 const sample=rows.reduce((n,item)=>n+item.row.sample.performances,0)
 const hero=rows[0].row,unit=labels[metric]
 const team=hero.team_abbrs?.join(" · ")
 const scope=q.season.replace("-","–")+" "+q.season_type.toLowerCase()
 const dual=!!q.split_by_player||card==="Comparison"||card==="Context"
 const count=(n:number)=>n+" "+(n===1?outcome==="losses"?"loss":outcome.slice(0,-1):outcome)
 function menu(value:string){setPanel(panel===value?"":value)}
 return <div className="explore">
 <div className="askLine">{back&&<button aria-label="Previous answer" onClick={back}>‹</button>}<button className="wording" onClick={()=>menu("question")}>{title}</button><button aria-label="Quick edit" onClick={()=>menu("quick")}>✎</button></div>
 {panel==="quick"&&<Quick result={result} apply={apply} edit={edit} cancel={()=>menu("")}/>}
 {panel==="question"&&<p>{describeScope(q,result.identities)} <button onClick={edit}>Edit search</button></p>}
 <div className="layout">
 <article className={"answerCard "+card} data-team={team}>
 <div className="hero"><h2>{team&&<span className="crest">{team}</span>}{player}</h2>
 <h4>{selected} {last}{resultFilter(q)?" · "+outcome:""}</h4>
 {rows.slice(0,dual?2:1).map(({row,label})=><div key={label} className="heroValue"><strong>{display(row.value,metric)}</strong> {unit} {dual&&<small>{label} · {count(row.sample.performances)}</small>}</div>)}
 </div>
 <p>{player} averaged <b>{display(hero.value,metric)} {unit}</b> in {count(hero.sample.performances)} {q.split_by_player?rows[0].label.toLowerCase().split(" ")[0]:selected} {name} during the {scope}.</p>
 {Array.from(new Set(rows.flatMap(x=>x.result.notes.filter(note=>note!=="Regular season by default.")))).map(note=><p className="note" key={note}>{note}</p>)}
 {result.excluded? <p>{result.excluded} excluded or unresolved. Verified games shown.</p>:null}
 <footer><small>Through {result.cutoff}</small><button aria-label="Save query" onClick={save}>♡</button><button aria-label="Share" onClick={()=>menu("share")}>⇧</button><button aria-label="More options" onClick={()=>menu("more")}>•••</button></footer>
 {panel==="share"&&<ResultActions result={result}/>}
 {panel==="more"&&<section className="subpanel"><h3>Answer style</h3>{cards.map(k=><button key={k} aria-pressed={card===k} onClick={()=>style(k)}>{k}</button>)}<h3>Table columns</h3>{Object.keys(families).map(k=><button key={k} aria-pressed={family===k} onClick={()=>setFamily(k)}>{k}</button>)}<button onClick={edit}>Guided search</button></section>}
 </article>
 <div className="evidence"><div className="spread"><h3>With and without {last}</h3><small>{count(sample)}</small></div>
 <div className="pan"><table className="splitTable"><thead><tr><th>Split</th><th>GP</th>{cols.map(k=><th key={k} className={k===metric?"featured":""}>{labels[k]||k.toUpperCase()+"/G"}</th>)}</tr></thead>
 <tbody>{rows.map(item=>{
 const {row,label}=item,log=logs[label]
 return <Fragment key={label}><tr onClick={()=>expand(item,!log?.open)}><th><button aria-expanded={!!log?.open} onClick={e=>{e.stopPropagation();expand(item,!log?.open)}}>{label} <span>{log?.open?"⌃":"⌄"}</span></button></th><td>{row.sample.performances}</td>{cols.map(k=><td key={k} className={k===metric?"featured":""}>{display(k===metric?row.value:row.line?.[k],k)}</td>)}</tr>
 {log&&<tr hidden={!log.open}><td colSpan={cols.length+2} className="inset">{log.games?<GameLog games={log.games} metric={metric} result={item.result} hide={()=>expand(item,false)}/>:log.error?<p role="alert">{log.error} <button onClick={()=>expand(item)}>Retry</button></p>:<p role="status">Loading games…</p>}</td></tr>}
 </Fragment>
 })}</tbody></table></div>
 <nav className="spread">{["Show chart","What counted?","Follow up"].map((v,i)=><button key={v} aria-expanded={extra===v} onClick={()=>toggle(extra===v?"":v)}>{["⌁","ⓘ","→"][i]} {extra===v&&!i?"Hide chart":v}</button>)}</nav>
 {extra==="What counted?"&&<div className="subpanel"><p>{describeScope(q,result.identities)}</p><p>With means an appearance for the same team. Without includes games outside roster overlap. Neither proves injury or shared minutes.</p>{rows.map(({label,row})=><p key={label}>{label} · {row.sample.total} {metric.toUpperCase()} ÷ {row.sample.performances} appearances</p>)}<small>Through {result.cutoff} · {result.generation}</small></div>}
 {extra==="Show chart"&&<div className="subpanel">{rows.map(({label,row})=><p key={label}>{label} · {display(row.value,metric)} {unit}<meter min={0} max={Math.max(...rows.map(x=>Number(x.row.value)),1)} value={Number(row.value)}/></p>)}</div>}
 {extra==="Follow up"&&<form className="subpanel" onSubmit={e=>{e.preventDefault();submit(text)}}><label>Follow up<input autoFocus value={text} placeholder="Wins only" onChange={e=>type(e.target.value)}/></label><button>Apply</button>{["In wins","In losses","Assists instead"].map(v=><button key={v} type="button" onClick={()=>submit(v)}>{v}</button>)}{issue&&<p role="alert">{issue}</p>}</form>}
 </div></div></div>
}
