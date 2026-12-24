import {useEffect,useState} from "react"
import {seasonIdentities} from "../../api/client"
import type {Identities} from "../../api/search"
import {currentSeasonYear,seasonName} from "../../lib/search"
import {normalize} from "../builder/inputs"
import {EXAMPLES} from "./examples"
const clean=(s:string)=>normalize(s).replace(/[.\u2019'-]/g,"")
export function useSuggestions(text:string,end:number,show:boolean,ambiguity=false){
 const year=text.match(/\b(19\d\d|20\d\d)(?:[-–/]\d\d)?\b/)
 const season=seasonName(year?Number(year[1])-(year[0].length===4?1:0):currentSeasonYear())
 const competition=/playoffs?/i.test(text)?"Playoffs":"Regular Season"
 const key=season+competition
 const [loaded,set]=useState<{key:string;data:Identities}>()
 const data=key===loaded?.key?loaded.data:undefined
 const word=text.slice(0,end).match(/[\p{L}’'.-]+$/u)?.[0]||""
 const need=show&&(word.length>=2||ambiguity)
 useEffect(()=>{
 if(!need)return
 let active=true
 const timer=setTimeout(()=>seasonIdentities(season,competition).then(data=>{if(active)set({key,data})},()=>{}),ambiguity?0:380)
 return ()=>{active=false;clearTimeout(timer)}
 },[key,season,competition,need,ambiguity])
 const choices:{label:string;text:string;caret?:number;kind:string}[]=[]
 if(!show)return choices
 const fragment=clean(word)
 const teams=data?.teams||[]
 for(const item of [...data?.players||[],...teams]){
 const name=clean(item.name),parts=name.split(" ")
 const clubs=Array.isArray(item.clubs)?item.clubs:[]
 let start=end-word.length,stop=end
 if(ambiguity){
 if(item.abbr||parts.length<2)continue
 const tokens=Array.from(text.matchAll(/[\p{L}’'.-]+/gu))
 const match=tokens.findIndex(t=>parts.slice(1).includes(clean(t[0])))
 if(match<0)continue
 const token=tokens[match],prior=tokens[match-1]
 start=token.index;stop=start+token[0].length
 if(prior&&clean(prior[0]).length===1){
 if(!name.startsWith(clean(prior[0])))continue
 start=prior.index
 }
 const club=teams.find(t=>tokens.some(w=>clean(w[0])===clean(t.abbr??"")))
 if(club&&clubs.length&&!clubs.includes(club.abbr!))continue
 }else{
 if(fragment.length<2||!(parts.some(p=>p.startsWith(fragment))||clean(item.abbr||"").startsWith(fragment)))continue
 const previous=text.slice(0,start).trimEnd().match(/[\p{L}’'.-]+$/u)?.[0]
 if(previous&&parts[0]===clean(previous)&&parts[1]?.startsWith(fragment))start=text.slice(0,start).trimEnd().length-previous.length
 stop+=text.slice(end).match(/^[\p{L}’'.-]*/u)?.[0].length||0
 }
 const next=text.slice(0,start)+item.name+text.slice(stop)
 choices.push({label:item.name+" · "+(item.abbr||clubs.join("/")||"#"+item.id)+" · "+season,kind:item.abbr?"Team":"Player",text:next,caret:start+item.name.length})
 if(choices.length>=(ambiguity?10:5))break
 }
 if(!ambiguity)for(const question of EXAMPLES.filter(q=>clean(q).includes(clean(text))).slice(0,3))choices.push({label:question,text:question,kind:"Question"})
 return choices
}
