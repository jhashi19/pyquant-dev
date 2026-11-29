import React,{useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Trades,TradeForm} from './Trades'
import {Grid,Row,useLoad,ErrorBox} from './common'
import './style.css'

declare const __UI_VERSION__:{git_sha:string,dirty:boolean}
function Versions(){const {data,error}=useLoad('/system/version');return <><h1>版情報</h1><div className="panel"><ErrorBox message={error}/><Grid columns={[{key:'component',label:'実行物'},{key:'git_sha',label:'Git SHA'},{key:'dirty',label:'未コミット変更'}]} items={[{component:'UI',...__UI_VERSION__},...(data?[data]:[])]}/></div></>}
function Settings({refSet}:{refSet:boolean}){const path=location.pathname.split('/'),base=refSet?'/reference-sets':'/settings';const {data,error}=useLoad(base+(path[2]?'/'+path[2]:''));return <><h1>{refSet?'参照データ':'設定版'}</h1><ErrorBox message={error}/><div className="panel">{path[2]?<pre>{JSON.stringify(data,null,2)}</pre>:<Grid items={data?.items||[]} columns={[{key:refSet?'ref_id':'setting_id',label:'版ID',render:r=><a href={location.pathname+'/'+(r.ref_id&&refSet?r.ref_id:r.setting_id)}>{refSet?r.ref_id:r.setting_id}</a>},{key:refSet?'set_key':'setting_key',label:'キー'},{key:'version_no',label:'版番号'},{key:'state',label:'状態'}]}/>}</div></>}
function App(){
 const path=location.pathname
 const links=[['/trades','取引'],['/markets','市場'],['/calculations/pv','PV計算'],['/jobs','ジョブ'],['/references','参照データ'],['/settings','設定']]
 let content
 if(path==='/version')content=<Versions/>
 else if(path.startsWith('/references')||path.startsWith('/settings'))content=<Settings refSet={path.startsWith('/references')}/>
 else if(path==='/'||path==='/trades')content=<Trades/>
 else if(path.startsWith('/trades/'))content=<TradeForm/>
 else content=<h1>画面が見つかりません</h1>
 return <><nav><a href="/" className="brand">pyquant</a><div className="navlinks">{links.map(([dest,title])=><a className={path.startsWith(dest)||path==='/'&&dest==='/trades'?'active':''} key={dest} href={dest}>{title}</a>)}</div><a className="version" href="/version">版情報</a></nav><main>{content}</main></>
}
createRoot(document.getElementById('root')!).render(<App/>)
