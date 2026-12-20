import { ModalRoot, DialogButton, Focusable, TextField } from "@decky/ui"
import { FC, useState, useEffect } from "react"
import { call } from "@decky/api"
import { CloudGameInfo, SniffDialog } from "./cloud"

type Directory = {directory:string, parent:string, truncated:boolean, entries:{name:string,path:string,directory:boolean}[]}
const row = {display:"flex",gap:8}
const half = {flex:1,minWidth:0}
const hint = {fontSize:14,opacity:0.8,overflowWrap:"anywhere" as const}
export const ManualGame: FC<{home:string, prepare:()=>Promise<void>, refresh:()=>Promise<void>, closeModal?:()=>void}> =
({home,prepare,refresh,closeModal}) => {
  const [name,setName] = useState("")
  const [location,setLocation] = useState("")
  const [id,setId] = useState("")
  const [dir,setDir] = useState("")
  const [listing,setListing] = useState<Directory|null>(null)
  const [game,setGame] = useState<CloudGameInfo|null>(null)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState("")
  useEffect(()=>{
    if(!dir) return
    let active=true
    setListing(null); setError("")
    call<[string],Directory>("list_save_files",dir).then(v=>{if(active)setListing(v)})
      .catch(e=>{if(active)setError(String(e))})
    return ()=>{active=false}
  },[dir])
  function pick(path:string) {
    setLocation(path); setDir(""); setError("")
    if(!name.trim()) setName(path.split("/").pop()?.replace(/\.(exe|sh|appimage)$/i,"")||"")
  }
  async function add(){
    setBusy(true); setError("")
    try {
      await prepare()
      const result=await call<[string,string,string],CloudGameInfo>("add_manual_game",name,location,id)
      await refresh()
      setGame(result)
    } catch(e){setError(String(e))} finally {setBusy(false)}
  }
  if(game) return <SniffDialog autoScan game={game} prepare={prepare} onChanged={refresh} closeModal={closeModal}/>
  return <ModalRoot closeModal={closeModal} onCancel={closeModal} bCloseAfterOK={false}>
    <Focusable flow-children="column" style={{display:"flex",flexDirection:"column",gap:10,maxHeight:"75vh",overflowY:"auto"}}>
      <div style={{fontSize:21,fontWeight:600}}>{dir?"选择游戏目录或启动文件":"手动添加游戏"}</div>
      {dir ? <>
        <Focusable flow-children="row" style={row}>
          <DialogButton style={half} onClick={()=>setDir(home)}>内置存储</DialogButton>
          <DialogButton style={half} onClick={()=>setDir("/run/media")}>SD 卡</DialogButton>
          <DialogButton style={half} onClick={()=>{setDir("");setError("")}}>返回</DialogButton>
        </Focusable>
        <div style={hint}>{dir}</div>
        {listing && <>
          <DialogButton onClick={()=>pick(listing.directory)}>使用此游戏目录</DialogButton>
          <DialogButton onClick={()=>setDir(listing.parent)}>上一级</DialogButton>
          {listing.entries.map(e=><DialogButton key={e.path} style={{textAlign:"left"}} onClick={()=>e.directory?setDir(e.path):pick(e.path)}>{e.directory?"▸  ":""}{e.name}</DialogButton>)}
          {listing.truncated && <div style={hint}>仅显示前 500 项，可返回输入完整路径。</div>}
        </>}
      </> : <>
        <div style={hint}>请先退出游戏。输入游戏名即可扫描，选择游戏目录或启动文件能缩小范围。</div>
        <TextField label="游戏名称" value={name} onChange={e=>setName(e.target.value)}/>
        <TextField label="游戏目录或启动文件（选填）" value={location} onChange={e=>setLocation(e.target.value)}/>
        <Focusable flow-children="row" style={row}>
          <DialogButton style={half} onClick={()=>setDir(home)}>浏览内置存储</DialogButton>
          <DialogButton style={half} onClick={()=>setDir("/run/media")}>浏览 SD 卡</DialogButton>
        </Focusable>
        <TextField label="AppID 或 compatdata 文件夹编号（选填）" value={id} onChange={e=>setId(e.target.value)}/>
        <div style={hint}>同名手动游戏会沿用原记录。添加只在插件内生效，扫描后请核对存档。</div>
        <DialogButton disabled={busy||(!name.trim()&&!location.trim())} onClick={add}>{busy?"正在添加…":"添加并查找存档"}</DialogButton>
        <DialogButton disabled={busy} onClick={closeModal}>取消</DialogButton>
      </>}
      {error && <div role="alert" style={{color:"#ffaaaa"}}>{error}</div>}
    </Focusable>
  </ModalRoot>
}
