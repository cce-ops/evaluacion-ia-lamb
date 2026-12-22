/* SlideJudge — interfaz y flujo */
(function(){
  var $ = function(id){return document.getElementById(id);};
  var BASE = window.toolBase || "/demo/presentaciones";
  var TOKEN = window.sessionToken || "demo";
  function api(path) {
    if (!TOKEN || TOKEN === "demo") return BASE + path;
    return BASE + path + (path.indexOf("?") === -1 ? "?" : "&") + "session=" + encodeURIComponent(TOKEN);
  }
  var STATE={refs:[],lista:[],configCargada:false,images:{}};
  function esc(s){return String(s==null?"":s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");}
  function post(path,body,isForm){
    var opts=isForm?{method:"POST",body:body}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body||{})};
    return fetch(api(path),opts).then(function(r){return r.json().then(function(d){if(!r.ok)throw new Error(d.error||("HTTP "+r.status));return d;});});
  }

  document.addEventListener("mouseover",function(e){
    var t=e.target.closest(".help-q");if(!t)return;
    var b=t.getBoundingClientRect(),div=document.createElement("div");
    div.textContent=t.dataset.tip||"";
    div.style.cssText="position:fixed;z-index:99;background:#1e293b;color:#fff;padding:10px;border-radius:8px;font-size:12px;max-width:300px;";
    div.style.left=Math.min(window.innerWidth-310,Math.max(8,b.left))+"px";div.style.top=(b.bottom+6)+"px";
    document.body.appendChild(div);
  });
  document.addEventListener("mouseout",function(e){if(e.target.closest(".help-q")){var d=document.querySelector("div[style*='z-index: 99']");if(d)d.remove();}});

  STATE.configCargada=true;
  function subirRubrica(input){
    var f=input.files[0];if(!f)return;
    var fd=new FormData();fd.append("file",f);
    post("/rubrica/archivo",fd,true).then(function(d){
      $("rubrica-texto").value=d.text;$("fuente-rubrica").textContent="Fuente: "+d.source;
    }).catch(function(e){$("fuente-rubrica").textContent="Error: "+e.message;});
  }
  function guardarRubrica(){
    post("/rubrica/guardar",{text:$("rubrica-texto").value,source:$("fuente-rubrica").textContent.replace("Fuente: ","")||"Manual"});
  }
  function anadirRef(input){
    var f=input.files[0];if(!f)return;
    var fd=new FormData();fd.append("file",f);
    $("estado-pres").textContent="Procesando referencia…";
    post("/referencia/anadir",fd,true).then(function(d){
      STATE.refs.push({id:String(STATE.refs.length+1),name:f.name,slides:d.slides});
      renderRefs();
      $("estado-pres").textContent="Referencia añadida: "+d.slides+" diapositivas.";
    }).catch(function(e){$("estado-pres").textContent="Error: "+e.message;});
  }
  function quitarRef(id){
    post("/referencia/quitar",{id:id}).then(function(){STATE.refs=STATE.refs.filter(function(r){return r.id!==id;});renderRefs();});
  }
  function renderRefs(){
    $("lista-refs").innerHTML=STATE.refs.map(function(r){
      return '<div style="display:flex;justify-content:space-between;align-items:center;padding:4px 0;border-bottom:1px solid #f3f4f6">'+
        '<span class="small">'+esc(r.name)+' ('+r.slides+')</span><button class="btn btn-sm" onclick="quitarRef(\''+r.id+'\')">✕</button></div>';
    }).join("")||'<p class="small">Sin presentaciones de referencia.</p>';
  }
  function subirPresentacion(input){
    var f=input.files[0];if(!f)return;
    var fd=new FormData();fd.append("file",f);
    $("estado-pres").textContent="Extrayendo diapositivas…";
    post("/presentacion/subir",fd,true).then(function(d){
      $("estado-pres").textContent=d.count+" diapositivas extraídas de "+d.fileName+".";
      STATE.lista=[];
      $("card-evaluar").style.display="block";
      $("resumen-config").innerHTML="<strong>Archivo:</strong> "+esc(d.fileName)+"<br><strong>Diapositivas:</strong> "+d.count+
        "<br><strong>Rúbrica:</strong> "+($("rubrica-texto").value.trim()?"activa":"no")+
        "<br><strong>Referencias:</strong> "+STATE.refs.length;
    }).catch(function(e){$("estado-pres").textContent="Error: "+e.message;});
  }
  function evaluar(){
    $("logs").textContent="Analizando…";
    post("/evaluar",{}).then(function(d){
      $("logs").textContent=(d.logs||[]).join("\n");
      $("panel-subir").style.display="none";
      $("panel-resultados").style.display="block";
      STATE.images={};(d.images||[]).forEach(function(im){STATE.images[im.slideNumber]=im.dataUrl;});
      renderResultado(d.result);
    }).catch(function(e){$("logs").textContent="Error: "+e.message;});
  }
  function renderResultado(r){
    $("valoracion-global").textContent="Valoración global: "+r.overallAssessment;
    $("resumen").textContent=r.summary;
    $("info-modelo").textContent="Evaluado con "+r.model;
    $("criterios").innerHTML=(r.criteria||[]).map(function(c){
      return '<div class="card" style="padding:10px;margin:6px 0"><strong>'+esc(c.name)+'</strong><p class="small">'+esc(c.feedback)+'</p></div>';
    }).join("");
    // Vista desplegable diapositiva + feedback (split view)
    $("diapositivas").innerHTML=(r.slides||[]).map(function(s,i){
      return slideFeedbackHTML(s,i);
    }).join("");
    // Abrir la primera por defecto
    var first=$("slide-body-0");if(first){first.style.display="block";}
  }

  function slideFeedbackHTML(s,i){
    var img=STATE.images[s.slideNumber];
    var strengths=(s.strengths||[]).map(function(x){return '<li><span style="color:#10b981">●</span> '+esc(x)+'</li>';}).join("");
    var improvements=(s.improvements||[]).map(function(x){return '<li><span style="color:#f59e0b">●</span> '+esc(x)+'</li>';}).join("");
    var sinComentarios=(!strengths&&!improvements)?'<p class="small">Sin comentarios adicionales para esta diapositiva.</p>':"";
    var preview=img
      ? '<div style="cursor:pointer;border:1px solid #e5e7eb;border-radius:8px;overflow:hidden;background:#f3f4f6" onclick="abrirModal('+s.slideNumber+')">'+
          '<img src="'+img+'" alt="Diapositiva '+s.slideNumber+'" style="width:100%;max-height:240px;object-fit:contain;display:block" />'+
          '<div style="text-align:center;font-size:11px;color:#6b7280;padding:4px">🔍 Ampliar vista</div></div>'
      : '<div style="border:1px dashed #d1d5db;border-radius:8px;padding:24px;text-align:center;color:#9ca3af;font-size:12px">Vista previa no disponible</div>';
    return '<div class="card" style="padding:0;margin:8px 0;overflow:hidden">'+
      '<button type="button" onclick="toggleSlide('+i+')" style="width:100%;display:flex;justify-content:space-between;align-items:center;padding:12px;background:none;border:none;cursor:pointer;text-align:left">'+
        '<span style="display:flex;align-items:center;gap:10px">'+
          '<span style="width:34px;height:34px;border-radius:8px;background:#f3f4f6;border:1px solid #e5e7eb;display:flex;align-items:center;justify-content:center;font-weight:700">'+s.slideNumber+'</span>'+
          '<span><strong style="font-size:14px">'+esc(s.title||("Diapositiva "+s.slideNumber))+'</strong><br><span class="small">Diapositiva '+s.slideNumber+'</span></span>'+
        '</span><span id="chev-'+i+'" style="transition:transform .2s">▼</span>'+
      '</button>'+
      '<div id="slide-body-'+i+'" style="display:none;border-top:1px solid #e5e7eb;padding:14px">'+
        '<div style="display:grid;grid-template-columns:5fr 7fr;gap:18px">'+
          '<div>'+preview+'</div>'+
          '<div>'+
            (strengths?'<div style="margin-bottom:12px"><div style="font-size:11px;font-weight:800;color:#166534;text-transform:uppercase;letter-spacing:.05em;margin-bottom:6px">✓ Puntos fuertes</div><ul style="list-style:none;padding:0;margin:0;font-size:12px;line-height:1.6">'+strengths+'</ul></div>':"")+
            (improvements?'<div><div style="font-size:11px;font-weight:800;color:#92400e;text-transform:uppercase;letter-spacing:.05em;margin-bottom:6px">🔧 Recomendaciones</div><ul style="list-style:none;padding:0;margin:0;font-size:12px;line-height:1.6">'+improvements+'</ul></div>':"")+
            sinComentarios+
          '</div>'+
        '</div>'+
      '</div>'+
    '</div>';
  }

  function toggleSlide(i){
    var b=$("slide-body-"+i),c=$("chev-"+i);
    if(!b)return;
    var abrir=b.style.display!=="block";
    b.style.display=abrir?"block":"none";
    c.style.transform=abrir?"rotate(180deg)":"";
  }
  function abrirModal(n){
    var img=STATE.images[n];if(!img)return;
    var overlay=document.createElement("div");
    overlay.style.cssText="position:fixed;inset:0;z-index:100;background:rgba(15,23,42,.85);display:flex;align-items:center;justify-content:center;padding:20px";
    overlay.onclick=function(){overlay.remove();};
    var box=document.createElement("div");
    box.style.cssText="background:#fff;border-radius:12px;padding:12px;max-width:95vw;max-height:90vh;overflow:auto";
    box.onclick=function(e){e.stopPropagation();};
    box.innerHTML='<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px"><strong>Diapositiva '+n+'</strong><button class="btn btn-sm" onclick="this.closest(\'div[style*=fixed]\').remove()">✕ Cerrar</button></div>'+
      '<img src="'+img+'" style="max-width:90vw;max-height:78vh;object-fit:contain;border-radius:8px" />';
    overlay.appendChild(box);document.body.appendChild(overlay);
  }
  function reset(){post("/reset",{}).then(function(){location.reload();});}

  window.subirRubrica=subirRubrica;
  window.guardarRubrica=guardarRubrica;window.anadirRef=anadirRef;window.quitarRef=quitarRef;
  window.subirPresentacion=subirPresentacion;window.evaluar=evaluar;window.reset=reset;
  window.toggleSlide=toggleSlide;window.abrirModal=abrirModal;
  renderRefs();
})();
