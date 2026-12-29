import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import Editor from '@monaco-editor/react';
import { ArrowDownToLine, ArrowLeft, ArrowRight, Check, ChevronDown, ChevronRight, FileCode2, ImagePlus, LoaderCircle, Monitor, RefreshCw, Settings2, Smartphone, Sparkles, X } from 'lucide-react';
import './workspace.css';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000';
const iconFor = name => name.endsWith('.css') ? '#8C9E84' : name.endsWith('.js') ? '#D3A85F' : '#C9826C';
const languageFor = name => {
  const ext=name.split('.').pop().toLowerCase();
  return ({html:'html',htm:'html',css:'css',js:'javascript',mjs:'javascript',json:'json',svg:'xml',xml:'xml',txt:'plaintext'})[ext]||'plaintext';
};
const sourceLabel = source => ({
  'qwen-staged': 'Qwen-generated',
  'qwen-visual-analysis': 'Qwen analysis · website generation pending',
  'fallback-structured-spec': 'Fallback-generated from design spec',
  'manual-qa-fixture': 'Manual test fixture',
})[source] || 'Source unavailable';

export default function Workspace({project,files,setFiles,active,setActive,save,isDirty,busy,notice,setNotice,previewUrl,setPreviewUrl,imageUrl,instructions,setInstructions,build,buildFallback,rename,goHome,setMobilePanel,mobilePanel,refreshPreview,setSettings}) {
  const frameRef=useRef(null);
  const [viewport,setViewport]=useState('desktop');
  const [previewState,setPreviewState]=useState('loading');
  const [previewError,setPreviewError]=useState('');
  const rootFiles=['index.html','styles.css','script.js'].filter(name=>files[name]!==undefined);
  const assets=project.assets||[];
  const canPreview=Boolean(files['index.html']&&files['styles.css']);
  const canUseFallback=Boolean(project.spec?.sections?.length&&!files['index.html']&&!files['styles.css']);
  const activeAsset=assets.find(asset=>asset.name===active);
  const editable=files[active]!==undefined;
  const sourceUrl=project.image?API+project.image:'';
  const assetUrl=activeAsset?`${API}/preview/${project.id}/${activeAsset.name}`:'';

  useLayoutEffect(()=>{
    setPreviewState('loading');setPreviewError('');
    if(!previewUrl||!canPreview)return;
    const timer=setTimeout(()=>setPreviewState(state=>state==='loading'?'error':state),5000);
    const receive=event=>{
      if(event.source!==frameRef.current?.contentWindow||event.data?.channel!=='sketch2site-preview')return;
      if(event.data.type==='ready'){setPreviewState('ready');setPreviewError('')}
      if(event.data.type==='error'){setPreviewState('error');setPreviewError(event.data.message||'The preview reported a runtime error.')}
    };
    window.addEventListener('message',receive);
    return()=>{clearTimeout(timer);window.removeEventListener('message',receive)};
  },[previewUrl,canPreview]);

  const chooseFile=name=>{setActive(name);setMobilePanel('editor')};
  const handleRefresh=async()=>{if(isDirty){const ok=await save();if(!ok)return}else{refreshPreview()}setPreviewState('loading');setPreviewError('')};
  const editorFiles=[...rootFiles,...assets.filter(asset=>files[asset.name]!==undefined).map(asset=>asset.name)];

  return <div className="workspace">
    <div className="workspace-head">
      <div className="crumb"><button onClick={()=>{if(!isDirty||window.confirm('Leave without saving your edits?'))goHome()}}><ArrowLeft size={15}/> Projects</button><ChevronRight size={14}/><button className="project-name" onClick={rename}>{project.name}<ChevronDown size={13}/></button></div>
      <div className="workspace-actions">
        <span className={`saved-label ${isDirty?'dirty':''}`}><span/>{busy==='Saving changes…'?'Saving…':isDirty?'Unsaved changes':'Saved'}</span>
        <button className="secondary-btn" onClick={save} disabled={!isDirty||Boolean(busy)}><Check size={15}/> Save changes</button>
        <button className="primary-btn small" onClick={()=>build(project.id,instructions)} disabled={Boolean(busy)}><RefreshCw size={14}/> Regenerate</button>
        <a className="icon-btn" href={`${API}/api/projects/${project.id}/export`} title="Download ZIP"><ArrowDownToLine size={17}/></a>
      </div>
    </div>
    {(notice||busy||canUseFallback)&&<div className={`workspace-notice ${busy?'is-busy':''}`} role="status">{busy&&<LoaderCircle className="spin" size={13}/>}<span>{busy||notice||'Qwen has not produced website files for this saved design.'}</span>{canUseFallback&&<button className="fallback-btn" onClick={()=>buildFallback(project.id,instructions)} disabled={Boolean(busy)} title="Build an editable draft from the saved structured visual specification">Use offline draft</button>}{!busy&&notice&&!canUseFallback&&<button onClick={()=>setNotice('')} aria-label="Dismiss message"><X size={13}/></button>}</div>}
    <div className="mobile-tabs"><button onClick={()=>setMobilePanel('source')} className={mobilePanel==='source'?'selected':''}>Reference</button><button onClick={()=>setMobilePanel('preview')} className={mobilePanel==='preview'?'selected':''}>Preview</button><button onClick={()=>setMobilePanel('editor')} className={mobilePanel==='editor'?'selected':''}>Code</button></div>
    <div className={`workspace-grid mobile-${mobilePanel}`}>
      <aside className="reference-panel">
        <div className="panel-title"><span>01</span> REFERENCE <button className="tiny-icon" onClick={()=>setSettings(true)} aria-label="Open settings"><Settings2 size={15}/></button></div>
        {imageUrl||sourceUrl?<div className="reference-image-wrap"><img src={imageUrl||sourceUrl} alt="Original uploaded reference"/></div>:<div className="reference-empty"><ImagePlus size={20}/><span>No reference image</span></div>}
        <div className="reference-info"><b>Original reference</b><span>{project.spec?.source_type||'Source image'}</span><span className={`generation-source ${project.generation_source==='fallback-structured-spec'?'is-fallback':'is-qwen'}`} title={project.generation_source||'legacy'}>{sourceLabel(project.generation_source)}</span></div>
        <div className="design-notes"><span>VISUAL ANALYSIS · {project.spec?.sections?.length||0} SECTIONS</span><p>{project.spec?.summary||'Visual structure analyzed from your reference.'}</p>{project.spec?.sections?.length>0&&<ol className="spec-section-list">{project.spec.sections.map((section,i)=><li key={`${section.order}-${i}`}><b>{section.name}</b>{section.layout&&<span>{section.layout}</span>}{section.visible_text?.length>0&&<small>Visible: {section.visible_text.join(' · ')}</small>}{section.inferred_text?.length>0&&<small>Inferred: {section.inferred_text.join(' · ')}</small>}</li>)}</ol>}{project.spec?.uncertainties?.length>0&&<small className="spec-uncertainty">Unclear: {project.spec.uncertainties.join(' · ')}</small>}</div>
      </aside>

      <section className="preview-panel">
        <div className="panel-title"><span>02</span> LIVE PREVIEW<div className="preview-tools"><button className={`tiny-icon ${viewport==='desktop'?'selected':''}`} onClick={()=>setViewport('desktop')} aria-label="Desktop viewport" title="Desktop viewport"><Monitor size={15}/></button><button className={`tiny-icon ${viewport==='mobile'?'selected':''}`} onClick={()=>setViewport('mobile')} aria-label="Mobile viewport" title="Mobile viewport"><Smartphone size={15}/></button></div></div>
        <div className="browser-bar"><div className="traffic"><i/><i/><i/></div><div className="address"><span>⌑</span> isolated preview <Check size={12}/></div><button className="tiny-icon" onClick={handleRefresh} aria-label="Save and refresh preview" title={isDirty?'Save and refresh':'Refresh preview'}><RefreshCw size={14}/></button></div>
        {!canPreview?<div className="preview-placeholder"><div className="placeholder-card"><Sparkles size={21}/><h3>Project files are incomplete</h3><p>{files['index.html']?'styles.css is missing.':'index.html is missing.'} Add the missing file before opening a preview.</p></div></div>:<div className={`preview-stage ${viewport==='mobile'?'mobile-viewport':''}`}><div className={`preview-frame-shell ${viewport}`}><iframe ref={frameRef} key={previewUrl} src={previewUrl} sandbox="allow-scripts" title="Generated website preview"/></div>{previewState==='loading'&&<div className="preview-status"><LoaderCircle className="spin" size={14}/> Loading preview…</div>}{previewState==='error'&&<div className="preview-error" role="alert">Preview failed to load{previewError?`: ${previewError}`:'. Check the saved HTML, CSS and JavaScript.'}<button onClick={handleRefresh}>Retry</button></div>}</div>}
      </section>

      <section className="editor-panel">
        <div className="panel-title"><span>03</span> YOUR CODE</div>
        <div className="file-area"><div className="explorer"><div className="explorer-label"><ChevronDown size={13}/> {project.name.toUpperCase()}</div>{rootFiles.map(name=><button key={name} className={`file-item ${active===name?'current':''}`} onClick={()=>chooseFile(name)}><FileCode2 size={14} color={iconFor(name)}/>{name}</button>)}{assets.length>0&&<><div className="explorer-label asset-folder"><ChevronDown size={13}/> ASSETS</div>{assets.map(asset=><button key={asset.name} className={`file-item asset-item ${active===asset.name?'current':''}`} onClick={()=>chooseFile(asset.name)} title={asset.name}><FileCode2 size={14} color={iconFor(asset.name)}/>{asset.name.split('/').pop()}</button>)}</>}</div>
          <div className="code-wrap">{editable?<><div className="code-heading"><span><i style={{background:iconFor(active)}}/>{active}</span><span className="active-file-dirty">{JSON.stringify(files[active])!==JSON.stringify(project.files?.[active])?'●':''}</span></div><Editor key={active} height="100%" language={languageFor(active)} theme="light" value={files[active]||''} onChange={value=>setFiles(previous=>({...previous,[active]:value??''}))} options={{minimap:{enabled:false},fontSize:12,fontFamily:'JetBrains Mono, monospace',lineNumbers:'on',scrollBeyondLastLine:false,wordWrap:'on',padding:{top:14},automaticLayout:true,readOnly:false,renderLineHighlight:'none',overviewRulerBorder:false,hideCursorInOverviewRuler:true}}/></>:activeAsset?<div className="asset-inspector">{activeAsset.media_type?.startsWith('image/')?<img src={assetUrl} alt={activeAsset.name}/>:<FileCode2 size={24}/>}<b>{activeAsset.name}</b><span>{activeAsset.media_type} · {Math.max(1,Math.round(activeAsset.size/1024))} KB</span><a href={assetUrl} download>Download asset</a></div>:<div className="asset-inspector"><FileCode2 size={24}/><b>Select a project file</b><span>Choose HTML, CSS, JavaScript or an asset from the explorer.</span></div>}</div>
        </div>
        <div className="editor-foot"><span className={isDirty?'unsaved-state':''}><i/>{isDirty?'Unsaved edits':'All changes saved'}</span></div>
      </section>
    </div>
    <div className="workspace-bottom"><div className="bottom-prompt"><Sparkles size={15}/><input value={instructions} onChange={e=>setInstructions(e.target.value)} placeholder="Ask for a change… e.g. Make the hero more spacious" aria-label="Regeneration instructions"/><button onClick={()=>build(project.id,instructions)} aria-label="Regenerate with instructions"><ArrowRight size={15}/></button></div><span>Preview runs in a sandbox. Review generated code before publishing.</span></div>
  </div>;
}
