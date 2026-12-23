const dialog=document.getElementById('workspace-inspector');
const body=document.getElementById('workspace-inspector-body');
const title=document.getElementById('workspace-inspector-title');
const closeButton=document.getElementById('workspace-close');
const backButton=document.getElementById('workspace-inspector-back');
const history=[];
let opener=null,inspectionRequest=0;
function rememberInspector(button){
 if(!dialog.open||!body.contains(button))return;
 // Move existing nodes, preserving initialized grids, filters and handlers.
 history.push({nodes:Array.from(body.childNodes),title:title.textContent,scroll:body.scrollTop,focus:button});
 // Bound memory retained by repeated nested navigation.
 if(history.length>8)history.shift();
 backButton.hidden=false;
}
backButton.addEventListener('click',()=>{
 if(!history.length)return;
 inspectionRequest++;
 const prior=history.pop();
 title.textContent=prior.title;
 body.replaceChildren(...prior.nodes);
 backButton.hidden=!history.length;
 body.scrollTop=prior.scroll;
 if(prior.focus.isConnected)prior.focus.focus({preventScroll:true});
});
function openInspector(button,keepBackFocus=false){
 if(!dialog.open){
  opener=button;
  dialog.showModal();
  document.documentElement.classList.add('inspector-open');
 }
 body.scrollTop=0;
 if(!keepBackFocus)closeButton.focus({preventScroll:true});
}
function renderInspector(template,button,keepBackFocus=false){
 const content=template.content.cloneNode(true);
 const heading=content.querySelector('.inspector-title');
 title.textContent=heading?heading.textContent.trim():'Configuration review';
 if(heading)heading.remove();
 body.replaceChildren(content);
 for(const grid of body.querySelectorAll('[data-paginated]'))initGrid(grid);
 openInspector(button,keepBackFocus);
 document.dispatchEvent(new Event('workspace-inspector-loaded'));
}
async function loadInspector(endpoint,button){
 const request=++inspectionRequest;
 title.textContent='Configuration review';
 const loading=document.createElement('p');loading.className='inspector-loading';loading.textContent='Loading captured evidence…';loading.setAttribute('role','status');
 body.replaceChildren(loading);openInspector(button);
 let retryable=true;
 try{
  const response=await fetch(endpoint,{credentials:'same-origin',cache:'no-store',redirect:'error'});
  retryable=response.status>=500||response.status===429;
  if(!response.ok)throw Error('Evidence unavailable');
  const documentCopy=new DOMParser().parseFromString(await response.text(),'text/html');
  const template=documentCopy.querySelector('template[data-advisor-evidence]');
  if(!template)throw Error('Evidence unavailable');
  if(request!==inspectionRequest||!dialog.open)return;
  // An operator may have moved to Back while waiting for nested evidence.
  renderInspector(template,button,document.activeElement===backButton);
 }catch(error){
  if(request!==inspectionRequest||!dialog.open)return;
  const message=document.createElement('p');
  message.textContent=retryable?'Unable to load captured evidence. Retry this finding.':'Unable to load the exact finding. Close the inspector and reopen the worklist; the snapshot or selection may have changed.';
  message.setAttribute('role','alert');body.replaceChildren(message);
  if(retryable){
   const retry=document.createElement('button');
   retry.type='button';retry.textContent='Retry evidence';
   retry.addEventListener('click',()=>loadInspector(endpoint,button));
   body.append(retry);
   if(document.activeElement!==backButton)retry.focus({preventScroll:true});
  }
 }
}
document.addEventListener('click',event=>{
 const button=event.target.closest('[data-inspect]');
 if(!button)return;
 if(button.dataset.inspectUrl){
  const endpoint=new URL(button.dataset.inspectUrl,location.href);
  if(endpoint.origin!==location.origin)return;
  rememberInspector(button);
  loadInspector(endpoint,button);
  return;
 }
 const template=button.nextElementSibling;
 if(!template||template.tagName!=='TEMPLATE')return;
 inspectionRequest++;
 rememberInspector(button);
 renderInspector(template,button);
});
closeButton.addEventListener('click',()=>dialog.close());
dialog.addEventListener('close',()=>{
 inspectionRequest++;
 document.documentElement.classList.remove('inspector-open');
 body.replaceChildren();title.textContent='';
 history.length=0;backButton.hidden=true;
 if(opener&&opener.isConnected)opener.focus({preventScroll:true});
 opener=null;
});
const theme=document.getElementById('workspace-theme');
const menu=document.getElementById('workspace-menu');
const shell=document.documentElement;
const mobile=matchMedia('(max-width: 820px)');
const sidebar=document.getElementById('workspace-sidebar');
const navClose=document.getElementById('workspace-nav-close');
const scrim=document.getElementById('workspace-nav-scrim');
const appBody=document.querySelector('.app-body');
const skipLink=document.querySelector('.skip-link');
try{if(sessionStorage.getItem('central-compact-nav')==='true')shell.classList.add('compact-nav');}catch{}
const navGroups=[...sidebar.querySelectorAll('[data-nav-group]')];
// Mark the open tool by its fixed route parameters and show its drawer.
const openTool=[...sidebar.querySelectorAll('a[data-nav-tool]')].find(link=>{
 const [path,search='']=link.getAttribute('href').split('?');
 const here=new URLSearchParams(location.search);
 return path===location.pathname&&[...new URLSearchParams(search)].every(([key,value])=>key==='snapshot'||here.get(key)===value);
});
if(openTool){
 openTool.setAttribute('aria-current','true');
 document.getElementById('main-content').dataset.jacket=openTool.closest('[data-jacket]').dataset.jacket;
}
let collapsedGroups=new Set(navGroups.filter(group=>group.classList.contains('nav-drawer')).map(group=>group.dataset.navGroup));
try{const raw=sessionStorage.getItem('central-nav-groups');if(raw!==null){const stored=JSON.parse(raw);if(Array.isArray(stored))collapsedGroups=new Set(stored.filter(name=>navGroups.some(group=>group.dataset.navGroup===name)));}}catch{}
function setGroup(group,collapsed){
 group.classList.toggle('collapsed',collapsed);
 group.querySelector('.nav-group-toggle').setAttribute('aria-expanded',String(!collapsed));
}
for(const group of navGroups){
 const name=group.dataset.navGroup;
 setGroup(group,collapsedGroups.has(name)&&!group.querySelector('[aria-current]'));
 group.querySelector('.nav-group-toggle').addEventListener('click',()=>{
  const collapsed=!group.classList.contains('collapsed');
  setGroup(group,collapsed);
  if(collapsed)collapsedGroups.add(name);else collapsedGroups.delete(name);
  try{sessionStorage.setItem('central-nav-groups',JSON.stringify([...collapsedGroups]));}catch{}
 });
}
function scrollActiveNav(){
 const nav=sidebar.querySelector('nav'),active=openTool||nav.querySelector('[aria-current=page]');
 if(active){const a=active.getBoundingClientRect(),s=nav.getBoundingClientRect();if(a.bottom>s.bottom||a.top<s.top)nav.scrollTop+=a.top-s.top-12;}
}
function syncMenu(){
 const opened=mobile.matches&&shell.classList.contains('mobile-nav');
 menu.setAttribute('aria-expanded',String(mobile.matches?opened:!shell.classList.contains('compact-nav')));
 scrim.hidden=!opened;appBody.inert=opened;skipLink.inert=opened;
 if(opened){
  sidebar.setAttribute('role','dialog');
  sidebar.setAttribute('aria-modal','true');
  sidebar.setAttribute('aria-label','Workspace navigation');
  scrollActiveNav();
 }else{
  sidebar.removeAttribute('role');
  sidebar.removeAttribute('aria-modal');
  sidebar.removeAttribute('aria-label');
 }
}
function closeMobileNav(){
 shell.classList.remove('mobile-nav');syncMenu();menu.focus({preventScroll:true});
}
menu.addEventListener('click',()=>{
 shell.classList.toggle(mobile.matches?'mobile-nav':'compact-nav');
 if(!mobile.matches){try{sessionStorage.setItem('central-compact-nav',String(shell.classList.contains('compact-nav')));}catch{}}
 syncMenu();
 if(mobile.matches&&shell.classList.contains('mobile-nav'))navClose.focus({preventScroll:true});
});
navClose.addEventListener('click',closeMobileNav);scrim.addEventListener('click',closeMobileNav);
sidebar.addEventListener('keydown',event=>{
 if(event.key!=='Tab'||!mobile.matches||!shell.classList.contains('mobile-nav'))return;
 const controls=[...sidebar.querySelectorAll('a[href],button:not([disabled]),[tabindex]')].filter(el=>el.tabIndex>=0&&el.getClientRects().length&&getComputedStyle(el).visibility!=='hidden');
 if(!controls.length){event.preventDefault();return;}
 const first=controls[0],last=controls[controls.length-1];
 if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}
 else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}
});
function sidebarWillHide(target){
 return mobile.matches&&!shell.classList.contains('mobile-nav')&&sidebar.contains(target);
}
mobile.addEventListener('change',()=>{
 const returnToMenu=shell.classList.contains('mobile-nav')||sidebarWillHide(document.activeElement);
 shell.classList.remove('mobile-nav');syncMenu();
 if(returnToMenu)menu.focus({preventScroll:true});
});
syncMenu();if(!mobile.matches)scrollActiveNav();
const parentLabel=document.getElementById('workspace-parent');
const parentNav=sidebar.querySelector('a[aria-current=page]');
if(parentLabel&&parentNav){const link=document.createElement('a');link.className='breadcrumb';link.id=parentLabel.id;link.href=parentNav.getAttribute('href');link.textContent=parentLabel.textContent;link.title='Open '+parentLabel.textContent;parentLabel.replaceWith(link);}
const picker=document.querySelector('.page-intro .snapshot-picker');
if(picker)document.getElementById('snapshot-slot').append(picker);
// Integrate existing exact-context return links with the task heading. Never
// substitute browser history or infer a destination from captured data.
const taskMain=document.getElementById('main-content');
const taskIntro=taskMain.querySelector(':scope > .page-intro');
const taskTitle=taskIntro?.querySelector('h1');
if(taskTitle){
 const returns=[...taskMain.querySelectorAll(':scope > p')].map(p=>({p,a:p.querySelector(':scope > a:only-child')}))
  .find(({p,a})=>a&&/^(Return to|Back to) /i.test(a.textContent.trim())&&p.textContent.trim()===a.textContent.trim()&&a.origin===location.origin&&a.pathname.split('/')[1]===location.pathname.split('/')[1]);
 let back=returns?.a;
 if(!back&&parentLabel&&parentNav){
  back=parentNav.cloneNode(false);back.removeAttribute('data-nav');back.removeAttribute('aria-current');back.removeAttribute('title');back.removeAttribute('aria-label');back.textContent='Return to '+parentLabel.textContent;back.dataset.parentBack='';
 }
 if(returns){
  returns.p.classList.add('back-link');
  taskIntro.before(returns.p);
 }else if(back){
  const label=back.textContent.trim();
  back.className='task-back';back.setAttribute('aria-label',label);back.title=label;
  back.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 19-7-7 7-7M5 12h14"/></svg>';
  const heading=document.createElement('div');heading.className='task-heading';taskTitle.before(heading);heading.append(back,taskTitle);
 }
}
for(const menu of document.querySelectorAll('[data-saved-view-menu]')){
 menu.addEventListener('keydown',event=>{if(event.key==='Escape'&&menu.open&&!isTextComposition(event)){event.preventDefault();menu.open=false;menu.querySelector('summary').focus();}});
 document.addEventListener('pointerdown',event=>{if(menu.open&&!menu.contains(event.target))menu.open=false;});
 menu.querySelector('.saved-view-panel').addEventListener('focusin',event=>{
  if(!matchMedia('screen and (max-height:560px)').matches)return;
  const target=event.target;
  // Some engines scroll an in-flow native focus target only partly into view.
  requestAnimationFrame(()=>{
   if(menu.open&&document.activeElement===target)target.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
  });
 });
}
const palette=document.getElementById('workspace-palette');
const query=document.getElementById('command-query');
const results=document.getElementById('command-results');
const commandButton=document.getElementById('workspace-command');
const extraCommands=document.getElementById('workspace-tool-commands');
const pages=[...document.querySelectorAll('.sidebar a[data-nav]'),...(extraCommands?extraCommands.content.querySelectorAll('a[data-nav]'):[])];
let selected=0, matching=[], paletteOpener=null;
let compositionEscapePending=false;
function highlight(){
 matching.forEach((link,index)=>link.classList.toggle('selected',index===selected));
 const active=matching[selected];
 const status=document.getElementById('command-selection-status');
 status.textContent=active?(selected+1)+' of '+matching.length+': '+(active.querySelector('.command-label')?.textContent||active.textContent.trim()):'No matching tools.';
 if(active)active.scrollIntoView({block:'nearest'});
}
function renderCommands(){
 const terms=query.value.trim().toLowerCase().split(/\s+/);
 matching=pages.filter(a=>terms.every(term=>[a.dataset.nav,a.dataset.commandDescription,a.dataset.commandSearch].join(' ').toLowerCase().includes(term))).map(a=>{
  const item=a.cloneNode(true);
  item.removeAttribute('aria-current');
  item.removeAttribute('data-nav');
  item.className='command-result';item.dataset.commandKind='tool';
  const label=item.querySelector('.nav-label');
  if(label){const stack=document.createElement('span');stack.className='command-text';label.className='command-label';stack.append(label);const description=document.createElement('small');description.textContent=a.dataset.commandDescription||'';stack.append(description);item.append(stack);}
  if(a.dataset.commandGroup){const group=document.createElement('small');group.className='command-group';group.textContent=a.dataset.commandGroup;if(a.dataset.jacket){const swatch=document.createElement('span');swatch.className='jacket';swatch.setAttribute('aria-hidden','true');group.prepend(swatch);}item.append(group);}
  return item;
 });
 const searchText=query.value.trim();
 const snapshotActions=[];
 if(searchText&&searchText.length<=200){
  for(const [name,label,description] of [
   ['Find devices and profiles','Search captured objects','Find matching names, identities and scopes in the selected snapshot.'],
   ['Find a setting','Search configuration fields','Find matching captured paths and values in the selected snapshot.']
  ]){
   const source=pages.find(a=>a.dataset.nav===name);
   if(!source)continue;
   const href=source.getAttribute('href');
   const at=href.indexOf('?');
   if(at<0)continue;
   const params=new URLSearchParams(href.slice(at+1));
   if(!params.get('snapshot'))continue;
   params.set('q',searchText);
   const item=document.createElement('a');
   item.className='command-result snapshot-command';item.dataset.commandKind='snapshot';
   item.setAttribute('href',href.slice(0,at)+'?'+params.toString());
   const glyph=source.querySelector('.ui-icon');if(glyph)item.append(glyph.cloneNode(true));
   const stack=document.createElement('span');stack.className='command-text';
   const title=document.createElement('span');title.className='command-label';title.textContent=label;
   const detail=document.createElement('small');detail.textContent=description;
   stack.append(title,detail);item.append(stack);
   const type=document.createElement('small');type.className='command-group';type.textContent='Snapshot search';item.append(type);
   snapshotActions.push(item);
  }
 }
 const items=[...matching];
 if(snapshotActions.length){
  const divider=document.createElement('div');divider.className='command-section-label';divider.textContent='Search the selected snapshot';
  items.push(divider,...snapshotActions);
 }
 matching.push(...snapshotActions);
 results.replaceChildren(...items);selected=0;
 document.getElementById('command-empty').hidden=matching.length>0;
 highlight();
}
function openPalette(){
 if(palette.open||shell.classList.contains('mobile-nav')||document.querySelector('.inspector[open]'))return;
 paletteOpener=document.activeElement;query.value='';palette.showModal();query.focus();renderCommands();
}
function isTextComposition(event){
 // Safari can end composition before delivering the confirming keydown.
 return event.isComposing||event.keyCode===229;
}
commandButton.addEventListener('click',openPalette);
query.addEventListener('input',renderCommands);
query.addEventListener('keydown',event=>{
 const composing=isTextComposition(event);
 compositionEscapePending=composing&&event.key==='Escape';
 if(composing)return;
 if(event.key==='Escape'){event.preventDefault();event.stopPropagation();palette.close();return;}
 if(event.key==='ArrowDown'||event.key==='ArrowUp'){
  event.preventDefault();if(matching.length){selected=(selected+(event.key==='ArrowDown'?1:-1)+matching.length)%matching.length;highlight();}
 }else if(event.key==='Enter'&&matching[selected]){
  event.preventDefault();matching[selected].click();
 }
});
document.addEventListener('keydown',event=>{
 if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){
  if(shell.classList.contains('mobile-nav')||document.querySelector('.inspector[open]'))return;
  event.preventDefault();if(palette.open)palette.close();else openPalette();
 }else if(event.key==='Escape'&&!palette.open&&shell.classList.contains('mobile-nav')){
  event.preventDefault();closeMobileNav();
 }
});
query.addEventListener('blur',()=>{compositionEscapePending=false;});
palette.addEventListener('cancel',event=>{
 // WebKit can request native dialog dismissal separately from keydown.
 // Leave the input method's key untouched; block only that dismissal.
 if(compositionEscapePending)event.preventDefault();
 compositionEscapePending=false;
});
palette.addEventListener('click',event=>{if(event.target===palette)palette.close();});
palette.addEventListener('close',()=>{
 if(palette.open||!paletteOpener?.isConnected)return;
 const target=sidebarWillHide(paletteOpener)?menu:paletteOpener;
 target.focus({preventScroll:true});
});
for(const launcher of document.querySelectorAll('[data-tool-launcher]')){
 const input=launcher.querySelector('[data-tool-filter]'), groups=[...launcher.querySelectorAll('[data-tool-category]')];
 const status=launcher.querySelector('[data-tool-status]');
 let searching=false, announcedSearch=false, previousOpen=new Map();
 function filterTools(announce=true){
  const terms=input.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
  if(terms.length&&!searching)previousOpen=new Map(groups.map(g=>[g,g.open]));
  let count=0;
  for(const group of groups){
   const cards=[...group.querySelectorAll('[data-tool-search]')];let matches=0;
   for(const card of cards){card.hidden=!terms.every(term=>card.dataset.toolSearch.toLowerCase().includes(term));if(!card.hidden)matches++;}
   group.hidden=matches===0;
   if(terms.length)group.open=matches>0;
   else if(searching)group.open=previousOpen.get(group)===true;
   group.querySelector('[data-tool-group-count]').textContent=matches+' tool'+(matches===1?'':'s');
   count+=matches;
  }
  searching=terms.length>0;
  launcher.querySelector('[data-tool-empty]').hidden=count!==0;
  if(announce){
   const message=searching?(count?count+' matching tool'+(count===1?'':'s')+'.':'No matching tools.')
    :announcedSearch?'Tool filter cleared.':'';
   if(message&&status.textContent!==message)status.textContent=message;
   announcedSearch=searching;
  }
 }
 input.addEventListener('input',event=>filterTools(!isTextComposition(event)));
 input.addEventListener('compositionend',()=>filterTools());
 input.addEventListener('keydown',event=>{
  if(event.key!=='Escape'||isTextComposition(event)||!input.value)return;
  event.preventDefault();
  event.stopPropagation();
  input.value='';
  filterTools();
 });
}

