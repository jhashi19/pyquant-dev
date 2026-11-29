import React,{useState,useEffect} from 'react'
export type Row=Record<string,any>
export class ApiError extends Error { constructor(public info:Row){super(info.message||'通信に失敗しました')} }
export async function api(path:string,method='GET',body?:unknown,key?:string,job=false):Promise<any>{
  const headers:Record<string,string>={}
  if(method!=='GET') headers[job?'Idempotency-Key':'X-Operation-Id']=key||crypto.randomUUID()
  const form=body instanceof FormData
  if(body!==undefined && !form) headers['Content-Type']='application/json'
  const resp=await fetch('/api/v1'+path,{method,headers,body:form?body:JSON.stringify(body)})
  const data=await resp.json()
  if(!resp.ok)throw new ApiError(data)
  return data
}
export function useLoad(path:string,refresh=0){
  const [data,setData]=useState<any>(null),[error,setError]=useState('')
  useEffect(()=>{let alive=true;setError('');api(path).then(v=>alive&&setData(v)).catch(e=>alive&&setError(e.message));return()=>{alive=false}},[path,refresh])
  return {data,error}
}
export const money=(n:number|string|null|undefined)=>n==null?'—':Number(n).toLocaleString('ja-JP',{minimumFractionDigits:2,maximumFractionDigits:2})
export function Status({value}:{value:string}){return <span className="status">{value}</span>}
export function ErrorBox({message}:{message:string}){return message?<p role="alert" className="error">{message}</p>:null}
export type Column={key:string,label:string,render?:(row:Row)=>React.ReactNode,sort?:string}
export function Grid({columns,items,onSort}:{columns:Column[],items:Row[],onSort?:(field:string)=>void}){
 const [hidden,setHidden]=useState<string[]>([])
 const cols=columns.filter(c=>!hidden.includes(c.key))
 return <><details className="cols"><summary>表示列</summary>{columns.slice(1).map(c=><label key={c.key}><input type="checkbox" checked={!hidden.includes(c.key)} onChange={()=>setHidden(hidden.includes(c.key)?hidden.filter(h=>h!==c.key):[...hidden,c.key])}/>{c.label}</label>)}</details>
 <div className="scroll"><table><thead><tr>{cols.map(c=><th key={c.key}>{c.sort&&onSort?<button className="sort" onClick={()=>onSort(c.sort!)}>{c.label} ↕</button>:c.label}</th>)}</tr></thead>
 <tbody>{items.map((r,i)=><tr key={String(r[cols[0].key]??i)}>{cols.map(c=><td key={c.key}>{c.render?c.render(r):String(r[c.key]??'—')}</td>)}</tr>)}</tbody></table>{!items.length&&<div className="empty">該当するデータはありません</div>}</div></>
}
export function Field({label,value,onChange,type='text',choices}:{label:string,value:string,onChange:(v:string)=>void,type?:string,choices?:string[]}){
 return <label className="field">{label}{choices?<select value={value} onChange={e=>onChange(e.target.value)}><option value="">選択</option>{choices.map(x=><option key={x}>{x}</option>)}</select>:<input type={type} value={value} onChange={e=>onChange(e.target.value)}/>}</label>
}
export function query(name:string,value:string){
 const u=new URL(location.href);if(value)u.searchParams.set(name,value);else u.searchParams.delete(name)
 if(name!=='page')u.searchParams.delete('page');location.href=u.toString()
}
export function Pager({data}:{data:Row}){
 const n=data.page
 return <div className="pager">{data.total} 件 <button disabled={n<=1} onClick={()=>query('page',String(n-1))}>前へ</button><span>{n}</span><button disabled={n*data.page_size>=data.total} onClick={()=>query('page',String(n+1))}>次へ</button></div>
}
