/* Rueda LIDS — cuestionario, radar y sugerencias */
(function(){
  var $ = function(id){return document.getElementById(id);};
  var BASE = window.toolBase || "/demo/lids";
  var TOKEN = window.sessionToken || "demo";
  function api(path) {
    if (!TOKEN || TOKEN === "demo") return BASE + path;
    return BASE + path + (path.indexOf("?") === -1 ? "?" : "&") + "session=" + encodeURIComponent(TOKEN);
  }
  var estado={modo:"producto",preguntas:[],dimensiones:[],opciones:[],indice:0,respuestas:{},modelos:[],sugerencias:{}};
  var ULTIMO={scores:null,dims:null};

  function esc(s){return String(s==null?"":s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");}
  function post(path,body){return fetch(api(path),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body||{})}).then(function(r){return r.json();});}
  function mostrar(id){["view-intro","view-cuestionario","view-resultados"].forEach(function(v){$(v).classList.toggle("hidden",v!==id);});window.scrollTo(0,0);}

  // Tooltips ?
  document.addEventListener("mouseover",function(e){
    var t=e.target.closest(".help-q");if(!t)return;
    var tip=t.dataset.tip||"";
    var b=t.getBoundingClientRect();
    var div=document.createElement("div");div.className="tooltip-lids";div.textContent=tip;
    div.style.cssText="position:fixed;z-index:99;background:#1e293b;color:#fff;padding:10px;border-radius:8px;font-size:12px;max-width:300px;line-height:1.4;";
    div.style.left=Math.min(window.innerWidth-320,Math.max(8,b.left))+"px";
    div.style.top=(b.bottom+6)+"px";
    document.body.appendChild(div);
  });
  document.addEventListener("mouseout",function(e){if(e.target.closest(".help-q")){var d=document.querySelector(".tooltip-lids");if(d)d.remove();}});

  function cargarDatos(d){
    estado.modo=d.modo;estado.preguntas=d.preguntas;estado.dimensiones=d.dimensiones;
    estado.opciones=d.opciones;estado.modelos=d.modelos;estado.sugerencias=d.sugerencias_locales;
    $("fases-producto").classList.toggle("hidden",d.modo!=="producto");
    $("fases-servicio").classList.toggle("hidden",d.modo!=="servicio");
    $("panel-producto").classList.toggle("hidden",d.modo!=="producto");
    $("panel-servicio").classList.toggle("hidden",d.modo!=="servicio");
    $("tab-producto").classList.toggle("active",d.modo==="producto");
    $("tab-servicio").classList.toggle("active",d.modo==="servicio");
    }

  function cambiarModo(modo){post("/modo",{modo:modo}).then(cargarDatos);}

  function iniciar(){
    var esServ=estado.modo==="servicio";
    var nombre=esServ?$("servicio-nombre").value.trim():$("producto-nombre").value.trim();
    var desc=esServ?$("servicio-desc").value.trim():$("producto-desc").value.trim();
    localStorage.setItem("lids_producto",JSON.stringify({nombre:nombre,desc:desc}));
    post("/iniciar",{modo:estado.modo,nombre:nombre,desc:desc}).then(function(d){
      estado.preguntas=d.preguntas;estado.respuestas={};estado.indice=0;
      $("producto-tag").textContent=nombre?((esServ?"🛎 ":"📦 ")+nombre):"";
      mostrar("view-cuestionario");mostrarPregunta();
    });
  }

  function dimActual(){
    var p=estado.preguntas[estado.indice];
    return estado.dimensiones.find(function(d){return d.id===p.dim;})||estado.dimensiones[0];
  }
  function mostrarPregunta(){
    var p=estado.preguntas[estado.indice],dim=dimActual();
    $("fase-actual").textContent="Fase: "+dim.fase+" · "+dim.nombre;
    $("pregunta-actual").textContent=(estado.indice+1)+"/"+estado.preguntas.length+". "+p.texto;
    $("pregunta-desc").textContent=p.desc;
    $("pregunta-help").dataset.tip=p.ayuda||"Valora del 1 al 5.";
    var box=$("opciones");box.innerHTML="";
    estado.opciones.forEach(function(op){
      var lab=document.createElement("label");lab.style.cssText="display:block;margin:4px 0;font-weight:400;padding:6px;border-radius:6px;cursor:pointer";
      var v=op[0],marcado=estado.respuestas[estado.indice]===v;
      lab.innerHTML='<input type="radio" name="op" value="'+v+'" style="width:auto;margin-right:6px"'+(marcado?" checked":"")+'> '+esc(op[1]);
      lab.querySelector("input").onchange=function(){estado.respuestas[estado.indice]=v;post("/respuesta",{indice:estado.indice,valor:v});Array.prototype.forEach.call(box.children,function(x){x.style.background="";});lab.style.background="#dcfce7";};
      if(marcado)lab.style.background="#dcfce7";
      box.appendChild(lab);
    });
    $("btn-atras").disabled=estado.indice===0;
    $("btn-siguiente").textContent=estado.indice===estado.preguntas.length-1?"Ver resultados ✓":"Siguiente →";
    var pct=estado.indice/estado.preguntas.length*100;
    $("barra-progreso").value=pct;
    $("progreso-texto").textContent="Pregunta "+(estado.indice+1)+" de "+estado.preguntas.length;
  }
  function siguiente(){
    if(!estado.respuestas[estado.indice]){alert("Selecciona una opción 1-5 para continuar.");return;}
    if(estado.indice<estado.preguntas.length-1){estado.indice++;mostrarPregunta();}
    else finalizar();
  }
  function atras(){if(estado.indice>0){estado.indice--;mostrarPregunta();}}

  function finalizar(){
    post("/finalizar",{}).then(function(d){
      ULTIMO={scores:d.scores,dims:d.dimensiones};
      $("resumen-global").innerHTML=(d.resumen.nombre?("<strong>"+esc(d.resumen.nombre)+"</strong><br>"):"")+
        "Media global: <strong>"+d.resumen.media.toFixed(1)+" / 5</strong> · Prioridad: <strong>"+esc(d.resumen.peor_nombre)+" ("+d.resumen.peor_nota.toFixed(1)+")</strong>";
      dibujarRadar(d.scores,d.dimensiones);
      mostrarPuntuaciones(d.scores,d.dimensiones,d.respuestas,d.mapa);
      mostrarSugerencias(d.sugerencias);
      $("sugerencias-output").textContent="Sugerencias locales ya visibles arriba. Usa IA solo si quieres redacción ampliada.";
      mostrar("view-resultados");
    });
  }

  function dibujarRadar(scores,dims){
    var c=$("radarChart"),ctx=c.getContext("2d"),size=600,cx=300,cy=310,R=200,n=dims.length;
    c.width=size;c.height=size;ctx.clearRect(0,0,size,size);
    var vals=dims.map(function(d){return Math.max(0,Math.min(5,scores[d.id]||0));});
    for(var lvl=1;lvl<=5;lvl++){
      var r=R/5*lvl;ctx.beginPath();
      for(var i=0;i<n;i++){var a=Math.PI*2*i/n-Math.PI/2,x=cx+Math.cos(a)*r,y=cy+Math.sin(a)*r;if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);}
      ctx.closePath();ctx.strokeStyle=lvl===5?"#9e9e9e":"rgba(0,0,0,0.15)";ctx.lineWidth=lvl===5?1.5:1;ctx.stroke();
      ctx.fillStyle="#999";ctx.font="11px sans-serif";ctx.fillText(String(lvl),cx+4,cy-r+12);
    }
    dims.forEach(function(d,i){
      var a=Math.PI*2*i/n-Math.PI/2;ctx.beginPath();ctx.moveTo(cx,cy);ctx.lineTo(cx+Math.cos(a)*R,cy+Math.sin(a)*R);ctx.strokeStyle="rgba(0,0,0,0.12)";ctx.stroke();
      var lx=cx+Math.cos(a)*(R+28),ly=cy+Math.sin(a)*(R+28);ctx.fillStyle="#1b5e20";ctx.font="bold 11px sans-serif";ctx.textAlign="center";
      var palabras=d.nombre.split(" ");
      if(d.nombre.length>16&&palabras.length>1){var m=Math.ceil(palabras.length/2);ctx.fillText(palabras.slice(0,m).join(" "),lx,ly-6);ctx.fillText(palabras.slice(m).join(" "),lx,ly+7);}
      else ctx.fillText(d.nombre,lx,ly);
      ctx.textAlign="left";
    });
    ctx.beginPath();vals.forEach(function(v,i){var a=Math.PI*2*i/n-Math.PI/2,r=R/5*v,x=cx+Math.cos(a)*r,y=cy+Math.sin(a)*r;if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});
    ctx.closePath();ctx.fillStyle="rgba(46,125,50,0.25)";ctx.fill();ctx.strokeStyle="rgba(46,125,50,1)";ctx.lineWidth=2.5;ctx.stroke();
    vals.forEach(function(v,i){var a=Math.PI*2*i/n-Math.PI/2,r=R/5*v,x=cx+Math.cos(a)*r,y=cy+Math.sin(a)*r;
      ctx.beginPath();ctx.arc(x,y,5,0,Math.PI*2);ctx.fillStyle=v<3?"#e53935":(v<4?"#fb8c00":"#2e7d32");ctx.fill();ctx.strokeStyle="#fff";ctx.lineWidth=2;ctx.stroke();});
  }

  function colorTermino(v){return !v?"":(v>=4?"color:#2e7d32;font-weight:700":(v>=3?"color:#fb8c00;font-weight:700":"color:#e53935;font-weight:700"));}

  function mostrarPuntuaciones(scores,dims,respuestas,mapa){
    var cont=$("puntuaciones");cont.innerHTML="";
    dims.forEach(function(dim){
      var v=scores[dim.id]||0,clase=v>=4?"puntuacion-alta":(v>=3?"puntuacion-media":"puntuacion-baja");
      var div=document.createElement("div");div.className="card "+clase;div.style.padding="10px";div.style.margin="6px 0";
      var idxs=(mapa&&mapa[dim.id])||[];
      var terms=(dim.terms||[]).map(function(t){var qi=idxs[t.q],rv=(qi!=null?respuestas[qi]:0)||0;return '<span style="'+colorTermino(rv)+'">'+esc(t.t)+'</span>';}).join(" · ");
      div.innerHTML="<strong>"+esc(dim.nombre)+":</strong> "+v.toFixed(1)+" / 5"+(terms?"<br>"+terms:"");
      cont.appendChild(div);
    });
  }

  function mostrarSugerencias(lista){
    var cont=$("sugerencias-locales");cont.innerHTML="";
    lista.forEach(function(d){
      var div=document.createElement("div");div.className="card";div.style.padding="10px";div.style.margin="6px 0";
      div.innerHTML="<strong>"+esc(d.nombre)+" ("+d.nota.toFixed(1)+"/5) — prioridad alta:</strong><ul>"+
        d.consejos.map(function(s){return "<li>"+esc(s)+"</li>";}).join("")+"</ul>";
      cont.appendChild(div);
    });
  }

  function volver(){mostrar(ULTIMO.scores?"view-resultados":"view-intro");}

  function generarIA(){
    var out=$("sugerencias-output");
    out.innerHTML="<p>Generando sugerencias…</p>";
    post("/sugerencias-ia",{}).then(function(d){
      if(d.ok){
        out.innerHTML=d.html+'<p class="small">✓ Generado con '+esc(d.modelo)+(d.reintentos&&d.reintentos.length?" (tras reintentos)":"")+"</p>";
      } else {
        out.innerHTML='<p>❌ '+esc(d.error||"No se pudo generar")+'</p>'+(d.intentos?'<p class="small">'+d.intentos.map(esc).join("<br>")+'</p>':"");
      }
    }).catch(function(e){out.textContent="Error: "+e.message;});
  }

  function exportar(){
    fetch(api("/exportar")).then(function(r){return r.blob();}).then(function(b){
      var a=document.createElement("a");a.href=URL.createObjectURL(b);a.download="diagnostico-lids.json";a.click();
      setTimeout(function(){URL.revokeObjectURL(a.href);},2000);
    });
  }

  window.mostrar=mostrar;window.cambiarModo=cambiarModo;window.iniciar=iniciar;window.siguiente=siguiente;
  window.atras=atras;window.volver=volver;window.generarIA=generarIA;window.exportar=exportar;

  document.addEventListener("DOMContentLoaded",function(){
    fetch(api("/datos")).then(function(r){return r.json();}).then(function(d){
      cargarDatos(d);
    }).catch(function(e){console.error("Error cargando datos LIDS:",e);});
  });
})();