function updateThemeLabel(){
 const dark=getComputedStyle(document.documentElement).colorScheme==='dark';
 theme.title=dark?'Switch to light mode':'Switch to dark mode';
 theme.setAttribute('aria-label',theme.title);
 theme.dataset.mode=dark?'dark':'light';
 theme.setAttribute('aria-pressed',String(dark));
}
theme.addEventListener('click',()=>{
 const dark=getComputedStyle(document.documentElement).colorScheme==='dark';
 document.documentElement.dataset.theme=dark?'light':'dark';
 try{sessionStorage.setItem('central-theme',document.documentElement.dataset.theme);}catch{}
 updateThemeLabel();
});
try{const saved=sessionStorage.getItem('central-theme');if(saved==='dark'||saved==='light')shell.dataset.theme=saved;}catch{}
updateThemeLabel();
// A snapshot switch changes the evidence context. Use the form's explicit
// Open action instead of leaving the page as a keyboard user browses options.
for(const picker of document.querySelectorAll('.auto-select')){
 picker.querySelector('select').addEventListener('change',()=>picker.requestSubmit());
}
// Pickers that depend on an earlier choice reload with the captured names for
// that choice. Focus returns to the control that was changed.
const refreshFocus='central-refresh-focus';
for(const form of document.querySelectorAll('form[data-refresh-on]')){
 const triggers=form.dataset.refreshOn.split(' ');
 form.addEventListener('change',event=>{
  if(!triggers.includes(event.target.name))return;
  try{sessionStorage.setItem(refreshFocus,event.target.name);}catch{}
  const operation=document.createElement('input');
  operation.type='hidden';operation.name='operation';operation.value='context';
  form.append(operation);form.submit();operation.remove();
 });
}
for(const form of document.querySelectorAll('[data-scope-filters]')){
 const options=JSON.parse(form.dataset.scopeFilters);
 const persona=form.elements.namedItem('persona');
 persona.addEventListener('change',()=>{
  const fields=options[persona.value];
  if(!fields)return;
  for(const [name,choices] of Object.entries(fields)){
   const select=form.elements.namedItem(name);
   const previous=select.value;
   select.replaceChildren(...choices.map(([value,label])=>new Option(label,value)));
   if(choices.some(([value])=>String(value)===previous))select.value=previous;
  }
 });
}
function initGrid(grid){
 const rows=Array.from(grid.querySelectorAll(':scope > .table-scroll > table > tbody > tr'));
 const tbody=grid.querySelector(':scope > .table-scroll > table > tbody');
 const orderVisiblePage=grid.hasAttribute('data-order-visible-page');
 const scroll=grid.querySelector(':scope > .table-scroll');
 const paging=grid.querySelector(':scope > .paging');
 const search=grid.querySelector(':scope > .table-toolbar [data-table-search]');
 const clear=grid.querySelector(':scope > .table-toolbar [data-clear-table-search]');
 const count=grid.querySelector(':scope > .table-toolbar [data-table-count]');
 const prev=paging.querySelector('[data-prev]'),next=paging.querySelector('[data-next]');
 const pageLabel=paging.querySelector('[data-page]'),empty=grid.querySelector(':scope > [data-table-empty]');
 const sizeControl=grid.querySelector(':scope > .table-toolbar [data-page-size]');
 const exportButton=grid.querySelector(':scope > .table-toolbar [data-export-csv]');
 // Keep only search text on this history entry; never retain selected rows,
 // plans, credentials, or state from a different snapshot or inspector.
 const worklists=[...document.querySelectorAll('main [data-paginated]')].filter(el=>!el.closest('dialog,template'));
 const worklistIndex=worklists.indexOf(grid);
 const searchKey=worklistIndex<0?null:JSON.stringify([worklistIndex,[...grid.querySelectorAll(':scope > .table-scroll > table > thead th')].map(el=>el.textContent.trim())]);
 // Findings can be replaced at the same filename. Scope remembered filters
 // to the existing snapshot identity; unbound worklists keep URL-only behavior.
 const binding=grid.closest('[data-snapshot-binding]')?.dataset.snapshotBinding;
 const sameSearchContext=entry=>entry?.url===location.href&&entry.binding===binding;
 if(search&&searchKey!==null){
  const saved=window.history.state?.centralWorklistSearch;
  if(sameSearchContext(saved)&&typeof saved.terms?.[searchKey]==='string')search.value=saved.terms[searchKey];
 }
 function rememberSearch(){
  if(!search||searchKey===null)return;
  try{
   const state=window.history.state||{}, previous=state.centralWorklistSearch;
   const terms=sameSearchContext(previous)?{...previous.terms}:{};
   if(search.value&&search.value.length<=512)terms[searchKey]=search.value;else delete terms[searchKey];
   window.history.replaceState({...state,centralWorklistSearch:{url:location.href,binding,terms}},'');
  }catch{}
 }
 const columnLabels=[...grid.querySelectorAll(':scope > .table-scroll > table > thead th')].map(el=>el.textContent.trim()).filter(Boolean);
 const sectionHeading=grid.closest('section')?.querySelector('h2,h3')?.textContent.trim();
 const regionLabel=[sectionHeading,columnLabels.slice(0,3).join(', ')].filter(Boolean).join(': ')||'Records';
 function syncScrollRegion(){
  const style=getComputedStyle(scroll);
  const canScroll=(axis,overflow)=>['auto','scroll'].includes(overflow)&&axis>1;
  const scrollable=scroll.clientWidth>0&&scroll.clientHeight>0&&(canScroll(scroll.scrollWidth-scroll.clientWidth,style.overflowX)||canScroll(scroll.scrollHeight-scroll.clientHeight,style.overflowY));
  if(scrollable){
   scroll.setAttribute('tabindex','0');scroll.setAttribute('role','region');scroll.setAttribute('aria-label',regionLabel);
  }else{
   scroll.removeAttribute('tabindex');scroll.removeAttribute('role');scroll.removeAttribute('aria-label');
  }
 }
 grid.addEventListener('workspace-grid-resize',syncScrollRegion);
 const headers=Array.from(grid.querySelectorAll(':scope > .table-scroll > table > thead [data-sort-column]'));
 const indexed=rows.map((row,index)=>{
  const cells=Array.from(row.cells,recordText);
  // Standard rows contain only cells. Reuse cell text without re-walking
  // their templates; preserve inter-cell text in unusual rows.
  const search=(row.childNodes.length===cells.length?cells.join(''):recordText(row)).toLowerCase();
  return {row,index,search,values:cells.map(text=>text.trim())};
 });
 const viewControl=grid.querySelector(':scope > .table-toolbar [data-table-view]');
 if(viewControl){
  const compact=viewControl.querySelector('[data-compact-table]');
  const options=viewControl.querySelector('[data-column-options]');
  const optional=[];
  const defaultHidden=new Set((grid.dataset.defaultHidden||'').split(',').filter(Boolean).map(Number));
  const fixed=new Set(['action','actions','review','evidence','select']);
  function visibility(column,show){
   const heading=headers.find(button=>Number(button.dataset.sortColumn)===column);
   if(heading)heading.closest('th').hidden=!show;
   for(const row of rows)if(row.cells[column])row.cells[column].hidden=!show;
   syncScrollRegion();
  }
  // Match table() eligibility: count all columns, including an unnamed action column.
  if(grid.querySelectorAll(':scope > .table-scroll > table > thead th').length>=4){
   for(const button of headers){
    const column=Number(button.dataset.sortColumn),label=button.textContent.trim();
    if(column===0||fixed.has(label.toLowerCase()))continue;
    const field=document.createElement('label'),check=document.createElement('input');
    check.type='checkbox';check.checked=!defaultHidden.has(column);check.dataset.columnVisibility=String(column);
    field.append(check,document.createTextNode(label));
    options.append(field);optional.push(check);
    if(!check.checked)visibility(column,false);
    check.addEventListener('change',()=>visibility(column,check.checked));
   }
  }
  compact.addEventListener('change',()=>{grid.classList.toggle('compact-table',compact.checked);syncScrollRegion();});
  viewControl.querySelector('[data-reset-table-view]').addEventListener('click',()=>{
   compact.checked=false;grid.classList.remove('compact-table');
   for(const check of optional){
    const column=Number(check.dataset.columnVisibility);
    check.checked=!defaultHidden.has(column);visibility(column,check.checked);
   }
  });
  viewControl.hidden=false;
  viewControl.addEventListener('keydown',event=>{if(event.key==='Escape'&&viewControl.open){event.stopPropagation();event.preventDefault();viewControl.open=false;viewControl.querySelector('summary').focus();}});
  viewControl.addEventListener('focusout',event=>{if(event.relatedTarget&&!viewControl.contains(event.relatedTarget))viewControl.open=false;});
 }
 const collator=new Intl.Collator(undefined,{numeric:true,sensitivity:'base'});
 let page=0,size=30,ordered=indexed,filtered=indexed,sortColumn=-1,direction=1;
 let lastTerms=null,lastVisible=new Set(rows.filter(row=>!row.hidden));
 function update(reset=false,reorder=false){
  if(reset)page=0;
  const terms=(search?.value||'').toLowerCase().trim().split(/\s+/).filter(Boolean);
  const termKey=terms.join(' ');
  if(reorder||termKey!==lastTerms){
   filtered=terms.length?ordered.filter(record=>terms.every(term=>record.search.includes(term))):ordered;
   lastTerms=termKey;
  }
  if(exportButton)exportButton.disabled=filtered.length===0;
  if(clear)clear.hidden=!search.value;
  grid.toggleAttribute('data-filter-empty',filtered.length===0&&rows.length>0);
  const pages=Math.max(1,Math.ceil(filtered.length/size));page=Math.min(page,pages-1);
  const visible=new Set(filtered.slice(page*size,(page+1)*size).map(record=>record.row));
  grid.toggleAttribute('data-long-grid',visible.size>15);
  scroll.scrollTop=0;
  // Change only rows entering or leaving the displayed page. Preserve DOM
  // nodes (including checkbox selections and inspector templates).
  for(const row of lastVisible)if(!visible.has(row))row.hidden=true;
  for(const row of visible)if(!lastVisible.has(row))row.hidden=false;
  if(orderVisiblePage){
   // The full index drives filtering, pagination and CSV. Only move out-of-order
   // rows on the displayed page. Hidden nodes retain their controls and state.
   let following=null;
   for(const row of Array.from(visible).reverse()){
    if(following&&!(row.compareDocumentPosition(following)&Node.DOCUMENT_POSITION_FOLLOWING))tbody.insertBefore(row,following);
    following=row;
   }
  }
  lastVisible=visible;
  count.textContent=search&&terms.length?filtered.length.toLocaleString()+' of '+rows.length.toLocaleString()+' records':rows.length.toLocaleString()+(grid.hasAttribute('data-batch-grid')?(rows.length===1?' loaded record':' loaded records'):(rows.length===1?' record':' records'));pageLabel.textContent='Page '+(page+1)+' / '+pages;
  sizeControl.closest('label').hidden=filtered.length<=30;
  if(paging)paging.hidden=pages<=1;
  prev.disabled=page===0;next.disabled=page+1>=pages;empty.hidden=filtered.length!==0;
   syncScrollRegion();
 }
 function applySort(){
  if(!orderVisiblePage){
   const fragment=document.createDocumentFragment();
   for(const record of ordered)fragment.append(record.row);
   tbody.append(fragment);
  }
  update(true,true);
 }
 function sortBy(column,requestedDirection){
  if(requestedDirection!==undefined){sortColumn=column;direction=requestedDirection;}
  else if(sortColumn===column)direction=-direction;else{sortColumn=column;direction=1;}
  for(const header of headers)header.closest('th').removeAttribute('aria-sort');
  headers.find(header=>Number(header.dataset.sortColumn)===column)?.closest('th').setAttribute('aria-sort',direction===1?'ascending':'descending');
  ordered=indexed.slice().sort((a,b)=>{
   const left=a.values[column]||'',right=b.values[column]||'';
   if(!left||!right)return left? -1:right?1:a.index-b.index;
   return direction*collator.compare(left,right)||a.index-b.index;
  });
  applySort();
  if(mobileSort)mobileSort.value=column+':'+direction;
 }
 for(const button of headers)button.addEventListener('click',()=>sortBy(Number(button.dataset.sortColumn)));
 let mobileSort=null;
 // Mobile headers are visually clipped: retain a sort control whenever two rows can change order.
 if(grid.hasAttribute('data-mobile-records')&&rows.length>1&&headers.length){
  const field=document.createElement('label');
  field.className='mobile-record-sort';
  field.textContent='Sort';
  mobileSort=document.createElement('select');
  mobileSort.setAttribute('aria-label','Sort records');
  mobileSort.append(new Option('Original order',''));
  for(const button of headers){
   const column=button.dataset.sortColumn,label=button.textContent.trim();
   mobileSort.append(new Option(label+' (ascending)',column+':1'),new Option(label+' (descending)',column+':-1'));
  }
  mobileSort.addEventListener('change',()=>{
   if(!mobileSort.value){
    sortColumn=-1;direction=1;ordered=indexed;
    for(const header of headers)header.closest('th').removeAttribute('aria-sort');
    applySort();return;
   }
   const [column,dir]=mobileSort.value.split(':').map(Number);
   sortBy(column,dir);
  });
  field.append(mobileSort);grid.querySelector(':scope > .table-toolbar').append(field);
 }
 exportButton?.addEventListener('click',()=>{
  const columns=headers.map(button=>({index:Number(button.dataset.sortColumn),label:button.textContent.trim()}));
  function csvCell(value){
   let text=String(value??'');
   // Spreadsheet programs may execute captured configuration as a formula.
   // Prefix formula-like and leading control characters as literal text.
   if(/^[\s\u0000-\u001f]*[=+\-@]/.test(text)||/^[\t\r\n]/.test(text))text="'"+text;
   return '"'+text.replaceAll('"','""')+'"';
  }
  const records=[columns.map(c=>c.label),...filtered.map(record=>columns.map(c=>record.values[c.index]??''))];
  const content='\uFEFF'+records.map(row=>row.map(csvCell).join(',')).join('\r\n');
  const link=document.createElement('a');
  const objectUrl=URL.createObjectURL(new Blob([content],{type:'text/csv;charset=utf-8'}));
  // Use task and schema labels only, not captured row values, search text or snapshot names.
  const slug=value=>String(value||'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'').slice(0,48).replace(/-+$/,'');
  const route=(/^https?:$/.test(location.protocol)&&slug(location.pathname.split('/').filter(Boolean).pop()))||'worklist';
  const params=new URLSearchParams(location.search);
  const mode=slug(params.get('mode')||params.get('workflow'));
  const schema=slug(columnLabels.slice(0,3).join(' '));
  const scope=grid.hasAttribute('data-batch-grid')?'batch':'filtered';
  const ordinal=worklistIndex>=0&&worklists.length>1?String(worklistIndex+1):'';
  link.href=objectUrl;link.download=['central',route,mode,schema,ordinal,scope].filter(Boolean).join('-')+'.csv';link.click();
  setTimeout(()=>URL.revokeObjectURL(objectUrl),1000);
 });
 sizeControl.addEventListener('change',()=>{size=Number(sizeControl.value);update(true);});
 function clearSearch(){search.value='';rememberSearch();update(true);search.focus();}
 if(search&&clear){
  search.addEventListener('input',()=>{rememberSearch();update(true);});clear.addEventListener('click',clearSearch);
  search.addEventListener('keydown',event=>{if(event.key==='Escape'&&!isTextComposition(event)&&search.value){event.preventDefault();event.stopPropagation();clearSearch();}});
 }
 function turnPage(button,step){
  const wasFocused=document.activeElement===button;
  page+=step;update();
  // Only restore focus if this action became disabled at the endpoint.
  // Leave focus on a non-action so a repeated Enter cannot reverse direction.
  if(wasFocused&&button.disabled)pageLabel.focus();
 }
 prev.addEventListener('click',()=>turnPage(prev,-1));
 next.addEventListener('click',()=>turnPage(next,1));update();
}
// Preserve the original table DOM for sorting, search, CSV and exact inspectors.
 // Genuine nested/matrix tables retain horizontal scrolling.
let recordGridNumber=0;
for(const grid of document.querySelectorAll('main [data-record-worklist]')){
 const table=grid.querySelector(':scope > .table-scroll > table');
 if(!table||table.querySelector('td table'))continue;
 const columns=[...table.querySelectorAll(':scope > thead > tr > th')];
 const rows=[...table.querySelectorAll(':scope > tbody > tr')];
 if(columns.length<(table.classList.contains('assignment-matrix')?2:3)||rows.some(row=>row.cells.length!==columns.length||[...row.cells].some(cell=>cell.colSpan!==1)))continue;
 const labels=columns.map(cell=>cell.textContent.trim());
 const primary=labels.findIndex(label=>label&&label.toLowerCase()!=='select');
 if(primary<0)continue;
 grid.setAttribute('data-mobile-records','');
 table.setAttribute('role','table');
 const heading=grid.closest('section')?.querySelector('h2,h3')?.textContent.trim();
 table.setAttribute('aria-label',heading||labels.filter(Boolean).slice(0,3).join(', ')||'Records');
 const prefix='workspace-record-'+(++recordGridNumber)+'-';
 columns.forEach((column,index)=>{
  column.id=prefix+index;
  if(!labels[index])column.setAttribute('aria-label','Actions');
 });
 table.tHead?.setAttribute('role','rowgroup');
 for(const body of table.tBodies)body.setAttribute('role','rowgroup');
 for(const row of table.rows){
  row.setAttribute('role','row');
  for(const cell of row.cells){
   cell.setAttribute('role',cell.tagName==='TH'?'columnheader':'cell');
   if(cell.tagName!=='TD')continue;
   const index=cell.cellIndex,label=labels[index];
   cell.setAttribute('headers',columns[index].id);
   if(index===primary)cell.dataset.recordPrimary='';
   else if(index===0&&(!label||label.toLowerCase()==='select'))cell.dataset.recordSelect='';
   else if(!table.classList.contains('assignment-matrix')&&index===labels.length-1&&(!label||/^(action|actions|review|evidence)$/i.test(label)))cell.dataset.recordAction='';
   else if(label){
    cell.dataset.recordLabel=label;
    const caption=document.createElement('span');
    caption.className='record-label';caption.setAttribute('aria-hidden','true');
    // Keep visual labels out of textContent, which drives sorting/search/CSV.
    caption.dataset.label=label;cell.prepend(caption);
   }
  }
 }
}
for(const grid of document.querySelectorAll('[data-paginated]'))initGrid(grid);
function syncStaticMatrixRegions(){
 for(const table of document.querySelectorAll('table.assignment-matrix')){
  const scroll=table.closest('.table-scroll');
  if(!scroll)continue;
  const scrollable=scroll.clientWidth>0&&scroll.clientHeight>0&&scroll.scrollWidth-scroll.clientWidth>1&&['auto','scroll'].includes(getComputedStyle(scroll).overflowX);
  if(scrollable){
   scroll.setAttribute('tabindex','0');scroll.setAttribute('role','region');scroll.setAttribute('aria-label','Profile by device evidence matrix');
  }else{
   scroll.removeAttribute('tabindex');scroll.removeAttribute('role');scroll.removeAttribute('aria-label');
  }
 }
}
const recordMedia=matchMedia('screen and (max-width:820px)');
function syncRecordHeaderFocus(){
 for(const button of document.querySelectorAll('main [data-mobile-records] > .table-scroll > table > thead button')){
  if(recordMedia.matches)button.tabIndex=-1;
  else button.removeAttribute('tabindex');
 }
}
syncRecordHeaderFocus();
recordMedia.addEventListener('change',syncRecordHeaderFocus);
function syncWorklistRegions(){
 for(const grid of document.querySelectorAll('[data-paginated]'))grid.dispatchEvent(new Event('workspace-grid-resize'));
 syncStaticMatrixRegions();
}
syncStaticMatrixRegions();
window.addEventListener('resize',syncWorklistRegions);
// Keep real native select controls (including their keyboard and touch pickers).
// Mirror only values that cannot fit their control, at any viewport width.
const selectValueQuery='main .filter-bar label > select, main .scenario-form label > select, main .collection-nav label > select, main .audit-editor label > select, #workspace-inspector-body .filter-bar label > select';
const selectMeasure=document.createElement('canvas').getContext('2d');
const selectWidths=new WeakMap();
const selectResize=typeof ResizeObserver==='function'?new ResizeObserver(entries=>{
 const updates=[];
 for(const entry of entries){
  const wrapper=entry.target,width=wrapper.clientWidth;
  if(selectWidths.get(wrapper)===width)continue;
  selectWidths.set(wrapper,width);
  const select=wrapper.querySelector(':scope > select');
  if(select)updates.push(select);
 }
 // The wrapped label can change the observed wrapper's height. Do not write
 // layout during ResizeObserver delivery (WebKit reports an observer loop).
 if(updates.length)requestAnimationFrame(()=>{
  for(const select of updates)if(select.isConnected)syncSelectValue(select);
 });
}):null;
function syncSelectValue(select){
 const wrapper=select.parentElement;
 if(!wrapper?.classList.contains('select-value-shell'))return;
 const display=wrapper.querySelector('.select-value-display');
 const value=select.selectedOptions[0]?.label||'';
 const style=getComputedStyle(select);
 if(!wrapper.clientWidth||!selectMeasure){
  wrapper.removeAttribute('data-wrapped-value');return;
 }
 selectMeasure.font=style.fontWeight+' '+style.fontSize+' '+style.fontFamily;
 const available=wrapper.clientWidth-parseFloat(style.paddingLeft||0)-Math.max(28,parseFloat(style.paddingRight||0))-4;
 const wrap=selectMeasure.measureText(value).width>Math.max(0,available);
 display.textContent=value;
 display.style.fontFamily=style.fontFamily;
 display.style.fontSize=style.fontSize;
 display.style.fontWeight=style.fontWeight;
 wrapper.toggleAttribute('data-wrapped-value',wrap);
}
const chevronSvg='<svg class="ui-icon select-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
function decorateSelect(select){
 if(select.multiple||select.size>1||select.closest('.select-wrap')||select.parentElement?.classList.contains('select-value-shell'))return;
 const wrap=document.createElement('span');wrap.className='select-wrap';
 select.before(wrap);wrap.append(select);wrap.insertAdjacentHTML('beforeend',chevronSvg);
}
function decorateSelectShell(shell){
 if(!shell.querySelector(':scope > .select-chevron'))shell.insertAdjacentHTML('beforeend',chevronSvg);
}
function decorateAllSelects(){
 for(const select of document.querySelectorAll('select'))decorateSelect(select);
 for(const shell of document.querySelectorAll('.select-value-shell'))decorateSelectShell(shell);
}
function initReadableSelects(){
 for(const select of document.querySelectorAll(selectValueQuery)){
  if(select.multiple||select.size>1)continue;
  const wrapper=document.createElement('span');wrapper.className='select-value-shell';
  const display=document.createElement('span');display.className='select-value-display';display.setAttribute('aria-hidden','true');
  select.before(wrapper);wrapper.append(select,display);decorateSelectShell(wrapper);
  selectResize?.observe(wrapper);
  select.addEventListener('change',()=>syncSelectValue(select));
  new MutationObserver(()=>syncSelectValue(select)).observe(select,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['selected','label']});
 }
 for(const select of document.querySelectorAll('.select-value-shell > select'))syncSelectValue(select);
}
initReadableSelects();
document.fonts?.ready.then(initReadableSelects);
window.addEventListener('resize',initReadableSelects);
window.addEventListener('pageshow',initReadableSelects);
document.addEventListener('workspace-inspector-loaded',initReadableSelects);
document.addEventListener('workspace-controls-added',initReadableSelects);
document.addEventListener('reset',()=>requestAnimationFrame(initReadableSelects));
document.addEventListener('toggle',event=>{if(event.target instanceof HTMLDetailsElement)initReadableSelects();},true);
document.addEventListener('workspace-inspector-loaded',syncWorklistRegions);
document.addEventListener('toggle',event=>{
 if(event.target instanceof HTMLDetailsElement)for(const grid of event.target.querySelectorAll('[data-paginated]'))grid.dispatchEvent(new Event('workspace-grid-resize'));
},true);
for(const list of document.querySelectorAll('[data-choice-list]')){
 const search=list.querySelector('[data-choice-search]'),selected=list.querySelector('[data-choice-selected]');
 if(!search||!selected)continue;
 const groups=[...list.querySelectorAll('[data-choice-group]')];
 const entries=groups.map(group=>({group,rows:[...group.querySelectorAll('[data-choice-row]')].map(row=>({
  row,check:row.querySelector('input'),text:(group.querySelector('h3').textContent+' '+row.textContent+' '+row.querySelector('input').getAttribute('aria-label')).toLowerCase()
 }))}));
 function update(){
  const terms=search.value.toLowerCase().trim().split(/\s+/).filter(Boolean);let count=0;
  for(const {group,rows} of entries){
   let shown=0;
   for(const {row,check,text} of rows){row.hidden=!(terms.every(term=>text.includes(term))&&(!selected.checked||check.checked));if(!row.hidden)shown++;}
   group.hidden=!shown;count+=shown;
  }
  list.querySelector('[data-choice-empty]').hidden=!!count;
 }
 search.addEventListener('input',update);selected.addEventListener('change',update);
 list.addEventListener('change',update);
 // Selection state can also be changed by the exact-ID fields or a device
 // function reset outside this picker. A form-level listener runs afterwards.
 list.closest('form')?.addEventListener('input',update);
 list.closest('form')?.addEventListener('change',update);
 update();
}
const main=document.getElementById('main-content');
for(const form of document.querySelectorAll('[data-placement-form]')){
 const results=main.querySelector('[data-placement-results]');
 if(!results)continue;
 function selection(){
  const data=new FormData(form);
  const normalize=(name,parse)=>{try{return JSON.stringify(parse(data.get(name)||''));}catch{return String(data.get(name)||'');}};
  return JSON.stringify([data.get('persona'),data.get('module'),data.get('identity'),
   normalize('profiles',value=>JSON.parse(value||'[]').map(row=>JSON.stringify(row)).sort()),
   normalize('scope_ids',value=>value.split(',').map(x=>x.trim()).filter(Boolean).sort())]);
 }
 const original=selection(),notice=document.createElement('p');
 notice.className='placement-feedback';notice.setAttribute('role','status');notice.hidden=true;
 notice.textContent='Selection changed. Review the current selection to show updated evidence.';
 (form.closest('[data-placement-editor]')||form).after(notice);
 function update(){
  const changed=selection()!==original;
  if(results.hidden===changed)return;
  results.hidden=changed;notice.hidden=!changed;initSectionIndex();
 }
 form.addEventListener('input',update);form.addEventListener('change',update);
}
function revealPageAnchor(){
 if(!main.querySelector('[data-page-section-nav], [data-no-section-index]')||!location.hash)return;
 let id;
 try{id=decodeURIComponent(location.hash.slice(1));}catch{return;}
 const target=document.getElementById(id);
 if(!target||!main.contains(target))return;
 let changed=false;
 for(let parent=target;parent&&parent!==main;parent=parent.parentElement){
  if(parent.tagName==='DETAILS'&&!parent.open){parent.open=true;changed=true;}
 }
 if(changed)target.scrollIntoView({block:'start',behavior:'instant'});
}
window.addEventListener('hashchange',revealPageAnchor);
revealPageAnchor();
document.addEventListener('click',event=>{
 const guide=event.target.closest('[data-open-guide]');
 if(guide){
  const row=guide.closest('tr.override-summary');
  const detail=row&&row.nextElementSibling;
  if(detail&&detail.classList.contains('override-detail')){
   detail.hidden=false;
   detail.scrollIntoView({block:'nearest',behavior:'instant'});
  }
  return;
 }
 const row=event.target.closest('tr.override-summary');
 if(!row||event.target.closest('button,a'))return;
 const detail=row.nextElementSibling;
 if(detail&&detail.classList.contains('override-detail'))detail.hidden=!detail.hidden;
});
const pageIntro=main.querySelector('.page-intro');
const pageNotes=main.querySelector('.data-notes');
if(pageIntro&&pageNotes){
 const summary=pageNotes.querySelector('summary');
 if(summary)summary.textContent='Notes';
 let actions=pageIntro.querySelector('.page-intro-actions');
 if(!actions){actions=document.createElement('div');actions.className='page-intro-actions';pageIntro.append(actions);}
 const views=pageIntro.querySelector('[data-saved-view-menu]');
 if(views)actions.append(views);
 actions.append(pageNotes);
}
decorateAllSelects();
document.addEventListener('workspace-controls-added',decorateAllSelects);
document.addEventListener('workspace-inspector-loaded',decorateAllSelects);
if(location.protocol==='http:'||location.protocol==='https:'){
 for(const link of document.querySelectorAll('.workspace-tabs a')){
  const target=new URL(link.href, location.href);
  const here=new URL(location.href);
  const samePath=target.pathname===here.pathname;
  const mode=(target.searchParams.get('mode')||'')===(here.searchParams.get('mode')||'');
  if(samePath&&mode)link.setAttribute('aria-current','page');
 }
}
for(const form of document.querySelectorAll('form.compact-toolbar')){
 form.addEventListener('change',event=>{
  if(event.target.matches('select')&&event.target.name!=='persona')form.requestSubmit();
 });
}
function initSectionIndex(){
 if(main.querySelector('.overview-findings'))return;
 if(main.querySelector('[data-page-section-nav], [data-no-section-index]'))return;
 const previous=main.querySelector(':scope > .section-index');
 const wasOpen=previous?previous.open:false;
 if(previous)previous.remove();
 const sections=[...main.querySelectorAll(':scope > section, :scope > div > section')].filter(section=>!section.closest('[hidden]')&&section.getClientRects().length);
 const entries=sections.map(section=>({section,heading:[...section.querySelectorAll('h2')].find(h=>h.closest('section')===section)})).filter(item=>item.heading&&item.heading.textContent.trim());
 if(entries.length<3)return;
 const index=document.createElement('details');index.className='section-index';index.open=wasOpen;
 const summary=document.createElement('summary');summary.textContent='Jump to section ('+entries.length+')';
 const links=document.createElement('nav');links.className='section-index-links';links.setAttribute('aria-label','Page sections');
 const jump=(item,button)=>{
  for(const other of links.querySelectorAll('[aria-current]'))other.removeAttribute('aria-current');
  button.setAttribute('aria-current','location');
  item.section.dataset.sectionAnchor='true';
  item.heading.tabIndex=-1;item.heading.focus({preventScroll:true});
  item.section.scrollIntoView({block:'start',behavior:'instant'});
 };
 for(const item of entries){
  const button=document.createElement('button');button.type='button';button.textContent=item.heading.textContent.trim();
  button.addEventListener('click',()=>jump(item,button));links.append(button);
 }
 const top=document.createElement('button');top.type='button';top.textContent='Back to top';top.className='section-top';
 top.addEventListener('click',()=>{for(const other of links.querySelectorAll('[aria-current]'))other.removeAttribute('aria-current');summary.focus({preventScroll:true});window.scrollTo({top:0,behavior:'instant'});});
 links.append(top);index.append(summary,links);
 const intro=main.querySelector(':scope > .page-intro'),lead=main.querySelector(':scope > .page-intro ~ .page-lead');if(lead||intro)(lead||intro).after(index);else main.prepend(index);
}
initSectionIndex();
document.addEventListener('click',async event=>{
 const button=event.target.closest('[data-copy-text]');
 if(!button)return;
 const text=button.getAttribute('data-copy-text')||'';
 const previous=button.textContent;
 try{
  if(navigator.clipboard&&navigator.clipboard.writeText)await navigator.clipboard.writeText(text);
  else{
   const field=document.createElement('textarea');
   field.value=text;field.setAttribute('readonly','');field.style.position='fixed';field.style.left='-9999px';
   document.body.append(field);field.select();document.execCommand('copy');field.remove();
  }
  button.textContent='Copied';
  const plan=button.getAttribute('data-plan-preview');
  const card=button.closest('[data-override-card]');
  const detail=card&&card.nextElementSibling;
  const preview=(detail&&detail.querySelector('.override-plan'))||(card&&card.querySelector('.override-plan'));
  if(detail&&detail.classList.contains('override-detail'))detail.hidden=false;
  if(plan&&preview){preview.hidden=false;preview.textContent=plan;}
 }catch{
  button.textContent='Copy failed';
 }
 setTimeout(()=>{button.textContent=previous;},1600);
});
for(const tabs of document.querySelectorAll('[data-tabs]')){
 const buttons=Array.from(tabs.querySelectorAll('[data-tab]'));
 const panels=Array.from(document.querySelectorAll('[data-panel]')).filter(p=>p.dataset.group===tabs.dataset.tabs);
 function select(name){for(const button of buttons)button.setAttribute('aria-selected',String(button.dataset.tab===name));
  for(const panel of panels)panel.hidden=panel.dataset.panel!==name;initSectionIndex();}
 for(const button of buttons)button.addEventListener('click',()=>select(button.dataset.tab));
 if(buttons.length)select(buttons[0].dataset.tab);
}
// Last, because earlier setup moves selects and would drop the focus again.
try{
 const name=sessionStorage.getItem(refreshFocus);
 sessionStorage.removeItem(refreshFocus);
 const field=name&&document.querySelector('form[data-refresh-on]')?.elements.namedItem(name);
 if(field)field.focus({preventScroll:true});
}catch{}
})();
