import type {GameRequest,GameResult,Metric,Presence} from "../../api/search"
import type {SampleRow} from "./Games"
export const labels:Record<string,string>={pts:"PPG",reb:"RPG",ast:"APG",stl:"SPG",blk:"BPG",tov:"TOV/G",minutes:"MPG",fg_pct:"FG%",fg3_pct:"3P%",ft_pct:"FT%",efg_pct:"eFG%",ts_pct:"TS%",plus_minus:"±/G"}
export function display(n:unknown,key:string){
 return typeof n!=="number"?"—":key.endsWith("_pct")?(100*n).toFixed(1)+"%":n.toFixed(1)
}
export function participant(q:GameRequest){return q.steps.find((s):s is Presence=>"player_id" in s)}
export function resultFilter(q:GameRequest){return q.steps.find(s=>"wl" in s)?.wl}
export function splitInfo(result:GameResult){
 const q=result.request,p=participant(q),id=q.split_by_player||p?.player_id
 const name=result.identities?.players.find(x=>x.id===id)?.name||"Player #"+id
 const last=name.split(" ").at(-1)
 const selected=q.split_by_player?"with and without":p?.state||"with"
 const wl=resultFilter(q),outcome=wl==="W"?"wins":wl==="L"?"losses":"games"
 const player=result.rows[0]?.player_name||result.counterpart?.rows[0]?.player_name||result.identities?.players.find(x=>x.id===q.player_ids?.[0])?.name
 const title=player?.split(" ").at(-1)+" "+labels[q.metric]+" "+(selected==="without"?"w/o":selected==="with"?"with":"with & without")+" "+last+(wl?" in "+outcome:"")+" · "+q.season
 const rows:SampleRow[]=[]
 for(const r of [result,result.counterpart]){
 if(!r)continue
 r.rows.forEach((row,drill)=>{
 const state=row.group?.presence??participant(r.request)?.state??"with"
 rows.push({row,result:r,drill,label:(state==="with"?"With ":"Without ")+last})
 })
 }
 return {rows,title,name,last,player,selected,outcome}
}
export function inline(r:GameResult){
 const q=r.request
 return !!(r.drill==null&&!r.has_more&&!r.offset&&!q.analysis&&q.calculation==="average"&&q.player_ids?.length===1&&q.group_by==="player"&&!q.period&&!q.sequence&&!q.team_ids&&!q.opponent_ids&&!q.start_date&&!q.end_date&&!q.end_season&&!q.game_ids&&labels[q.metric]&&(q.split_by_player||r.counterpart)&&q.steps.every(s=>"wl" in s||"player_id" in s)&&r.rows.length&&r.rows.every(x=>x.line&&typeof x.value==="number")&&(!r.counterpart||r.counterpart.generation===r.generation))
}
export function withOutcome(q:GameRequest,wl:string):GameRequest{
 const steps=q.steps.filter(s=>!("wl" in s))
 return {...q,steps:wl==="W"||wl==="L"?[...steps,{wl}]:steps}
}
export function follow(q:GameRequest,raw:string):GameRequest|null{
 const text=raw.toLowerCase().trim().replace(/[?.!]$/,"").replace(/^(what about |how about |only |in )/,"").replace(/ (instead|only)$/,"")
 if(/^(wins|losses|all games)$/.test(text))return withOutcome(q,text==="wins"?"W":text==="losses"?"L":"")
 const key=Object.keys(labels).find(k=>labels[k].toLowerCase()===text||k===text)||({points:"pts",assists:"ast",rebounds:"reb",blocks:"blk",steals:"stl"} as Record<string,string>)[text]
 if(key&&!key.endsWith("_pct"))return {...q,metric:key as Metric}
 if(/^(with|without) (him|them)$/.test(text)&&participant(q))return {...q,steps:q.steps.map(s=>"player_id" in s?{...s,state:text.startsWith("with ")?"with":"without"}:s)}
 if(text==="remove the minimum")return {...q,minimum:1}
 return null
}
