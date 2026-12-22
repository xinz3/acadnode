// The server renders every listing. Preserve one entry per level, including deep links.
const trail=Array.from(document.querySelectorAll('.crumbs a'),a=>a.getAttribute('href'));
const current=trail.at(-1);
if(history.state?.folder!==current){
  trail.forEach((folder,i)=>{
    if(i===0)history.replaceState({folder},'',folder);
    else history.pushState({folder},'',folder);
  });
}
window.addEventListener('popstate',()=>{
  if(history.state?.folder!==current)location.reload();
});
document.addEventListener('click',event=>{
  const a=event.target.closest('.folder, a.folder-back, .parent-link, .crumbs a');
  if(!a||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
  event.preventDefault();
  const folder=a.getAttribute('href'),index=trail.indexOf(folder);
  if(index<0){
    history.pushState({folder},'',folder);
    location.reload();
  }else if(folder!==current)history.go(index+1-trail.length);
});
const pick=document.getElementById('picker'), upload=document.getElementById('upload'), msg=document.getElementById('file-msg');
upload.onclick=()=>pick.click();
pick.onchange=async()=>{
  const file=pick.files[0]; if(!file)return;
  pick.value='';
  if(!file.size||file.size>100*1024*1024){msg.textContent='Choose a non-empty file up to 100 MiB.';return;}
  upload.disabled=true;msg.textContent='Uploading…';
  try{
    const folder=pick.dataset.folder;
    const r=await fetch(folder+(folder.endsWith('=')?'':'/')+encodeURIComponent(file.name),{method:'POST',headers:{'X-AcadNode':'files','Content-Type':'application/octet-stream'},body:file});
    if(r.status===409){msg.textContent='That name already exists. Rename your file before uploading.';return;}
    if(r.status!==201)throw Error();
    location.reload();
  }catch{msg.textContent='Upload failed. Refresh the folder to check before retrying.';}
  finally{upload.disabled=false;}
};
