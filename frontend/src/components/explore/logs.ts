import {runSearch} from "../../api/client"
import type {Game,GameResult,ResultRow} from "../../api/search"
export type SampleRow={row:ResultRow; result:GameResult; drill:number; label:string}
export async function loadGames({row,result,drill}:SampleRow,signal:AbortSignal) {
 const games:Game[]=[]
 const {generation,request}=result
 for(;;){
  const page=await runSearch({request,generation,drill,offset:games.length,page_size:50},signal)
  if("view" in page || !Array.isArray(page.rows[0]?.value)) throw Error("Game details unavailable.")
  const batch=page.rows[0].value
  if(!batch.length && page.has_more)throw Error("Incomplete game log.")
  games.push(...batch)
  if(!page.has_more)break
 }
 if(games.length!==row.sample.performances || new Set(games.map(g=>g.game_id)).size!==games.length || row.game_ids.some(id=>!games.some(g=>g.game_id===id)))throw Error("The full sample could not be verified.")
 return games
}
export const gameValue=(g:Game,k:string)=>k==="pts"||k==="ast"||k==="reb"?g[k]:g.stats?.[k]
